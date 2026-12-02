"""Per-device parental controls."""
from alembic import op
import sqlalchemy as sa

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade():
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("devices")}
    for column in (
        sa.Column("parental_schedule_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("parental_lock_start", sa.String(5), nullable=False, server_default="20:00"),
        sa.Column("parental_lock_end", sa.String(5), nullable=False, server_default="07:00"),
        sa.Column("parental_manual_lock", sa.Boolean(), nullable=False, server_default=sa.false()),
    ):
        if column.name not in existing:
            op.add_column("devices", column)


def downgrade():
    for name in ("parental_manual_lock", "parental_lock_end", "parental_lock_start", "parental_schedule_enabled"):
        op.drop_column("devices", name)
