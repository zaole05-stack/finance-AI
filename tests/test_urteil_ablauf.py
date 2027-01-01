"""Welche Stufe das Urteil bestimmt und welche Tage ein Fenster umfasst. Nur ausgedachte Kurse."""

from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal as D

import pytest

from finance_ai.core.settings import Settings
from finance_ai.data.form4 import Transaction
from finance_ai.data.sec_edgar import EASTERN
from finance_ai.decision.agent import DecisionRules
from finance_ai.evaluation import backtest as bt
from finance_ai.evaluation import backtest_runs as runs
from finance_ai.evaluation import measure as m
from finance_ai.paper_trading.prices import StaticPriceSource
from test_backtest import DAY, filing
from test_measure import at_open, bsignal, series

VERDICT = bt.Section.VERDICT


def regelwerk():
    settings = Settings(rules=DecisionRules(), benchmark_ticker="IWM")
    return runs.regelwerk_from_settings(settings, runs.WindowRule.FIVE_PP)


def test_only_the_realistic_tier_decides(monkeypatch):
    means = {m.Tier.OPTIMISTIC: "0.10", m.Tier.REALISTIC: "0.01", m.Tier.WORST: "-0.10"}

    def measured(signals, prices, r, tier, etf, costs, starts, draws):
        key = (m.Summary(100, D(means[tier]), 1.0, 1.0), D("0.01"), 0.001)
        trace = {"Fenster": {"Stufe": tier.value}, "Signale": {}}
        return {VERDICT.value: {}}, {VERDICT.value: key}, trace

    monkeypatch.setattr(runs, "_measure", measured)
    result = runs.compute([], None, regelwerk())

    assert result.details["Urteil je Stufe"] == {
        m.Tier.OPTIMISTIC.value: runs.BacktestVerdict.PASSED.value,
        m.Tier.REALISTIC.value: runs.BacktestVerdict.CLOSE.value,
        m.Tier.WORST.value: runs.BacktestVerdict.FAILED.value,
    }
    assert result.verdict is runs.BacktestVerdict.CLOSE
    assert result.details["Fensterverlauf"] == {"Stufe": m.Tier.REALISTIC.value}


def test_window_has_every_trading_day_before_its_end():
    prices = StaticPriceSource({"IWM": series(date(2015, 2, 25), date(2015, 3, 12), "100")})

    days = m._trading_days(prices, "IWM", date(2015, 3, 2), date(2015, 3, 10))

    # Mo–Fr und Mo. Der Tag des Endes gehört schon zum nächsten Fenster.
    assert days == [at_open(date(2015, 3, d)) for d in (2, 3, 4, 5, 6, 9)]


def test_signal_without_price_switches_to_its_fixed_value_after_the_holding_period():
    s = bsignal(status=bt.SignalStatus.NO_PRICE, case=bt.MissingPrice.BANKRUPTCY, reported=D("10"))
    holding = timedelta(days=91)
    prices = m.TierPrices(StaticPriceSource({}), [s], m.Tier.WORST, holding)
    key, start = m.fixed_key(s), s.signal.observed_at
    second = timedelta(seconds=1)

    assert prices.last_at_or_before(key, start) == (start, D("10"))
    assert prices.last_at_or_before(key, start + holding - second)[1] == D("10")
    assert prices.last_at_or_before(key, start + holding)[1] == 0
    assert prices.first_at_or_after(key, start + holding)[1] == 0
    with pytest.raises(m.NoPriceError):
        prices.last_at_or_before(key, start - second)


def test_signals_count_from_midnight_after_the_filing_day():
    assert m._next_day(date(2015, 3, 6)) == datetime.combine(date(2015, 3, 7), time(0), tzinfo=EASTERN)


def test_reported_price_ignores_sales_and_gifts():
    f = filing()
    (buy,) = f.form4.transactions
    other = (Transaction("S", False, D("100"), D("50"), DAY), Transaction("G", True, D("100"), D("70"), DAY),
             Transaction("P", False, D("100"), D("90"), DAY))
    f = replace(f, form4=replace(f.form4, transactions=(*other, buy)))

    assert bt._reported_price(f) == D("10")


def test_size_classes_start_at_their_lower_bound():
    limit = D("2000000000")

    assert runs._cap_class(D("49999999"), limit) == "unter 50 Mio. USD"
    assert runs._cap_class(D("50000000"), limit) == "50–300 Mio. USD"
    assert runs._cap_class(D("300000000"), limit) == "300 Mio. USD bis Grenze"
    assert runs._cap_class(D("300000000"), None) == "ab 300 Mio. USD"


def test_coverage_uses_the_limits_of_the_rules_inclusively():
    r = regelwerk()
    signals = [bsignal(cap=r.rules.max_market_cap, confidence=r.rules.min_confidence)]

    assert runs.coverage(signals, r)["Zielsegment"]["messbar"] == 1


@pytest.mark.parametrize(
    ("start", "end", "quarters"),
    [
        # Erster und letzter Tag eines Quartals gehören dazu, das Nachbarquartal nicht.
        (date(2012, 1, 1), date(2012, 3, 31), {"2012q1"}),
        (date(2012, 3, 31), date(2012, 4, 1), {"2012q1", "2012q2"}),
        (date(2012, 4, 1), date(2012, 6, 30), {"2012q2"}),
        (date(2011, 12, 31), date(2012, 10, 1), {"2011q4", "2012q1", "2012q2", "2012q3", "2012q4"}),
    ],
)
def test_backtest_loads_exactly_the_quarters_it_touches(start, end, quarters):
    # Dazu immer die drei Vorjahre, aus denen Routinekäufer erkannt werden.
    history = {f"{y}q{q}" for y in range(start.year - 3, start.year) for q in range(1, 5)}
    assert runs._quarters(replace(regelwerk(), start=start, end=end)) == history | quarters


def test_rules_without_size_limit_have_their_own_fingerprint():
    r = regelwerk()
    free = replace(r, rules=replace(r.rules, max_market_cap=None))

    assert free.canonical()["Börsenwert_Grenze"] is None
    assert r.canonical()["Börsenwert_Grenze"] == str(r.rules.max_market_cap)
    assert runs.fingerprint(free) != runs.fingerprint(r)


def test_window_level_with_the_etf_is_not_ahead():
    assert m.summarize([D("0"), D("0.01")]).share_ahead == 0.5


def test_windows_start_monthly_and_end_within_their_section():
    starts = m.window_starts(VERDICT)

    assert starts[0] == m.VERDICT_START
    assert all(b == m.add_months(a, 1) for a, b in zip(starts, starts[1:], strict=False))
    # Das Ende zählt nicht mehr mit, der Tag nach `bt.END` wäre also noch erlaubt.
    assert m.add_months(starts[-1], m.WINDOW_MONTHS) <= bt.END + timedelta(days=1)
    assert len(starts) >= 177
