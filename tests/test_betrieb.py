"""Tests für den Einstiegsbefehl (betrieb.py). Kein Netz: Scan und Kurse sind ausgedacht."""

import ast
import json
import os
import sqlite3
import subprocess
import sys
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest
from test_decision import RULES, T0, sig
from test_sec_insider_history import quarter_zip

from finance_ai import betrieb
from finance_ai.core import storage
from datetime import date

from finance_ai.core.insider_history import loaded_quarters, mark_day_loaded, mark_quarter_loaded
from finance_ai.core.models import Side
from finance_ai.core.settings import Settings, save_settings
from finance_ai.core.testrun import (
    create_test_run,
    default_portfolios,
    end_test_run,
    get_test_run,
)
from finance_ai.decision import run as run_module
from finance_ai.decision.agent import DecisionRules, MarketCapUnavailable
from finance_ai.decision.regelwerk import code_rules
from finance_ai.experts import insider
from finance_ai.data.fred import FredError
from finance_ai.paper_trading.daily_prices import DailyBar
from finance_ai.paper_trading.market_data import Bar, CachedPriceSource
from finance_ai.regime import check as regime
from finance_ai.regime.indicators import Regime, RegimeSnapshot

START = T0 - timedelta(hours=2)
HOUR = timedelta(hours=1)


def fetcher(ticker, start, end):
    bars, t = [], start.replace(minute=0, second=0, microsecond=0)
    while t + HOUR <= end:
        bars.append(Bar(ticker, t, t + HOUR, D("10"), D("10")))
        t += HOUR
    return bars


def fresh(path):
    conn = storage.connect(path)
    run = create_test_run(
        conn, "insider-91d", "Insider", "a", START, Settings(rules=RULES),
        default_portfolios([insider.EXPERT]), code_rules=code_rules(),
    )
    return conn, run


@pytest.fixture
def db(tmp_path):
    conn, run = fresh(tmp_path / "finance_ai.sqlite")
    yield conn, run, tmp_path / "backups"
    conn.close()


def once(conn, run, backups, scan, at=T0, fetch=fetcher, regime_check=None):
    """Ein Lauf; mit `regime_check` danach der Regime-Schritt wie in `_run`."""
    prices = CachedPriceSource(conn, fetch, clock=lambda: at, adjust=True)
    result = betrieb.run_once(conn, run, scan, prices, lambda _: None, backups, clock=lambda: at)
    if regime_check is None:
        return result
    betrieb.regime_nach_dem_lauf(conn, run, result, regime_check)
    return betrieb.list_operation_runs(conn, run.id, 1)[0]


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


@pytest.mark.parametrize("ended", [False, True])
def test_sold_ticker_still_gets_the_price_that_executes_the_sale(db, ended):
    """Nach dem Verkauf ist der Bestand weg, der Balken zur Ausführung kommt aber erst danach."""
    conn, run, backups = db
    once(conn, run, backups, lambda s, n: [sig("AAA")])
    sold_at = T0 + run.settings.rules.holding_period
    sold = once(conn, run, backups, lambda s, n: [], at=sold_at)
    if ended:
        run = end_test_run(conn, run.id, sold_at + timedelta(minutes=1))

    once(conn, run, backups, lambda s, n: [], at=sold_at + 2 * HOUR)

    assert sold.orders >= 1
    portfolio = run.portfolio(run.portfolios[0])
    sale = storage.list_orders(conn, portfolio)[-1]
    assert sale.side is Side.SELL
    executed, _ = CachedPriceSource(conn, fetcher).first_at_or_after("AAA", sale.created_at)
    assert executed >= sale.created_at


def test_sold_ticker_is_tracked_until_a_price_executes_the_sale(db):
    """Auch nach einer Pause von mehr als einer Woche. Danach braucht es keine Kurse mehr."""
    conn, run, backups = db
    once(conn, run, backups, lambda s, n: [sig("AAA")])
    sold_at = T0 + run.settings.rules.holding_period
    once(conn, run, backups, lambda s, n: [], at=sold_at)
    later = sold_at + timedelta(days=10)

    assert "AAA" in betrieb.tracked_tickers(conn, run, later)
    once(conn, run, backups, lambda s, n: [], at=later)
    assert "AAA" not in betrieb.tracked_tickers(conn, run, later + HOUR)


