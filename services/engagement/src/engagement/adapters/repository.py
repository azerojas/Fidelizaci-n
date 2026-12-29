from datetime import datetime
from typing import Any
from uuid import UUID, uuid7

from service_kit.repository import SqlRepository
from sqlalchemy import Row

from engagement.application.ports import Delivery, Promotion
from engagement.domain.policies import (
    ATTRIBUTION,
    MAX_DAYS_AWAY,
    MAX_RADIUS,
    NEARBY_WINDOW,
    WEEKLY_CAP,
    Group,
    Segment,
)

PROMOTION = (
    "SELECT id, title, body, segment, threshold, use_control, status, scheduled_at FROM promotion"
    " WHERE tenant_id = :tenant_id"
)
SEGMENTS = {
    Segment.ALL: "CAST(:threshold AS bigint) IS NOT NULL",
    Segment.INACTIVE: (
        "s.last_visit_at < now()"
        f" - make_interval(days => least(CAST(:threshold AS integer), {MAX_DAYS_AWAY}))"
    ),
    Segment.BALANCE: "s.balance >= :threshold",
    Segment.VISITS: "s.visits >= :threshold",
    Segment.SPENT: "s.spent_cents >= :threshold",
    Segment.NEARBY: (
        "s.location AND EXISTS (SELECT 1 FROM nearby n WHERE n.tenant_id = s.tenant_id"
        " AND n.customer_id = s.customer_id AND n.distance_m <= :threshold"
        f" AND n.seen_at > now() - interval '{int(NEARBY_WINDOW.total_seconds())} seconds')"
    ),
}

PEOPLE = (
    "WITH recent AS (SELECT customer_id, max(paid_at) AS last_at,"
    " count(*) FILTER (WHERE paid_at >= now() - make_interval(days => :days)) AS payments,"
    " count(DISTINCT CAST(paid_at AT TIME ZONE 'America/Lima' AS date))"
    " FILTER (WHERE paid_at >= now() - make_interval(days => :days)) AS days,"
    " bool_or(paid_at < now() - make_interval(days => :days)) AS came_before"
    " FROM payment_record WHERE tenant_id = :tenant_id AND NOT refunded"
    " AND paid_at >= now() - make_interval(days => 2 * :days) GROUP BY customer_id),"
    " person AS (SELECT s.customer_id, s.marketing, s.visits, s.spent_cents, s.balance,"
    " coalesce(r.days, 0) AS recent_days, coalesce(r.came_before, false) AS came_before,"
    " coalesce(r.last_at, (SELECT max(p.paid_at) FROM payment_record p"
    " WHERE p.tenant_id = s.tenant_id AND p.customer_id = s.customer_id"
    " AND NOT p.refunded)) AS last_visit_at,"
    " CASE WHEN s.visits = 0 THEN 'NEVER' WHEN r.customer_id IS NULL THEN 'LOST'"
    " WHEN r.payments = 0 THEN 'AWAY'"
    " WHEN r.payments = s.visits AND r.days = 1 THEN 'NEW' ELSE 'REGULAR' END AS kind"
    " FROM customer_stats s LEFT JOIN recent r ON r.customer_id = s.customer_id"
    " WHERE s.tenant_id = :tenant_id AND NOT s.erased)"
)


