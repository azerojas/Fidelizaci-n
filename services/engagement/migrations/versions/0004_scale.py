from alembic import op
from service_kit.migrations import disable_retention, enable_retention

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    enable_retention("engagement_worker")
    op.execute(
        "CREATE INDEX payment_record_recent_idx ON payment_record (tenant_id, paid_at)"
        " INCLUDE (customer_id) WHERE NOT refunded"
    )


def downgrade() -> None:
    op.execute("DROP INDEX payment_record_recent_idx")
    disable_retention("engagement_worker")
