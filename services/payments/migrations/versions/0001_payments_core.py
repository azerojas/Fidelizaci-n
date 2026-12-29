from alembic import op
from service_kit.migrations import CUSTOMER, allow, create_platform_v1, create_table

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

APP = "payments_app"


def upgrade() -> None:
    create_platform_v1("payments")
    create_table(
        "payment_source",
        """
        id uuid PRIMARY KEY, tenant_id uuid NOT NULL, branch_id uuid NOT NULL,
        kind text NOT NULL CHECK (kind IN ('notipagos', 'culqi', 'android')),
        is_primary boolean NOT NULL, public_key text, key_hmac bytea UNIQUE,
        active boolean NOT NULL DEFAULT true, created_at timestamptz NOT NULL DEFAULT now()
        """,
        APP,
        "SELECT, INSERT, UPDATE (public_key, key_hmac, active)",
    )
    op.execute(
        "CREATE POLICY source_lookup ON payment_source FOR SELECT TO payments_app USING"
        " (encode(key_hmac, 'hex') = current_setting('app.source_key', true)"
        " OR id::text = current_setting('app.source_id', true))"
    )
    create_table(
        "payment_event",
        """
        id uuid PRIMARY KEY, tenant_id uuid NOT NULL, branch_id uuid NOT NULL,
        source text NOT NULL, external_id text NOT NULL, wallet text NOT NULL,
        amount_cents bigint NOT NULL CHECK (amount_cents > 0),
        payer_name_enc bytea, payer_name_hmac bytea, operation_hmac bytea,
        status text NOT NULL
          CHECK (status IN ('RECEIVED', 'MATCHED', 'REVIEW', 'UNMATCHED', 'REFUNDED')),
        customer_id uuid, booking_id uuid, version bigint NOT NULL DEFAULT 0,
        occurred_at timestamptz NOT NULL, received_at timestamptz NOT NULL DEFAULT now(),
        CHECK (status <> 'MATCHED' OR customer_id IS NOT NULL),
        UNIQUE (tenant_id, source, external_id), UNIQUE (tenant_id, id)
        """,
        APP,
        "SELECT, INSERT, UPDATE (status, customer_id, booking_id, version)",
    )
    op.execute(
        "CREATE UNIQUE INDEX payment_event_operation_uq ON payment_event"
        " (tenant_id, wallet, operation_hmac) WHERE operation_hmac IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX payment_event_status_idx ON payment_event"
        " (tenant_id, status, occurred_at DESC)"
    )
    create_table(
        "payment_intent",
        """
        id uuid PRIMARY KEY, tenant_id uuid NOT NULL, branch_id uuid NOT NULL,
        customer_id uuid NOT NULL, amount_cents bigint NOT NULL CHECK (amount_cents > 0),
        status text NOT NULL CHECK (status IN ('OPEN', 'MATCHED', 'EXPIRED', 'CANCELLED')),
        booking_id uuid UNIQUE, expires_at timestamptz NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
        """,
        APP,
        "SELECT, INSERT, UPDATE (status)",
    )
    op.execute(
        "CREATE INDEX payment_intent_match_idx ON payment_intent"
        " (tenant_id, branch_id, amount_cents, expires_at) WHERE status = 'OPEN'"
    )
    allow("customer_own", "payment_intent", "payments_customer", "SELECT", CUSTOMER)
    create_table(
        "payment_claim",
        """
        tenant_id uuid NOT NULL, payment_id uuid NOT NULL, customer_id uuid NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant_id, payment_id, customer_id),
        FOREIGN KEY (tenant_id, payment_id) REFERENCES payment_event (tenant_id, id)
        """,
        APP,
        "SELECT, INSERT",
    )
    create_table(
        "payer_alias",
        """
        tenant_id uuid NOT NULL, name_hmac bytea NOT NULL, customer_id uuid NOT NULL,
        confirmations integer NOT NULL, disabled boolean NOT NULL DEFAULT false,
        PRIMARY KEY (tenant_id, name_hmac, customer_id)
        """,
        APP,
        "SELECT, INSERT, UPDATE",
    )
    create_table(
        "payment_settings",
        "tenant_id uuid PRIMARY KEY, stamp_without_scan boolean NOT NULL",
        APP,
        "SELECT, INSERT, UPDATE",
    )
    create_table(
        "device_nonce",
        """
        tenant_id uuid NOT NULL, source_id uuid NOT NULL, nonce text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (source_id, nonce)
        """,
        APP,
        "SELECT, INSERT",
    )
    worker = "payments_worker"
    allow(
        "worker_purge",
        "payment_event",
        worker,
        "SELECT (received_at, payer_name_enc), UPDATE (payer_name_enc, payer_name_hmac)",
        "true",
    )
    allow(
        "worker_expire",
        "payment_intent",
        worker,
        "SELECT (status, expires_at), UPDATE (status)",
        "true",
    )
    allow("worker_purge", "device_nonce", worker, "SELECT (created_at), DELETE", "true")


def downgrade() -> None:
    op.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