class EngagementRepository(SqlRepository):
    topic = "engagement-events"

    async def add_promotion(self, item: Promotion) -> None:
        await self._run(
            "INSERT INTO promotion (id, tenant_id, title, body, segment, threshold, use_control,"
            " status, scheduled_at) VALUES (:id, :tenant_id, :title, :body, :segment, :threshold,"
            " :control, :status, :scheduled)",
            id=item.id,
            title=item.title,
            body=item.body,
            segment=item.segment,
            threshold=item.threshold,
            control=item.use_control,
            status=item.status,
            scheduled=item.scheduled_at,
        )

    async def promotions(self) -> list[Promotion]:
        rows = await self._run(f"{PROMOTION} ORDER BY id DESC LIMIT 100")
        return [Promotion(**row._mapping) for row in rows]

    async def lock_promotion(self, promotion_id: UUID) -> Promotion | None:
        row = (await self._run(f"{PROMOTION} AND id = :id FOR UPDATE", id=promotion_id)).first()
        return Promotion(**row._mapping) if row else None

    async def set_promotion_status(self, promotion_id: UUID, status: str) -> None:
        await self._run(
            "UPDATE promotion SET status = :status WHERE tenant_id = :tenant_id AND id = :id",
            id=promotion_id,
            status=status,
        )

    async def audience(self, promotion: Promotion, limit: int) -> list[UUID]:
        rows = await self._run(
            "SELECT s.customer_id FROM customer_stats s WHERE s.tenant_id = :tenant_id"
            f" AND s.marketing AND NOT s.erased AND {SEGMENTS[Segment(promotion.segment)]}"
            " AND NOT EXISTS (SELECT 1 FROM delivery d WHERE d.tenant_id = s.tenant_id"
            " AND d.promotion_id = :promotion AND d.customer_id = s.customer_id)"
            " AND (SELECT count(*) FROM delivery d WHERE d.tenant_id = s.tenant_id"
            " AND d.customer_id = s.customer_id AND NOT d.is_control"
            " AND d.sent_at > now() - interval '7 days') < :cap"
            " ORDER BY s.customer_id LIMIT :limit FOR UPDATE",
            threshold=promotion.threshold,
            promotion=promotion.id,
            cap=WEEKLY_CAP,
            limit=limit,
        )
        return [row.customer_id for row in rows]

    async def add_delivery(self, delivery: Delivery) -> None:
        await self._run(
            "INSERT INTO delivery (id, tenant_id, promotion_id, customer_id, is_control)"
            " VALUES (:id, :tenant_id, :promotion, :customer, :control)",
            id=delivery.id,
            promotion=delivery.promotion_id,
            customer=delivery.customer_id,
            control=delivery.is_control,
        )

    async def add_notice(
        self, customer_id: UUID, kind: str, title: str, body: str, promotion_id: UUID | None
    ) -> None:
        await self._run(
            "INSERT INTO notice (id, tenant_id, customer_id, kind, title, body, promotion_id)"
            " VALUES (:id, :tenant_id, :customer, :kind, :title, :body, :promotion)",
            id=uuid7(),
            customer=customer_id,
            kind=kind,
            title=title,
            body=body,
            promotion=promotion_id,
        )

    async def set_consent(self, customer_id: UUID, granted: bool, version: int) -> None:
        await self._run(
            "INSERT INTO customer_stats (tenant_id, customer_id, marketing, consent_version)"
            " VALUES (:tenant_id, :customer, :granted, :version)"
            " ON CONFLICT (tenant_id, customer_id) DO UPDATE SET marketing = excluded.marketing,"
            " consent_version = excluded.consent_version"
            " WHERE customer_stats.consent_version < excluded.consent_version"
            " AND NOT customer_stats.erased",
            customer=customer_id,
            granted=granted,
            version=version,
        )

    async def set_location(self, customer_id: UUID, granted: bool, version: int) -> None:
        await self._run(
            "INSERT INTO customer_stats (tenant_id, customer_id, location, location_version)"
            " VALUES (:tenant_id, :customer, :granted, :version)"
            " ON CONFLICT (tenant_id, customer_id) DO UPDATE SET location = excluded.location,"
            " location_version = excluded.location_version"
            " WHERE customer_stats.location_version < excluded.location_version"
            " AND NOT customer_stats.erased",
            customer=customer_id,
            granted=granted,
            version=version,
        )
        if not granted:
            await self.forget_nearby(customer_id)

    async def forget_nearby(self, customer_id: UUID) -> None:
        await self._run(
            "DELETE FROM nearby WHERE tenant_id = :tenant_id AND customer_id = :customer",
            customer=customer_id,
        )

    async def zones(self) -> list[Row[Any]]:
        rows = await self._run(
            "SELECT z.branch_id, z.latitude, z.longitude,"
            " count(s.customer_id) FILTER (WHERE n.distance_m <= 200) AS within_200,"
            " count(s.customer_id) AS within_300 FROM branch_zone z"
            " LEFT JOIN nearby n ON n.tenant_id = z.tenant_id AND n.branch_id = z.branch_id"
            " AND n.distance_m <= :radius AND n.seen_at > now() - CAST(:window AS interval)"
            " LEFT JOIN customer_stats s ON s.tenant_id = n.tenant_id"
            " AND s.customer_id = n.customer_id AND s.marketing AND s.location AND NOT s.erased"
            " WHERE z.tenant_id = :tenant_id"
            " GROUP BY z.branch_id, z.latitude, z.longitude ORDER BY z.branch_id",
            radius=MAX_RADIUS,
            window=NEARBY_WINDOW,
        )
        return list(rows)

    async def set_zone(self, branch_id: UUID, latitude: float, longitude: float) -> None:
        await self.delete_zone(branch_id)
        await self._run(
            "INSERT INTO branch_zone (tenant_id, branch_id, latitude, longitude)"
            " VALUES (:tenant_id, :branch, :latitude, :longitude)",
            branch=branch_id,
            latitude=latitude,
            longitude=longitude,
        )

    async def delete_zone(self, branch_id: UUID) -> None:
        await self._run(
            "DELETE FROM branch_zone WHERE tenant_id = :tenant_id AND branch_id = :branch",
            branch=branch_id,
        )

    async def set_balance(self, customer_id: UUID, balance: int, version: int) -> None:
        await self._run(
            "INSERT INTO customer_stats (tenant_id, customer_id, balance, balance_version)"
            " VALUES (:tenant_id, :customer, :balance, :version)"
            " ON CONFLICT (tenant_id, customer_id) DO UPDATE SET balance = excluded.balance,"
            " balance_version = excluded.balance_version"
            " WHERE customer_stats.balance_version < excluded.balance_version",
            customer=customer_id,
            balance=balance,
            version=version,
        )

    async def erase(self, customer_id: UUID) -> None:
        await self._run(
            "INSERT INTO customer_stats (tenant_id, customer_id, erased)"
            " VALUES (:tenant_id, :customer, true) ON CONFLICT (tenant_id, customer_id)"
            " DO UPDATE SET erased = true, marketing = false, location = false",
            customer=customer_id,
        )
        await self.forget_nearby(customer_id)

    async def add_payment(
        self, payment_id: UUID, customer_id: UUID, amount: int, moment: datetime
    ) -> bool:
        result = await self._run(
            "INSERT INTO payment_record (tenant_id, payment_id, customer_id, amount_cents, paid_at)"
            " VALUES (:tenant_id, :payment, :customer, :amount, :moment) ON CONFLICT DO NOTHING",
            payment=payment_id,
            customer=customer_id,
            amount=amount,
            moment=moment,
        )
        if result.rowcount != 1:
            return False
        await self._run(
            "INSERT INTO customer_stats (tenant_id, customer_id, visits, spent_cents,"
            " last_visit_at) VALUES (:tenant_id, :customer, 1, :amount, :moment)"
            " ON CONFLICT (tenant_id, customer_id) DO UPDATE SET"
            " visits = customer_stats.visits + 1,"
            " spent_cents = customer_stats.spent_cents + excluded.spent_cents,"
            " last_visit_at = greatest(customer_stats.last_visit_at, excluded.last_visit_at)",
            customer=customer_id,
            amount=amount,
            moment=moment,
        )
        return True

    async def refund_payment(self, payment_id: UUID) -> None:
        await self.lock(f"payment:{payment_id}")
        row = (
            await self._run(
                "UPDATE payment_record SET refunded = true WHERE tenant_id = :tenant_id"
                " AND payment_id = :payment AND NOT refunded RETURNING customer_id, amount_cents",
                payment=payment_id,
            )
        ).first()
        if row is None:
            await self._run(
                "INSERT INTO payment_record (tenant_id, payment_id, amount_cents, refunded)"
                " VALUES (:tenant_id, :payment, 0, true) ON CONFLICT DO NOTHING",
                payment=payment_id,
            )
            return
        await self._run(
            "UPDATE customer_stats SET visits = visits - 1, spent_cents = spent_cents - :amount"
            " WHERE tenant_id = :tenant_id AND customer_id = :customer",
            customer=row.customer_id,
            amount=row.amount_cents,
        )
        await self._run(
            "UPDATE delivery SET converted_at = NULL, payment_id = NULL, amount_cents = NULL"
            " WHERE tenant_id = :tenant_id AND payment_id = :payment",
            payment=payment_id,
        )

    async def convert(
        self, customer_id: UUID, payment_id: UUID, amount: int, moment: datetime
    ) -> Delivery | None:
        row = (
            await self._run(
                "UPDATE delivery SET converted_at = :moment, payment_id = :payment,"
                " amount_cents = :amount WHERE tenant_id = :tenant_id AND id ="
                " (SELECT id FROM delivery WHERE tenant_id = :tenant_id"
                " AND customer_id = :customer AND converted_at IS NULL AND sent_at <= :moment"
                " AND sent_at >= CAST(:moment AS timestamptz) - CAST(:window AS interval)"
                " ORDER BY sent_at DESC, id DESC LIMIT 1 FOR UPDATE)"
                " RETURNING id, promotion_id, customer_id, is_control",
                customer=customer_id,
                payment=payment_id,
                amount=amount,
                moment=moment,
                window=ATTRIBUTION,
            )
        ).first()
        return Delivery(**row._mapping) if row else None

    async def results(self, promotion_id: UUID) -> Row[Any]:
        return (
            await self._run(
                "SELECT count(*) FILTER (WHERE NOT is_control) AS sent,"
                " count(converted_at) FILTER (WHERE NOT is_control) AS converted,"
                " coalesce(sum(amount_cents) FILTER (WHERE NOT is_control), 0)::bigint"
                " AS amount_cents, count(*) FILTER (WHERE is_control) AS control,"
                " count(converted_at) FILTER (WHERE is_control) AS control_converted"
                " FROM delivery WHERE tenant_id = :tenant_id AND promotion_id = :id",
                id=promotion_id,
            )
        ).one()

    async def customers(self, segment: Segment, threshold: int) -> list[Row[Any]]:
        rows = await self._run(
            "SELECT s.customer_id, s.marketing, s.visits, s.spent_cents, s.balance,"
            f" s.last_visit_at FROM customer_stats s WHERE s.tenant_id = :tenant_id"
            f" AND NOT s.erased AND {SEGMENTS[segment]}"
            " ORDER BY s.last_visit_at DESC NULLS LAST, s.customer_id LIMIT 200",
            threshold=threshold,
        )
        return list(rows)

    async def group_totals(self, days: int) -> Row[Any]:
        totals = ", ".join(
            f"count(*) FILTER (WHERE kind = '{group}') AS {group.lower()}" for group in Group
        )
        return (
            await self._run(
                f"{PEOPLE} SELECT {totals}, count(*) FILTER (WHERE came_before) AS came_before,"
                " count(*) FILTER (WHERE came_before AND recent_days > 0) AS came_back FROM person",
                days=days,
            )
        ).one()

    async def group_people(self, group: Group, days: int) -> list[Row[Any]]:
        rows = await self._run(
            f"{PEOPLE} SELECT customer_id, marketing, visits, spent_cents, balance, last_visit_at"
            " FROM person WHERE kind = :group"
            " ORDER BY last_visit_at DESC NULLS LAST, customer_id LIMIT 200",
            group=group,
            days=days,
        )
        return list(rows)

    async def weekly_visitors(self, weeks: int) -> list[Row[Any]]:
        rows = await self._run(
            "WITH calendar AS (SELECT date_trunc('week', now() AT TIME ZONE 'America/Lima')"
            " - make_interval(weeks => step) AS week FROM generate_series(0, :weeks - 1) step),"
            " visit AS (SELECT p.customer_id,"
            " date_trunc('week', p.paid_at AT TIME ZONE 'America/Lima') AS week,"
            " count(*) AS payments FROM payment_record p"
            " WHERE p.tenant_id = :tenant_id AND NOT p.refunded AND p.paid_at >="
            " (SELECT min(week) AT TIME ZONE 'America/Lima' FROM calendar) GROUP BY 1, 2),"
            " known AS (SELECT v.week, v.week = min(v.week) OVER person"
            " AND s.visits = sum(v.payments) OVER person AS is_new"
            " FROM visit v JOIN customer_stats s ON s.tenant_id = :tenant_id"
            " AND s.customer_id = v.customer_id AND NOT s.erased"
            " WINDOW person AS (PARTITION BY v.customer_id))"
            " SELECT CAST(c.week AS date) AS starts_on,"
            " count(*) FILTER (WHERE k.is_new) AS new,"
            " count(*) FILTER (WHERE NOT k.is_new) AS returning"
            " FROM calendar c LEFT JOIN known k ON k.week = c.week GROUP BY c.week ORDER BY c.week",
            weeks=weeks,
        )
        return list(rows)

    async def review_links(self) -> list[Row[Any]]:
        rows = await self._run(
            "SELECT branch_id, url FROM review_link WHERE tenant_id = :tenant_id ORDER BY branch_id"
        )
        return list(rows)

    async def set_review_link(self, branch_id: UUID, url: str) -> None:
        await self._run(
            "INSERT INTO review_link (tenant_id, branch_id, url)"
            " VALUES (:tenant_id, :branch, :url)"
            " ON CONFLICT (tenant_id, branch_id) DO UPDATE SET url = excluded.url",
            branch=branch_id,
            url=url,
        )

    async def delete_review_link(self, branch_id: UUID) -> None:
        await self._run(
            "DELETE FROM review_link WHERE tenant_id = :tenant_id AND branch_id = :branch",
            branch=branch_id,
        )
