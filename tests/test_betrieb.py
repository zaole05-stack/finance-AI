"""Tests für den Einstiegsbefehl (betrieb.py). Kein Netz: Scan und Kurse sind ausgedacht."""

from datetime import timedelta
from decimal import Decimal as D

import pytest
from test_decision import RULES, T0, sig
from test_sec_insider_history import quarter_zip

from finance_ai import betrieb
from finance_ai.core import storage
from datetime import date

from finance_ai.core.insider_history import loaded_quarters, mark_day_loaded, mark_quarter_loaded
from finance_ai.core.settings import Settings, save_settings
from finance_ai.core.testrun import create_test_run, default_portfolios, get_test_run
from finance_ai.decision.agent import DecisionRules, MarketCapUnavailable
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


def test_no_decision_when_even_the_benchmark_has_no_prices(db):
    """yfinance meldet eine Störung oft als leere Antwort statt als Fehler."""
    conn, run, backups = db

    result = once(conn, run, backups, lambda s, n: [sig("AAA")], fetch=lambda t, s, e: [])

    assert "Keine Entscheidung" in result.error
    assert run.settings.benchmark_ticker in result.error
    portfolio = run.portfolio(run.portfolios[0])
    assert storage.list_decisions(conn, portfolio) == []
    assert storage.pending_signals(conn, portfolio, T0)


def test_signal_without_a_price_waits_for_the_next_run(db):
    """Ein einzelner Ticker ohne Kurse ist keine Ablehnung und kein Fehler des Laufs."""
    conn, run, backups = db
    portfolio = run.portfolio(run.portfolios[0])

    def without_aaa(ticker, start, end):
        return [] if ticker == "AAA" else fetcher(ticker, start, end)

    first = once(conn, run, backups, lambda s, n: [sig("AAA")], fetch=without_aaa)

    assert first.ok and first.orders == 0 and first.missing_prices == ("AAA",)
    assert [s.ticker for s in storage.pending_signals(conn, portfolio, T0)] == ["AAA"]

    second = once(conn, run, backups, lambda s, n: [], at=T0 + HOUR)

    assert second.ok and second.orders >= 1
    assert storage.pending_signals(conn, portfolio, T0 + HOUR) == []


def test_failed_market_cap_lookup_is_logged_and_the_signal_stays_open(db):
    conn, _, backups = db
    run = create_test_run(
        conn, "mit-grenze", "Insider", "a", START, Settings(rules=DecisionRules(max_positions=2)),
        default_portfolios([insider.EXPERT]), code_rules=code_rules(),
    )

    def down(ticker):
        raise MarketCapUnavailable("ConnectionError")

    prices = CachedPriceSource(conn, fetcher, clock=lambda: T0)
    result = betrieb.run_once(
        conn, run, lambda s, n: [sig("AAA")], prices, down, backups, clock=lambda: T0
    )

    assert result.error == "Börsenwert: Abruf gescheitert für AAA. Die Signale bleiben offen."
    assert result.orders == 0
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
    monkeypatch.setattr(insider, "scan_recent", lambda client, since, **_: [])
    monkeypatch.setattr(insider, "scan_day", lambda client, day, **_: days.append(day) or [])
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


def test_history_load_saves_published_quarters_and_names_the_others(tmp_path):
    conn = storage.connect()
    published = {"2026q3": quarter_zip(tmp_path)}

    def download(only):
        return {q: published[q] for q in only if q in published}

    result = betrieb.load_history(conn, "2026q3", "2026q4", download, T0)

    assert [(r.quarter, r.new) for r in result.loaded] == [("2026q3", 15)]
    assert result.unavailable == ["2026q4"]
    assert loaded_quarters(conn) == {"2026q3"}


def test_cli_loads_history_and_says_what_is_missing(tmp_path, capsys, monkeypatch):
    path = quarter_zip(tmp_path)
    monkeypatch.setattr(betrieb, "_sec_downloader", lambda raw_dir: lambda only: {"2026q3": path})
    base = ["--db", str(tmp_path / "finance_ai.sqlite"), "--backup-dir", str(tmp_path / "b")]

    code = betrieb.main([*base, "historie-laden", "--von", "2026q3", "--bis", "2026q3"],
                        clock=lambda: T0)

    out = capsys.readouterr().out
    assert code == 1  # die Vorjahre fehlen noch
    assert "2026q3: 15 neue Trades" in out
    assert f"{T0.year - 3}q1" in out and "fehlen" in out


