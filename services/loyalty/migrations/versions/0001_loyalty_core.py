from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TENANT = "tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid"
CUSTOMER = "customer_id = nullif(current_setting('app.customer_id', true), '')::uuid"

TABLES = [
    """
    CREATE TABLE program (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      name text NOT NULL,
      kind text NOT NULL CHECK (kind IN ('STAMPS', 'POINTS', 'CASHBACK')),
      rule jsonb NOT NULL,
      status text NOT NULL CHECK (status IN ('ACTIVE', 'PAUSED')),
      version bigint NOT NULL DEFAULT 1,
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id)
    )
    """,
    "CREATE UNIQUE INDEX program_one_active_uq ON program (tenant_id) WHERE status = 'ACTIVE'",
    """
    CREATE TABLE reward (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      program_id uuid NOT NULL,
      name text NOT NULL,
      cost bigint NOT NULL CHECK (cost > 0),
      active boolean NOT NULL DEFAULT true,
      created_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY (tenant_id, program_id) REFERENCES program (tenant_id, id),
      UNIQUE (tenant_id, id)
    )
    """,
    "CREATE INDEX reward_program_idx ON reward (tenant_id, program_id) WHERE active",
    """
    CREATE TABLE loyalty_account (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      customer_id uuid NOT NULL,
      program_id uuid NOT NULL,
      balance bigint NOT NULL DEFAULT 0 CHECK (balance >= 0),
      version bigint NOT NULL DEFAULT 0,
      created_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY (tenant_id, program_id) REFERENCES program (tenant_id, id),
      UNIQUE (tenant_id, customer_id, program_id),
      UNIQUE (tenant_id, id)
    )
    """,
    "CREATE INDEX loyalty_account_customer_idx ON loyalty_account (customer_id)",
    """
    CREATE TABLE loyalty_ledger (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      account_id uuid NOT NULL,
      kind text NOT NULL CHECK (kind IN ('EARN', 'REDEEM', 'REVERSE', 'EXPIRE', 'ADJUST')),
      delta bigint NOT NULL CHECK (delta <> 0),
      source_type text NOT NULL,
      source_id uuid NOT NULL,
      actor_id uuid,
      reason text,
      created_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY (tenant_id, account_id) REFERENCES loyalty_account (tenant_id, id),
      UNIQUE (tenant_id, source_type, source_id, kind)
    )
    """,
    """
    CREATE INDEX loyalty_ledger_account_idx
      ON loyalty_ledger (tenant_id, account_id, created_at DESC)
    """,
    """
    CREATE TABLE voided_source (
      tenant_id uuid NOT NULL,
      source_type text NOT NULL,
      source_id uuid NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (tenant_id, source_type, source_id)
    )
    """,
    """
    CREATE TABLE loyalty_debt (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      account_id uuid NOT NULL,
      amount bigint NOT NULL CHECK (amount > 0),
      source_type text NOT NULL,
      source_id uuid NOT NULL,
      status text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'RESOLVED')),
      created_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY (tenant_id, account_id) REFERENCES loyalty_account (tenant_id, id),
      UNIQUE (tenant_id, source_type, source_id)
    )
    """,
    """
    CREATE TABLE redemption (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      account_id uuid NOT NULL,
      reward_id uuid NOT NULL,
      cost bigint NOT NULL CHECK (cost > 0),
      cashier_id uuid NOT NULL,
      branch_id uuid NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY (tenant_id, account_id) REFERENCES loyalty_account (tenant_id, id),
      FOREIGN KEY (tenant_id, reward_id) REFERENCES reward (tenant_id, id)
    )
    """,
    """
    CREATE TABLE used_token (
      jti uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      expires_at timestamptz NOT NULL
    )
    """,
    """
    CREATE TABLE idempotency_key (
      tenant_id uuid NOT NULL,
      actor_id uuid NOT NULL,
      route text NOT NULL,
      key text NOT NULL,
      body_hash text NOT NULL,
      response jsonb,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (tenant_id, actor_id, route, key)
    )
    """,
    """
    CREATE TABLE audit_log (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      actor_id uuid NOT NULL,
      action text NOT NULL,
      object_id uuid NOT NULL,
      details jsonb NOT NULL,
      correlation_id uuid NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX audit_log_tenant_idx ON audit_log (tenant_id, created_at DESC)",
    """
    CREATE TABLE outbox (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      topic text NOT NULL,
      payload jsonb NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      published_at timestamptz
    )
    """,
    "CREATE INDEX outbox_pending_idx ON outbox (created_at) WHERE published_at IS NULL",
    """
    CREATE TABLE inbox (
      consumer text NOT NULL,
      event_id uuid NOT NULL,
      processed_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (consumer, event_id)
    )
    """,
    """
    CREATE TABLE rate_limit (
      bucket text PRIMARY KEY,
      window_start bigint NOT NULL,
      hits integer NOT NULL
    )
    """,
]

APP_GRANTS = {
    "program": "SELECT, INSERT, UPDATE",
    "reward": "SELECT, INSERT, UPDATE",
    "loyalty_account": "SELECT, INSERT, UPDATE",
    "loyalty_ledger": "SELECT, INSERT",
    "voided_source": "SELECT, INSERT",
    "loyalty_debt": "SELECT, INSERT",
    "redemption": "SELECT, INSERT",
    "used_token": "SELECT, INSERT",
    "idempotency_key": "SELECT, INSERT, UPDATE",
    "audit_log": "INSERT",
    "outbox": "INSERT",
}


def upgrade() -> None:
    for statement in TABLES:
        op.execute(statement)
    op.execute("GRANT USAGE ON SCHEMA public TO loyalty_app, loyalty_customer")
    op.execute("GRANT USAGE ON SCHEMA public TO loyalty_publisher, loyalty_auditor")
    for table, privileges in APP_GRANTS.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} TO loyalty_app"
            f" USING ({TENANT}) WITH CHECK ({TENANT})"
        )
        op.execute(f"GRANT {privileges} ON {table} TO loyalty_app")
    op.execute("GRANT SELECT, INSERT ON inbox TO loyalty_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON rate_limit TO loyalty_app")

    op.execute(
        f"CREATE POLICY customer_own ON loyalty_account FOR SELECT TO loyalty_customer"
        f" USING ({CUSTOMER})"
    )
    op.execute(
        "CREATE POLICY customer_member ON program FOR SELECT TO loyalty_customer USING"
        " (EXISTS (SELECT 1 FROM loyalty_account a WHERE a.program_id = program.id))"
    )
    op.execute(
        "CREATE POLICY customer_member ON reward FOR SELECT TO loyalty_customer USING"
        " (EXISTS (SELECT 1 FROM loyalty_account a WHERE a.program_id = reward.program_id))"
    )
    op.execute("GRANT SELECT ON loyalty_account, program, reward TO loyalty_customer")

    op.execute(
        "CREATE POLICY publisher_all ON outbox TO loyalty_publisher USING (true) WITH CHECK (true)"
    )
    op.execute("GRANT SELECT, UPDATE (published_at) ON outbox TO loyalty_publisher")

    for table in ("loyalty_account", "loyalty_ledger"):
        op.execute(
            f"CREATE POLICY auditor_read ON {table} FOR SELECT TO loyalty_auditor USING (true)"
        )
        op.execute(f"GRANT SELECT ON {table} TO loyalty_auditor")


def downgrade() -> None:
    for table in (
        "rate_limit",
        "inbox",
        "outbox",
        "audit_log",
        "idempotency_key",
        "used_token",
        "redemption",
        "loyalty_debt",
        "voided_source",
        "loyalty_ledger",
        "loyalty_account",
        "reward",
        "program",
    ):
        op.execute(f"DROP TABLE {table}")
