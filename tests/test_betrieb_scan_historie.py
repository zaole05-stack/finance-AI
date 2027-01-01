"""Tests: Der Scan im Lauf ergänzt die Insider-Historie (betrieb.py, Beschluss 14). Kein Netz."""

import sqlite3
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

from test_betrieb import HOUR, START, once
from test_betrieb_einstufung import (  # noqa: F401
    AFTER_A_BREAK,
    ALDX_FEED,
    ALDX_ISSUER,
    ALDX_OWNER,
    BREAK_END,
    BREAK_START,
    db,
    earlier_trades,
    reaching_feed,
)
from test_decision import T0
from test_insider import ALDX, CBK, FIXTURES, FeedClient, constructed_feed, filing

from finance_ai import betrieb
from finance_ai.core import insider_history
from finance_ai.core.insider_history import owner_trades
from finance_ai.core.models import ROUTINE, UNCLASSIFIED
from finance_ai.data import form4_history

CBK_OWNER = "0002087401"  # CFO kauft für ~11.000 USD: kein Signal
BOTH = reaching_feed(ALDX_FEED, (CBK, "0001981546", "Issuer", "2026-11-24T08:20:00-05:00"))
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

    scan_with_history(conn, reaching_feed(ALDX_FEED))(START, T0)  # Kauf im November 2026

    assert classify(ALDX_OWNER, ALDX_ISSUER, january) == ROUTINE


DECEMBER = "0001193125-25-999001"
JANUARY = "0001193125-26-000002"


def variant(accession, accepted, trade_day):
    """Die echte ALDX-Meldung mit anderem Annahmezeitpunkt und Handelstag."""
    text = (FIXTURES / f"{ALDX}.txt").read_text(encoding="utf-8").replace(ALDX, accession)
    for old, new in (
        ("<ACCEPTANCE-DATETIME>20261124065832", f"<ACCEPTANCE-DATETIME>{accepted}"),
        ("<value>2026-11-20</value>", f"<value>{trade_day}</value>"),
    ):
        assert old in text
        text = text.replace(old, new)
    return text


class YearChangeClient:
    """Der CEO kauft am 30.12.2025 (gemeldet am 31.12. um 18 Uhr) und am 05.01.2026."""

    docs = {
        DECEMBER: variant(DECEMBER, "20251231180000", "2025-12-30"),
        JANUARY: variant(JANUARY, "20260105090000", "2026-01-05"),
    }

    def __init__(self, feed, indexes=None):
        self.pages = [feed]
        self.indexes = indexes or {}

    def get(self, url):
        name = url.rsplit("/", 1)[-1]
        if "getcurrent" in url:
            return self.pages.pop(0) if self.pages else None
        if name.endswith(".idx"):
            return self.indexes.get(name)
        return self.docs[name.removesuffix(".txt")]


IN_JANUARY = (JANUARY, ALDX_ISSUER, "Issuer", "2026-01-05T09:00:00-05:00")
IN_DECEMBER = (DECEMBER, ALDX_ISSUER, "Issuer", "2025-12-31T18:00:00-05:00")
BEFORE_THE_SCAN = ("0001193125-25-999000", ALDX_ISSUER, "Issuer", "2025-12-31T16:00:00-05:00")
OTHER_FORM = "0001193125-26-000001"
ON_FRIDAY = (OTHER_FORM, ALDX_ISSUER, "Issuer", "2026-01-02T20:00:00-05:00")


def with_other_form(feed: str, accession: str) -> str:
    """Der Feed zeigt auch andere Formulare (424B2). Sie zählen für seine Reichweite, sonst nicht."""
    old = f'term="4"/>\n<id>urn:tag:sec.gov,2008:accession-number={accession}</id>'
    assert old in feed
    return feed.replace(old, old.replace('term="4"', 'term="424B2"'))


# Letzter gelungener Scan am 31.12. um 17 Uhr New York, der nächste erst am 05.01. um 10 Uhr.
BEFORE_NEW_YEAR = datetime(2025, 12, 31, 17, tzinfo=NEW_YORK)
AFTER_NEW_YEAR = datetime(2026, 1, 5, 10, tzinfo=NEW_YORK)


