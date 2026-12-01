"""NFL per-player per-game history for the NFL Streak Finder.

pred_nfl_player_games: one row per (player, season, week) from nflverse weekly stats joined to
the schedule (date, venue, rest) and snap counts. Filled by
app/services/etl/nfl/update_player_games.py and scripts/nfl_streak_backfill.py.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261201_nfl_player_games"
down_revision: Union[str, None] = "20261130_nba_streak_picks"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "pred_nfl_player_games"


def upgrade() -> None:
    bind = op.get_bind()
    if TABLE in sa.inspect(bind).get_table_names():
        return  # safe to re-run
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("player_id", sa.String(20), nullable=False),
        sa.Column("player_name", sa.String(120)),
        sa.Column("position", sa.String(8)),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("week", sa.Integer(), nullable=False),
        sa.Column("season_type", sa.String(8)),
        sa.Column("game_date", sa.Date(), nullable=False),
        sa.Column("kickoff", sa.DateTime()),
        sa.Column("team", sa.String(4)),
        sa.Column("opponent", sa.String(4)),
        sa.Column("is_home", sa.Boolean()),
        sa.Column("days_rest", sa.SmallInteger()),
        sa.Column("attempts", sa.Integer()),
        sa.Column("completions", sa.Integer()),
        sa.Column("passing_yards", sa.Float()),
        sa.Column("passing_tds", sa.Integer()),
        sa.Column("interceptions", sa.Integer()),
        sa.Column("carries", sa.Integer()),
        sa.Column("rushing_yards", sa.Float()),
        sa.Column("rushing_tds", sa.Integer()),
        sa.Column("targets", sa.Integer()),
        sa.Column("receptions", sa.Integer()),
        sa.Column("receiving_yards", sa.Float()),
        sa.Column("receiving_tds", sa.Integer()),
        sa.Column("offense_snaps", sa.Integer()),
        sa.Column("offense_pct", sa.Float()),
        sa.Column("headshot_url", sa.String(255)),
        sa.Column("updated_at", sa.DateTime()),
        sa.UniqueConstraint("player_id", "season", "week", name="uq_nfl_player_game"),
    )
    op.create_index("ix_nfl_player_game_player_date", TABLE, ["player_id", "game_date"])
    op.create_index("ix_nfl_player_game_season_week", TABLE, ["season", "week"])
    op.create_index("ix_nfl_player_game_opp", TABLE, ["opponent", "season"])


def downgrade() -> None:
    bind = op.get_bind()
    if TABLE in sa.inspect(bind).get_table_names():
        op.drop_table(TABLE)
