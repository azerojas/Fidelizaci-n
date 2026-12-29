import json
import random
import subprocess
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from service_kit.crypto import FieldCipher, decode_key

ROOT = Path(__file__).parents[1]
LIMA = ZoneInfo("America/Lima")
PREFIX = "fa15e000"
HISTORY_DAYS = 85
NEARBY_DAYS = 30
SOURCE = "muestra"
REVIEW_EXAMPLE = "https://www.google.com/maps/search/?api=1&query=Parque+Kennedy+Miraflores"
DATABASES = ("engagement", "booking", "payments", "loyalty", "identity")
KEPT = ("audit_log", "outbox", "inbox", "idempotency_key", "alembic_version")

NAMES = (
    "Rosa Quispe",
    "Carlos Huamán",
    "Lucía Flores",
    "Jorge Mamani",
    "Andrea Rojas",
    "Miguel Castillo",
    "Valeria Paredes",
    "Luis Chávez",
    "Carmen Salazar",
    "Diego Vargas",
    "Fiorella Ramos",
    "Renato Espinoza",
    "Patricia Gutiérrez",
    "Sebastián Torres",
    "Milagros Cárdenas",
    "Raúl Medina",
    "Gabriela Ponce",
    "Álvaro Reyes",
    "Daniela Aguilar",
    "Óscar Villanueva",
    "Claudia Benites",
    "Fernando Arce",
    "Karla Zevallos",
    "Iván Delgado",
    "Silvia Palomino",
    "Bruno Cáceres",
    "Noelia Tapia",
    "Héctor Loayza",
    "Mariana Escobar",
    "Piero Navarro",
    "Teresa Alarcón",
    "Gustavo Rivas",
    "Jimena Soto",
    "Ernesto Campos",
    "Pamela Luna",
    "Rodrigo Injante",
    "Elena Mejía",
    "César Portugal",
    "Ximena Lazo",
    "Marco Olivera",
)
PRICES = (650, 800, 950, 1200, 1250, 1400, 1550, 1800, 2100, 2450, 2900, 3600)
SERVICES = (
    ("Taller de latte", 60, 6000, 2000),
    ("Cata de café", 45, 4500, 1500),
    ("Desayuno para dos", 60, 5200, 0),
    ("Mesa para grupo", 90, 3000, 3000),
)
PEOPLE = ("Ana, barista", "Joaquín, barista", "Mesa grande")
BUSINESSES: tuple[dict[str, Any], ...] = (
    {
        "name": "Barbería Don Lucho",
        "category": "barberia",
        "kind": "STAMPS",
        "rule": {"stamps_per_payment": 1},
        "design": ("ticket", "graphite", "plain", "scissors", "Desde 1998"),
        "rewards": (("Corte gratis", 6),),
        "balance": 4,
    },
    {
        "name": "Bodega La Esquina",
        "category": "tienda",
        "kind": "POINTS",
        "rule": {"cents_per_point": 100},
        "design": ("chip", "orange", "waves", "bag", "Todo a la mano"),
        "rewards": (("Canasta de desayuno", 200), ("Panetón", 350)),
        "balance": 128,
    },
    {
        "name": "Veterinaria Huellitas",
        "category": "salud",
        "kind": "STAMPS",
        "rule": {"stamps_per_payment": 1},
        "design": ("capsule", "lime", "grid", "paw", "Cuidamos a tu familia"),
        "rewards": (("Baño gratis", 5),),
        "balance": 5,
    },
)

REBALANCE = """
UPDATE loyalty_account a SET balance = found.total, version = a.version + 1
FROM (
  SELECT x.id, coalesce(sum(l.delta), 0) AS total
  FROM loyalty_account x LEFT JOIN loyalty_ledger l ON l.account_id = x.id
  GROUP BY x.id
) found
WHERE found.id = a.id AND found.total <> a.balance;
"""

Row = dict[str, Any]


@dataclass(frozen=True)
class Raw:
    sql: str


def literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, Raw):
        return value.sql
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, bytes):
        return f"'\\x{value.hex()}'"
    if isinstance(value, dict):
        value = json.dumps(value)
    if isinstance(value, datetime | date | time):
        value = value.isoformat()
    return "'" + str(value).replace("'", "''") + "'"


