"""Point-in-time NFL defense tiers (pure). Ranks the 32 defenses into tough/average/soft
thirds by what they allowed per game, using only games before the one being classified."""

from __future__ import annotations

from collections import defaultdict
from typing import Optional

from .streak_markets import STREAK_MARKETS, position_group, stat_value
from .streak_scoring import Game

_PLURAL = {"WR": "WRs", "TE": "TEs", "RB": "RBs", "QB": "QBs"}


def _games(rows):
    return [r if isinstance(r, Game) else Game.from_row(r) for r in rows]


def _boundaries(n: int, cfg) -> tuple[int, int]:
    """Last rank of 'tough' and of 'average'. For 32 teams with [11,10,11] that is (11, 21).
    With fewer teams (early data, tests) the thirds scale proportionally, rounded half up.
    """
    a, b, _ = cfg.tier_thirds
    total = sum(cfg.tier_thirds)
    return (n * a + total // 2) // total, (n * (a + b) + total // 2) // total


# Yards that count toward the anytime-TD tie-break, by the offensive group faced.
_TIEBREAK_YARDS = {
    "WR": ("receiving_yards",),
    "TE": ("receiving_yards",),
    "RB": ("rushing_yards", "receiving_yards"),
    "QB": ("rushing_yards",),
}


def _rank(allowed: dict, played: dict, cfg, yards: Optional[dict] = None) -> dict:
    """{team: (rank, value, tier)}; value = allowed per game played. Rank 1 = fewest allowed.

    Ties on value (common for TDs allowed per game) go to the defense that allowed fewer
    yards per game to the same group (`yards`, anytime TD only), then team abbreviation, so
    the thirds are never decided alphabetically unless the yards tie too."""
    vals = {t: allowed.get(t, 0.0) / played[t] for t in played}
    ypg = {t: (yards or {}).get(t, 0.0) / played[t] for t in played}
    order = sorted(vals, key=lambda t: (vals[t], ypg[t], t))
    t_end, a_end = _boundaries(len(order), cfg)
    out = {}
    for i, team in enumerate(order, 1):
        tier = "tough" if i <= t_end else "average" if i <= a_end else "soft"
        out[team] = (i, vals[team], tier)
    return out


def build_tiers(rows, cfg, markets) -> dict:
    """{(season, as_of_week, market, group): {team: (rank, value, tier)}}.

    as_of_week = w uses only that season's games with week < w (season to date);
    as_of_week None is the full season. group is the offensive position group (WR/TE/RB/QB)
    for markets that split by position, else None. Value = allowed per game the defense
    played (every game counts, even one where nobody in the group scored).
    Anytime-TD ties (many defenses allow the same TDs per game) are broken by yards allowed
    per game to that group (WR/TE receiving; RB rushing + receiving; QB rushing), then by
    team abbreviation. The `defense` object is unchanged; the tie-break only fixes the rank.
    """
    games = _games(rows)
    # (season, week, defense, market, group) -> total allowed
    by_game: dict = defaultdict(float)
    by_yards: dict = defaultdict(float)  # anytime-TD tie-break: same key as by_game
    played: dict = defaultdict(set)  # (season, defense) -> weeks played
    for g in games:
        played[(g.season, g.opponent)].add(g.week)
        for m in markets:
            v = stat_value(g.stats, m)
            if v is None:
                continue
            grp = (
                position_group(g.position)
                if STREAK_MARKETS[m]["group_by_position"]
                else None
            )
            if STREAK_MARKETS[m]["group_by_position"] and grp is None:
                continue
            by_game[(g.season, g.week, g.opponent, m, grp)] += v
            if m == "anytime_td":
                by_yards[(g.season, g.week, g.opponent, m, grp)] += sum(
                    g.stats.get(c) or 0.0 for c in _TIEBREAK_YARDS.get(grp, ())
                )
    tiers: dict = {}
    seasons = {s for s, _ in played}
    for s in seasons:
        weeks = sorted({w for (ss, _), ws in played.items() if ss == s for w in ws})
        cuts = list(range(2, weeks[-1] + 2))  # every as_of week with games before it
        for m in markets:
            groups = {k[4] for k in by_game if k[0] == s and k[3] == m} or {None}
            for grp in groups:
                for cut in cuts + [None]:
                    allowed: dict = defaultdict(float)
                    yds: dict = defaultdict(float)
                    pl: dict = {}
                    for team in {t for (ss, t) in played if ss == s}:
                        wk = [w for w in played[(s, team)] if cut is None or w < cut]
                        if wk:
                            pl[team] = len(wk)
                            allowed[team] = sum(
                                by_game[(s, w, team, m, grp)]
                                for w in wk
                                if (s, w, team, m, grp) in by_game
                            )
                            yds[team] = sum(
                                by_yards.get((s, w, team, m, grp), 0.0) for w in wk
                            )
                    if pl:
                        tiers[(s, cut, m, grp)] = _rank(allowed, pl, cfg, yds)
    return tiers


def tier_for(tiers, season, week, market, group, team, cfg):
    """(rank, value, tier, basis) for `team`'s defense going into `week`, or None if unknown.

    Week-5 rule: before cfg.defense_tier_min_week the season-to-date table is too thin, so
    use last season's full table (basis "2025 season"); from that week on use this season to date
    (basis "2026 to date")."""
    if not STREAK_MARKETS[market]["group_by_position"]:
        group = None
    if week < cfg.defense_tier_min_week:
        key, basis = (season - 1, None, market, group), f"{season - 1} season"
    else:
        # History a week behind (or a slate week ahead): no cut for `week` exists, and
        # season to date before it equals the newest cut <= week. Never use a cut > week.
        cuts = [
            k[1]
            for k in tiers
            if (k[0], k[2], k[3]) == (season, market, group)
            and k[1] is not None
            and k[1] <= week
        ]
        key, basis = (
            season,
            max(cuts, default=week),
            market,
            group,
        ), f"{season} to date"
    hit = tiers.get(key, {}).get(team)
    return None if hit is None else (*hit, basis)


def _ordinal(n: int) -> str:
    suffix = (
        "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    )
    return f"{n}{suffix}"


def defense_note(market, group, team, tier, rank, last_season=False) -> str:
    """ "vs soft pass D (CAR 28th)"; receiving "vs soft D vs WRs (...)"; anytime TD
    "vs soft TD D vs RBs (...)". Adds " · tier from last season" when the week-5 rule used it.
    """
    who = _PLURAL.get(group, group)
    body = {
        "passing_yards": "pass D",
        "receiving_yards": f"D vs {who}",
        "anytime_td": f"TD D vs {who}",
    }[market]
    note = f"vs {tier} {body} ({team} {_ordinal(rank)})"
    return note + (" · tier from last season" if last_season else "")


def defense_object(market, group, team, tier, rank, of, value, basis) -> dict:
    """The API `defense` dict."""
    label = STREAK_MARKETS[market]["defense_stat_label"].format(group=group)
    return {
        "abbr": team,
        "tier": tier,
        "rank": rank,
        "of": of,
        "stat_label": label,
        "value": round(value, 1),
        "basis": basis,
    }
