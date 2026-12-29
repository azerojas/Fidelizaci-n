from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from engagement.domain.policies import MAX_RADIUS, distance_m


async def record_position(
    connection: AsyncConnection, customer_id: UUID, latitude: float, longitude: float
) -> None:
    owner = {"customer": customer_id}
    zones = await connection.execute(
        text("SELECT tenant_id, branch_id, latitude, longitude FROM branch_zone")
    )
    near = [
        {"tenant": zone.tenant_id, "branch": zone.branch_id, "distance": distance} | owner
        for zone in zones
        if (distance := distance_m(latitude, longitude, zone.latitude, zone.longitude))
        <= MAX_RADIUS
    ]
    await forget_position(connection, customer_id)
    if near:
        await connection.execute(
            text(
                "INSERT INTO nearby (tenant_id, branch_id, customer_id, distance_m)"
                " VALUES (:tenant, :branch, :customer, :distance)"
                " ON CONFLICT (tenant_id, branch_id, customer_id)"
                " DO UPDATE SET distance_m = excluded.distance_m, seen_at = now()"
            ),
            near,
        )


async def forget_position(connection: AsyncConnection, customer_id: UUID) -> None:
    await connection.execute(
        text("DELETE FROM nearby WHERE customer_id = :customer"), {"customer": customer_id}
    )
