from alembic import op
from service_kit.migrations import disable_retention, enable_retention

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    enable_retention("loyalty_worker")
    op.execute("CREATE INDEX used_token_expires_idx ON used_token (expires_at)")
    op.execute("GRANT SELECT (jti) ON used_token TO loyalty_worker")


def downgrade() -> None:
    op.execute("REVOKE SELECT (jti) ON used_token FROM loyalty_worker")
    op.execute("DROP INDEX used_token_expires_idx")
    disable_retention("loyalty_worker")
