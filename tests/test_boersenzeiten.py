"""Tests für den Handelskalender der NYSE."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from finance_ai.boersenzeiten import boerse_offen, ist_handelstag, kaufschluss, kalender_bis

NY = ZoneInfo("America/New_York")


def ny(*args):
    return datetime(*args, tzinfo=NY)


@pytest.mark.parametrize("when, offen", [
    (ny(2027, 1, 4, 9, 34), False),   # Eröffnung abwarten
    (ny(2027, 1, 4, 9, 35), True),
    (ny(2027, 1, 4, 15, 54), True),
    (ny(2027, 1, 4, 15, 55), False),  # kurz vor Schluss nichts mehr senden
    (ny(2027, 1, 2, 11), False),      # Samstag
    (ny(2027, 1, 1, 11), False),      # Neujahr
    (ny(2027, 12, 24, 11), False),    # Weihnachten, nachgeholt am Freitag davor
    (ny(2027, 11, 26, 12, 54), True),
    (ny(2027, 11, 26, 12, 56), False),  # verkürzter Tag, Schluss um 13 Uhr
    (ny(2029, 3, 1, 11), False),      # Jahr ohne Kalender gilt als geschlossen
])
def test_market_hours(when, offen):
    assert boerse_offen(when) is offen


def test_time_must_have_a_zone():
    with pytest.raises(ValueError):
        boerse_offen(datetime(2027, 1, 4, 11))


def test_unknown_year_is_not_a_trading_day():
    assert not ist_handelstag(date(2029, 3, 1))
    assert kalender_bis() == date(2028, 12, 31)


@pytest.mark.parametrize("created, schluss", [
    (ny(2027, 1, 4, 8), ny(2027, 1, 4, 16)),     # vor der Eröffnung: heute
    (ny(2027, 1, 4, 11), ny(2027, 1, 5, 16)),    # während der Sitzung: noch der nächste Tag
    (ny(2026, 12, 31, 18), ny(2027, 1, 4, 16)),  # über Neujahr und Wochenende
    (ny(2027, 11, 24, 18), ny(2027, 11, 26, 13)),  # über Thanksgiving, verkürzter Tag
])
def test_buy_is_valid_until_the_next_full_session_ends(created, schluss):
    assert kaufschluss(created) == schluss


def test_buy_has_no_deadline_without_a_calendar():
    assert kaufschluss(ny(2028, 12, 30, 12)) is None
