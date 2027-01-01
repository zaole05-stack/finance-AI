import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest

from finance_ai.core import storage
from finance_ai.core.models import MAIN_PORTFOLIO, Order, Side, Signal, shadow_portfolio
from finance_ai.decision.agent import (
    DecisionRules,
    MarketCapUnavailable,
    decide,
    holdings_from_orders,
    yahoo_market_cap,
)
from finance_ai.decision.run import run_decisions
from finance_ai.evaluation.report import Verdict, evaluate, verdict
from finance_ai.paper_trading.costs import CostModel
from finance_ai.paper_trading.prices import StaticPriceSource

DAY = timedelta(days=1)
T0 = datetime(2026, 11, 24, 15, tzinfo=UTC)
RULES = DecisionRules(start_cash=D("10000"), max_positions=2, max_market_cap=None)


def sig(ticker, expert="insider", conf=0.5, observed=T0 - timedelta(hours=5), n=0, side=Side.BUY):
    return Signal(
        expert=expert,
        ticker=ticker,
        side=side,
        source_url=f"https://www.sec.gov/{ticker}/{expert}/{n}",
        summary=f"{ticker} Kauf {n}",
        observed_at=observed,
        created_at=T0 - timedelta(hours=1),
        confidence=conf,
        id=f"{expert}:{ticker}:{n}",
    )


def prices(**tickers):
    series = {}
    for ticker, price in tickers.items():
        series[ticker] = [(T0 - DAY + timedelta(hours=h), D(price)) for h in range(0, 24 * 200, 1)]
    return StaticPriceSource(series)


PRICES = prices(AAA="10", BBB="20", CCC="30", DDD="6000")


def test_ranking_and_position_size():
    signals = [sig("AAA"), sig("BBB", conf=0.6), sig("CCC"), sig("CCC", expert="politik")]
    d = decide(MAIN_PORTFOLIO, signals, {}, T0, PRICES, RULES)
    # BBB hat die höchste Konfidenz, CCC zwei Signale, AAA fällt aus Platzmangel weg.
    assert [o.ticker for o in d.orders] == ["BBB", "CCC"]
    assert d.orders[0].quantity == D("245")  # 10000 / 2 * 0.98 / 20
    assert d.orders[1].signal_ids == ("insider:CCC:0", "politik:CCC:0")
    reasons = {sid: reason for sid, _, reason in d.outcomes}
    assert "insider:AAA:0" not in reasons  # wartet auf einen freien Platz
    assert d.deferred == [("insider:AAA:0", "kein freier Platz (Rang 3)")]
    assert reasons["politik:CCC:0"] == "gekauft (Rang 2)"


def test_every_order_is_traceable_to_its_signals():
    """Prüfkriterium M3: Jede Order lässt sich auf ihre Signale zurückführen."""
    signals = [sig("BBB", conf=0.6), sig("CCC"), sig("CCC", expert="politik")]
    d = decide(MAIN_PORTFOLIO, signals, {}, T0, PRICES, RULES)
    for order in d.orders:
        assert order.signal_ids
        for signal_id in order.signal_ids:
            assert signal_id in d.signals
            assert d.signals[signal_id].source_url in order.rationale
            assert any(sid == signal_id and oid == order.id for sid, oid, _ in d.outcomes)
    assert {sid for sid, oid, _ in d.outcomes if oid} == {s.id for s in signals}


@pytest.mark.parametrize(
    ("signal", "holdings", "expected"),
    [
        (sig("AAA", observed=T0 - 4 * DAY), {}, "Signal älter als 3 Tage"),
        (sig("AAA", conf=0.4), {}, "Konfidenz unter 0.5"),
        (sig("XXX", observed=T0 - 4 * DAY), {}, "Signal älter als 3 Tage, bis dahin kein Kurs"),
        (sig("DDD"), {}, "Kurs 6000 USD zu hoch für das Budget je Position"),
        (sig("AAA", side=Side.SELL), {}, "Verkaufssignale werden noch nicht gehandelt"),
    ],
)
def test_rejection_reasons(signal, holdings, expected):
    d = decide(MAIN_PORTFOLIO, [signal], holdings, T0, PRICES, RULES)
    assert d.orders == []
    assert d.outcomes == [(signal.id, None, expected)]


