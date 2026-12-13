"""Tests: Der Scan im Lauf ergänzt die Insider-Historie (betrieb.py, Beschluss 14). Kein Netz."""

import sqlite3
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

from test_betrieb import HOUR, START, once
from test_betrieb_einstufung import ALDX_FEED, ALDX_ISSUER, ALDX_OWNER, db, earlier_trades  # noqa: F401
from test_decision import T0
from test_insider import ALDX, CBK, FeedClient, constructed_feed, filing

from finance_ai import betrieb
from finance_ai.core import insider_history
from finance_ai.core.insider_history import owner_trades
from finance_ai.core.models import ROUTINE, UNCLASSIFIED
from finance_ai.data import form4_history
from finance_ai.experts import insider

CBK_OWNER = "0002087401"  # CFO kauft für ~11.000 USD: kein Signal
BOTH = constructed_feed(ALDX_FEED, (CBK, "0001981546", "Issuer", "2026-11-24T08:20:00-05:00"))
NEW_YORK = timezone(timedelta(hours=-5))


def scan_with_history(conn, *pages):
    return betrieb.edgar_scan(
        FeedClient(*pages), betrieb.history_classifier(conn), betrieb.history_recorder(conn)
    )


def test_scan_adds_the_trades_it_sees_to_the_history(db):
    conn, _, _ = db

    scan_with_history(conn, BOTH)(START, T0)

    aldx = owner_trades(conn, ALDX_OWNER, T0)
    assert [(t.accession, t.line, t.code, t.trade_date) for t in aldx] == [
        (ALDX, 0, "P", date(2026, 11, 20))
    ]
    assert aldx[0].filed_at == datetime(2026, 11, 24, 6, 58, 32, tzinfo=NEW_YORK)
    # Auch die Meldung ohne Signal: Die Historie braucht jeden Kauf, nicht nur große.
    # Angenommen wurde sie erst um 16:19 Uhr New York, also nach T0.
    assert [t.accession for t in owner_trades(conn, CBK_OWNER, T0 + timedelta(days=1))] == [CBK]


def test_next_year_classifies_with_what_the_scan_saw_this_year(db):
    """Der Fall am Jahreswechsel: Ohne den Kauf aus dem Scan fehlt 2026 in der Historie."""
    conn, _, _ = db
    earlier_trades(conn, (11, 11, 11))  # November 2023, 2024 und 2025
    classify = betrieb.history_classifier(conn)
    january = datetime(2027, 1, 5, 10, tzinfo=NEW_YORK)
    assert classify(ALDX_OWNER, ALDX_ISSUER, january) == UNCLASSIFIED

    scan_with_history(conn, constructed_feed(ALDX_FEED))(START, T0)  # Kauf im November 2026

    assert classify(ALDX_OWNER, ALDX_ISSUER, january) == ROUTINE


def test_trades_of_the_running_year_do_not_change_its_classification(db):
    """Stand bleibt der 01.01.: Der Scan vom November ändert keine Einstufung im Dezember."""
    conn, _, _ = db
    earlier_trades(conn, (1, 5, 9))
    classify = betrieb.history_classifier(conn)
    december = datetime(2026, 12, 15, 10, tzinfo=NEW_YORK)
    before = classify(ALDX_OWNER, ALDX_ISSUER, december)

    scan_with_history(conn, constructed_feed(ALDX_FEED))(START, T0)

    assert classify(ALDX_OWNER, ALDX_ISSUER, december) == before


def test_repeated_scan_does_not_duplicate_the_history(db):
    conn, _, _ = db

    scan_with_history(conn, BOTH)(START, T0)
    scan_with_history(conn, BOTH)(START, T0)

    assert conn.execute("SELECT COUNT(*) FROM insider_trades").fetchone()[0] == 2


