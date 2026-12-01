"""pred_nfl_slates: the open week's schedule as last loaded, so a schedule outage never guesses."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261201_nfl_slates"
down_revision: Union[str, None] = "20261201_nfl_streak_picks"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "pred_nfl_slates"


def upgrade() -> None:
    bind = op.get_bind()
    if TABLE in sa.inspect(bind).get_table_names():
        return
    if bind.dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_table(
        TABLE,
        sa.Column(
            "id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True
        ),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("week", sa.Integer(), nullable=False),
        sa.Column("games", sa.JSON(), nullable=False),
        sa.Column("loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("availability", sa.Text()),
        sa.Column("last_run_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("season", "week", name="uq_nfl_slate_week"),
    )


def downgrade() -> None:
    op.execute(f"DROP TABLE IF EXISTS {TABLE}")
