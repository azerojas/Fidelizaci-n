from alembic import op
from service_kit.migrations import CUSTOMER, allow, create_table

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

APP, OWN, WORKER = "engagement_app", "engagement_customer", "engagement_worker"
MEMBER = (
    "EXISTS (SELECT 1 FROM customer_stats s WHERE s.tenant_id = branch_zone.tenant_id"
    " AND s.marketing AND s.location AND NOT s.erased)"
)


def upgrade() -> None:
    op.execute(
        "ALTER TABLE customer_stats ADD COLUMN location boolean NOT NULL DEFAULT false,"
        " ADD COLUMN location_version bigint NOT NULL DEFAULT 0"
    )
    allow(
        "customer_own",
        "customer_stats",
        OWN,
        "SELECT (tenant_id, customer_id, marketing, location, erased)",
        CUSTOMER,
    )
    create_table(
        "branch_zone",
        """
        tenant_id uuid NOT NULL, branch_id uuid NOT NULL,
        latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
        longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
        PRIMARY KEY (tenant_id, branch_id)
        """,
        APP,
        "SELECT, INSERT, UPDATE, DELETE",
    )
    allow("customer_zone", "branch_zone", OWN, "SELECT", MEMBER)
    create_table(
        "nearby",
        """
        tenant_id uuid NOT NULL, branch_id uuid NOT NULL, customer_id uuid NOT NULL,
        distance_m integer NOT NULL CHECK (distance_m BETWEEN 0 AND 300),
        seen_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant_id, branch_id, customer_id),
        FOREIGN KEY (tenant_id, branch_id) REFERENCES branch_zone (tenant_id, branch_id)
        ON DELETE CASCADE
        """,
        APP,
        "SELECT, DELETE",
    )
    op.execute("CREATE INDEX nearby_seen_idx ON nearby (seen_at)")
    allow("customer_own", "nearby", OWN, "SELECT, INSERT, UPDATE, DELETE", CUSTOMER)
    allow("worker_purge", "nearby", WORKER, "SELECT (seen_at), DELETE", "true")


def downgrade() -> None:
    op.execute("DROP TABLE nearby, branch_zone")
    op.execute("DROP POLICY customer_own ON customer_stats")
    op.execute(
        "REVOKE SELECT (tenant_id, customer_id, marketing, location, erased)"
        " ON customer_stats FROM engagement_customer"
    )
    op.execute("ALTER TABLE customer_stats DROP COLUMN location, DROP COLUMN location_version")
