from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

NETWORK, WORKER = "loyalty_network", "loyalty_worker"
ACTOR = "nullif(current_setting('app.tenant_id', true), '')::uuid"
ISSUER = "nullif(current_setting('app.issuer_id', true), '')::uuid"
PARTY = f"{ACTOR} IN (issuer_id, receiver_id)"

TABLES = {
    "network_agreement": (
        """
        id uuid PRIMARY KEY, issuer_id uuid NOT NULL, receiver_id uuid NOT NULL,
        issuer_name text NOT NULL, receiver_name text,
        cents_per_point bigint NOT NULL CHECK (cents_per_point > 0),
        exposure_limit_cents bigint NOT NULL CHECK (exposure_limit_cents > 0),
        terms_version text NOT NULL, version bigint NOT NULL DEFAULT 1,
        status text NOT NULL CHECK (status IN ('PROPOSED', 'ACTIVE', 'SUSPENDED')),
        created_at timestamptz NOT NULL DEFAULT now(), CHECK (issuer_id <> receiver_id)
        """,
        "SELECT, INSERT, UPDATE (receiver_name, status, version)",
        PARTY,
    ),
    "network_redemption": (
        """
        id uuid PRIMARY KEY, agreement_id uuid NOT NULL REFERENCES network_agreement (id),
        issuer_id uuid NOT NULL, receiver_id uuid NOT NULL, account_id uuid NOT NULL,
        points bigint NOT NULL CHECK (points > 0),
        value_cents bigint NOT NULL CHECK (value_cents > 0),
        cashier_id uuid NOT NULL, branch_id uuid NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        FOREIGN KEY (issuer_id, account_id) REFERENCES loyalty_account (tenant_id, id)
        """,
        "SELECT, INSERT",
        PARTY,
    ),
    "settlement_entry": (
        """
        id uuid PRIMARY KEY, transfer_id uuid NOT NULL,
        agreement_id uuid NOT NULL REFERENCES network_agreement (id),
        issuer_id uuid NOT NULL, receiver_id uuid NOT NULL, tenant_id uuid NOT NULL,
        amount_cents bigint NOT NULL CHECK (amount_cents <> 0),
        kind text NOT NULL CHECK (kind IN ('REDEMPTION', 'SETTLEMENT')),
        created_at timestamptz NOT NULL DEFAULT now(),
        CHECK (tenant_id IN (issuer_id, receiver_id)), UNIQUE (transfer_id, tenant_id)
        """,
        "SELECT, INSERT",
        PARTY,
    ),
}


def upgrade() -> None:
    op.execute(f"GRANT USAGE ON SCHEMA public TO {NETWORK}, {WORKER}")
    for name, (columns, privileges, rule) in TABLES.items():
        op.execute(f"CREATE TABLE {name} ({columns})")
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY network_party ON {name} TO {NETWORK} USING ({rule}) WITH CHECK ({rule})"
        )
        op.execute(f"GRANT {privileges} ON {name} TO {NETWORK}")
    op.execute(
        "CREATE UNIQUE INDEX network_agreement_pair_uq ON network_agreement"
        " (issuer_id, receiver_id) WHERE status <> 'SUSPENDED'"
    )
    op.execute("CREATE INDEX network_agreement_receiver_idx ON network_agreement (receiver_id)")
    op.execute("CREATE INDEX settlement_agreement_idx ON settlement_entry (agreement_id)")
    op.execute(
        "CREATE FUNCTION settlement_is_balanced() RETURNS trigger LANGUAGE plpgsql AS $$"
        " BEGIN IF (SELECT sum(amount_cents) <> 0 OR count(*) <> 2 FROM settlement_entry"
        " WHERE transfer_id = NEW.transfer_id) THEN"
        " RAISE EXCEPTION 'unbalanced transfer' USING ERRCODE = 'check_violation';"
        " END IF; RETURN NULL; END $$"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER settlement_balanced AFTER INSERT ON settlement_entry"
        " DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION settlement_is_balanced()"
    )
    issuer_tables = {
        "loyalty_account": "SELECT, UPDATE (balance, version)",
        "loyalty_ledger": "INSERT",
        "outbox": "INSERT",
    }
    for name, privileges in issuer_tables.items():
        op.execute(
            f"CREATE POLICY network_issuer ON {name} TO {NETWORK}"
            f" USING (tenant_id = {ISSUER}) WITH CHECK (tenant_id = {ISSUER})"
        )
        op.execute(f"GRANT {privileges} ON {name} TO {NETWORK}")
    actor_tables = {
        "used_token": "SELECT, INSERT",
        "idempotency_key": "SELECT, INSERT, UPDATE",
        "audit_log": "INSERT",
    }
    for name, privileges in actor_tables.items():
        op.execute(
            f"CREATE POLICY network_actor ON {name} TO {NETWORK}"
            f" USING (tenant_id = {ACTOR}) WITH CHECK (tenant_id = {ACTOR})"
        )
        op.execute(f"GRANT {privileges} ON {name} TO {NETWORK}")
    op.execute(
        "CREATE POLICY customer_options ON network_agreement FOR SELECT TO loyalty_customer USING"
        " (status = 'ACTIVE' AND EXISTS"
        " (SELECT 1 FROM loyalty_account a WHERE a.tenant_id = issuer_id))"
    )
    op.execute("GRANT SELECT ON network_agreement TO loyalty_customer")

    op.execute("GRANT UPDATE (status) ON loyalty_debt TO loyalty_app")
    for name, privileges in {
        "loyalty_account": "SELECT (id, tenant_id, program_id, balance)",
        "program": "SELECT (id, tenant_id, rule)",
        "used_token": "SELECT (expires_at), DELETE",
        "idempotency_key": "SELECT (created_at), DELETE",
    }.items():
        op.execute(f"CREATE POLICY worker_all ON {name} TO {WORKER} USING (true) WITH CHECK (true)")
        op.execute(f"GRANT {privileges} ON {name} TO {WORKER}")


def downgrade() -> None:
    for name in reversed(TABLES):
        op.execute(f"DROP TABLE {name}")
    op.execute("DROP FUNCTION settlement_is_balanced")
