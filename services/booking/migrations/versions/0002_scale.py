from service_kit.migrations import disable_retention, enable_retention

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    enable_retention("booking_worker")


def downgrade() -> None:
    disable_retention("booking_worker")
