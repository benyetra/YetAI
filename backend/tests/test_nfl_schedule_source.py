"""Resilient schedule loader: library first, nflverse release second, no network in tests."""

import io
import sys
import types
from pathlib import Path

import pandas as pd
import pytest

from app.services.etl.nfl import schedule_source as ss

SAMPLE = pd.read_csv(Path(__file__).parent / "fixtures" / "nfl_schedules_sample.csv")
# Columns the seven callers + recv_yds_usage read from import_schedules.
CALLER_COLUMNS = {
    "season", "week", "game_type", "gameday", "gametime", "home_team",
    "away_team", "home_score", "away_score", "stadium", "total_line", "spread_line",
}  # fmt: skip


def _fake_lib(monkeypatch, fn):
    mod = types.ModuleType("nfl_data_py")
    mod.import_schedules = fn
    monkeypatch.setitem(sys.modules, "nfl_data_py", mod)


def _release_bytes():
    other = SAMPLE.assign(season=2024)  # a season nobody asked for
    buf = io.BytesIO()
    pd.concat([SAMPLE, other]).to_parquet(buf)
    return buf.getvalue()


def test_library_result_returned_as_is_and_no_release_fetch(monkeypatch):
    _fake_lib(monkeypatch, lambda years: SAMPLE)
    monkeypatch.setattr(ss, "_fetch_release_bytes", lambda t: pytest.fail("network"))
    assert ss.load_schedules([2025]) is SAMPLE


def test_release_fallback_column_parity_and_season_filter(monkeypatch):
    def down(_):
        raise OSError("404")

    _fake_lib(monkeypatch, down)
    monkeypatch.setattr(ss, "_fetch_release_bytes", lambda t: _release_bytes())
    got = ss.load_schedules([2025])
    assert CALLER_COLUMNS <= set(got.columns)
    assert set(got.columns) == set(SAMPLE.columns)
    assert set(got["season"]) == {2025} and len(got) == len(SAMPLE)


def test_both_sources_down_returns_none_and_or_raise_raises(monkeypatch):
    def down(_):
        raise OSError("404")

    _fake_lib(monkeypatch, down)
    monkeypatch.setattr(ss, "_fetch_release_bytes", lambda t: down(t))
    assert ss.load_schedules([2025]) is None
    with pytest.raises(RuntimeError):
        ss.load_schedules_or_raise([2025])


def test_library_hang_times_out_then_falls_back(monkeypatch):
    import time

    _fake_lib(monkeypatch, lambda years: time.sleep(2))
    monkeypatch.setattr(ss, "_fetch_release_bytes", lambda t: _release_bytes())
    assert len(ss.load_schedules([2025], timeout=0.1)) == len(SAMPLE)
