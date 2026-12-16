"""The audit's last-10 baseline follows the serving rule and the report prints it."""

import importlib.util
from datetime import date, timedelta
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "nba_props_audit",
    Path(__file__).resolve().parents[1] / "scripts/nba_props_audit.py",
)
audit = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(audit)

TODAY = date(2026, 11, 13)  # season opener 2026-10-20
CUR = date(2026, 11, 1)
OLD = date(2026, 3, 1)


def _rows(pid, values, start):
    return [(pid, start + timedelta(days=i), v) for i, v in enumerate(values)]


def test_uses_current_season_when_five_games():
    h = audit.History(_rows(1, [9] * 5, OLD) + _rows(1, [1, 2, 3, 4, 5], CUR))
    assert h.last10(1, TODAY) == 3.0


def test_falls_back_across_seasons_and_caps_at_ten():
    h = audit.History(_rows(1, [10] * 12, OLD) + _rows(1, [0, 0, 0], CUR))
    # last ten games before TODAY: 3 current zeros + 7 old tens
    assert h.last10(1, TODAY) == pytest.approx(70 / 10)


def test_ignores_games_on_or_after_the_date_and_needs_five():
    h = audit.History(_rows(1, [4, 4, 4, 4], CUR) + [(1, TODAY, 40)])
    assert h.last10(1, TODAY) is None
    h = audit.History(_rows(1, [4, 4, 4, 4, 4], CUR) + [(1, TODAY, 40)])
    assert h.last10(1, TODAY) == 4.0


def test_skips_null_values_and_unknown_players():
    h = audit.History([(1, CUR, None)] + _rows(1, [2] * 5, CUR + timedelta(days=1)))
    assert h.last10(1, TODAY) == 2.0
    assert h.last10(99, TODAY) is None


def test_l10_report_prints_comparison(capsys):
    data = [
        audit.Graded(
            proj=20.0 + i % 3,
            line=19.5,
            actual=18.0 + i % 7,
            date=TODAY,
            player_id=i,
            l10=19.0 + i % 2,
        )
        for i in range(60)
    ]
    audit.l10_report(data)
    out = capsys.readouterr().out
    assert "last-10 baseline on 60 lined rows" in out
    assert "l10 |edge|>=0.0" in out


def test_l10_report_skips_when_too_few(capsys):
    audit.l10_report([])
    assert "skipped" in capsys.readouterr().out
