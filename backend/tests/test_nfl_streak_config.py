import copy
import json
from types import SimpleNamespace

import pytest

from app.services.etl.nfl import streak_config as sc
from app.services.etl.nfl import streak_markets as sm


def _raw():
    return json.loads(sc.DEFAULT_PATH.read_text())


def _write(tmp_path, raw):
    p = tmp_path / "c.json"
    p.write_text(json.dumps(raw))
    return p


def test_default_loads_and_is_cached():
    cfg = sc.load_config()
    assert cfg.config_version == "nfl-streak-v1"
    assert (cfg.pass_bar, cfg.near_floor, cfg.snap_share_cutoff) == (0.9, 0.8, 0.25)
    assert cfg.min_games["rest_long"] == 3 and cfg.tier_thirds == (11, 10, 11)
    assert (cfg.rest_short_max, cfg.rest_long_min) == (5, 9)
    assert cfg.ladder["anytime_td"] == (0.5, 1.5)
    assert cfg.ladder["passing_yards"][3] == 0
    assert cfg.markets == ("passing_yards", "receiving_yards", "anytime_td")
    assert sc.load_config() is cfg


def test_explicit_path_not_cached(tmp_path):
    p = _write(tmp_path, _raw())
    assert sc.load_config(p) is not sc.load_config(p)


@pytest.mark.parametrize(
    "mutate,msg",
    [
        (lambda r: r.update(near_floor=0.95), "near_floor"),
        (lambda r: r.update(pass_bar=1.5), "pass_bar"),
        (lambda r: r.update(snap_share_cutoff=1.5), "snap_share_cutoff"),
        (lambda r: r.pop("snap_share_cutoff"), "snap_share_cutoff"),
        (lambda r: r["min_games"].update(venue=0), "min_games.venue"),
        (lambda r: r["min_games"].update(venue=2.5), "min_games.venue"),
        (lambda r: r["min_games"].pop("rest_normal"), "min_games.rest_normal"),
        (lambda r: r.update(rest_days={"short_max": 9, "long_min": 5}), "rest_days"),
        (lambda r: r.pop("rest_days"), "rest_days"),
        (lambda r: r.update(tier_thirds=[11, 10, 10]), "tier_thirds"),
        (lambda r: r.update(tier_thirds=[16, 16]), "tier_thirds"),
        (lambda r: r.update(markets=["passing_yards", "dunks"]), "unknown markets"),
        (lambda r: r.update(markets=[]), "markets"),
        (lambda r: r["ladder"].pop("receiving_yards"), "ladder.receiving_yards"),
        (lambda r: r["ladder"].update(passing_yards=[1, "a"]), "ladder.passing_yards"),
        (lambda r: r["ladder"].update(anytime_td=[0.5]), "ladder.anytime_td"),
        (lambda r: r["ladder"].update(anytime_td={"rungs": []}), "rungs"),
        (lambda r: r.update(l10_window=0), "l10_window"),
        (lambda r: r.update(defense_tier_min_week=0), "defense_tier_min_week"),
        (lambda r: r.update(max_missed_team_games=0), "max_missed_team_games"),
        (lambda r: r.update(history_seasons=0), "history_seasons"),
        (lambda r: r.update(position_filter_enabled="yes"), "position_filter_enabled"),
        (lambda r: r.update(default_book=""), "default_book"),
        (lambda r: r.update(config_version=""), "config_version"),
    ],
)
def test_rejects_bad_values(tmp_path, mutate, msg):
    raw = copy.deepcopy(_raw())
    mutate(raw)
    with pytest.raises(ValueError, match=msg):
        sc.load_config(_write(tmp_path, raw))


@pytest.mark.parametrize(
    "val,want",
    [(None, "off"), ("", "off"), ("0", "off"), ("False", "off"), ("no", "off"), ("off", "off"),
     ("admin", "admin"), ("ADMIN", "admin"), ("1", "all"), ("true", "all"), ("Yes", "all"),
     ("all", "all"), ("garbage", "off")],
)  # fmt: skip
def test_flag(monkeypatch, val, want):
    if val is None:
        monkeypatch.delenv("NFL_STREAK_FINDER_ENABLED", raising=False)
    else:
        monkeypatch.setenv("NFL_STREAK_FINDER_ENABLED", val)
    assert sc.streak_flag() == want


def test_market_names_round_trip_to_odds_keys():
    for m in sc.load_config().markets:
        assert sm.internal_market(sm.odds_market(m)) == m
    assert sm.odds_market("passing_yards") == "player_pass_yds"
    assert sm.odds_market("anytime_td") == "player_anytime_td"
    assert sm.internal_market("player_points") is None
    assert sm.market_label("receiving_yards") == "Rec Yds"
    assert sm.NFL_SPORT == "americanfootball_nfl"


def test_anytime_td_is_rush_plus_receiving_only():
    row = {"rushing_tds": 1, "receiving_tds": 1, "passing_tds": 3}
    assert sm.stat_value(row, "anytime_td") == 2  # the 3 passing TDs do not count
    qb = SimpleNamespace(rushing_tds=0, receiving_tds=0, passing_tds=4)
    assert sm.stat_value(qb, "anytime_td") == 0
    assert sm.stat_value({"passing_yards": 301.0}, "passing_yards") == 301.0
    assert (
        sm.stat_value({"rushing_tds": None, "receiving_tds": 1}, "anytime_td") is None
    )


def test_position_groups_and_market_shape():
    assert [sm.position_group(p) for p in ("WR", "te", "RB", "FB", "QB", "K", None)] == [
        "WR", "TE", "RB", "RB", "QB", None, None,
    ]  # fmt: skip
    assert sm.STREAK_MARKETS["anytime_td"]["sides"] == ("over",)
    assert sm.STREAK_MARKETS["anytime_td"]["fixed_line"] == 0.5
    assert sm.STREAK_MARKETS["passing_yards"]["group_by_position"] is False
