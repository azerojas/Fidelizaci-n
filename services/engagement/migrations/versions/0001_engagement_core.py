from alembic import op
from service_kit.migrations import CUSTOMER, allow, create_platform_v1, create_table

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

APP, OWN, WORKER = "engagement_app", "engagement_customer", "engagement_worker"


def upgrade() -> None:
    create_platform_v1("engagement")
    create_table(
        "customer_stats",
        """
        tenant_id uuid NOT NULL, customer_id uuid NOT NULL,
        marketing boolean NOT NULL DEFAULT false, consent_version bigint NOT NULL DEFAULT 0,
        balance bigint NOT NULL DEFAULT 0, balance_version bigint NOT NULL DEFAULT 0,
        visits bigint NOT NULL DEFAULT 0, spent_cents bigint NOT NULL DEFAULT 0,
        last_visit_at timestamptz, erased boolean NOT NULL DEFAULT false,
        PRIMARY KEY (tenant_id, customer_id)
        """,
        APP,
        "SELECT, INSERT, UPDATE",
    )
    create_table(
        "payment_record",
        """
        tenant_id uuid NOT NULL, payment_id uuid NOT NULL, customer_id uuid,
        amount_cents bigint NOT NULL, refunded boolean NOT NULL DEFAULT false,
        PRIMARY KEY (tenant_id, payment_id)
        """,
        APP,
        "SELECT, INSERT, UPDATE (refunded)",
    )
    create_table(
        "promotion",
        """
        id uuid PRIMARY KEY, tenant_id uuid NOT NULL, title text NOT NULL, body text NOT NULL,
        segment text NOT NULL, threshold bigint NOT NULL, use_control boolean NOT NULL,
        status text NOT NULL CHECK (status IN ('SCHEDULED', 'SENDING', 'SENT', 'CANCELLED')),
        scheduled_at timestamptz NOT NULL, UNIQUE (tenant_id, id)
        """,
        APP,
        "SELECT, INSERT, UPDATE (status)",
    )
    op.execute(
        "CREATE INDEX promotion_due_idx ON promotion (scheduled_at)"
        " WHERE status IN ('SCHEDULED', 'SENDING')"
    )
    allow("worker_due", "promotion", WORKER, "SELECT (id, tenant_id, status, scheduled_at)", "true")
    create_table(
        "delivery",
        """
        id uuid PRIMARY KEY, tenant_id uuid NOT NULL, promotion_id uuid NOT NULL,
        customer_id uuid NOT NULL, is_control boolean NOT NULL,
        sent_at timestamptz NOT NULL DEFAULT now(), converted_at timestamptz, payment_id uuid,
        amount_cents bigint, UNIQUE (tenant_id, promotion_id, customer_id),
        FOREIGN KEY (tenant_id, promotion_id) REFERENCES promotion (tenant_id, id)
        """,
        APP,
        "SELECT, INSERT, UPDATE (converted_at, payment_id, amount_cents)",
    )
    op.execute("CREATE INDEX delivery_customer_idx ON delivery (tenant_id, customer_id, sent_at)")
    create_table(
        "notice",
        """
        id uuid PRIMARY KEY, tenant_id uuid NOT NULL, customer_id uuid NOT NULL,
        kind text NOT NULL, title text NOT NULL, body text NOT NULL, promotion_id uuid,
        created_at timestamptz NOT NULL DEFAULT now(), read_at timestamptz
        """,
        APP,
        "SELECT, INSERT",
    )
    op.execute("CREATE INDEX notice_customer_idx ON notice (customer_id, id DESC)")
    allow("customer_own", "notice", OWN, "SELECT, UPDATE (read_at)", CUSTOMER)
    op.execute(
        "CREATE TABLE push_subscription (id uuid PRIMARY KEY, customer_id uuid NOT NULL,"
        " endpoint text NOT NULL, p256dh text NOT NULL, auth text NOT NULL,"
        " created_at timestamptz NOT NULL DEFAULT now(), UNIQUE (customer_id, endpoint))"
    )
    op.execute("ALTER TABLE push_subscription ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE push_subscription FORCE ROW LEVEL SECURITY")
    allow("customer_own", "push_subscription", OWN, "SELECT, INSERT, DELETE", CUSTOMER)
    allow("worker_push", "push_subscription", WORKER, "SELECT, DELETE", "true")


def downgrade() -> None:
    op.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
