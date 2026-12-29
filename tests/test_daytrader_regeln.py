from datetime import UTC, date, datetime, timedelta

import pytest
from daytrader_welt import T0, sichtung

from finance_ai.daytrader.regeln import kaufgrund, tag

ET = lambda h, m, s=0: datetime(2027, 1, 6, h + 5, m, s, tzinfo=UTC)  # Winterzeit


def test_kauf_wenn_alles_passt():
    assert kaufgrund(sichtung(), T0 + timedelta(seconds=5), []) is None


@pytest.mark.parametrize("aenderung, sekunden, gekauft, grund", [
    ({"passes_rules": False}, 5, [], "kein_signal"),
    ({"ticker": None}, 5, [], "kein_ticker"),
    ({"ticker": "AB C"}, 5, [], "kein_ticker"),
    ({"accepted_at": None}, 5, [], "nicht_frisch"),
    ({"accepted_at": T0 - timedelta(seconds=121)}, 5, [], "nicht_frisch"),
    ({}, 31, [], "nicht_frisch"),
    ({}, 5, ["ABC"], "schon_gekauft"),
    ({}, 5, [f"T{i}" for i in range(10)], "tageslimit"),
])
def test_grund(aenderung, sekunden, gekauft, grund):
    assert kaufgrund(sichtung(**aenderung), T0 + timedelta(seconds=sekunden), gekauft) == grund


def test_grenzen_gelten_einschliesslich():
    s = sichtung(accepted_at=T0 - timedelta(seconds=120))
    assert kaufgrund(s, T0 + timedelta(seconds=30), []) is None


@pytest.mark.parametrize("jetzt, erwartet", [
    (ET(9, 34, 59), "handelsfenster"), (ET(9, 35), None),
    (ET(15, 15), None), (ET(15, 15, 1), "handelsfenster"),
])
def test_handelsfenster(jetzt, erwartet):
    s = sichtung(seen_at=jetzt, accepted_at=jetzt - timedelta(seconds=10))
    assert kaufgrund(s, jetzt, []) == erwartet


def test_verkuerzter_handelstag():  # 26.11.2027, Schluss 13:00 ET
    spaet = datetime(2027, 11, 26, 17, 15, 1, tzinfo=UTC)
    s = sichtung(seen_at=spaet, accepted_at=spaet)
    assert kaufgrund(s, spaet, []) == "handelsfenster"
    frueh = spaet - timedelta(seconds=1)
    assert kaufgrund(sichtung(seen_at=frueh, accepted_at=frueh), frueh, []) is None


def test_ticker_mit_punkt_ist_erlaubt():
    assert kaufgrund(sichtung(ticker="BRK.B"), T0, []) is None


def test_tag_ist_das_datum_in_new_york():
    assert tag(datetime(2027, 1, 7, 3, 0, tzinfo=UTC)) == date(2027, 1, 6)
