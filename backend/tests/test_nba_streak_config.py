import copy
import json

import pytest

from app.services.etl.nba import streak_config as sc


def _raw():
    return json.loads(sc.DEFAULT_PATH.read_text())


def _write(tmp_path, raw):
    p = tmp_path / "c.json"
    p.write_text(json.dumps(raw))
    return p


def test_default_loads_and_is_cached():
    cfg = sc.load_config()
    assert cfg.config_version == "streak-v1"
    assert (cfg.pass_bar, cfg.near_floor, cfg.minutes_cutoff) == (0.9, 0.8, 10)
    assert cfg.min_games["rest_b2b"] == 3 and cfg.ladder_offsets == (
        -3,
        -2,
        -1,
        0,
        1,
        2,
        3,
    )
    assert sc.load_config() is cfg


def test_explicit_path_not_cached(tmp_path):
    p = _write(tmp_path, _raw())
    assert sc.load_config(p) is not sc.load_config(p)


@pytest.mark.parametrize(
    "mutate,msg",
    [
        (lambda r: r.update(near_floor=0.95), "near_floor"),
        (lambda r: r.update(pass_bar=1.5), "pass_bar"),
        (lambda r: r.update(near_floor=0), "near_floor"),
        (lambda r: r["min_games"].update(venue=0), "min_games.venue"),
        (lambda r: r["min_games"].update(venue=2.5), "min_games.venue"),
        (lambda r: r["min_games"].pop("season"), "min_games.season"),
        (lambda r: r.update(position_overrides={"1": "XX"}), "position_overrides"),
        (lambda r: r.update(ladder_offsets=[1, "a"]), "ladder_offsets"),
        (lambda r: r.update(markets=["points", "dunks"]), "unknown markets"),
        (lambda r: r.update(l10_window=0), "l10_window"),
        (lambda r: r.update(max_missed_team_games=0), "max_missed_team_games"),
        (lambda r: r.pop("max_missed_team_games"), "max_missed_team_games"),
    ],
)
def test_rejects_bad_values(tmp_path, mutate, msg):
    raw = copy.deepcopy(_raw())
    mutate(raw)
    with pytest.raises(ValueError, match=msg):
        sc.load_config(_write(tmp_path, raw))


def test_valid_override_accepted(tmp_path):
    raw = _raw()
    raw["position_overrides"] = {"203999": "C"}
    assert sc.load_config(_write(tmp_path, raw)).position_overrides == {"203999": "C"}


@pytest.mark.parametrize(
    "val,want",
    [(None, "off"), ("", "off"), ("0", "off"), ("False", "off"), ("no", "off"), ("off", "off"),
     ("admin", "admin"), ("ADMIN", "admin"), ("1", "all"), ("true", "all"), ("Yes", "all"),
     ("all", "all"), ("garbage", "off")],
)  # fmt: skip
def test_flag(monkeypatch, val, want):
    if val is None:
        monkeypatch.delenv("NBA_STREAK_FINDER_ENABLED", raising=False)
    else:
        monkeypatch.setenv("NBA_STREAK_FINDER_ENABLED", val)
    assert sc.streak_flag() == want


def test_market_names_round_trip_to_snapshot_keys():
    from app.services.etl.nba.streak_config import (
        internal_market,
        load_config,
        odds_market,
    )

    for m in load_config().markets:
        assert (
            odds_market(m).startswith("player_")
            and internal_market(odds_market(m)) == m
        )
    assert odds_market("pra") == "player_points_rebounds_assists"
    assert internal_market("points") is None
