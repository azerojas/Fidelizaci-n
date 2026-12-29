from alembic import op
from service_kit.migrations import allow, create_table

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

APP, OWN = "engagement_app", "engagement_customer"
BUYER = (
    "EXISTS (SELECT 1 FROM customer_stats s WHERE s.tenant_id = review_link.tenant_id"
    " AND s.visits > 0 AND NOT s.erased)"
)


def upgrade() -> None:
    op.execute("ALTER TABLE payment_record ADD COLUMN paid_at timestamptz")
    op.execute("ALTER TABLE payment_record NO FORCE ROW LEVEL SECURITY")
    op.execute("UPDATE payment_record SET paid_at = uuid_extract_timestamp(payment_id)")
    op.execute("ALTER TABLE payment_record FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE INDEX payment_record_visit_idx ON payment_record (tenant_id, customer_id, paid_at)"
        " WHERE NOT refunded"
    )
    create_table(
        "review_link",
        """
        tenant_id uuid NOT NULL, branch_id uuid NOT NULL,
        url text NOT NULL CHECK (url LIKE 'https://%' AND length(url) <= 1000),
        PRIMARY KEY (tenant_id, branch_id)
        """,
        APP,
        "SELECT, INSERT, UPDATE, DELETE",
    )
    op.execute(f"GRANT SELECT (visits) ON customer_stats TO {OWN}")
    allow("customer_review", "review_link", OWN, "SELECT", BUYER)


def downgrade() -> None:
    op.execute("DROP TABLE review_link")
    op.execute(f"REVOKE SELECT (visits) ON customer_stats FROM {OWN}")
    op.execute("ALTER TABLE payment_record DROP COLUMN paid_at")
