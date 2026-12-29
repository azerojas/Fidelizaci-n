from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE recovery_code (tenant_id uuid NOT NULL, staff_id uuid NOT NULL"
        " REFERENCES staff (id), code_hmac bytea NOT NULL,"
        " created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (staff_id, code_hmac))"
    )
    op.execute("ALTER TABLE recovery_code ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE recovery_code FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY auth_flows ON recovery_code TO identity_auth USING (true) WITH CHECK (true)"
    )
    op.execute("GRANT SELECT, INSERT, DELETE ON recovery_code TO identity_auth")


def downgrade() -> None:
    op.execute("DROP TABLE recovery_code")
