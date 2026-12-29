from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def constrain(purposes: str) -> None:
    op.execute("ALTER TABLE consent DROP CONSTRAINT consent_purpose_check")
    op.execute("ALTER TABLE consent DROP CONSTRAINT consent_check")
    op.execute(
        "ALTER TABLE consent"
        f" ADD CONSTRAINT consent_purpose_check CHECK (purpose IN ('SERVICE', {purposes})),"
        " ADD CONSTRAINT consent_check"
        f" CHECK ((purpose IN ({purposes})) = (tenant_id IS NOT NULL))"
    )


def upgrade() -> None:
    constrain("'MARKETING', 'LOCATION'")


def downgrade() -> None:
    constrain("'MARKETING'")
