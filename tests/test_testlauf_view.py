"""Tests für den Dashboard-Tab „Testläufe“. Kein Netz, nur Testdaten."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest
from test_dashboard import HOUR, PRICES, RULES, T0, sig

from finance_ai.core import storage
from finance_ai.core.bugfixes import BugFix, save_bugfix
from finance_ai.core.models import ROUTINE
from finance_ai.core.settings import Settings, save_settings
from finance_ai.core.testrun import create_test_run, default_portfolios, end_test_run
from finance_ai.dashboard import testlauf_view as tv
from finance_ai.decision.regelwerk import code_rules
from finance_ai.decision.run import run_decisions, run_test_run
from finance_ai.evaluation.report import evaluate
from finance_ai.paper_trading.costs import CostModel
from finance_ai.paper_trading.market_data import Bar, CachedPriceSource
from finance_ai.paper_trading.prices import NoPriceError, StaticPriceSource

START = T0 - 2 * HOUR
AT = T0 + 48 * HOUR
FROZEN = Settings(rules=RULES, costs=CostModel(fee_fixed=D("7")))


def filled(conn, run_id="insider-91d", settings=FROZEN, rules=None):
    """Ein Testlauf mit einem gewöhnlichen Kauf (AAA) und einem Routinekauf (BBB)."""
    run = create_test_run(conn, run_id, "Insider", "a", START, settings,
                          default_portfolios(["insider"]), code_rules=rules or code_rules())
    if rules is None:
        storage.save_new_signals(conn, [sig("AAA"), replace(sig("BBB"), tags=frozenset({ROUTINE}))])
        run_test_run(conn, run, T0, PRICES)
    return run


def test_runs_are_listed_newest_first():
    conn = storage.connect()
    filled(conn, "alt")
    create_test_run(conn, "neu", "Neu", "a", T0, FROZEN, default_portfolios(["insider"]),
                    code_rules=code_rules())

    assert [r.id for r in tv.list_runs(conn)] == ["neu", "alt"]


def test_numbers_equal_the_evaluation_with_the_frozen_settings():
    """Weder die heutigen Einstellungen noch Orders außerhalb des Laufs ändern die Zahlen."""
    conn = storage.connect()
    run = filled(conn)
    own = storage.list_orders(conn)
    run_decisions(conn, T0, PRICES, ["insider"], RULES)
    save_settings(conn, Settings(benchmark_ticker="BBB", rules=replace(RULES, start_cash=D("500"))))

    view = tv.view(conn, run, PRICES, AT)

    expected = evaluate(own, PRICES, "IWM", START, AT, RULES.start_cash, FROZEN.costs)
    assert len(storage.list_orders(conn)) > len(own)
    assert [r.report for r in view.portfolios if r.report] == sorted(
        expected, key=lambda r: [run.portfolio(s) for s in run.portfolios].index(r.portfolio)
    )
    assert view.error is None


def test_observation_portfolio_is_marked_and_portfolios_without_orders_stay_visible():
    conn = storage.connect()
    run = create_test_run(conn, "leer", "Leer", "a", START, FROZEN, default_portfolios(["insider"]),
                          code_rules=code_rules())

    rows = tv.view(conn, run, PRICES, AT).portfolios

    assert [(r.key, r.counts_for_verdict, r.report) for r in rows] == [
        ("main", True, None), ("shadow:insider", True, None), ("kontrolle:routine", False, None),
    ]
    assert [r.signals for r in rows] == [
        "alle Experten, ohne routine, unclassified", "insider, ohne routine, unclassified",
        "insider, nur routine",
    ]


def test_orders_without_a_quote_stay_open():
    conn = storage.connect()
    run = filled(conn)

    view = tv.view(conn, run, StaticPriceSource({}), AT)

    main = view.portfolios[0].report
    assert view.error is None
    assert (main.orders, main.pending_delayed, main.benchmark_pending) == (1, 1, True)


def test_missing_valuation_is_reported_instead_of_raised(monkeypatch):
    conn = storage.connect()
    run = filled(conn)

    def gone(*args):
        raise NoPriceError("Keine Kurse für AAA")

    monkeypatch.setattr(PRICES, "last_at_or_before", gone)

    view = tv.view(conn, run, PRICES, AT)

    assert "AAA" in view.error
    assert len(view.portfolios) == 3 and all(r.report is None for r in view.portfolios)


def test_frozen_rules_are_shown_and_changes_in_the_code_named():
    conn = storage.connect()
    same = filled(conn)
    old = code_rules()
    old["Insider"]["Mindestbetrag"] = "1"
    changed = filled(conn, "alt", rules=old)

    assert tv.view(conn, same, PRICES, AT).changed_rules == []
    view = tv.view(conn, changed, PRICES, AT)
    assert view.changed_rules == ["Insider.Mindestbetrag"]
    rules = {r["Regel"]: r["Wert"] for r in view.rules}
    assert rules["Insider.Mindestbetrag"] == "1"
    assert rules["Vergleichs-ETF"] == "IWM"
    assert rules["Haltedauer"] == f"{RULES.holding_period.days} Tage"
    assert rules["Gebühr je Order"] == "7 USD"
    assert rules["Börsenwert höchstens"] == "keine Grenze"
    assert rules["Steuer auf Gewinne"] == f"{(FROZEN.costs.tax_rate * 100).normalize():f} %"


def test_bugfixes_and_end_are_shown():
    conn = storage.connect()
    run = filled(conn)
    save_bugfix(conn, BugFix(run.id, T0, "Routine", "falsch gezählt", "abcdef1"))
    run = end_test_run(conn, run.id, AT)

    view = tv.view(conn, run, PRICES, AT)

    assert [f.commit for f in view.bugfixes] == ["abcdef1"]
    assert view.run.ended_at == AT and view.operations == []


def test_missing_price_hides_only_the_portfolio_that_needs_it(monkeypatch):
    conn = storage.connect()
    run = filled(conn)
    original = PRICES.last_at_or_before

    def without_bbb(ticker, *args):
        if ticker == "BBB":
            raise NoPriceError("Keine Kurse für BBB")
        return original(ticker, *args)

    monkeypatch.setattr(PRICES, "last_at_or_before", without_bbb)

    view = tv.view(conn, run, PRICES, AT)

    assert "BBB" in view.error
    assert {p.key: p.report is not None for p in view.portfolios} == {
        "main": True, "shadow:insider": True, "kontrolle:routine": False,
    }


APP = Path(__file__).parents[1] / "src/finance_ai/dashboard/app.py"


@pytest.fixture
def app(tmp_path, monkeypatch):
    """Die echte Seite gegen eine Testdatenbank."""
    testing = pytest.importorskip("streamlit.testing.v1")
    path = tmp_path / "test.sqlite"
    monkeypatch.setenv("FINANCE_AI_DB", str(path))
    monkeypatch.setenv("FINANCE_AI_BACKTEST_DB", str(tmp_path / "fehlt.sqlite"))
    return path, testing.AppTest.from_file(str(APP), default_timeout=60)


def test_page_without_test_run_explains_how_to_create_one(app):
    _, page = app
    page.run()
    assert not page.exception
    assert any("testlauf-anlegen" in i.value for i in page.info)


def test_page_shows_the_run_without_a_verdict_for_it(app):
    path, page = app
    conn = storage.connect(path)
    run = filled(conn)

    def fetch(ticker, start, end):
        return [Bar(ticker, t, t + HOUR, D("10"), D("10"))
                for t in (START + i * HOUR for i in range(50))]

    source = CachedPriceSource(conn, fetch)
    for ticker in ("AAA", "BBB", "IWM"):
        source.download(ticker, START, START + timedelta(hours=50))
    conn.close()
    before = path.read_bytes()

    page.run()

    assert not page.exception
    assert page.selectbox(key="testlauf").value == run.id
    tables = [d.value for d in page.dataframe]
    (shown,) = [t for t in tables if "Zählt fürs Urteil" in t.columns]
    assert list(shown["Zählt fürs Urteil"]) == ["ja", "ja", "nein, nur Beobachtung"]
    assert "Urteil" not in shown.columns
    assert path.read_bytes() == before  # Anzeigen schreibt nichts


@pytest.mark.parametrize("ended, final", [(T0 + HOUR / 2, T0 + HOUR), (T0 + 2 * HOUR, T0 + 2 * HOUR)])
def test_ended_run_keeps_its_result(ended, final):
    """Nach der letzten Ausführung schwankt das Ergebnis nicht mehr: AAA fällt erst später."""
    conn = storage.connect()
    filled(conn)
    run = end_test_run(conn, "insider-91d", ended)
    view = tv.view(conn, run, PRICES, AT)
    assert view.at == final
    main = view.portfolios[0].report
    assert main.orders == 1 and main.pending_delayed == 0
    assert main == tv.view(conn, run, PRICES, final).portfolios[0].report


def test_orders_waiting_a_week_for_a_quote_are_named():
    conn = storage.connect()
    run = filled(conn)
    stale = StaticPriceSource({"AAA": [(T0 - HOUR, "10")], "IWM": [(T0 - HOUR, "100")]})
    assert tv.view(conn, run, stale, T0 + 6 * 24 * HOUR).without_quote == []
    assert tv.view(conn, run, stale, T0 + 7 * 24 * HOUR).without_quote == [
        "AAA (Kauf vom 24.11.2026)", "BBB (Kauf vom 24.11.2026)"]
    assert tv.view(conn, run, PRICES, T0 + 7 * 24 * HOUR).without_quote == []