def test_scan_without_recorder_leaves_the_history_alone(db):
    conn, _, _ = db

    betrieb.edgar_scan(FeedClient(BOTH), betrieb.history_classifier(conn))(START, T0)

    assert conn.execute("SELECT COUNT(*) FROM insider_trades").fetchone()[0] == 0


def test_gap_days_are_recorded_too(db, monkeypatch):
    conn, _, _ = db
    seen = []
    monkeypatch.setattr(insider, "scan_recent", lambda client, since, **_: [])
    monkeypatch.setattr(insider, "scan_day",
                        lambda client, day, on_filing, **_: seen.append(on_filing) or [])
    record = betrieb.history_recorder(conn)

    betrieb.edgar_scan(None, on_filing=record)(T0 - timedelta(days=2), T0)

    assert seen == [record, record]


def test_history_that_cannot_be_written_is_a_scan_error_and_the_next_run_catches_up(
    db, monkeypatch
):
    """Sonst gälte der Zeitraum als gescannt, und die Trades fehlten der Historie für immer."""
    conn, run, backups = db

    def locked(conn, trades):
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as broken:
        broken.setattr(insider_history, "save_trades", locked)
        failed = once(conn, run, backups, scan_with_history(conn, BOTH))

    assert "Scan: " in failed.error and "locked" in failed.error
    assert failed.scan_until is None and failed.new_signals == 0

    again = once(conn, run, backups, scan_with_history(conn, BOTH), at=T0 + HOUR)

    assert again.scan_since == START and again.new_signals == 1
    assert [t.accession for t in owner_trades(conn, ALDX_OWNER, T0 + HOUR)] == [ALDX]


def test_recorder_reports_what_it_left_out(db, caplog):
    conn, _, _ = db
    source = filing(ALDX)
    late = replace(source, accepted_at=source.accepted_at - timedelta(days=30))

    betrieb.history_recorder(conn)(late)  # Handelsdatum nach der Annahme: unmöglich

    assert conn.execute("SELECT COUNT(*) FROM insider_trades").fetchone()[0] == 0
    assert ALDX in caplog.text and "ausgelassen" in caplog.text


def test_filing_the_history_cannot_read_still_gives_its_signal(db, monkeypatch, caplog):
    """Eine fehlende Zeile der Historie wiegt weniger als ein verlorenes Signal."""
    conn, _, _ = db

    def unreadable(filing):
        raise ValueError("Handelsdatum liegt nach der Meldung")

    monkeypatch.setattr(form4_history, "filing_trades", unreadable)

    signals = scan_with_history(conn, constructed_feed(ALDX_FEED))(START, T0)

    assert [s.ticker for s in signals] == ["ALDX"]
    assert conn.execute("SELECT COUNT(*) FROM insider_trades").fetchone()[0] == 0
    assert ALDX in caplog.text and "nicht in die Insider-Historie" in caplog.text


def test_cli_run_records_into_its_database(db, tmp_path, monkeypatch):
    conn, run, backups = db
    conn.close()
    seen = {}

    def fake_edgar_scan(client, classify=None, on_filing=None):
        seen["on_filing"] = on_filing
        return lambda since, now: []

    def fake_run_once(conn, run, scan, prices, market_cap, backup_dir):
        seen["on_filing"](filing(ALDX))
        return betrieb.OperationRun(
            test_run=run.id, started_at=T0, finished_at=T0, scan_since=START, scan_until=T0,
            new_signals=0, orders=0, missing_prices=(), backup=None, error=None,
        )

    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.org")
    monkeypatch.setattr(betrieb, "edgar_scan", fake_edgar_scan)
    monkeypatch.setattr(betrieb, "run_once", fake_run_once)
    path = tmp_path / "finance_ai.sqlite"

    betrieb.main(["--db", str(path), "--backup-dir", str(backups), "lauf", "--testlauf", run.id])

    check = sqlite3.connect(path)
    assert check.execute("SELECT accession FROM insider_trades").fetchall() == [(ALDX,)]
    check.close()
