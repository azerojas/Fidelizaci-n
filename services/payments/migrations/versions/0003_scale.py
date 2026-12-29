from alembic import op
from service_kit.migrations import disable_retention, enable_retention

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

INDEXES = (
    "CREATE INDEX payment_event_payer_age_idx ON payment_event (received_at)"
    " WHERE payer_name_enc IS NOT NULL",
    "CREATE INDEX payment_intent_overdue_idx ON payment_intent (expires_at) WHERE status = 'OPEN'",
    "CREATE INDEX device_nonce_age_idx ON device_nonce (created_at)",
)
GRANTS = (
    "GRANT SELECT (id) ON payment_event, payment_intent TO payments_worker",
    "GRANT SELECT (source_id, nonce) ON device_nonce TO payments_worker",
)
REVOKES = (
    "REVOKE SELECT (source_id, nonce) ON device_nonce FROM payments_worker",
    "REVOKE SELECT (id) ON payment_event, payment_intent FROM payments_worker",
    "DROP INDEX device_nonce_age_idx, payment_intent_overdue_idx, payment_event_payer_age_idx",
)


def upgrade() -> None:
    enable_retention("payments_worker")
    for statement in (*INDEXES, *GRANTS):
        op.execute(statement)


def downgrade() -> None:
    for statement in REVOKES:
        op.execute(statement)
    disable_retention("payments_worker")
