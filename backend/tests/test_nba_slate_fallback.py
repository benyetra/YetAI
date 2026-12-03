"""ESPN refusing the worker (403) must not empty the NBA slate: fall back to the Odds API."""

from datetime import date
from unittest.mock import MagicMock, patch

import pytest
import requests

from app.services.etl.nba import _espn
from app.services.etl.nba import _slate_fallback as fb

TODAY = date(2026, 12, 3)
MIA, WAS, LAC, POR = 1610612748, 1610612764, 1610612746, 1610612757


def _forbidden(*_a, **_k):
    resp = MagicMock()
    resp.raise_for_status.side_effect = requests.HTTPError(
        "403 Client Error: Forbidden"
    )
    return resp


def test_scoreboard_sends_browser_headers():
    resp = MagicMock()
    resp.json.return_value = {"events": []}
    with patch.object(_espn.requests, "get", return_value=resp) as get:
        assert _espn.fetch_games_for_date(TODAY) == []
    assert "Mozilla" in get.call_args.kwargs["headers"]["User-Agent"]


def test_403_falls_back_to_odds_api_games():
    games = [fb._game(MIA, WAS)]
    with (
        patch.object(_espn.requests, "get", side_effect=_forbidden),
        patch.object(
            fb, "fallback_games_for_date", return_value=(games, "pred_nba_game_lines")
        ) as fall,
    ):
        assert _espn.fetch_games_for_date(TODAY) == games
    fall.assert_called_once_with(TODAY)


def test_403_with_no_fallback_games_still_raises():
    with (
        patch.object(_espn.requests, "get", side_effect=_forbidden),
        patch.object(fb, "fallback_games_for_date", return_value=([], "none")),
        pytest.raises(requests.HTTPError),
    ):
        _espn.fetch_games_for_date(TODAY)


def test_live_scoreboard_request_never_falls_back():
    with (
        patch.object(_espn.requests, "get", side_effect=_forbidden),
        patch.object(fb, "fallback_games_for_date") as fall,
        pytest.raises(requests.HTTPError),
    ):
        _espn.fetch_games_for_date(None)
    fall.assert_not_called()


def test_odds_events_filtered_to_the_eastern_date_and_names_mapped():
    events = [
        # 7:30 PM ET on Dec 3 (00:30 UTC Dec 4) is still Dec 3's slate.
        {
            "commence_time": "2026-12-04T00:30:00Z",
            "home_team": "Miami Heat",
            "away_team": "Washington Wizards",
        },
        {
            "commence_time": "2026-12-04T03:00:00Z",
            "home_team": "Portland Trail Blazers",
            "away_team": "LA Clippers",
        },
        {
            "commence_time": "2026-12-05T00:00:00Z",
            "home_team": "Boston Celtics",
            "away_team": "Atlanta Hawks",
        },
        {
            "commence_time": "2026-12-04T01:00:00Z",
            "home_team": "Unknown FC",
            "away_team": "Miami Heat",
        },
        {
            "commence_time": "2026-12-04T00:30:00Z",
            "home_team": "Miami Heat",
            "away_team": "Washington Wizards",
        },
    ]
    games = fb.games_from_odds_events(TODAY, events=events)
    assert [(g["home_team_id"], g["away_team_id"]) for g in games] == [
        (MIA, WAS),
        (POR, LAC),
    ]
    assert games[1]["away_team_name"] == "Los Angeles Clippers"


def test_stored_lines_preferred_over_events():
    with (
        patch.object(fb, "games_from_stored_lines", return_value=[fb._game(MIA, WAS)]),
        patch.object(fb, "games_from_odds_events") as ev,
    ):
        games, source = fb.fallback_games_for_date(TODAY)
    assert source == "pred_nba_game_lines" and len(games) == 1
    ev.assert_not_called()


def test_events_used_when_no_stored_lines_and_db_errors_are_survived():
    with (
        patch.object(
            fb, "games_from_stored_lines", side_effect=RuntimeError("db down")
        ),
        patch.object(fb, "games_from_odds_events", return_value=[fb._game(POR, LAC)]),
    ):
        games, source = fb.fallback_games_for_date(TODAY)
    assert source == "odds_api_events" and games[0]["home_team_id"] == POR
