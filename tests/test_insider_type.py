"""Tests für die Einstufung nach Cohen/Malloy/Pomorski (docs/plans/2026-12-06-insider-typ.md, Aufgabe 3)."""

from datetime import date

from finance_ai.latency.insider_history import HistoryTrade, quarters, save_quarter
from finance_ai.latency.insider_type import (
    InsiderType,
    classify_insider,
    history_complete,
    sighting_type,
)
from finance_ai.latency.sightings import connect

Y = 2026


def db(*trades: tuple, loaded=("2023q1", "2025q4")):
    """Trades als (Jahr, Monat) oder (trans_date, filing_date, owner, issuer)."""
    conn = connect()
    rows = []
    for t in trades:
        if len(t) == 2:
            day = date(t[0], t[1], 15)
            rows.append(HistoryTrade("222", "111", day, day, "P"))
        else:
            rows.append(HistoryTrade(t[2], t[3], t[0], t[1], "S"))
    save_quarter(conn, "2023q1", rows)
    if loaded:
        for q in quarters(*loaded):
            save_quarter(conn, q, [])
    return conn


def test_history_complete():
    assert history_complete(db(), Y)
    assert not history_complete(db(loaded=("2023q1", "2025q3")), Y)
    conn = connect()  # 2023q1 fehlt
    for q in quarters("2023q2", "2025q4"):
        save_quarter(conn, q, [])
    assert not history_complete(conn, Y)


def test_routine_same_month_three_years():
    conn = db((2023, 3), (2024, 3), (2025, 3), (2025, 8))
    assert classify_insider(conn, "222", "111", Y) is InsiderType.ROUTINE


def test_opportunistic_no_common_month():
    conn = db((2023, 3), (2024, 6), (2025, 5))
    assert classify_insider(conn, "222", "111", Y) is InsiderType.OPPORTUNISTISCH


def test_two_of_three_years_is_not_routine():
    conn = db((2023, 3), (2024, 3), (2025, 7))
    assert classify_insider(conn, "222", "111", Y) is InsiderType.OPPORTUNISTISCH


def test_missing_year_no_history():
    conn = db((2023, 3), (2025, 3))
    assert classify_insider(conn, "222", "111", Y) is InsiderType.OHNE_HISTORIE


def test_older_years_do_not_count():
    conn = db((2022, 3), (2023, 3), (2024, 3))
    assert classify_insider(conn, "222", "111", Y) is InsiderType.OHNE_HISTORIE


def test_late_filing_ignored():
    conn = db((2023, 3), (2024, 3), (date(2025, 12, 30), date(2026, 1, 2), "222", "111"))
    assert classify_insider(conn, "222", "111", Y) is InsiderType.OHNE_HISTORIE


def test_other_issuer_does_not_count():
    conn = db((2023, 3), (2025, 3), (date(2024, 3, 1), date(2024, 3, 3), "222", "999"))
    assert classify_insider(conn, "222", "111", Y) is InsiderType.OHNE_HISTORIE


def test_missing_quarter():
    conn = db((2023, 3), (2024, 3), (2025, 3), loaded=("2023q1", "2025q3"))
    assert classify_insider(conn, "222", "111", Y) is InsiderType.DATEN_FEHLEN


def _owners(conn, accession, *pairs, error=None):
    conn.executemany("INSERT INTO sighting_owners VALUES (?, ?, ?)",
                     [(accession, o, i) for o, i in pairs])
    conn.execute("INSERT INTO owner_lookups VALUES (?, ?)", (accession, error))


def test_sighting_any_opportunistic_wins():
    conn = db((2023, 3), (2024, 3), (2025, 3),
              *[(date(y, m, 1), date(y, m, 2), "333", "111") for y, m in ((2023, 1), (2024, 2), (2025, 4))])
    _owners(conn, "a", ("222", "111"), ("333", "111"))
    assert sighting_type(conn, "a", Y) is InsiderType.OPPORTUNISTISCH


def test_sighting_routine_over_no_history():
    conn = db((2023, 3), (2024, 3), (2025, 3))
    _owners(conn, "a", ("222", "111"), ("444", "111"))
    assert sighting_type(conn, "a", Y) is InsiderType.ROUTINE


def test_sighting_missing_data_over_no_history():
    conn = db((2023, 3), (2024, 3), (2025, 3), loaded=("2023q1", "2025q3"))
    _owners(conn, "a", ("444", "111"))
    assert sighting_type(conn, "a", Y) is InsiderType.DATEN_FEHLEN


def test_sighting_without_lookup_is_none():
    conn = db()
    assert sighting_type(conn, "a", Y) is None
    _owners(conn, "b", error="Abruf fehlgeschlagen: x")
    assert sighting_type(conn, "b", Y) is None


def test_sighting_lookup_without_insiders_no_history():
    conn = db()
    _owners(conn, "a")
    assert sighting_type(conn, "a", Y) is InsiderType.OHNE_HISTORIE