def test_sold_ticker_stays_tracked_for_a_week_after_its_price_came(db):
    """Yahoo rechnet ältere Balken nach einem Split oft erst später um. Das muss ein Lauf sehen."""
    conn, run, backups = db
    once(conn, run, backups, lambda s, n: [sig("AAA")])
    sold_at = T0 + run.settings.rules.holding_period
    once(conn, run, backups, lambda s, n: [], at=sold_at)
    once(conn, run, backups, lambda s, n: [], at=sold_at + 5 * HOUR)

    assert "AAA" in betrieb.tracked_tickers(conn, run, sold_at + 6 * HOUR)
    assert "AAA" not in betrieb.tracked_tickers(conn, run, sold_at + timedelta(days=8))


def test_two_runs_at_once_do_not_sell_twice(db, monkeypatch):
    """Ein Lauf von Hand neben dem geplanten: Der zweite verkauft, während der erste noch rechnet."""
    conn, run, backups = db
    once(conn, run, backups, lambda s, n: [sig("AAA")])
    sold_at = T0 + run.settings.rules.holding_period
    path = conn.execute("PRAGMA database_list").fetchone()["file"]
    decide, others = run_module.decide, []

    def slow(*args):
        decision = decide(*args)
        if not others:
            others.append(None)  # nur einmal, der zweite Lauf ruft decide auch auf
            other = storage.connect(path)
            others.append(once(other, run, backups, lambda s, n: [], at=sold_at))
            other.close()
        return decision

    monkeypatch.setattr(run_module, "decide", slow)
    first = once(conn, run, backups, lambda s, n: [], at=sold_at)

    assert others[1].ok and "anderer Lauf" in first.error
    for spec in run.portfolios:
        sides = [o.side for o in storage.list_orders(conn, run.portfolio(spec))]
        assert sides.count(Side.SELL) == sides.count(Side.BUY)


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


def test_unclear_price_adjustment_is_an_error_but_other_tickers_go_on(db):
    conn, run, backups = db
    once(conn, run, backups, lambda s, n: [sig("AAA")])

    def split_and_dividend(ticker, start, end):
        bars = fetcher(ticker, start, end)
        if ticker != "AAA":
            return bars
        half = len(bars) // 2
        return [
            Bar(b.ticker, b.start, b.end, D(p), D(p))
            for b, p in zip(bars, ["4"] * half + ["5"] * (len(bars) - half), strict=True)
        ]

    result = once(conn, run, backups, lambda s, n: [sig("BBB", n=1)], at=T0 + HOUR,
                  fetch=split_and_dividend)

    assert "AAA" in result.error and "nicht eindeutig" in result.error
    assert "AAA" in result.missing_prices
    assert "BBB" in {o.ticker for o in storage.list_orders(conn)}


def test_cli_sets_price_factor_by_hand(tmp_path, capsys):
    """So löst A eine Sperre nach unklarer Anpassung (BETRIEB.md)."""
    db = tmp_path / "finance_ai.sqlite"
    conn = storage.connect(db)
    CachedPriceSource(conn, fetcher, clock=lambda: T0).download("AAA", START, T0)
    conn.close()
    base = ["--db", str(db), "--backup-dir", str(tmp_path / "b")]

    assert betrieb.main([*base, "kurse-faktor", "--ticker", "aaa", "--faktor", "0.5"],
                        clock=lambda: T0) == 0
    assert "AAA" in capsys.readouterr().out
    conn = storage.connect(db)
    prices = CachedPriceSource(conn)
    assert prices.adjustments("AAA") == [(T0, D("0.5"))]
    assert prices.first_at_or_after("AAA", START)[1] == D("5")
    conn.close()

    assert betrieb.main([*base, "kurse-faktor", "--ticker", "ZZZ", "--faktor", "0.5"]) == 1
    assert "ZZZ" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        betrieb.main([*base, "kurse-faktor", "--ticker", "AAA", "--faktor", "null"])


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


