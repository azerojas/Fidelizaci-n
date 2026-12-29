from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE payment_intent ADD COLUMN cash boolean NOT NULL DEFAULT false")
    op.execute(
        "CREATE INDEX payment_intent_cash_idx ON payment_intent (tenant_id, branch_id, created_at)"
        " WHERE cash AND status = 'OPEN'"
    )


def downgrade() -> None:
    op.execute("DROP INDEX payment_intent_cash_idx")
    op.execute("ALTER TABLE payment_intent DROP COLUMN cash")
