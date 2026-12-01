"""Fill pred_recent_games.team_id / started / days_rest from the table itself (no API calls).

Old rows carry only the opponent, the home flag and (since mid-November) an api_game_id, so a
player's own team is worked out from the other side of the same game. Everything here is
deterministic and conservative: when a value cannot be established it stays NULL.

``compute_context`` is pure (plain row dicts in, values out) so it can be tested without a
database; ``fill_game_context`` loads rows, diffs the result against what is stored and writes
only the values that change, so a second run changes nothing.
"""

from __future__ import annotations

import logging
from collections import Counter, defaultdict
from datetime import date
from typing import Any, Iterable

from app.services.etl.nba._rest import days_rest as _days_rest
from app.services.etl.nba._season import season_opener, season_start_year

log = logging.getLogger(__name__)

CHUNK = 1000
STARTERS = 5
# A team-game with more rows than a roster can dress is two games merged by a date shift.
MAX_TEAM_GAME_ROWS = 15
MAX_PASSES = 6
MIN_POSITION_STARTERS, MAX_POSITION_STARTERS = 4, 6

Side = tuple  # (game_date, opponent_team_id, home_game)


def _season(row: dict) -> int:
    return season_start_year(row["game_date"])


class _Teams:
    """Resolved team per row id plus each player's date-ordered rows, for neighbour lookups."""

    def __init__(self, rows: list[dict]):
        self.team: dict[Any, int] = {
            r["id"]: r["team_id"] for r in rows if r["team_id"] is not None
        }
        self.by_player: dict[Any, list[dict]] = defaultdict(list)
        for r in sorted(rows, key=lambda r: (r["game_date"], r["id"])):
            self.by_player[r["player_id"]].append(r)
        self.pos = {
            r["id"]: i for seq in self.by_player.values() for i, r in enumerate(seq)
        }

    def neighbours(
        self, row: dict, resolved: dict[Any, int], earlier_seasons: bool = False
    ) -> tuple[int | None, int | None]:
        """Team of the previous and next resolved row of this player in the same season.

        earlier_seasons: when the player has no resolved row at all in this season, the
        previous season's last resolved row stands in (opening weeks of a season have no
        anchors yet; rosters mostly carry over, and votes still need a majority).
        """
        seq = self.by_player[row["player_id"]]
        i, season = self.pos[row["id"]], _season(row)
        out: list[int | None] = []
        for step in (-1, 1):
            j, found = i + step, None
            while 0 <= j < len(seq) and _season(seq[j]) == season:
                if seq[j]["id"] in resolved:
                    found = resolved[seq[j]["id"]]
                    break
                j += step
            out.append(found)
        if earlier_seasons and out == [None, None]:
            j = i - 1
            while j >= 0 and not (
                seq[j]["id"] in resolved and _season(seq[j]) < season
            ):
                j -= 1
            if j >= 0:
                out[0] = resolved[seq[j]["id"]]
        return out[0], out[1]

    def vote(self, row: dict, resolved: dict[Any, int]) -> int | None:
        before, after = self.neighbours(row, resolved, earlier_seasons=True)
        if before is not None and after is not None and before != after:
            return None  # the player changed teams here: abstain
        return before if before is not None else after