def test_signal_without_a_price_stays_open():
    """Yahoo liefert für einzelne Ticker zeitweise nichts: Der nächste Lauf prüft erneut."""
    d = decide(MAIN_PORTFOLIO, [sig("AAA"), sig("XXX")], {}, T0, PRICES, RULES)
    assert [o.ticker for o in d.orders] == ["AAA"]
    assert [signal_id for signal_id, _, _ in d.outcomes] == ["insider:AAA:0"]
    assert d.deferred == [("insider:XXX:0", "kein aktueller Kurs")]


def test_waiting_signals_expire_one_by_one():
    """Kommt immer wieder ein neues Signal dazu, dürfen die alten nicht ewig offen bleiben."""
    old, fresh = sig("XXX", observed=T0 - 4 * DAY), sig("XXX", n=1)
    d = decide(MAIN_PORTFOLIO, [old, fresh], {}, T0, PRICES, RULES)
    assert d.outcomes == [(old.id, None, "Signal älter als 3 Tage, bis dahin kein Kurs")]
    assert d.deferred == [(fresh.id, "kein aktueller Kurs")]


def test_signals_waiting_for_the_market_cap_expire_one_by_one():
    def down(ticker):
        raise MarketCapUnavailable("ConnectionError")

    old, fresh = sig("BBB", observed=T0 - 4 * DAY), sig("BBB", n=1)
    d = decide(MAIN_PORTFOLIO, [old, fresh], {}, T0, PRICES, DecisionRules(), down)
    assert d.outcomes == [(old.id, None, "Signal älter als 3 Tage")]
    assert d.deferred == [(fresh.id, "Börsenwert nicht abrufbar (ConnectionError)")]


def test_market_cap_filter():
    rules = DecisionRules(max_positions=5)
    caps = {"AAA": D("500000000"), "BBB": D("3000000000")}
    d = decide(MAIN_PORTFOLIO, [sig("AAA"), sig("BBB"), sig("CCC")], {}, T0, PRICES, rules, caps.get)
    assert [o.ticker for o in d.orders] == ["AAA"]
    reasons = {sid: reason for sid, _, reason in d.outcomes}
    assert reasons["insider:BBB:0"] == "Börsenwert 3000 Mio. USD über Grenze 2000 Mio. USD"
    assert reasons["insider:CCC:0"] == "Börsenwert unbekannt"


def test_failed_market_cap_lookup_leaves_the_signal_open():
    """Ein Netzfehler ist keine Ablehnung: ohne Ergebnis prüft der nächste Lauf erneut."""

    def cap(ticker):
        if ticker == "BBB":
            raise MarketCapUnavailable("ConnectionError")
        return D("500000000")

    d = decide(MAIN_PORTFOLIO, [sig("AAA"), sig("BBB")], {}, T0, PRICES, DecisionRules(), cap)
    assert [o.ticker for o in d.orders] == ["AAA"]
    assert [signal_id for signal_id, _, _ in d.outcomes] == ["insider:AAA:0"]
    assert d.deferred == [("insider:BBB:0", "Börsenwert nicht abrufbar (ConnectionError)")]


def test_run_decides_later_when_the_market_cap_lookup_failed():
    conn = storage.connect()
    storage.save_new_signals(conn, [sig("AAA")])

    def down(ticker):
        raise MarketCapUnavailable("ConnectionError")

    first = run_decisions(conn, T0, PRICES, ["insider"], DecisionRules(), down)
    assert all(d.orders == [] and d.outcomes == [] for d in first)
    assert storage.list_decisions(conn, MAIN_PORTFOLIO) == []

    up = {"AAA": D("500000000")}.get
    second = run_decisions(conn, T0 + timedelta(hours=1), PRICES, ["insider"], DecisionRules(), up)
    assert [[o.ticker for o in d.orders] for d in second] == [["AAA"], ["AAA"]]


