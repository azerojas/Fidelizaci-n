from alembic import op
from service_kit.migrations import allow

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE payment_source ADD COLUMN last_seen_at timestamptz")
    op.execute("GRANT UPDATE (last_seen_at) ON payment_source TO payments_app")
    columns = "SELECT (kind, active, last_seen_at)"
    allow("worker_signal", "payment_source", "payments_worker", columns, "true")


def downgrade() -> None:
    op.execute("DROP POLICY worker_signal ON payment_source")
    op.execute("ALTER TABLE payment_source DROP COLUMN last_seen_at")
