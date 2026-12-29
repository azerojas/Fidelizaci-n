from alembic import op
from service_kit.migrations import CUSTOMER, allow, create_platform_v1, create_table

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

APP = "booking_app"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    create_platform_v1("booking")
    create_table(
        "service",
        """
        id uuid PRIMARY KEY, tenant_id uuid NOT NULL, name text NOT NULL,
        duration_minutes integer NOT NULL CHECK (duration_minutes > 0),
        price_cents bigint NOT NULL CHECK (price_cents >= 0),
        deposit_cents bigint NOT NULL CHECK (deposit_cents BETWEEN 0 AND price_cents),
        active boolean NOT NULL DEFAULT true, UNIQUE (tenant_id, id)
        """,
        APP,
        "SELECT, INSERT, UPDATE (active)",
    )
    create_table(
        "resource",
        """
        id uuid PRIMARY KEY, tenant_id uuid NOT NULL, branch_id uuid NOT NULL, name text NOT NULL,
        service_ids uuid[] NOT NULL, active boolean NOT NULL DEFAULT true, UNIQUE (tenant_id, id)
        """,
        APP,
        "SELECT, INSERT, UPDATE (active)",
    )
    create_table(
        "opening",
        """
        tenant_id uuid NOT NULL, resource_id uuid NOT NULL,
        weekday integer NOT NULL CHECK (weekday BETWEEN 0 AND 6),
        opens time NOT NULL, closes time NOT NULL CHECK (closes > opens),
        PRIMARY KEY (resource_id, weekday, opens),
        FOREIGN KEY (tenant_id, resource_id) REFERENCES resource (tenant_id, id)
        """,
        APP,
        "SELECT, INSERT, DELETE",
    )
    create_table(
        "booking",
        """
        id uuid PRIMARY KEY, tenant_id uuid NOT NULL, branch_id uuid NOT NULL,
        resource_id uuid NOT NULL, service_id uuid NOT NULL, customer_id uuid NOT NULL,
        period tstzrange NOT NULL CHECK (NOT isempty(period)),
        status text NOT NULL CHECK (status IN
          ('PENDING_PAYMENT', 'CONFIRMED', 'COMPLETED', 'CANCELLED', 'EXPIRED', 'NO_SHOW')),
        deposit_cents bigint NOT NULL, hold_expires_at timestamptz, payment_id uuid,
        version bigint NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (tenant_id, id),
        FOREIGN KEY (tenant_id, resource_id) REFERENCES resource (tenant_id, id),
        FOREIGN KEY (tenant_id, service_id) REFERENCES service (tenant_id, id),
        CONSTRAINT booking_no_overlap EXCLUDE USING gist
          (tenant_id WITH =, resource_id WITH =, period WITH &&)
          WHERE (status IN ('PENDING_PAYMENT', 'CONFIRMED'))
        """,
        APP,
        "SELECT, INSERT, UPDATE (status, payment_id, version)",
    )
    op.execute("CREATE INDEX booking_customer_idx ON booking (customer_id)")
    op.execute(
        "CREATE INDEX booking_hold_idx ON booking (hold_expires_at)"
        " WHERE status = 'PENDING_PAYMENT'"
    )
    allow("customer_own", "booking", "booking_customer", "SELECT", CUSTOMER)
    allow(
        "worker_overdue",
        "booking",
        "booking_worker",
        "SELECT (tenant_id, status, hold_expires_at)",
        "true",
    )
    create_table(
        "waitlist",
        """
        id uuid PRIMARY KEY, tenant_id uuid NOT NULL, customer_id uuid NOT NULL,
        service_id uuid NOT NULL, resource_id uuid NOT NULL, day date NOT NULL,
        offered_at timestamptz, UNIQUE (tenant_id, customer_id, resource_id, day),
        FOREIGN KEY (tenant_id, resource_id) REFERENCES resource (tenant_id, id)
        """,
        APP,
        "SELECT, INSERT, UPDATE (offered_at)",
    )
    create_table(
        "refund_case",
        """
        id uuid PRIMARY KEY, tenant_id uuid NOT NULL, booking_id uuid NOT NULL,
        payment_id uuid NOT NULL, amount_cents bigint NOT NULL, resolved_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now(), UNIQUE (tenant_id, payment_id),
        FOREIGN KEY (tenant_id, booking_id) REFERENCES booking (tenant_id, id)
        """,
        APP,
        "SELECT, INSERT, UPDATE (resolved_at)",
    )


def downgrade() -> None:
    op.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
