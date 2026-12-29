from alembic import op
from service_kit.migrations import disable_retention, enable_retention

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    enable_retention("identity_auth", with_inbox=False)
    op.execute("CREATE INDEX refresh_family_expires_idx ON refresh_family (expires_at)")


def downgrade() -> None:
    op.execute("DROP INDEX refresh_family_expires_idx")
    disable_retention("identity_auth", with_inbox=False)