def test_run_asks_the_market_cap_once_per_ticker():
    """Haupt- und Schattenportfolio bekommen dieselbe Antwort aus einem Abruf."""
    conn = storage.connect()
    storage.save_new_signals(conn, [sig("AAA")])
    asked = []

    def cap(ticker):
        asked.append(ticker)
        return D("500000000")

    run_decisions(conn, T0, PRICES, ["insider"], DecisionRules(), cap)
    assert asked == ["AAA"]


def test_run_gives_every_portfolio_the_same_failed_lookup():
    """Sonst stellt das Haupt-Portfolio zurück und das Schattenportfolio kauft."""
    conn = storage.connect()
    storage.save_new_signals(conn, [sig("AAA")])
    asked = []

    def flaky(ticker):
        asked.append(ticker)
        if len(asked) == 1:
            raise MarketCapUnavailable("ConnectionError")
        return D("500000000")

    decisions = run_decisions(conn, T0, PRICES, ["insider"], DecisionRules(), flaky)
    assert len(decisions) == 2
    assert all(d.orders == [] and d.outcomes == [] for d in decisions)
    assert asked == ["AAA"]


def _yahoo(monkeypatch, **answers):
    """Ersatz für yfinance.Ticker: je Ticker Antworten in Reihenfolge, Ausnahmen werden geworfen.

    Die letzte Antwort eines Tickers gilt für alle weiteren Abrufe.
    """
    import yfinance

    asked = []
    hidden = []

    class Ticker:
        def __init__(self, ticker):
            self.ticker = ticker

        @property
        def fast_info(self):
            asked.append(self.ticker)
            hidden.append(yfinance.config.debug.hide_exceptions)
            queue = answers[self.ticker]
            answer = queue.pop(0) if len(queue) > 1 else queue[0]
            if isinstance(answer, Exception):
                raise answer
            return {"marketCap": answer}

    monkeypatch.setattr("yfinance.Ticker", Ticker)
    return asked, hidden


REFERENCE = "AAPL"
DOWN = ConnectionError("keine Verbindung")


def test_yahoo_outage_is_not_an_unknown_market_cap(monkeypatch):
    _yahoo(monkeypatch, AAA=[DOWN], **{REFERENCE: [DOWN]})
    with pytest.raises(MarketCapUnavailable, match="ConnectionError"):
        yahoo_market_cap("AAA")


def test_yahoo_without_reference_value_counts_as_outage(monkeypatch):
    _yahoo(monkeypatch, AAA=[KeyError("currentTradingPeriod")], **{REFERENCE: [None]})
    with pytest.raises(MarketCapUnavailable, match="KeyError"):
        yahoo_market_cap("AAA")


def test_ticker_that_always_fails_is_unknown_when_yahoo_works(monkeypatch):
    """TSMWF und CYBN werfen bei gesundem Yahoo immer. Das ist keine Störung."""
    asked, _ = _yahoo(monkeypatch, TSMWF=[KeyError("currentTradingPeriod")],
                      **{REFERENCE: [3e12]})
    assert yahoo_market_cap("TSMWF") is None
    assert asked == ["TSMWF", REFERENCE, "TSMWF"]


def test_single_failed_call_is_asked_again(monkeypatch):
    _yahoo(monkeypatch, AAA=[TimeoutError("timed out"), 5e8], **{REFERENCE: [3e12]})
    assert yahoo_market_cap("AAA") == D("500000000.0")


@pytest.mark.parametrize("answer", [None, float("nan"), 0])
def test_yahoo_without_a_value_is_an_unknown_market_cap(monkeypatch, answer):
    asked, _ = _yahoo(monkeypatch, AAA=[answer])
    assert yahoo_market_cap("AAA") is None
    assert asked == ["AAA"]


def test_yahoo_lookup_does_not_let_yfinance_swallow_errors(monkeypatch):
    """Sonst sieht ein gescheiterter Abruf der Aktienzahl aus wie „unbekannt“."""
    import yfinance

    _, hidden = _yahoo(monkeypatch, AAA=[5e8])
    yahoo_market_cap("AAA")
    assert hidden == [False]
    assert yfinance.config.debug.hide_exceptions is True


