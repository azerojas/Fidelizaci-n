from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TENANT_ID = "nullif(current_setting('app.tenant_id', true), '')::uuid"
CUSTOMER_ID = "nullif(current_setting('app.customer_id', true), '')::uuid"

TABLES = {
    "tenant": """
      id uuid PRIMARY KEY,
      name text NOT NULL,
      category text NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now()
    """,
    "branch": """
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES tenant (id),
      name text NOT NULL,
      public_code text NOT NULL UNIQUE,
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id)
    """,
    "staff": """
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES tenant (id),
      branch_id uuid,
      role text NOT NULL CHECK (role IN ('owner', 'admin', 'cashier')),
      name text NOT NULL,
      status text NOT NULL CHECK (status IN ('PENDING', 'ACTIVE', 'DISABLED')),
      email_enc bytea,
      email_hmac bytea UNIQUE,
      phone_hmac bytea,
      login_code text,
      secret_hash text,
      totp_enc bytea,
      totp_last_step bigint NOT NULL DEFAULT 0,
      failures integer NOT NULL DEFAULT 0,
      locked_until timestamptz,
      created_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY (tenant_id, branch_id) REFERENCES branch (tenant_id, id),
      UNIQUE (tenant_id, login_code),
      CHECK ((role = 'cashier') = (branch_id IS NOT NULL)),
      CHECK ((role = 'cashier') = (login_code IS NOT NULL)),
      CHECK ((role = 'cashier') = (email_hmac IS NULL))
    """,
    "device": """
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      branch_id uuid NOT NULL,
      name text NOT NULL,
      token_hmac bytea NOT NULL UNIQUE,
      status text NOT NULL CHECK (status IN ('ACTIVE', 'REVOKED')),
      created_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY (tenant_id, branch_id) REFERENCES branch (tenant_id, id)
    """,
    "customer": """
      id uuid PRIMARY KEY,
      phone_enc bytea,
      phone_hmac bytea UNIQUE,
      status text NOT NULL CHECK (status IN ('ACTIVE', 'ERASED')),
      version bigint NOT NULL DEFAULT 0,
      created_at timestamptz NOT NULL DEFAULT now(),
      CHECK ((status = 'ERASED') = (phone_enc IS NULL)),
      CHECK ((status = 'ERASED') = (phone_hmac IS NULL))
    """,
    "tenant_customer": """
      tenant_id uuid NOT NULL REFERENCES tenant (id),
      customer_id uuid NOT NULL REFERENCES customer (id),
      branch_id uuid NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (tenant_id, customer_id),
      FOREIGN KEY (tenant_id, branch_id) REFERENCES branch (tenant_id, id)
    """,
    "consent": """
      id uuid PRIMARY KEY,
      tenant_id uuid,
      customer_id uuid NOT NULL REFERENCES customer (id),
      purpose text NOT NULL CHECK (purpose IN ('SERVICE', 'MARKETING')),
      granted boolean NOT NULL,
      policy_version text NOT NULL,
      channel text NOT NULL,
      correlation_id uuid NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      CHECK ((purpose = 'MARKETING') = (tenant_id IS NOT NULL)),
      FOREIGN KEY (tenant_id, customer_id) REFERENCES tenant_customer (tenant_id, customer_id)
    """,
    "challenge": """
      id uuid PRIMARY KEY,
      tenant_id uuid,
      subject_id uuid,
      purpose text NOT NULL,
      secret_hmac bytea,
      payload_enc bytea,
      attempts integer NOT NULL DEFAULT 0,
      expires_at timestamptz NOT NULL,
      consumed_at timestamptz
    """,
    "refresh_family": """
      id uuid PRIMARY KEY,
      tenant_id uuid,
      subject_id uuid NOT NULL,
      role text NOT NULL,
      device_id uuid REFERENCES device (id),
      expires_at timestamptz NOT NULL,
      revoked_at timestamptz,
      created_at timestamptz NOT NULL DEFAULT now()
    """,
    "refresh_token": """
      token_hmac bytea PRIMARY KEY,
      family_id uuid NOT NULL REFERENCES refresh_family (id) ON DELETE CASCADE,
      used_at timestamptz,
      created_at timestamptz NOT NULL DEFAULT now()
    """,
    "idempotency_key": """
      tenant_id uuid NOT NULL,
      actor_id uuid NOT NULL,
      route text NOT NULL,
      key text NOT NULL,
      body_hash text NOT NULL,
      response jsonb,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (tenant_id, actor_id, route, key)
    """,
    "audit_log": """
      id uuid PRIMARY KEY,
      tenant_id uuid,
      actor_id uuid NOT NULL,
      action text NOT NULL,
      object_id uuid NOT NULL,
      correlation_id uuid NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now()
    """,
    "outbox": """
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      topic text NOT NULL,
      payload jsonb NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      published_at timestamptz
    """,
    "rate_limit": """
      bucket text PRIMARY KEY,
      window_start bigint NOT NULL,
      hits integer NOT NULL
    """,
}