def _resolve_teams(rows: list[dict]) -> dict[Any, int]:
    """Row id -> team id for every row whose team can be established."""
    teams = _Teams(rows)
    resolved = teams.team  # payload team ids are anchors and are never overwritten

    # (a) rows sharing an api_game_id: the team is the game's other opponent.
    by_game: dict[Any, list[dict]] = defaultdict(list)
    for r in rows:
        if r["api_game_id"] is not None:
            by_game[r["api_game_id"]].append(r)
    for group in by_game.values():
        opponents = {r["opponent_team_id"] for r in group}
        for r in group:
            # 0 = opponent the ETL could not map; it is not a team.
            other = opponents - {r["opponent_team_id"], 0}
            if r["id"] not in resolved and len(other) == 1:
                resolved[r["id"]] = next(iter(other))

    # (b)/(c) sides of the same date: (date, opponent, home).
    sides: dict[Side, list[dict]] = defaultdict(list)
    for r in rows:
        if r["home_game"] is not None and r["opponent_team_id"]:
            sides[(r["game_date"], r["opponent_team_id"], r["home_game"])].append(r)
    by_date: dict[date, list[Side]] = defaultdict(list)
    for side in sides:
        by_date[side[0]].append(side)
    for d in by_date:
        by_date[d].sort(key=lambda s: (s[1], s[2]))
    paired: set[Side] = set()

    def anchors(side: Side) -> set[int]:
        return {resolved[r["id"]] for r in sides[side] if r["id"] in resolved}

    def valid(a: Side, b: Side) -> bool:
        """b can be the other side of a's game: opposite venue, each side's opponent is the
        other's team, and no payload team already contradicts that."""
        return (
            a[2] != b[2]
            and a[1] != b[1]
            and anchors(a) <= {b[1]}
            and anchors(b) <= {a[1]}
        )

    def candidates(a: Side, d: date) -> list[Side]:
        return [b for b in by_date[d] if b not in paired and valid(a, b)]

    def pair(a: Side, b: Side) -> None:
        paired.update((a, b))
        for side, team in ((a, b[1]), (b, a[1])):
            for r in sides[side]:
                resolved.setdefault(r["id"], team)

    def pair_unique(d: date) -> bool:
        changed = False
        again = True
        while again:
            again = False
            for a in by_date[d]:
                if a in paired:
                    continue
                cands = candidates(a, d)
                if len(cands) == 1 and candidates(cands[0], d) == [a]:
                    pair(a, cands[0])
                    again = changed = True
        return changed

    def vote_pair(d: date) -> bool:
        """Apply the single best vote-backed pairing on this date, if any."""
        best: tuple | None = None
        for a in by_date[d]:
            if a in paired:
                continue
            counts = Counter(
                v for r in sides[a] if (v := teams.vote(r, resolved)) is not None
            )
            cast = sum(counts.values())
            for b in candidates(a, d):
                got = counts[b[1]]
                if got * 2 <= cast or got < (1 if len(sides[a]) == 1 else 2):
                    continue
                theirs = Counter(
                    v for r in sides[b] if (v := teams.vote(r, resolved)) is not None
                )
                if theirs and a[1] not in {
                    t for t, n in theirs.items() if n == max(theirs.values())
                }:
                    continue  # the other side's players point to a different team
                score = (-(got + theirs[a[1]]), a, b)
                if best is None or score < best:
                    best = score
        if best is None:
            return False
        pair(best[1], best[2])
        return True

    changed = True
    while changed:
        changed = False
        for d in sorted(by_date):
            if pair_unique(d) or vote_pair(d):
                changed = True

    # (d) strays: neighbours of the player (same season) all agree, and it is not the opponent.
    snapshot = dict(resolved)
    for r in rows:
        if r["id"] in snapshot:
            continue
        seen = {t for t in teams.neighbours(r, snapshot) if t is not None}
        if len(seen) == 1 and next(iter(seen)) != r["opponent_team_id"]:
            resolved[r["id"]] = next(iter(seen))
    return resolved


def _starters(group: list[dict]) -> dict[Any, bool | None]:
    """started per row id for one team-game."""
    if len(group) > MAX_TEAM_GAME_ROWS:
        return {r["id"]: None for r in group}
    if any(_has_position(r) for r in group):
        count = sum(_has_position(r) for r in group)
        if MIN_POSITION_STARTERS <= count <= MAX_POSITION_STARTERS:
            return {r["id"]: _has_position(r) for r in group}
    if len(group) < STARTERS:
        return {r["id"]: None for r in group}
    ranked = sorted(
        group,
        key=lambda r: (
            -(r["minutes"] if r["minutes"] is not None else -1),
            r["player_id"],
        ),
    )
    top = {r["id"] for r in ranked[:STARTERS]}
    return {r["id"]: r["id"] in top for r in group}


