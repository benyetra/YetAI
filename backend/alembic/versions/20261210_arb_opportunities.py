"""arb_opportunities: cross-book arbitrage opportunities found by the poller."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261210_arb_opportunities"
down_revision: Union[str, None] = "20261201_nfl_slates"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "arb_opportunities"
INDEXES = (
    ("ix_arb_opp_sport_key", "sport_key"),
    ("ix_arb_opp_closed_at", "closed_at"),
)

_PG = """
CREATE TABLE IF NOT EXISTS arb_opportunities (
    id BIGSERIAL PRIMARY KEY,
    dedupe_key TEXT NOT NULL UNIQUE,
    sport_key TEXT NOT NULL,
    event_id TEXT NOT NULL,
    home_team TEXT,
    away_team TEXT,
    commence_time TIMESTAMPTZ,
    market TEXT NOT NULL,
    line NUMERIC,
    edge_pct NUMERIC NOT NULL,
    legs JSONB NOT NULL,
    first_seen_at TIMESTAMPTZ NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL,
    closed_at TIMESTAMPTZ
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
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("dedupe_key", sa.Text(), nullable=False, unique=True),
        sa.Column("sport_key", sa.Text(), nullable=False),
        sa.Column("event_id", sa.Text(), nullable=False),
        sa.Column("home_team", sa.Text()),
        sa.Column("away_team", sa.Text()),
        sa.Column("commence_time", sa.DateTime(timezone=True)),
        sa.Column("market", sa.Text(), nullable=False),
        sa.Column("line", sa.Numeric()),
        sa.Column("edge_pct", sa.Numeric(), nullable=False),
        sa.Column("legs", sa.JSON(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
    )
    for name, cols in INDEXES:
        op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {TABLE} ({cols})")


def downgrade() -> None:
    op.execute(f"DROP TABLE IF EXISTS {TABLE}")