def test_cli_names_an_id_that_is_already_taken(tmp_path):
    db = tmp_path / "finance_ai.sqlite"
    create = ["--db", str(db), "testlauf-anlegen", "--id", "t1", "--owner", "a"]
    betrieb.main([*create, "--name", "Erster"], clock=lambda: START)

    with pytest.raises(SystemExit, match="t1.*gibt es schon"):
        betrieb.main([*create, "--name", "Zweiter"], clock=lambda: T0)

    conn = storage.connect(db)
    assert get_test_run(conn, "t1").name == "Erster"
    conn.close()


@pytest.mark.parametrize("id, name", [("T1", "Test"), ("t1 ", "Test"), ("t1", " ")])
def test_cli_names_an_invalid_id_or_name(tmp_path, id, name):
    create = ["--db", str(tmp_path / "finance_ai.sqlite"), "testlauf-anlegen",
              "--id", id, "--name", name, "--owner", "a"]

    with pytest.raises(SystemExit, match="Nicht angelegt: "):
        betrieb.main(create, clock=lambda: START)


def test_run_after_the_end_only_backs_up_and_loads_prices(db):
    """Die Aufgabenplanung ruft `lauf` nach dem Ende weiter auf.

    Gescannt und entschieden wird dann nicht mehr. Kurse braucht die Auswertung
    weiter: Die letzten Orders werden erst mit dem nächsten Balken ausgeführt.
    """
    conn, run, backups = db
    assert once(conn, run, backups, lambda s, n: [sig("AAA")]).orders >= 1
    ended = end_test_run(conn, run.id, T0 + HOUR)
    storage.save_new_signals(conn, [sig("CCC")])  # etwa vom Scan eines anderen Testlaufs
    scans, fetched = [], []

    def scan(since, now):
        scans.append(since)
        return [sig("BBB")]

    def fetch(ticker, start, end):
        fetched.append(ticker)
        return fetcher(ticker, start, end)

    result = once(conn, ended, backups, scan, at=T0 + 26 * HOUR, fetch=fetch)

    assert result.ok and scans == []
    assert (result.new_signals, result.orders, result.scan_until) == (0, 0, None)
    assert result.backup is not None
    assert set(fetched) == {"AAA", run.settings.benchmark_ticker}
    assert betrieb.list_operation_runs(conn, run.id)[0] == result


def test_cli_says_that_the_test_run_has_ended(tmp_path, capsys, monkeypatch):
    db = tmp_path / "finance_ai.sqlite"
    base = ["--db", str(db), "--backup-dir", str(tmp_path / "b")]
    betrieb.main([*base, "testlauf-anlegen", "--id", "t1", "--name", "Test", "--owner", "a"],
                 clock=lambda: START)
    betrieb.main([*base, "testlauf-beenden", "--testlauf", "t1", "--bestaetigen"], clock=lambda: T0)
    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.com")
    after = betrieb.OperationRun("t1", T0 + HOUR, T0 + HOUR, START, None, 0, 0, (), None, None)
    monkeypatch.setattr(betrieb, "run_once", lambda *args, **kwargs: after)
    capsys.readouterr()

    assert betrieb.main([*base, "lauf", "--testlauf", "t1"]) == 0

    out = capsys.readouterr().out
    assert f"seit {T0:%Y-%m-%d %H:%M} UTC beendet" in out and "Aufgabenplanung" in out
    assert "Scan fehlgeschlagen" not in out


def test_cli_backs_up_the_final_state_when_the_test_run_ends(tmp_path):
    """Wird die Aufgabe gleich nach dem Ende abgeschaltet, käme sonst kein Backup mehr."""
    db = tmp_path / "finance_ai.sqlite"
    base = ["--db", str(db), "--backup-dir", str(tmp_path / "b")]
    betrieb.main([*base, "testlauf-anlegen", "--id", "t1", "--name", "Test", "--owner", "a"],
                 clock=lambda: START)

    betrieb.main([*base, "testlauf-beenden", "--testlauf", "t1", "--bestaetigen"], clock=lambda: T0)

    (copy,) = (tmp_path / "b").glob("*-ende.sqlite")
    saved = sqlite3.connect(copy)
    assert saved.execute("SELECT ended_at FROM test_runs WHERE id = 't1'").fetchone()[0] is not None
    saved.close()