INDEXES = [
    "CREATE INDEX staff_phone_idx ON staff (phone_hmac) WHERE phone_hmac IS NOT NULL",
    "CREATE INDEX tenant_customer_customer_idx ON tenant_customer (customer_id)",
    "CREATE INDEX consent_customer_idx ON consent (customer_id, tenant_id, purpose, id DESC)",
    "CREATE INDEX challenge_subject_idx ON challenge (subject_id, purpose)",
    "CREATE INDEX challenge_expires_idx ON challenge (expires_at)",
    """CREATE UNIQUE INDEX challenge_device_code_uq ON challenge (secret_hmac)
       WHERE purpose = 'DEVICE_ENROLL'""",
    "CREATE INDEX refresh_family_subject_idx ON refresh_family (subject_id)",
    "CREATE INDEX refresh_family_device_idx ON refresh_family (device_id)",
    "CREATE INDEX refresh_token_family_idx ON refresh_token (family_id)",
    "CREATE INDEX outbox_pending_idx ON outbox (created_at) WHERE published_at IS NULL",
]

STAFF_VISIBLE = "id, tenant_id, branch_id, role, name, status, email_enc, login_code, created_at"

APP_GRANTS = {
    "tenant": ["SELECT"],
    "branch": ["SELECT", "INSERT", "UPDATE (public_code)"],
    "staff": [f"SELECT ({STAFF_VISIBLE})", "INSERT", "UPDATE (status)"],
    "device": ["SELECT (id, tenant_id, branch_id, name, status, created_at)", "UPDATE (status)"],
    "challenge": [
        "SELECT (id, tenant_id, subject_id, purpose, consumed_at)",
        "INSERT",
        "UPDATE (consumed_at)",
    ],
    "refresh_family": [
        "SELECT (id, tenant_id, subject_id, device_id, revoked_at)",
        "UPDATE (revoked_at)",
    ],
    "idempotency_key": ["SELECT", "INSERT", "UPDATE"],
    "audit_log": ["INSERT"],
    "outbox": ["INSERT"],
}

AUTH_GRANTS = {
    "tenant": ["SELECT", "INSERT"],
    "branch": ["SELECT", "INSERT"],
    "staff": [
        "SELECT",
        "INSERT",
        "UPDATE (status, secret_hash, totp_enc, totp_last_step, failures, locked_until)",
    ],
    "device": ["SELECT", "INSERT"],
    "customer": ["SELECT", "INSERT", "UPDATE (version)"],
    "tenant_customer": ["SELECT", "INSERT"],
    "consent": ["SELECT", "INSERT"],
    "challenge": ["SELECT", "INSERT", "UPDATE", "DELETE"],
    "refresh_family": ["SELECT", "INSERT", "UPDATE (revoked_at)", "DELETE"],
    "refresh_token": ["SELECT", "INSERT", "UPDATE (used_at)", "DELETE"],
    "idempotency_key": ["SELECT (created_at)", "DELETE"],
    "audit_log": ["INSERT"],
    "outbox": ["INSERT"],
}

CUSTOMER_POLICIES = {
    "customer": (
        f"id = {CUSTOMER_ID}",
        ["SELECT", "UPDATE (status, phone_enc, phone_hmac, version)"],
    ),
    "tenant_customer": (f"customer_id = {CUSTOMER_ID}", ["SELECT", "INSERT"]),
    "consent": (f"customer_id = {CUSTOMER_ID}", ["SELECT", "INSERT"]),
    "refresh_family": (
        f"subject_id = {CUSTOMER_ID}",
        ["SELECT (id, subject_id, revoked_at)", "UPDATE (revoked_at)"],
    ),
    "tenant": (
        "EXISTS (SELECT 1 FROM tenant_customer c WHERE c.tenant_id = tenant.id)",
        ["SELECT"],
    ),
    "outbox": (
        "EXISTS (SELECT 1 FROM tenant_customer c WHERE c.tenant_id = outbox.tenant_id)",
        ["INSERT"],
    ),
    "audit_log": (f"actor_id = {CUSTOMER_ID}", ["INSERT"]),
}


def grant(table: str, privileges: list[str], role: str) -> None:
    op.execute(f"GRANT {', '.join(privileges)} ON {table} TO {role}")


def upgrade() -> None:
    for name, columns in TABLES.items():
        op.execute(f"CREATE TABLE {name} ({columns})")
        if name != "rate_limit":
            op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
    for statement in INDEXES:
        op.execute(statement)
    op.execute(
        "GRANT USAGE ON SCHEMA public"
        " TO identity_app, identity_auth, identity_customer, identity_publisher"
    )
    for table, privileges in APP_GRANTS.items():
        column = "id" if table == "tenant" else "tenant_id"
        rule = f"{column} = {TENANT_ID}"
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} TO identity_app"
            f" USING ({rule}) WITH CHECK ({rule})"
        )
        grant(table, privileges, "identity_app")
    for table, privileges in AUTH_GRANTS.items():
        op.execute(
            f"CREATE POLICY auth_flows ON {table} TO identity_auth USING (true) WITH CHECK (true)"
        )
        grant(table, privileges, "identity_auth")
    for table, (rule, privileges) in CUSTOMER_POLICIES.items():
        op.execute(
            f"CREATE POLICY customer_own ON {table} TO identity_customer"
            f" USING ({rule}) WITH CHECK ({rule})"
        )
        grant(table, privileges, "identity_customer")
    grant("rate_limit", ["SELECT", "INSERT", "UPDATE"], "identity_auth")
    op.execute(
        "CREATE POLICY publisher_all ON outbox TO identity_publisher USING (true) WITH CHECK (true)"
    )
    grant("outbox", ["SELECT", "UPDATE (published_at)"], "identity_publisher")


def downgrade() -> None:
    for name in reversed(TABLES):
        op.execute(f"DROP TABLE {name}")