def _split_double_headers(groups: dict[tuple, list[dict]]) -> dict[tuple, list[dict]]:
    """A (date, team) group holding two different api_game_ids is a real double-header or a
    date shift: keep the games apart. Rows without an id cannot be placed, so they get no
    ``started`` (NULL) rather than a guess."""
    out: dict[tuple, list[dict]] = {}
    for key, group in groups.items():
        ids = {r["api_game_id"] for r in group if r["api_game_id"] is not None}
        if key[0] != "team" or len(ids) < 2:
            out[key] = group
            continue
        log.warning(
            "team-game %s has api_game_ids %s: kept apart", key[1:], sorted(ids)
        )
        for gid in ids:
            out[(*key, gid)] = [r for r in group if r["api_game_id"] == gid]
    return out


def _has_position(row: dict) -> bool:
    return bool((row["position"] or "").strip())


def compute_context(rows: Iterable[dict], keep_stored: bool = True) -> dict[Any, dict]:
    """{row id: {"team_id", "started", "days_rest"}} for every row, from the rows alone.

    Rows need: id, player_id, game_date, opponent_team_id, home_game, api_game_id, team_id,
    minutes, position. Every stored ``team_id`` is an anchor, so a team-game's rows group the
    same way whatever window was loaded (a team derived from neighbours and votes would shift
    with the window and flip ``started``). ``keep_stored=False`` (recompute) anchors only
    payload teams, those on rows with an api_game_id, and works the rest out again.
    """
    rows = [
        r if keep_stored or r["api_game_id"] is not None else {**r, "team_id": None}
        for r in rows
    ]
    teams = _resolve_teams(rows)
    # Derived teams can anchor more pairings: repeat until a pass changes nothing.
    for _ in range(MAX_PASSES):
        again = _resolve_teams([{**r, "team_id": teams.get(r["id"])} for r in rows])
        if again == teams:
            break
        teams = again

    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        team = teams.get(r["id"])
        if team is not None:
            groups[("team", r["game_date"], team)].append(r)
        elif r["api_game_id"] is not None:
            groups[("game", r["api_game_id"], r["opponent_team_id"])].append(r)
        elif r["home_game"] is not None:
            groups[
                ("side", r["game_date"], r["opponent_team_id"], r["home_game"])
            ].append(r)
    groups = _split_double_headers(groups)
    started: dict[Any, bool | None] = {r["id"]: None for r in rows}
    for group in groups.values():
        started.update(_starters(group))

    rest: dict[Any, int | None] = {}
    last: dict[Any, date] = {}
    for r in sorted(rows, key=lambda r: (r["game_date"], r["id"])):
        prev = last.get(r["player_id"])
        same_season = prev is not None and season_start_year(prev) == _season(r)
        rest[r["id"]] = _days_rest(r["game_date"], prev) if same_season else None
        last[r["player_id"]] = r["game_date"]

    return {
        r["id"]: {
            "team_id": teams.get(r["id"]),
            "started": started[r["id"]],
            "days_rest": rest[r["id"]],
        }
        for r in rows
    }


def _changes(
    rows: list[dict],
    computed: dict[Any, dict],
    since: date | None,
    recompute: bool = False,
    dates: set[date] | None = None,
):
    """Per-row updates for rows in the write window.

    Default: only NULL columns are filled, so a value, once written, never moves.
    recompute: every value that differs is rewritten (a computed NULL never erases one).
    """
    updates: list[dict] = []
    for r in rows:
        if since is not None and r["game_date"] < since:
            continue
        if dates is not None and r["game_date"] not in dates:
            continue
        new, upd = computed[r["id"]], {}
        for col in ("team_id", "started", "days_rest"):
            if new[col] is None or new[col] == r[col]:
                continue
            # A payload team (row has an api_game_id) is never replaced.
            if recompute and not (col == "team_id" and r[col] and r["api_game_id"]):
                upd[col] = new[col]
            elif r[col] is None:
                upd[col] = new[col]
        if upd:
            updates.append({"id": r["id"], **upd})
    return updates


