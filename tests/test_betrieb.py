"""Tests für den Einstiegsbefehl (betrieb.py). Kein Netz: Scan und Kurse sind ausgedacht."""

import sqlite3
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

import pytest
from test_decision import RULES, T0, sig
from test_insider import ALDX, FeedClient, constructed_feed

from finance_ai import betrieb
from finance_ai.core import storage
from finance_ai.core.insider_history import InsiderTrade, save_trades
from finance_ai.core.models import OPPORTUNISTIC, ROUTINE, UNCLASSIFIED
from finance_ai.core.settings import Settings, save_settings
from finance_ai.core.testrun import create_test_run, default_portfolios, get_test_run
from finance_ai.decision.regelwerk import code_rules
from finance_ai.experts import insider
from finance_ai.paper_trading.market_data import Bar, CachedPriceSource

START = T0 - timedelta(hours=2)
HOUR = timedelta(hours=1)


def fetcher(ticker, start, end):
    bars, t = [], start.replace(minute=0, second=0, microsecond=0)
    while t + HOUR <= end:
        bars.append(Bar(ticker, t, t + HOUR, D("10"), D("10")))
        t += HOUR
    return bars


@pytest.fixture
def db(tmp_path):
    conn = storage.connect(tmp_path / "finance_ai.sqlite")
    run = create_test_run(
        conn, "insider-91d", "Insider", "a", START, Settings(rules=RULES),
        default_portfolios([insider.EXPERT]), code_rules=code_rules(),
    )
    yield conn, run, tmp_path / "backups"
    conn.close()


def once(conn, run, backups, scan, at=T0, fetch=fetcher):
    prices = CachedPriceSource(conn, fetch, clock=lambda: at)
    return betrieb.run_once(conn, run, scan, prices, lambda _: None, backups, clock=lambda: at)


def test_run_scans_downloads_decides_and_logs(db):
    conn, run, backups = db
    calls = []

    def scan(since, now):
        calls.append((since, now))
        return [sig("AAA")]

    result = once(conn, run, backups, scan)

    assert calls == [(START, T0)]
    assert result.ok and result.new_signals == 1 and result.orders >= 1
    assert result.scan_until == T0 and result.backup is not None
    assert betrieb.list_operation_runs(conn, run.id) == [result]


def test_second_run_continues_scan_and_creates_nothing_twice(db):
    conn, run, backups = db
    seen = []

    def scan(since, now):
        seen.append(since)
        return [sig("AAA")]

    first = once(conn, run, backups, scan)
    orders = len(storage.list_orders(conn))
    second = once(conn, run, backups, scan, at=T0 + HOUR)

    assert seen == [START, T0]
    assert second.new_signals == 0 and second.orders == 0 and second.backup is None
    assert len(storage.list_orders(conn)) == orders == first.orders


def test_failed_scan_is_logged_and_retried_from_the_same_point(db):
    conn, run, backups = db
    seen = []

    def broken(since, now):
        seen.append(since)
        raise OSError("SEC nicht erreichbar")

    result = once(conn, run, backups, broken)
    once(conn, run, backups, broken, at=T0 + HOUR)

    assert not result.ok and "Scan: SEC nicht erreichbar" in result.error
    assert result.scan_until is None
    assert seen == [START, START]


def test_failed_price_download_skips_the_decision(db):
    conn, run, backups = db

    def offline(ticker, start, end):
        raise ConnectionError("Yahoo nicht erreichbar")

    result = once(conn, run, backups, lambda s, n: [sig("AAA")], fetch=offline)

    assert "Keine Entscheidung" in result.error
    assert storage.list_orders(conn) == []
    # Das Signal bleibt offen und wird im nächsten Lauf entschieden.
    assert storage.pending_signals(conn, run.portfolio(run.portfolios[0]), T0)


def test_changed_code_rules_are_an_error_in_the_log(db, monkeypatch):
    conn, run, backups = db
    monkeypatch.setattr(insider, "DEFAULT_MIN_VALUE", D("1"))
    result = once(conn, run, backups, lambda s, n: [sig("AAA")])
    assert "Entscheidung" in result.error and "Insider.Mindestbetrag" in result.error
    assert storage.list_orders(conn) == []


def test_tickers_cover_pending_signals_holdings_and_benchmark(db):
    conn, run, backups = db
    once(conn, run, backups, lambda s, n: [sig("AAA")])
    storage.save_signal(conn, sig("BBB", n=1))
    tickers = betrieb.tracked_tickers(conn, run, T0 + HOUR)
    assert {"AAA", "BBB", run.settings.benchmark_ticker} <= tickers


def test_edgar_scan_fills_gaps_with_daily_indexes(monkeypatch):
    days = []
    monkeypatch.setattr(insider, "scan_recent", lambda client, since, classify: [])
    monkeypatch.setattr(insider, "scan_day", lambda client, day, classify: days.append(day) or [])
    scan = betrieb.edgar_scan(client=None)

    scan(T0 - timedelta(hours=3), T0)
    assert days == []
    scan(T0 - timedelta(days=3), T0)
    assert days == [(T0 - timedelta(days=d)).date() for d in (3, 2, 1)]