def test_holding_period_sells_and_frees_slot():
    buy = Order(MAIN_PORTFOLIO, "AAA", Side.BUY, D("10"), T0 - 91 * DAY, ("s1",), "alt")
    keep = Order(MAIN_PORTFOLIO, "BBB", Side.BUY, D("5"), T0 - 10 * DAY, ("s2",), "neu")
    holdings = holdings_from_orders([buy, keep])
    d = decide(MAIN_PORTFOLIO, [sig("BBB"), sig("CCC")], holdings, T0, PRICES, RULES)
    sell, new = d.orders
    assert (sell.side, sell.ticker, sell.quantity, sell.signal_ids) == (Side.SELL, "AAA", D("10"), ("s1",))
    assert (new.side, new.ticker) == (Side.BUY, "CCC")
    assert ("insider:BBB:0", None, "schon im Depot") in d.outcomes


def test_sale_and_new_purchase_of_one_run_start_a_new_holding():
    """Beide Orders haben dieselbe Zeit. Die zufällige ID darf nicht über die Reihenfolge entscheiden."""
    later = T0 + RULES.holding_period
    buy = Order(MAIN_PORTFOLIO, "AAA", Side.BUY, D("5"), T0, ("s1",), "x")
    sell = Order(MAIN_PORTFOLIO, "AAA", Side.SELL, D("5"), later, ("s1",), "x", id="z")
    again = Order(MAIN_PORTFOLIO, "AAA", Side.BUY, D("7"), later, ("s2",), "x", id="a")

    held = holdings_from_orders([buy, sell, again])["AAA"]

    assert (held.quantity, held.opened_at, held.signal_ids) == (D("7"), later, ("s2",))


def test_holdings_from_orders():
    orders = [
        Order(MAIN_PORTFOLIO, "AAA", Side.BUY, D("10"), T0, ("a",), "x"),
        Order(MAIN_PORTFOLIO, "AAA", Side.BUY, D("5"), T0 + DAY, ("b",), "x"),
        Order(MAIN_PORTFOLIO, "BBB", Side.BUY, D("1"), T0, ("c",), "x"),
        Order(MAIN_PORTFOLIO, "BBB", Side.SELL, D("1"), T0 + DAY, ("c",), "x"),
    ]
    holdings = holdings_from_orders(orders)
    assert list(holdings) == ["AAA"]
    assert holdings["AAA"].quantity == D("15")
    assert holdings["AAA"].opened_at == T0
    assert holdings["AAA"].signal_ids == ("a", "b")


def test_briefing_lists_orders_and_reasons():
    signals = [sig("AAA"), sig("BBB", conf=0.6), sig("CCC"), sig("XXX")]
    briefing = decide(MAIN_PORTFOLIO, signals, {}, T0, PRICES, RULES).briefing
    assert "### Kauf BBB" in briefing
    assert "https://www.sec.gov/BBB/insider/0" in briefing
    assert briefing.index("## Noch offen") < briefing.index("- kein aktueller Kurs: XXX")
    assert "- kein freier Platz: CCC" in briefing


def test_run_decisions_main_and_shadow_once():
    conn = storage.connect()
    storage.save_new_signals(conn, [sig("AAA"), sig("BBB", expert="politik")])
    decisions = run_decisions(conn, T0, PRICES, ["insider", "politik"], RULES)
    assert [d.portfolio for d in decisions] == [MAIN_PORTFOLIO, "shadow:insider", "shadow:politik"]
    assert [o.ticker for o in storage.list_orders(conn, MAIN_PORTFOLIO)] == ["AAA", "BBB"]
    assert [o.ticker for o in storage.list_orders(conn, shadow_portfolio("insider"))] == ["AAA"]
    assert [o.ticker for o in storage.list_orders(conn, shadow_portfolio("politik"))] == ["BBB"]
    rows = storage.list_decisions(conn, MAIN_PORTFOLIO)
    assert [(r["ticker"], r["reason"]) for r in rows] == [("AAA", "gekauft (Rang 1)"), ("BBB", "gekauft (Rang 2)")]
    # Zweiter Lauf: Signale sind entschieden, nichts Neues.
    again = run_decisions(conn, T0 + timedelta(hours=1), PRICES, ["insider", "politik"], RULES)
    assert all(d.orders == [] and d.outcomes == [] for d in again)
    assert len(storage.list_orders(conn)) == 4