def tags_after_the_break(conn, client):
    earlier_trades(conn, (12, 12))  # Käufe im Dezember 2023 und 2024
    scan = betrieb.edgar_scan(
        client, betrieb.history_classifier(conn), betrieb.history_recorder(conn)
    )
    return {s.id.split(":")[1]: s.tags for s in scan(BEFORE_NEW_YEAR, AFTER_NEW_YEAR)}


def test_january_signal_knows_the_december_filing_of_the_same_scan(db):
    """Der Feed liefert die neueste Meldung zuerst. Der Tag darf davon nicht abhängen."""
    conn, _, _ = db

    feed = constructed_feed(IN_JANUARY, IN_DECEMBER, BEFORE_THE_SCAN)

    tags = tags_after_the_break(conn, YearChangeClient(feed))

    assert tags[JANUARY] == {ROUTINE}


def test_january_signal_knows_the_december_filing_from_the_daily_index(db):
    """Nach einer langen Pause reicht der Feed nur bis Freitagabend, der Tagesindex bis Dezember."""
    conn, _, _ = db
    index = f"4   Brady Todd C   {int(ALDX_OWNER)}   20251231   edgar/data/{int(ALDX_OWNER)}/{DECEMBER}.txt\n"
    feed = with_other_form(constructed_feed(IN_JANUARY, ON_FRIDAY), OTHER_FORM)
    client = YearChangeClient(feed, {"form.20251231.idx": index})

    tags = tags_after_the_break(conn, client)

    assert tags[JANUARY] == {ROUTINE}


def test_repeated_scan_does_not_duplicate_the_history(db):
    conn, _, _ = db

    scan_with_history(conn, BOTH)(START, T0)
    scan_with_history(conn, BOTH)(START, T0)

    assert conn.execute("SELECT COUNT(*) FROM insider_trades").fetchone()[0] == 2


def test_scan_without_recorder_leaves_the_history_alone(db):
    conn, _, _ = db

    betrieb.edgar_scan(FeedClient(BOTH), betrieb.history_classifier(conn))(START, T0)

    assert conn.execute("SELECT COUNT(*) FROM insider_trades").fetchone()[0] == 0


def test_gap_days_are_recorded_too(db):
    """Die ALDX-Meldung steht nur im Tagesindex vom Dienstag, nicht im Feed."""
    conn, _, _ = db
    client = FeedClient(constructed_feed(AFTER_A_BREAK))

    betrieb.edgar_scan(client, on_filing=betrieb.history_recorder(conn))(BREAK_START, BREAK_END)

    assert [t.accession for t in owner_trades(conn, ALDX_OWNER, BREAK_END)] == [ALDX]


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

    signals = scan_with_history(conn, reaching_feed(ALDX_FEED))(START, T0)

    assert [s.ticker for s in signals] == ["ALDX"]
    assert conn.execute("SELECT COUNT(*) FROM insider_trades").fetchone()[0] == 0
    assert ALDX in caplog.text and "nicht in die Insider-Historie" in caplog.text


def test_cli_run_records_into_its_database(db, tmp_path, monkeypatch):
    conn, run, backups = db
    conn.close()
    seen = {}

    def fake_edgar_scan(client, classify=None, on_filing=None, test_start=None):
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


def test_cli_waits_a_minute_for_a_locked_database(db, tmp_path, monkeypatch):
    """Mit den 5 Sekunden von sqlite3 fehlten nach einer Sperre Protokoll und Lebenszeichen."""
    conn, run, backups = db
    conn.close()
    seen = []

    def fake_run(conn, *args):
        seen.append(conn.execute("PRAGMA busy_timeout").fetchone()[0])
        return 0

    monkeypatch.setattr(betrieb, "_run", fake_run)

    betrieb.main(["--db", str(tmp_path / "finance_ai.sqlite"), "--backup-dir", str(backups),
                  "lauf", "--testlauf", run.id])

    assert seen == [60_000]
