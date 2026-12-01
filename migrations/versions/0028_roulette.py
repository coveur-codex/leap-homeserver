"""Roulette bank and shared table."""
from alembic import op
import sqlalchemy as sa

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("devices")}
    for name, kind, default in (
        ("roulette_balance", sa.Integer(), "1000"),
        ("roulette_payout", sa.Integer(), "0"),
    ):
        if name not in columns:
            op.add_column("devices", sa.Column(name, kind, nullable=False, server_default=default))
    if not sa.inspect(bind).has_table("roulette_table"):
        op.create_table("roulette_table", sa.Column("id", sa.Integer(), primary_key=True),
                        sa.Column("state", sa.JSON(), nullable=False))


def downgrade():
    op.drop_table("roulette_table")
    op.drop_column("devices", "roulette_payout")
    op.drop_column("devices", "roulette_balance")