def insert(table: str, rows: Iterable[Row]) -> str:
    rows = list(rows)
    if not rows:
        return ""
    names = list(rows[0])
    values = ",\n".join(f"({', '.join(literal(row[name]) for name in names)})" for row in rows)
    return f"INSERT INTO {table} ({', '.join(names)}) VALUES\n{values};\n"


def psql(database: str, sql: str) -> str:
    command = ["docker", "compose", "exec", "-T", "db", "psql", "-U", "postgres"]
    command += ["-d", f"db_{database}", "-v", "ON_ERROR_STOP=1", "-qAt", "-1", "-f", "-"]
    result = subprocess.run(  # noqa: S603
        command, cwd=ROOT, input=sql, capture_output=True, encoding="utf-8"
    )
    if result.returncode:
        raise RuntimeError(f"{database}: {result.stderr.strip()}")
    return result.stdout.strip()


def clean() -> None:
    kept = ", ".join(f"'{name}'" for name in KEPT)
    for database in DATABASES:
        psql(
            database,
            f"""
SET LOCAL session_replication_role = replica;
DO $$
DECLARE found record;
BEGIN
  FOR found IN
    SELECT c.table_name, string_agg(
      format('%I::text LIKE %L', c.column_name, '{PREFIX}-%'), ' OR ') AS matches
    FROM information_schema.columns c
    JOIN information_schema.tables t USING (table_schema, table_name)
    WHERE c.table_schema = 'public' AND t.table_type = 'BASE TABLE'
      AND c.udt_name = 'uuid' AND c.table_name NOT IN ({kept})
    GROUP BY c.table_name
  LOOP
    EXECUTE format('DELETE FROM %I WHERE %s', found.table_name, found.matches);
  END LOOP;
END $$;
""",
        )
    psql("loyalty", REBALANCE)