def test_cli_creates_run_with_current_settings_and_shows_log(tmp_path, capsys):
    db = tmp_path / "finance_ai.sqlite"
    conn = storage.connect(db)
    save_settings(conn, Settings(rules=RULES))
    conn.close()
    base = ["--db", str(db), "--backup-dir", str(tmp_path / "b")]

    assert betrieb.main([*base, "testlauf-anlegen", "--id", "t1", "--name", "Test", "--owner", "a"],
                        clock=lambda: START) == 0
    assert "t1/main" in capsys.readouterr().out

    conn = storage.connect(db)
    run = get_test_run(conn, "t1")
    assert run.settings.rules == RULES and run.started_at == START
    conn.close()
    assert betrieb.main([*base, "protokoll", "--testlauf", "t1"]) == 0
    with pytest.raises(SystemExit, match="gibt es nicht"):
        betrieb.main([*base, "lauf", "--testlauf", "fehlt"])


# --- Einstufung im Lauf (docs/BEREICH-A.md, Beschluss 15) -------------------------------
#
# Echte Meldung vom 24.11.2026: Der CEO von Aldeyra (Owner-CIK 1579179, Emittent
# 1341235) kauft. Die Vorgeschichte in der Tabelle ist ausgedacht.

ALDX_OWNER, ALDX_ISSUER = "0001579179", "0001341235"
ALDX_FEED = (ALDX, ALDX_ISSUER, "Issuer", "2026-11-24T08:30:00-05:00")


def earlier_trades(conn, months):
    """Je ein Kauf des CEO in den Jahren 2023 bis 2025, im genannten Monat."""
    save_trades(conn, [
        InsiderTrade(
            accession=f"0000000000-{year % 100}-{month:06d}", line=0, owner_cik=ALDX_OWNER,
            issuer_cik=ALDX_ISSUER, ticker="ALDX", code="P", acquired=True, shares=D("100"),
            price=D("5"), trade_date=date(year, month, 10),
            filed_at=datetime(year, month, 12, 21, tzinfo=UTC),
        )
        for year, month in zip((2023, 2024, 2025), months, strict=False)
    ])


@pytest.mark.parametrize(
    ("months", "tag"),
    [((11, 11, 11), ROUTINE), ((1, 5, 9), OPPORTUNISTIC), ((11, 11), UNCLASSIFIED), ((), UNCLASSIFIED)],
)
def test_scan_tags_a_signal_with_the_trade_pattern_from_the_history(db, months, tag):
    conn, run, _ = db
    earlier_trades(conn, months)
    scan = betrieb.edgar_scan(
        FeedClient(constructed_feed(ALDX_FEED)), betrieb.history_classifier(conn)
    )

    storage.save_new_signals(conn, scan(START, T0))

    assert storage.get_signal(conn, f"insider:{ALDX}").tags == {tag}


def test_scan_without_classification_leaves_the_signal_untagged():
    scan = betrieb.edgar_scan(FeedClient(constructed_feed(ALDX_FEED)))

    assert [s.tags for s in scan(START, T0)] == [frozenset()]


def test_gap_days_are_classified_too(db, monkeypatch):
    conn, _, _ = db
    seen = []
    monkeypatch.setattr(insider, "scan_recent", lambda client, since, classify: [])
    monkeypatch.setattr(insider, "scan_day",
                        lambda client, day, classify: seen.append(classify) or [])
    classify = betrieb.history_classifier(conn)

    betrieb.edgar_scan(None, classify)(T0 - timedelta(days=2), T0)

    assert seen == [classify, classify]


def test_failed_classification_is_a_scan_error_and_the_scan_is_repeated(db):
    conn, run, backups = db

    def broken(owner_cik, issuer_cik, at):
        raise sqlite3.OperationalError("database is locked")

    result = once(conn, run, backups,
                  betrieb.edgar_scan(FeedClient(constructed_feed(ALDX_FEED)), broken))

    assert "Scan: " in result.error and ALDX in result.error and "locked" in result.error
    assert result.scan_until is None and result.new_signals == 0
    assert betrieb.scan_start(conn, run) == START
    assert storage.get_signal(conn, f"insider:{ALDX}") is None


def test_cli_run_classifies_with_the_history_of_its_database(db, tmp_path, monkeypatch):
    conn, run, backups = db
    earlier_trades(conn, (11, 11, 11))
    conn.close()
    seen = {}

    def fake_edgar_scan(client, classify=None):
        seen["classify"] = classify
        return lambda since, now: []

    def fake_run_once(conn, run, scan, prices, market_cap, backup_dir):
        seen["tag"] = seen["classify"](ALDX_OWNER, ALDX_ISSUER, T0)
        return betrieb.OperationRun(run.id, T0, T0, START, T0, 0, 0, (), None, None)

    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.org")
    monkeypatch.setattr(betrieb, "edgar_scan", fake_edgar_scan)
    monkeypatch.setattr(betrieb, "run_once", fake_run_once)

    betrieb.main(["--db", str(tmp_path / "finance_ai.sqlite"), "--backup-dir", str(backups),
                  "lauf", "--testlauf", run.id])

    assert seen["tag"] == ROUTINE
