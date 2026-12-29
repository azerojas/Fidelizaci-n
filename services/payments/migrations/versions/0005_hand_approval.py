from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

STATUS = "RECEIVED", "MATCHED", "REVIEW", "UNMATCHED", "REFUNDED"


def allow_status(*names: str) -> None:
    listed = ", ".join(f"'{name}'" for name in names)
    op.execute("ALTER TABLE payment_event DROP CONSTRAINT payment_event_status_check")
    op.execute(
        "ALTER TABLE payment_event ADD CONSTRAINT payment_event_status_check"
        f" CHECK (status IN ({listed}))"
    )


def upgrade() -> None:
    allow_status(*STATUS, "DUPLICATE")
    op.execute("ALTER TABLE payment_event ADD COLUMN repeats uuid")
    op.execute(
        "CREATE UNIQUE INDEX payment_event_repeats_uq ON payment_event (tenant_id, repeats)"
        " WHERE repeats IS NOT NULL"
    )
    op.execute("GRANT UPDATE (repeats) ON payment_event TO payments_app")


def downgrade() -> None:
    op.execute("UPDATE payment_event SET status = 'UNMATCHED' WHERE status = 'DUPLICATE'")
    op.execute("DROP INDEX payment_event_repeats_uq")
    op.execute("ALTER TABLE payment_event DROP COLUMN repeats")
    allow_status(*STATUS)
