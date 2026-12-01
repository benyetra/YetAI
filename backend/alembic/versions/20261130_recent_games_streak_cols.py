"""Streak Finder game context on pred_recent_games.

team_id (NBA.com id of the player's team in that game), started, days_rest (date difference to
the player's previous row; NULL for a first row or across an offseason) and position (raw
API-Sports ``pos`` for that game). All nullable; filled by the ETL going forward and by
``scripts/nba_streak_backfill.py`` for existing rows.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261130_recent_games_streak_cols"
down_revision: Union[str, None] = "20261118_game_best_price"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "pred_recent_games"
COLUMNS = [
    ("team_id", "INTEGER", sa.Integer()),
    ("started", "BOOLEAN", sa.Boolean()),
    ("days_rest", "SMALLINT", sa.SmallInteger()),
    ("position", "VARCHAR(8)", sa.String(8)),
]


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # Fail fast if a running pipeline holds the table; safe to re-run.
        op.execute("SET LOCAL lock_timeout = '5s'")
        for name, pg_type, _ in COLUMNS:
            op.execute(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS {name} {pg_type}")
        return
    existing = {c["name"] for c in sa.inspect(bind).get_columns(TABLE)}
    for name, _, sa_type in COLUMNS:
        if name not in existing:
            op.add_column(TABLE, sa.Column(name, sa_type, nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '5s'")
        for name, _, _ in COLUMNS:
            op.execute(f"ALTER TABLE {TABLE} DROP COLUMN IF EXISTS {name}")
        return
    existing = {c["name"] for c in sa.inspect(bind).get_columns(TABLE)}
    drop = [name for name, _, _ in COLUMNS if name in existing]
    if drop:
        with op.batch_alter_table(TABLE) as batch:
            for name in drop:
                batch.drop_column(name)
