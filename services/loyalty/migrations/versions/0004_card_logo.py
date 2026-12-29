from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TENANT = "tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid"
ICONS = (
    "rubro",
    "logo",
    "cup",
    "scissors",
    "fork",
    "comb",
    "heart",
    "ball",
    "bag",
    "star",
    "paw",
    "tooth",
    "flower",
    "pizza",
    "burger",
    "bread",
    "icecream",
    "beer",
    "car",
    "wrench",
    "book",
    "dumbbell",
    "crown",
    "bolt",
    "gem",
    "music",
    "camera",
)


def upgrade() -> None:
    allowed = ", ".join(f"'{icon}'" for icon in ICONS)
    op.execute(
        "ALTER TABLE program ADD COLUMN card_icon text NOT NULL DEFAULT 'rubro'"
        f" CONSTRAINT program_card_icon_check CHECK (card_icon IN ({allowed})),"
        " ADD COLUMN card_phrase text NOT NULL DEFAULT ''"
        " CONSTRAINT program_card_phrase_check CHECK (char_length(card_phrase) <= 40)"
    )
    op.execute(
        "CREATE TABLE card_logo (tenant_id uuid PRIMARY KEY, id uuid NOT NULL UNIQUE,"
        " content bytea NOT NULL CHECK (octet_length(content) <= 200000),"
        " created_at timestamptz NOT NULL DEFAULT now())"
    )
    op.execute("ALTER TABLE card_logo ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE card_logo FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON card_logo TO loyalty_app"
        f" USING ({TENANT}) WITH CHECK ({TENANT})"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON card_logo TO loyalty_app")
    op.execute("CREATE POLICY public_logo ON card_logo FOR SELECT TO loyalty_customer USING (true)")
    op.execute("GRANT SELECT ON card_logo TO loyalty_customer")


def downgrade() -> None:
    op.execute("DROP TABLE card_logo")
    op.execute("ALTER TABLE program DROP COLUMN card_icon, DROP COLUMN card_phrase")