def test_cli_reports_a_failed_final_backup_but_keeps_the_end(tmp_path, capsys):
    db = tmp_path / "finance_ai.sqlite"
    blocked = tmp_path / "b"
    blocked.write_text("kein Ordner", encoding="utf-8")
    base = ["--db", str(db), "--backup-dir", str(blocked)]
    betrieb.main([*base, "testlauf-anlegen", "--id", "t1", "--name", "Test", "--owner", "a"],
                 clock=lambda: START)

    code = betrieb.main([*base, "testlauf-beenden", "--testlauf", "t1", "--bestaetigen"],
                        clock=lambda: T0)

    assert code == 1 and "Backup des Endstands fehlgeschlagen" in capsys.readouterr().err
    conn = storage.connect(db)
    assert get_test_run(conn, "t1").ended_at == T0
    conn.close()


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


# --- Regime-Check (beobachtender Schritt) ----------------------------------------


def festes_regime(conn, at):
    snapshot = RegimeSnapshot(
        at=at, regime=Regime.REZESSIONSRISIKO, gruende=("Test",), werte={},
        verstaerker_aktiv=1, verstaerker_messbar=2, basisraten=(), quellen=(),
    )
    regime.save_snapshot(conn, snapshot)
    return snapshot


def kaputtes_regime(conn, at):
    raise RuntimeError("FRED down")


def snapshot_count(conn):
    return conn.execute("SELECT COUNT(*) FROM regime_snapshots").fetchone()[0]


def ohne_id(conn):
    """Orderliste ohne die zufällige Kennung."""
    return [replace(o, id="") for o in storage.list_orders(conn)]


@pytest.mark.parametrize("check", [festes_regime, kaputtes_regime])
def test_orders_gleich_mit_und_ohne_check(db, tmp_path, check):
    conn, run, backups = db
    other, other_run = fresh(tmp_path / "ohne.sqlite")
    scan = lambda since, now: [sig("AAA"), sig("BBB", n=1)]

    mit = once(conn, run, backups, scan, regime_check=check)
    ohne = once(other, other_run, tmp_path / "backups-ohne", scan)

    assert ohne_id(conn) == ohne_id(other) != []
    assert (mit.new_signals, mit.orders, mit.scan_until) == (
        ohne.new_signals, ohne.orders, ohne.scan_until)
    other.close()


def test_regime_fehler_blockiert_nicht(db):
    conn, run, backups = db

    result = once(conn, run, backups, lambda s, n: [sig("AAA")], regime_check=kaputtes_regime)

    assert result.error == "Regime: FRED down"
    assert result.orders >= 1 and result.scan_until == T0
    assert betrieb.list_operation_runs(conn, run.id) == [result]


def test_snapshot_gespeichert_nach_der_entscheidung(db):
    conn, run, backups = db
    orders_beim_check = []

    def check(conn, at):
        orders_beim_check.append(len(storage.list_orders(conn)))
        return festes_regime(conn, at)

    result = once(conn, run, backups, lambda s, n: [sig("AAA")], regime_check=check)

    assert result.ok and snapshot_count(conn) == 1
    assert orders_beim_check == [result.orders] != [0]
    assert regime.list_snapshots(conn)[0].at == T0


def test_regime_laeuft_auch_ohne_kurse(db):
    conn, run, backups = db

    def offline(ticker, start, end):
        raise ConnectionError("Yahoo nicht erreichbar")

    result = once(conn, run, backups, lambda s, n: [], fetch=offline, regime_check=festes_regime)

    assert "Keine Entscheidung" in result.error and snapshot_count(conn) == 1


def test_kein_regime_check_nach_dem_ende(db):
    conn, run, backups = db
    ended = end_test_run(conn, run.id, T0)

    result = once(conn, ended, backups, lambda s, n: [], at=T0 + HOUR, regime_check=kaputtes_regime)

    assert result.ok