def test_cli_reports_a_failed_download_without_traceback(tmp_path, monkeypatch):
    def failing(raw_dir):
        def download(only):
            raise RuntimeError("Übersichtsseite nicht erreichbar")
        return download

    monkeypatch.setattr(betrieb, "_sec_downloader", failing)
    base = ["--db", str(tmp_path / "finance_ai.sqlite"), "--backup-dir", str(tmp_path / "b")]

    with pytest.raises(SystemExit, match="nicht erreichbar"):
        betrieb.main([*base, "historie-laden"], clock=lambda: T0)


def test_cli_reports_a_damaged_download_without_traceback(tmp_path, monkeypatch):
    broken = tmp_path / "2026q3_form345.zip"
    broken.write_text("<html>Fehlerseite</html>", encoding="utf-8")
    monkeypatch.setattr(betrieb, "_sec_downloader", lambda raw_dir: lambda only: {"2026q3": broken})
    base = ["--db", str(tmp_path / "finance_ai.sqlite"), "--backup-dir", str(tmp_path / "b")]

    with pytest.raises(SystemExit, match="Historie nicht geladen.*gelöscht"):
        betrieb.main([*base, "historie-laden", "--von", "2026q3", "--bis", "2026q3"],
                     clock=lambda: T0)


def quarters(conn, *years):
    for year in years:
        for q in (1, 2, 3, 4):
            mark_quarter_loaded(conn, f"{year}q{q}", trades=1, at=START)


def test_scan_waits_while_the_history_has_gaps(db):
    """Sonst bekäme ein Signal für immer `unclassified` und Routinekäufe kämen durch."""
    conn, run, backups = db
    quarters(conn, 2023, 2025)  # 2024 fehlt
    seen = []

    def scan(since, now):
        seen.append(since)
        return [sig("AAA")]

    result = once(conn, run, backups, betrieb.history_checked(conn, run, scan))

    assert seen == [] and result.scan_until is None and result.new_signals == 0
    assert "Scan: Insider-Historie" in result.error
    assert "2024-01-01 bis 2024-12-31" in result.error and "historie-laden" in result.error


def test_scan_runs_when_the_history_is_complete(db):
    conn, run, backups = db
    quarters(conn, 2023, 2024, 2025)

    result = once(conn, run, backups, betrieb.history_checked(conn, run, lambda s, n: [sig("AAA")]))

    assert result.ok and result.new_signals == 1


def test_after_new_year_the_weeks_before_the_test_start_must_be_loaded(db):
    """Testlauf beginnt am 24.11.2026; 2026q4 gibt es erst im Januar."""
    conn, run, backups = db
    quarters(conn, 2023, 2024, 2025)
    for q in (1, 2, 3):
        mark_quarter_loaded(conn, f"2026q{q}", trades=1, at=START)
    january = T0.replace(year=2027, month=1, day=4)
    check = betrieb.history_checked(conn, run, lambda s, n: [])

    gap = "2026-10-01 bis 2026-11-24.*nachladen"
    with pytest.raises(betrieb.IncompleteHistoryError, match=gap):
        check(START, january)

    day = date(2026, 10, 1)
    while day <= date(2026, 11, 24):
        mark_day_loaded(conn, day, filings=1, trades=1, at=START)
        day += timedelta(days=1)
    assert check(START, january) == []


def test_history_gaps_are_shown_as_ranges():
    days = [date(2026, 11, 24), date(2026, 11, 25), date(2026, 11, 27), date(2026, 11, 30)]

    assert betrieb.day_ranges(days) == "2026-11-24 bis 2026-11-25, 2026-11-27 bis 2026-11-30"
    assert betrieb.day_ranges([date(2026, 11, 24)]) == "2026-11-24"


def test_run_says_in_december_what_to_load_before_new_year(db):
    conn, run, _ = db
    quarters(conn, 2023, 2024, 2025)
    for q in (1, 2, 3):
        mark_quarter_loaded(conn, f"2026q{q}", trades=1, at=START)

    note = betrieb.next_year_gaps(conn, run, T0.replace(day=26))

    assert note.startswith("Vor dem 01.01.2027 nachladen")
    assert "2026-10-01 bis 2026-11-24" in note
    mark_quarter_loaded(conn, "2026q4", trades=1, at=START)
    assert betrieb.next_year_gaps(conn, run, T0.replace(day=26)) is None