def _coverage(rows: list[dict], computed: dict[Any, dict]) -> dict[int, dict]:
    """Per-season counts of rows that have each column after the fill."""
    out: dict[int, dict] = defaultdict(
        lambda: {"rows": 0, "team_id": 0, "started": 0, "days_rest": 0}
    )
    for r in rows:
        new, season = computed[r["id"]], out[_season(r)]
        season["rows"] += 1
        for col in ("team_id", "started", "days_rest"):
            season[col] += new[col] is not None
    return dict(sorted(out.items()))


_COLUMNS = (
    "id",
    "player_id",
    "game_date",
    "opponent_team_id",
    "home_game",
    "api_game_id",
    "team_id",
    "minutes",
    "position",
    "started",
    "days_rest",
)


def _load_rows(db, since: date | None, dates: set[date] | None) -> list[dict]:
    """Rows needed for the fill. ``dates``: the touched date range plus each of its players'
    previous row (for days_rest and votes) instead of whole seasons."""
    from sqlalchemy import func

    from app.models.predictions_models import RecentGames as R

    cols = tuple(getattr(R, c) for c in _COLUMNS)
    if dates is not None:
        if not dates:
            return []
        lo, hi = min(dates), max(dates)
        rows = db.query(*cols).filter(R.game_date.between(lo, hi)).all()
        players = sorted({r.player_id for r in rows})
        for i in range(0, len(players), CHUNK // 2):
            ids = players[i : i + CHUNK // 2]
            prev = (
                db.query(R.player_id, func.max(R.game_date).label("d"))
                .filter(R.player_id.in_(ids), R.game_date < lo)
                .group_by(R.player_id)
                .subquery()
            )
            rows += (
                db.query(*cols)
                .join(
                    prev, (R.player_id == prev.c.player_id) & (R.game_date == prev.c.d)
                )
                .all()
            )
    else:
        query = db.query(*cols)
        if since is not None:
            query = query.filter(R.game_date >= season_opener(since))
        rows = query.all()
    return [dict(zip(_COLUMNS, row)) for row in rows]


def fill_game_context(
    db,
    since: date | None = None,
    dry_run: bool = False,
    recompute: bool = False,
    dates: Iterable[date] | None = None,
) -> dict:
    """Fill NULL team_id / started / days_rest. Idempotent; a stored value never moves.

    Rows from the opening night of ``since``'s season are loaded (a team-game or a rest gap
    needs its neighbours) but only rows with game_date >= since are written. ``dates``
    (the ETL's touched dates) loads and writes only that date range, plus each player's
    previous row. recompute=True rewrites values that differ, not just NULLs. dry_run
    counts the same changes and writes nothing.
    """
    from app.models.predictions_models import RecentGames

    date_set = set(dates) if dates is not None else None
    rows = _load_rows(db, since, date_set)
    computed = compute_context(rows, keep_stored=not recompute)
    updates = _changes(rows, computed, since, recompute, date_set)

    window = [
        r
        for r in rows
        if (since is None or r["game_date"] >= since)
        and (date_set is None or r["game_date"] in date_set)
    ]
    result = {
        "rows": len(rows),
        "team_id": sum("team_id" in u for u in updates),
        "started": sum("started" in u for u in updates),
        "days_rest": sum("days_rest" in u for u in updates),
        "team_id_null": sum(
            r["team_id"] is None and computed[r["id"]]["team_id"] is None
            for r in window
        ),
        "dry_run": dry_run,
        "recompute": recompute,
        "by_season": _coverage(rows, computed),
    }
    if not dry_run:
        for i in range(0, len(updates), CHUNK):
            db.bulk_update_mappings(RecentGames, updates[i : i + CHUNK])
            db.commit()
    return result