def test_save_decision_is_atomic():
    conn = storage.connect()
    storage.save_new_signals(conn, [sig("AAA")])
    d = decide(MAIN_PORTFOLIO, [sig("AAA")], {}, T0, PRICES, RULES)
    bad = d.outcomes + [("unbekannt", None, "x")]  # Fremdschlüssel verletzt
    with pytest.raises(Exception):
        storage.save_decision(conn, MAIN_PORTFOLIO, T0, d.orders, bad)
    assert storage.list_orders(conn) == []


def test_evaluate_reports_per_portfolio_against_etf():
    costs = CostModel(fee_fixed=D("0"), slippage_rate=D("0"), tax_rate=D("0"))
    src = StaticPriceSource(
        {
            "AAA": [(T0, D("10")), (T0 + timedelta(hours=1), D("11")), (T0 + 10 * DAY, D("20"))],
            "ETF": [(T0, D("100")), (T0 + 10 * DAY, D("110"))],
        }
    )
    orders = [
        Order(MAIN_PORTFOLIO, "AAA", Side.BUY, D("100"), T0, ("a",), "x"),
        Order("shadow:insider", "AAA", Side.BUY, D("100"), T0, ("a",), "x"),
    ]
    reports = evaluate(orders, src, "ETF", T0, T0 + 10 * DAY, D("10000"), costs)
    main = reports[0]
    assert main.portfolio == MAIN_PORTFOLIO
    # sofort: 100 Stück zu 10 → +1000; verzögert: zu 11 → +900
    assert main.return_immediate == D("0.1")
    assert main.return_delayed == D("0.09")
    assert main.benchmark_return == D("0.1")
    assert main.approval_cost == D("0.01")
    assert main.verdict is Verdict.BEHIND
    assert [r.portfolio for r in reports] == [MAIN_PORTFOLIO, "shadow:insider"]


@pytest.mark.parametrize(
    ("ret", "bench", "finished", "expected"),
    [
        (D("-0.21"), D("-0.30"), False, Verdict.STOP),
        (D("0.01"), D("0.02"), False, Verdict.BEHIND),
        (D("0.03"), D("0.02"), False, Verdict.RUNNING),
        (D("0.07"), D("0.02"), True, Verdict.GO_LIVE),
        (D("0.04"), D("0.02"), True, Verdict.EXTEND),
        (D("0.01"), D("0.02"), True, Verdict.STOP),
    ],
)
def test_verdict_rules(ret, bench, finished, expected):
    assert verdict(ret, bench, finished) is expected


def test_orders_are_compared_and_saved_under_the_write_lock(tmp_path, monkeypatch):
    """Ohne Sperre könnte ein zweiter Lauf zwischen Vergleich und Speichern Orders anlegen."""
    db = tmp_path / "lauf.sqlite"
    conn = storage.connect(db)
    storage.save_signal(conn, sig("AAA"))
    locked = []
    original = storage.save_decision

    def probe(*args, **kwargs):
        other = sqlite3.connect(db, timeout=0)
        try:
            other.execute("BEGIN IMMEDIATE")
            locked.append(False)
            other.rollback()
        except sqlite3.OperationalError:
            locked.append(True)
        finally:
            other.close()
        return original(*args, **kwargs)

    monkeypatch.setattr(storage, "save_decision", probe)
    run_decisions(conn, T0, PRICES, ["insider"], RULES)
    conn.close()
    assert locked and all(locked)


def test_held_positions_take_up_slots():
    buy = Order(MAIN_PORTFOLIO, "DDD", Side.BUY, D("1"), T0 - DAY, ("alt",), "Kauf")
    d = decide(MAIN_PORTFOLIO, [sig("AAA", conf=0.6), sig("BBB")], holdings_from_orders([buy]), T0, PRICES, RULES)
    # Zwei Plätze, einer ist belegt.
    assert [o.ticker for o in d.orders] == ["AAA"]
    assert d.deferred == [("insider:BBB:0", "kein freier Platz (Rang 2)")]


