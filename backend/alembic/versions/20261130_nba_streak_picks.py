"""pred_nba_streak_picks: the Streak Finder board (one row per player/market/run)."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261130_nba_streak_picks"
down_revision: Union[str, None] = "20261130_recent_games_streak_cols"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "pred_nba_streak_picks"
INDEXES = (
    ("ix_nba_streak_pick_board", "game_date, tier, rank_score DESC"),
    ("ix_nba_streak_pick_player", "player_id, game_date"),
    ("ix_nba_streak_pick_run", "game_date, run_at"),
)

_PG = """
CREATE TABLE IF NOT EXISTS pred_nba_streak_picks (
    id BIGSERIAL PRIMARY KEY,
    game_date DATE NOT NULL,
    run_at TIMESTAMPTZ NOT NULL,
    player_id INTEGER NOT NULL,
    player_name TEXT,
    team_id INTEGER,
    api_game_id INTEGER,
    opponent_team_id INTEGER,
    is_home BOOLEAN,
    event_id TEXT,
    commence_time TIMESTAMP,
    market TEXT NOT NULL,
    side TEXT NOT NULL,
    line NUMERIC,
    price INTEGER,
    book TEXT,
    best_price INTEGER,
    best_book TEXT,
    current_line NUMERIC,
    current_price INTEGER,
    tier TEXT NOT NULL,
    near_miss_reason TEXT,
    filters JSONB,
    warnings JSONB,
    matchup_player_id INTEGER,
    matchup_source TEXT,
    min_rate NUMERIC,
    implied_prob NUMERIC,
    edge NUMERIC,
    rank_score NUMERIC,
    total_games INTEGER,
    withdrawn_reason TEXT,
    closing_line NUMERIC,
    closing_price INTEGER,
    line_clv NUMERIC,
    prob_clv NUMERIC,
    actual_value NUMERIC,
    result TEXT,
    graded_at TIMESTAMPTZ,
    config_version TEXT,
    CONSTRAINT uq_nba_streak_pick_run UNIQUE (game_date, player_id, market, run_at, side, tier)
)
"""


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '5s'")
        op.execute(_PG)
        for name, cols in INDEXES:
            op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {TABLE} ({cols})")
        return
    if TABLE in sa.inspect(bind).get_table_names():
        return
    json_t = sa.JSON()
    num = sa.Numeric(asdecimal=False)
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("game_date", sa.Date(), nullable=False),
        sa.Column("run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("player_id", sa.Integer(), nullable=False),
        sa.Column("player_name", sa.Text()),
        sa.Column("team_id", sa.Integer()),
        sa.Column("api_game_id", sa.Integer()),
        sa.Column("opponent_team_id", sa.Integer()),
        sa.Column("is_home", sa.Boolean()),
        sa.Column("event_id", sa.Text()),
        sa.Column("commence_time", sa.DateTime()),
        sa.Column("market", sa.Text(), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        sa.Column("line", num),
        sa.Column("price", sa.Integer()),
        sa.Column("book", sa.Text()),
        sa.Column("best_price", sa.Integer()),
        sa.Column("best_book", sa.Text()),
        sa.Column("current_line", num),
        sa.Column("current_price", sa.Integer()),
        sa.Column("tier", sa.Text(), nullable=False),
        sa.Column("near_miss_reason", sa.Text()),
        sa.Column("filters", json_t),
        sa.Column("warnings", json_t),
        sa.Column("matchup_player_id", sa.Integer()),
        sa.Column("matchup_source", sa.Text()),
        sa.Column("min_rate", num),
        sa.Column("implied_prob", num),
        sa.Column("edge", num),
        sa.Column("rank_score", num),
        sa.Column("total_games", sa.Integer()),
        sa.Column("withdrawn_reason", sa.Text()),
        sa.Column("closing_line", num),
        sa.Column("closing_price", sa.Integer()),
        sa.Column("line_clv", num),
        sa.Column("prob_clv", num),
        sa.Column("actual_value", num),
        sa.Column("result", sa.Text()),
        sa.Column("graded_at", sa.DateTime(timezone=True)),
        sa.Column("config_version", sa.Text()),
        sa.UniqueConstraint(
            "game_date",
            "player_id",
            "market",
            "run_at",
            "side",
            "tier",
            name="uq_nba_streak_pick_run",
        ),
    )
    for name, cols in INDEXES:
        op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {TABLE} ({cols})")


def downgrade() -> None:
    op.execute(f"DROP TABLE IF EXISTS {TABLE}")
