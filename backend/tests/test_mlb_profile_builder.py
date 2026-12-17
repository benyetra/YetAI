from datetime import date

import pandas as pd

from app.services.etl.mlb.profiles.profile_builder import (
    aggregate_batter,
    aggregate_pitcher,
)


def _synthetic_pitches(n: int = 500) -> pd.DataFrame:
    rows = []
    pitchers = [101, 102]
    batters = [201, 202]
    for i in range(n):
        pt = "FF" if i % 3 else "SL"
        rows.append(
            {
                "game_date": date(2024, 5, 1 + (i % 20)),
                "pitcher": pitchers[i % 2],
                "batter": batters[i % 2],
                "pitch_type_canon": pt,
                "zone_bucket": "high_inside" if i % 2 else "low_outside",
                "p_throws": "R",
                "stand": "L",
                "is_whiff": i % 5 == 0,
                "release_speed": 96.0 if pt == "FF" else 85.0,
            }
        )
    return pd.DataFrame(rows)


def test_aggregate_pitcher_usage_sums():
    df = _synthetic_pitches()
    as_of = date(2024, 6, 1)
    prof = aggregate_pitcher(df, 101, "season", as_of)
    assert prof is not None
    assert abs(sum(prof["usage"].values()) - 1.0) < 0.01
    assert prof["n_pitches"] > 0
    assert "FF" in prof["velo_by_pitch"]
    assert prof["velo_by_pitch"]["FF"] == 96.0
    assert prof["avg_fb_velo"] == 96.0


def test_aggregate_batter_whiff_shrunk():
    df = _synthetic_pitches()
    as_of = date(2024, 6, 1)
    prof = aggregate_batter(df, 201, "R", "season", as_of)
    assert prof is not None
    assert "whiff_by_pitch" in prof
    assert "FF" in prof["whiff_by_pitch"] or "SL" in prof["whiff_by_pitch"]


def test_load_pitches_skips_seasons_older_than_since_year(tmp_path, monkeypatch):
    from app.services.etl.mlb.profiles import profile_builder as pb

    for season in (2019, 2022, 2023, 2025):
        d = tmp_path / f"season={season}"
        d.mkdir()
        f = d / "part.parquet"
        pd.DataFrame({"season": [season]}).to_parquet(f)
        (d / "_manifest.json").write_text("{}")
    monkeypatch.setattr(
        pb,
        "read_manifest",
        lambda season: [str(tmp_path / f"season={season}" / "part.parquet")],
    )
    every = pb.load_pitches(str(tmp_path))
    assert sorted(every["season"]) == [2019, 2022, 2023, 2025]
    recent = pb.load_pitches(str(tmp_path), since_year=2022)
    assert sorted(recent["season"]) == [2022, 2023, 2025]


def test_rebuild_loads_only_the_seasons_its_windows_read(monkeypatch):
    from app.services.etl.mlb.profiles import profile_builder as pb

    seen = {}

    def fake_load(prefix=None, since_year=None):
        seen["since_year"] = since_year
        return pd.DataFrame()

    monkeypatch.setattr(pb, "load_pitches", fake_load)
    pb.rebuild_all_profiles(as_of_date=date(2026, 7, 1))
    # 3yr_decay reaches back 3 * 365 days from 2026-07-01, into 2023.
    assert seen["since_year"] == 2023


def test_rebuild_script_skips_off_season(monkeypatch):
    import importlib.util
    import sys
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "mlb_rebuild_profiles.py"
    spec = importlib.util.spec_from_file_location("mlb_rebuild_profiles_cli", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    calls = []
    monkeypatch.setattr(
        mod, "rebuild_all_profiles", lambda **kw: calls.append(kw) or {}
    )
    monkeypatch.delenv("MLB_JOBS_ENABLED", raising=False)
    monkeypatch.setattr(sys, "argv", ["mlb_rebuild_profiles.py"])
    assert mod.main() == 0 and calls == []
    monkeypatch.setattr(sys, "argv", ["mlb_rebuild_profiles.py", "--force"])
    assert mod.main() == 0 and len(calls) == 1
    monkeypatch.setenv("MLB_JOBS_ENABLED", "true")
    monkeypatch.setattr(sys, "argv", ["mlb_rebuild_profiles.py"])
    assert mod.main() == 0 and len(calls) == 2