def test_signal_without_slot_waits_until_it_is_too_old():
    """Der Backtest legt Signale täglich neu vor. Der Betrieb muss dasselbe tun."""
    conn = storage.connect()
    storage.save_new_signals(conn, [sig("AAA", conf=0.6), sig("BBB")])
    rules = replace(RULES, max_positions=1, holding_period=2 * DAY)

    def main(at):
        return run_decisions(conn, at, PRICES, [], rules)[0]

    assert [(o.side, o.ticker) for o in main(T0).orders] == [(Side.BUY, "AAA")]
    assert main(T0 + DAY).orders == []
    later = main(T0 + 2 * DAY)
    assert [(o.side, o.ticker) for o in later.orders] == [(Side.SELL, "AAA"), (Side.BUY, "BBB")]


def test_signal_without_slot_is_rejected_for_good_when_too_old():
    buy = Order(MAIN_PORTFOLIO, "AAA", Side.BUY, D("1"), T0 - DAY, ("alt",), "Kauf")
    old = sig("BBB", observed=T0 - RULES.max_signal_age - timedelta(hours=1))
    rules = replace(RULES, max_positions=1)
    d = decide(MAIN_PORTFOLIO, [old], holdings_from_orders([buy]), T0, PRICES, rules)
    assert d.deferred == [] and [o[0] for o in d.outcomes] == [old.id]


def test_budget_follows_the_account_value():
    d = decide(MAIN_PORTFOLIO, [sig("BBB")], {}, T0, PRICES, RULES, equity=D("5000"))
    assert d.orders[0].quantity == D("122")  # 5000 / 2 * 0.98 / 20 = 122,5


def test_run_takes_the_budget_from_the_delayed_account_after_a_loss():
    conn = storage.connect()
    storage.save_new_signals(conn, [sig("AAA")])
    halved = StaticPriceSource({
        "AAA": [(T0 - DAY, D("10")), (T0, D("10")), (T0 + timedelta(hours=1), D("10")), (T0 + DAY, D("5"))],
        "BBB": [(T0 - DAY, D("20"))],
    })
    run_decisions(conn, T0, halved, [], RULES)
    seen = T0 + timedelta(hours=20)
    signal = replace(sig("BBB"), observed_at=seen, created_at=seen)
    storage.save_new_signals(conn, [signal])

    (order,) = run_decisions(conn, T0 + DAY, halved, [], RULES)[0].orders

    # 490 Stück zu 10 USD, jetzt 5 USD: Vom Startkapital ist gut ein Viertel weg (ohne Kosten 7550).
    assert D("170") <= order.quantity <= D("184")


@pytest.mark.parametrize("price", ["3000", "4900"])
def test_one_share_within_the_budget_is_bought(price):
    # Budget je Position: 10000 / 2 * 0.98 = 4900
    d = decide(MAIN_PORTFOLIO, [sig("EEE")], {}, T0, prices(EEE=price), RULES)
    assert [o.quantity for o in d.orders] == [D("1")]


@pytest.mark.parametrize(
    "bad",
    [
        {"start_cash": D("0")},
        {"max_positions": 0},
        {"holding_period": timedelta(0)},
        {"max_signal_age": timedelta(0)},
    ],
)
def test_rules_reject_values_without_meaning(bad):
    with pytest.raises(ValueError):
        DecisionRules(**bad)


def test_rules_accept_a_single_position():
    assert DecisionRules(max_positions=1).max_positions == 1


def test_a_single_remaining_share_is_still_held():
    buy = Order(MAIN_PORTFOLIO, "AAA", Side.BUY, D("5"), T0 - 2 * DAY, ("s",), "Kauf")
    sell = Order(MAIN_PORTFOLIO, "AAA", Side.SELL, D("4"), T0 - DAY, ("s",), "Verkauf")
    assert holdings_from_orders([buy, sell])["AAA"].quantity == D("1")


def test_signal_created_at_the_time_of_the_run_counts_a_later_one_does_not():
    now = replace(sig("AAA"), created_at=T0)
    later = replace(sig("BBB"), created_at=T0 + timedelta(seconds=1))
    d = decide(MAIN_PORTFOLIO, [now, later], {}, T0, PRICES, RULES)
    assert [o.ticker for o in d.orders] == ["AAA"]
    assert "insider:BBB:0" not in {sid for sid, _, _ in d.outcomes}