def test_fingerabdruck_unveraendert():
    assert "regime" not in json.dumps(code_rules(), default=str).lower()


def test_entscheidung_und_auswertung_importieren_regime_nicht():
    paket = Path(betrieb.__file__).parent
    treffer = []
    for ordner in ("decision", "evaluation", "core"):
        module = sorted((paket / ordner).rglob("*.py"))
        assert module, ordner
        for modul in module:
            for knoten in ast.walk(ast.parse(modul.read_text(encoding="utf-8"))):
                if isinstance(knoten, ast.Import):
                    namen = [a.name for a in knoten.names]
                elif isinstance(knoten, ast.ImportFrom):
                    namen = [f"{knoten.module}.{a.name}" for a in knoten.names]
                else:
                    continue
                treffer += [
                    f"{modul.name}: {n}" for n in namen
                    if f"{n}.".startswith(("finance_ai.regime.", "regime."))
                ]
    assert treffer == []


def test_fingerabdruck_gleich_nach_import_von_regime():
    """In einem frischen Prozess, denn hier ist `regime.check` längst importiert."""
    code = (
        "import sys\n"
        "from finance_ai.decision.regelwerk import code_rules, fingerprint\n"
        "assert not any(m.startswith('finance_ai.regime') for m in sys.modules)\n"
        "vorher = fingerprint(code_rules())\n"
        "import finance_ai.regime.check\n"
        "assert fingerprint(code_rules()) == vorher\n"
    )
    quelle = str(Path(betrieb.__file__).parents[1])
    lauf = subprocess.run(
        [sys.executable, "-c", code], env=os.environ | {"PYTHONPATH": quelle},
        capture_output=True, text=True, timeout=60,
    )
    assert lauf.returncode == 0, lauf.stderr


def tagesbalken(ticker):
    return [DailyBar((T0 - timedelta(days=2)).date(), D("1"), D("1"), D("1"), D("0"))]


def alfred(serie):
    return json.dumps({"observations": [
        {"date": "2026-11-01", "realtime_start": "2026-11-05",
         "realtime_end": "9999-12-31", "value": "1.0"}]})


@pytest.fixture
def ohne_schluessel(monkeypatch):
    monkeypatch.delenv("FRED_API_KEY", raising=False)


def test_check_im_lauf_ohne_schluessel_ist_kein_fehler(db, tmp_path, ohne_schluessel):
    conn, run, backups = db
    abrufe = []

    def yahoo(ticker):
        abrufe.append(ticker)
        return tagesbalken(ticker)

    check = regime.check_im_lauf(tmp_path / "data", yahoo, abrufe.append)
    result = once(conn, run, backups, lambda s, n: [], regime_check=check)

    assert result.ok and abrufe == ["IWM", "^VIX"]
    (snapshot,) = regime.list_snapshots(conn)
    assert snapshot.regime is Regime.UNBEKANNT and snapshot.werte["vix"] == 1
    assert (tmp_path / "data" / "regime_prices.sqlite").exists()
    assert not (tmp_path / "data" / "macro.sqlite").exists()


def test_check_im_lauf_laedt_makrodaten(db, tmp_path, monkeypatch):
    conn, run, backups = db
    monkeypatch.setenv("FRED_API_KEY", "testwert")
    abrufe = []

    def fred(serie):
        abrufe.append(serie)
        return alfred(serie)

    check = regime.check_im_lauf(tmp_path / "data", tagesbalken, fred)
    result = once(conn, run, backups, lambda s, n: [], regime_check=check)

    assert result.ok
    assert sorted(abrufe) == ["BAA10Y", "CPIAUCNS", "SAHMREALTIME", "T10Y3M", "UNRATE"]
    assert regime.list_snapshots(conn)[0].werte["sahm"] == D("1.0")
    assert (tmp_path / "data" / "macro.sqlite").exists()