@dataclass
class Sample:
    tenant: UUID
    branch: UUID
    owner: UUID
    customers: list[UUID]
    program: UUID
    rewards: list[tuple[UUID, int]]
    cipher: FieldCipher
    now: datetime = field(default_factory=lambda: datetime.now(UTC))
    chance: random.Random = field(default_factory=lambda: random.Random(2026))

    def new_id(self) -> UUID:
        return UUID(f"{PREFIX}-0000-7000-8000-{self.chance.getrandbits(48):012x}")

    def moment(self, days_ago: int) -> datetime:
        local = self.now.astimezone(LIMA)
        day = local.date() - timedelta(days=days_ago)
        opening = datetime.combine(day, time(8), LIMA)
        minutes = 12 * 60 - 1
        if days_ago == 0:
            minutes = max(int((local - opening).total_seconds() // 60) - 60, 1)
        return (opening + timedelta(minutes=self.chance.randint(0, minutes))).astimezone(UTC)

    def at(self, days: int, hour: int, minute: int = 0) -> datetime:
        day = self.now.astimezone(LIMA).date() + timedelta(days=days)
        return datetime.combine(day, time(hour, minute), LIMA)

    def payment(
        self, name: str, amount: int, status: str, moment: datetime, customer: UUID | None
    ) -> Row:
        payment_id = self.new_id()
        return {
            "id": payment_id,
            "tenant_id": self.tenant,
            "branch_id": self.branch,
            "source": SOURCE,
            "external_id": str(payment_id),
            "wallet": self.chance.choice(("yape", "yape", "yape", "plin")),
            "amount_cents": amount,
            "payer_name_enc": self.cipher.seal("payment_event", "payer_name_enc", payment_id, name),
            "status": status,
            "customer_id": customer,
            "occurred_at": moment,
            "received_at": moment,
        }

    def build(self) -> dict[str, str]:
        sql: dict[str, str] = defaultdict(str)
        people = [(self.new_id(), name) for name in NAMES]
        payments: list[Row] = []
        accounts: list[Row] = []
        ledger: list[Row] = []
        redemptions: list[Row] = []
        stats: list[Row] = []
        cheap = min(cost for _, cost in self.rewards)
        prizes = {cost: reward for reward, cost in self.rewards}
        for index, (customer, name) in enumerate(people):
            visits = self.chance.choice((1, 2, 3, 4, 5, 6, 8, 11, 14))
            ranges = {3: (32, 50), 7: (64, 78)}
            latest = self.chance.randint(*ranges.get(index % 8, (0, 12)))
            days = sorted(
                {latest, *(self.chance.randint(latest, HISTORY_DAYS) for _ in range(visits - 1))},
                reverse=True,
            )
            account, balance, spent = self.new_id(), 0, 0
            moments = [self.moment(day) for day in days]
            for moment in moments:
                amount = self.chance.choice(PRICES)
                row = self.payment(name, amount, "MATCHED", moment, customer)
                payments.append(row)
                ledger.append(self.entry(account, "EARN", 1, "PAYMENT", row["id"], moment))
                balance, spent = balance + 1, spent + amount
                cost = max((item for item in prizes if item <= balance), default=0)
                if cost and (cost > cheap or self.chance.random() < 0.35):
                    redemption = self.new_id()
                    later = moment + timedelta(minutes=2)
                    redemptions.append(
                        {
                            "id": redemption,
                            "tenant_id": self.tenant,
                            "account_id": account,
                            "reward_id": prizes[cost],
                            "cost": cost,
                            "cashier_id": self.owner,
                            "branch_id": self.branch,
                            "created_at": later,
                        }
                    )
                    ledger.append(
                        self.entry(account, "REDEEM", -cost, "REDEMPTION", redemption, later)
                    )
                    balance -= cost
            accounts.append(
                {
                    "id": account,
                    "tenant_id": self.tenant,
                    "customer_id": customer,
                    "program_id": self.program,
                    "balance": balance,
                    "created_at": moments[0],
                }
            )
            stats.append(
                {
                    "tenant_id": self.tenant,
                    "customer_id": customer,
                    "marketing": index % 5 != 4,
                    "balance": balance,
                    "visits": len(moments),
                    "spent_cents": spent,
                    "last_visit_at": moments[-1],
                    "location": index < 11,
                }
            )
        paid = list(payments)
        sql["payments"] += insert("payment_event", payments) + self.doubtful(people)
        sql["loyalty"] += insert("loyalty_account", accounts)
        sql["loyalty"] += insert("loyalty_ledger", ledger) + insert("redemption", redemptions)
        sql["engagement"] += insert("customer_stats", stats)
        sql["engagement"] += insert(
            "payment_record",
            (
                {
                    "tenant_id": self.tenant,
                    "payment_id": row["id"],
                    "customer_id": row["customer_id"],
                    "amount_cents": row["amount_cents"],
                    "paid_at": row["occurred_at"],
                }
                for row in paid
            ),
        )
        self.promotions(sql, [row for row in stats if row["marketing"]])
        self.around(sql, [customer for customer, _ in people[:11]])
        self.bookings(sql, [customer for customer, _ in people])
        self.team(sql)
        self.neighbours(sql)
        return sql

    def entry(
        self, account: UUID, kind: str, delta: int, source: str, origin: UUID, moment: datetime
    ) -> Row:
        return {
            "id": self.new_id(),
            "tenant_id": self.tenant,
            "account_id": account,
            "kind": kind,
            "delta": delta,
            "source_type": source,
            "source_id": origin,
            "created_at": moment,
        }

    def doubtful(self, people: list[tuple[UUID, str]]) -> str:
        rows, intents = [], []
        for index, (customer, name) in enumerate(people[:4]):
            moment = self.now - timedelta(minutes=6 + index * 11)
            amount = PRICES[index * 2 + 1] + 10 * index
            rows.append(self.payment(name, amount, "REVIEW", moment, None))
            intents.append(
                {
                    "id": self.new_id(),
                    "tenant_id": self.tenant,
                    "branch_id": self.branch,
                    "customer_id": customer,
                    "amount_cents": amount,
                    "status": "OPEN",
                    "expires_at": moment + timedelta(minutes=5),
                    "created_at": moment - timedelta(minutes=2),
                }
            )
        for index, (_, name) in enumerate(people[20:23]):
            rows.append(
                self.payment(name, PRICES[index + 5], "UNMATCHED", self.moment(index + 1), None)
            )
        for index, (_, name) in enumerate(people[30:32]):
            rows.append(
                self.payment(name, PRICES[index + 3], "REFUNDED", self.moment(index + 4), None)
            )
        return insert("payment_event", rows) + insert("payment_intent", intents)

    def promotions(self, sql: dict[str, str], reachable: list[Row]) -> None:
        planned = (
            ("Doble sello este fin de semana", "Ven con un amigo y sumen el doble.", "ALL", 0, -24),
            ("Te extrañamos", "Vuelve esta semana y tu café va con galleta.", "INACTIVE", 30, -16),
            ("Café 2x1 por aniversario", "Solo hoy, hasta las 7 p. m.", "ALL", 0, -9),
            ("Desayuno de Año Nuevo", "Reserva tu mesa y llévate un postre.", "VISITS", 5, 3),
            ("Tarde de postres", "Todos los postres a mitad de precio.", "BALANCE", 1, -5),
        )
        promotions, deliveries = [], []
        for index, (title, body, segment, threshold, days) in enumerate(planned):
            promotion = self.new_id()
            sent = self.at(days, 10 + index)
            status = "SCHEDULED" if days > 0 else "CANCELLED" if index == 4 else "SENT"
            promotions.append(
                {
                    "id": promotion,
                    "tenant_id": self.tenant,
                    "title": title,
                    "body": body,
                    "segment": segment,
                    "threshold": threshold,
                    "use_control": index == 0,
                    "status": status,
                    "scheduled_at": sent,
                }
            )
            if status != "SENT":
                continue
            for position, row in enumerate(reachable):
                if segment == "INACTIVE" and position % 3:
                    continue
                control = index == 0 and position % 10 == 9
                bought = not control and self.chance.random() < 0.38
                deliveries.append(
                    {
                        "id": self.new_id(),
                        "tenant_id": self.tenant,
                        "promotion_id": promotion,
                        "customer_id": row["customer_id"],
                        "is_control": control,
                        "sent_at": sent,
                        "converted_at": sent + timedelta(days=2) if bought else None,
                        "amount_cents": self.chance.choice(PRICES) if bought else None,
                    }
                )
        notices = (
            ("SERVICE", "Tienes un premio", "Ya puedes canjearlo desde tu tarjeta.", 1),
            ("SERVICE", "Cita confirmada", "Revisa la fecha y la hora en tus citas.", 5),
            ("MARKETING", "Café 2x1 por aniversario", "Solo hoy, hasta las 7 p. m.", 200),
        )
        sql["engagement"] += insert("promotion", promotions) + insert("delivery", deliveries)
        sql["engagement"] += insert(
            "notice",
            (
                {
                    "id": self.new_id(),
                    "tenant_id": self.tenant,
                    "customer_id": customer,
                    "kind": kind,
                    "title": title,
                    "body": body,
                    "created_at": self.now - timedelta(hours=hours),
                }
                for customer in self.customers
                for kind, title, body, hours in notices
            ),
        )

    def around(self, sql: dict[str, str], customers: list[UUID]) -> None:
        sql["engagement"] += insert(
            "nearby",
            (
                {
                    "tenant_id": self.tenant,
                    "branch_id": self.branch,
                    "customer_id": customer,
                    "distance_m": 75 + 25 * (index % 5) if index < 7 else 250,
                    "seen_at": self.now + timedelta(days=NEARBY_DAYS),
                }
                for index, customer in enumerate(customers)
            ),
        )

    def bookings(self, sql: dict[str, str], customers: list[UUID]) -> None:
        services = [
            {
                "id": self.new_id(),
                "tenant_id": self.tenant,
                "name": name,
                "duration_minutes": minutes,
                "price_cents": price,
                "deposit_cents": deposit,
                "active": True,
            }
            for name, minutes, price, deposit in SERVICES
        ]
        listed = ", ".join(f"'{item['id']}'" for item in services)
        resources = [
            {
                "id": self.new_id(),
                "tenant_id": self.tenant,
                "branch_id": self.branch,
                "name": name,
                "service_ids": Raw(f"ARRAY[{listed}]::uuid[]"),
                "active": True,
            }
            for name in PEOPLE
        ]
        openings = [
            {
                "tenant_id": self.tenant,
                "resource_id": item["id"],
                "weekday": weekday,
                "opens": time(8),
                "closes": time(20),
            }
            for item in resources
            for weekday in range(7)
        ]
        rows, refunds = [], []
        for day in range(-6, 8):
            for lane, resource in enumerate(resources):
                for hour in (9 + lane, 12 + lane, 16 + lane):
                    if self.chance.random() > (0.85 if day == 0 else 0.55):
                        continue
                    service = self.chance.choice(services)
                    start = self.at(day, hour, self.chance.choice((0, 30)))
                    status = "CONFIRMED"
                    if start < self.now:
                        status = self.chance.choice(
                            ("COMPLETED", "COMPLETED", "COMPLETED", "NO_SHOW")
                        )
                    elif self.chance.random() < 0.12:
                        status = "CANCELLED"
                    rows.append(self.booking(service, resource, customers, start, status))
        rows += [
            self.booking(services[0], resources[0], [customer], self.at(2 + index, 19), "CONFIRMED")
            for index, customer in enumerate(self.customers)
        ]
        lost = self.booking(services[1], resources[1], customers, self.at(1, 19), "CANCELLED")
        refunds.append(
            {
                "id": self.new_id(),
                "tenant_id": self.tenant,
                "booking_id": lost["id"],
                "payment_id": self.new_id(),
                "amount_cents": lost["deposit_cents"],
            }
        )
        sql["booking"] += insert("service", services) + insert("resource", resources)
        sql["booking"] += insert("opening", openings) + insert("booking", [*rows, lost])
        sql["booking"] += insert("refund_case", refunds)

    def booking(
        self, service: Row, resource: Row, customers: list[UUID], start: datetime, status: str
    ) -> Row:
        end = start + timedelta(minutes=service["duration_minutes"])
        return {
            "id": self.new_id(),
            "tenant_id": self.tenant,
            "branch_id": self.branch,
            "resource_id": resource["id"],
            "service_id": service["id"],
            "customer_id": self.chance.choice(customers),
            "period": f"[{start.isoformat()},{end.isoformat()})",
            "status": status,
            "deposit_cents": service["deposit_cents"],
            "version": 1,
        }

    def team(self, sql: dict[str, str]) -> None:
        people = (("Marisol Vega", "ACTIVE", "518204"), ("Kevin Ñaupari", "PENDING", "730951"))
        sql["identity"] += insert(
            "staff",
            (
                {
                    "id": self.new_id(),
                    "tenant_id": self.tenant,
                    "branch_id": self.branch,
                    "role": "cashier",
                    "name": name,
                    "status": status,
                    "login_code": code,
                }
                for name, status, code in people
            ),
        )
        sql["identity"] += insert(
            "device",
            [
                {
                    "id": self.new_id(),
                    "tenant_id": self.tenant,
                    "branch_id": self.branch,
                    "name": "Tablet del mostrador",
                    "token_hmac": self.chance.randbytes(32),
                    "status": "ACTIVE",
                }
            ],
        )

    def neighbours(self, sql: dict[str, str]) -> None:
        tables: dict[str, list[Row]] = defaultdict(list)
        ids = []
        for item in BUSINESSES:
            tenant, branch, program = (self.new_id() for _ in range(3))
            ids.append(tenant)
            shape, color, finish, icon, phrase = item["design"]
            tables["tenant"].append(
                {"id": tenant, "name": item["name"], "category": item["category"]}
            )
            tables["branch"].append(
                {
                    "id": branch,
                    "tenant_id": tenant,
                    "name": "Principal",
                    "public_code": f"{self.chance.getrandbits(64):016x}",
                }
            )
            tables["review_link"].append(
                {"tenant_id": tenant, "branch_id": branch, "url": REVIEW_EXAMPLE}
            )
            tables["customer_stats"] += [
                {"tenant_id": tenant, "customer_id": customer, "visits": 1}
                for customer in self.customers
            ]
            tables["tenant_customer"] += [
                {"tenant_id": tenant, "customer_id": customer, "branch_id": branch}
                for customer in self.customers
            ]
            rule = {"min_amount_cents": 0, "max_earnings_per_day": 20, "expires_after_days": None}
            tables["program"].append(
                {
                    "id": program,
                    "tenant_id": tenant,
                    "name": "Cliente frecuente",
                    "kind": item["kind"],
                    "rule": rule | item["rule"],
                    "status": "ACTIVE",
                    "card_shape": shape,
                    "card_color": color,
                    "card_finish": finish,
                    "card_icon": icon,
                    "card_phrase": phrase,
                }
            )
            tables["reward"] += [
                {
                    "id": self.new_id(),
                    "tenant_id": tenant,
                    "program_id": program,
                    "name": name,
                    "cost": cost,
                    "active": True,
                }
                for name, cost in item["rewards"]
            ]
            moment = self.now - timedelta(days=5)
            for customer in self.customers:
                account, origin = self.new_id(), self.new_id()
                tables["loyalty_account"].append(
                    {
                        "id": account,
                        "tenant_id": tenant,
                        "customer_id": customer,
                        "program_id": program,
                        "balance": item["balance"],
                    }
                )
                entry = self.entry(account, "EARN", item["balance"], "MANUAL", origin, moment)
                tables["loyalty_ledger"].append(entry | {"tenant_id": tenant})
        barber, shop, vet = ids
        names = {
            barber: "Barbería Don Lucho",
            shop: "Bodega La Esquina",
            vet: "Veterinaria Huellitas",
        }
        deals = (
            (self.tenant, barber, "ACTIVE", 150, 30000, 4200),
            (shop, self.tenant, "ACTIVE", 10, 20000, 8650),
            (vet, self.tenant, "PROPOSED", 200, 25000, 0),
        )
        for issuer, receiver, status, value, limit, owed in deals:
            agreement = self.new_id()
            tables["network_agreement"].append(
                {
                    "id": agreement,
                    "issuer_id": issuer,
                    "receiver_id": receiver,
                    "issuer_name": names.get(issuer, "Cafetería Demo"),
                    "receiver_name": None
                    if status == "PROPOSED"
                    else names.get(receiver, "Cafetería Demo"),
                    "cents_per_point": value,
                    "exposure_limit_cents": limit,
                    "terms_version": "2026-12-borrador",
                    "status": status,
                }
            )
            if owed:
                transfer = self.new_id()
                tables["settlement_entry"] += [
                    {
                        "id": self.new_id(),
                        "transfer_id": transfer,
                        "agreement_id": agreement,
                        "issuer_id": issuer,
                        "receiver_id": receiver,
                        "tenant_id": tenant,
                        "amount_cents": amount,
                        "kind": "REDEMPTION",
                    }
                    for tenant, amount in ((issuer, -owed), (receiver, owed))
                ]
        sql["engagement"] += insert("review_link", tables["review_link"])
        sql["engagement"] += insert("customer_stats", tables["customer_stats"])
        for table in ("tenant", "branch", "tenant_customer"):
            sql["identity"] += insert(table, tables[table])
        for table in (
            "program",
            "reward",
            "loyalty_account",
            "loyalty_ledger",
            "network_agreement",
            "settlement_entry",
        ):
            sql["loyalty"] += insert(table, tables[table])


def seed(tenant: UUID, branch: UUID, keys: str) -> None:
    clean()
    owner = psql(
        "identity", f"SELECT id FROM staff WHERE tenant_id = '{tenant}' AND role = 'owner' LIMIT 1"
    )
    customers = psql(
        "identity",
        f"SELECT customer_id FROM tenant_customer WHERE tenant_id = '{tenant}'"
        " ORDER BY created_at LIMIT 2",
    )
    program = psql(
        "loyalty", f"SELECT id FROM program WHERE tenant_id = '{tenant}' AND status = 'ACTIVE'"
    )
    found = psql(
        "loyalty", f"SELECT id, cost FROM reward WHERE program_id = '{program}' AND active"
    )
    rewards = [line.split("|") for line in found.splitlines()]
    sample = Sample(
        tenant=tenant,
        branch=branch,
        owner=UUID(owner),
        customers=[UUID(line) for line in customers.splitlines()],
        program=UUID(program),
        rewards=[(UUID(reward), int(cost)) for reward, cost in rewards],
        cipher=FieldCipher({int(key): decode_key(raw) for key, raw in json.loads(keys).items()}),
    )
    statements = sample.build()
    try:
        for database in reversed(DATABASES):
            psql(database, statements[database])
    except RuntimeError:
        clean()
        raise
