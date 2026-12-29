from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

COLUMNS = {
    "card_shape": ("chip", "ticket", "capsule", "leaf", "postal"),
    "card_color": ("magenta", "cyan", "lime", "orange", "violet", "graphite"),
    "card_finish": ("holo", "grid", "waves", "plain"),
}


def upgrade() -> None:
    for name, values in COLUMNS.items():
        allowed = ", ".join(f"'{value}'" for value in values)
        op.execute(
            f"ALTER TABLE program ADD COLUMN {name} text NOT NULL DEFAULT '{values[0]}'"
            f" CONSTRAINT program_{name}_check CHECK ({name} IN ({allowed}))"
        )


def downgrade() -> None:
    for name in COLUMNS:
        op.execute(f"ALTER TABLE program DROP COLUMN {name}")