def test_check_im_lauf_meldet_abruffehler_und_speichert_trotzdem(db, tmp_path, monkeypatch):
    conn, run, backups = db
    monkeypatch.setenv("FRED_API_KEY", "testwert")

    def yahoo(ticker):
        raise OSError("keine Verbindung")

    def fred(serie):
        raise FredError(f"FRED {serie}: HTTP 500")

    check = regime.check_im_lauf(tmp_path / "data", yahoo, fred)
    result = once(conn, run, backups, lambda s, n: [sig("AAA")], regime_check=check)

    assert result.error.startswith("Regime: ") and result.orders >= 1
    assert "Kurse IWM: keine Verbindung" in result.error
    assert "FRED T10Y3M: HTTP 500" in result.error
    assert "testwert" not in result.error
    assert regime.list_snapshots(conn)[0].regime is Regime.UNBEKANNT


def test_cli_lauf_baut_den_check_neben_der_datenbank(tmp_path, monkeypatch, ohne_schluessel):
    db = tmp_path / "data" / "finance_ai.sqlite"
    base = ["--db", str(db), "--backup-dir", str(tmp_path / "b")]
    betrieb.main([*base, "testlauf-anlegen", "--id", "t1", "--name", "Test", "--owner", "a"],
                 clock=lambda: START)
    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.com")
    monkeypatch.delenv("FINANCE_AI_HEARTBEAT_URL", raising=False)
    monkeypatch.setattr(regime, "fetch_yahoo_daily", tagesbalken)

    def lauf(conn, run, *args):
        result = betrieb.OperationRun("t1", T0, T0, START, T0, 0, 0, (), None, None)
        betrieb._save(conn, result)
        return result

    monkeypatch.setattr(betrieb, "run_once", lauf)

    assert betrieb.main([*base, "lauf", "--testlauf", "t1"]) == 0

    conn = storage.connect(db)
    assert snapshot_count(conn) == 1
    conn.close()
    assert (tmp_path / "data" / "regime_prices.sqlite").exists()


def test_cli_lauf_regime_check_erst_nach_dem_pilot(tmp_path, monkeypatch, capsys):
    """Die Abrufe des Regime-Checks dürfen das Senden der Pilot-Orders nicht verzögern."""
    db = tmp_path / "data" / "finance_ai.sqlite"
    base = ["--db", str(db), "--backup-dir", str(tmp_path / "b")]
    betrieb.main([*base, "testlauf-anlegen", "--id", "t1", "--name", "Test", "--owner", "a"],
                 clock=lambda: START)
    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.com")
    monkeypatch.delenv("FINANCE_AI_HEARTBEAT_URL", raising=False)
    schritte = []

    def lauf(conn, run, *args):
        schritte.append("lauf")
        result = betrieb.OperationRun("t1", T0, T0, START, T0, 0, 0, (), None, None)
        betrieb._save(conn, result)
        return result

    def pilot(conn, run, prices, now):
        schritte.append("pilot")
        return None

    def check_im_lauf(data_dir):
        def check(conn, at):
            schritte.append(("regime", at))
            raise RuntimeError("FRED down")
        return check

    import finance_ai.pilot.lauf as pilot_lauf
    monkeypatch.setattr(betrieb, "run_once", lauf)
    monkeypatch.setattr(pilot_lauf, "nach_dem_lauf", pilot)
    monkeypatch.setattr(regime, "check_im_lauf", check_im_lauf)

    code = betrieb.main([*base, "lauf", "--testlauf", "t1"])

    assert schritte == ["lauf", "pilot", ("regime", T0)]
    assert code == 1 and "FEHLER Regime: FRED down" in capsys.readouterr().out
    conn = storage.connect(db)
    assert betrieb.list_operation_runs(conn, "t1")[0].error == "Regime: FRED down"
    conn.close()


def test_regime_fehler_haengt_an_vorhandenen_fehler(db):
    conn, run, backups = db

    def offline(ticker, start, end):
        raise ConnectionError("Yahoo nicht erreichbar")

    result = once(conn, run, backups, lambda s, n: [], fetch=offline, regime_check=kaputtes_regime)

    assert "Keine Entscheidung" in result.error
    assert result.error.endswith(" | Regime: FRED down")
    assert betrieb.list_operation_runs(conn, run.id) == [result]
