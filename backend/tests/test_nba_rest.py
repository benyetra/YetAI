from datetime import date

from app.services.etl.nba._rest import days_rest, rest_state


def test_days_rest():
    assert days_rest(date(2026, 11, 10), date(2026, 11, 9)) == 1
    assert days_rest(date(2026, 11, 10), date(2026, 11, 7)) == 3
    assert days_rest(date(2026, 11, 10), None) is None


def test_rest_state():
    assert rest_state(1) == "b2b"
    assert rest_state(2) == "rested"
    assert rest_state(0) == "rested"
    assert rest_state(None) == "rested"
