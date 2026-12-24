"""Grenzwerte, an denen das Urteil des Backtests kippt. Nur ausgedachte Kurse."""

from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import pytest

from finance_ai.core.settings import Settings
from finance_ai.decision.agent import DecisionRules
from finance_ai.evaluation import backtest_runs as runs
from finance_ai.evaluation import measure as m
from finance_ai.evaluation.backtest import Section
from finance_ai.paper_trading.costs import CostModel
from finance_ai.paper_trading.prices import StaticPriceSource
from test_measure import bsignal, series  # pytest legt tests/ in den Suchpfad

PASSED, CLOSE = runs.BacktestVerdict.PASSED, runs.BacktestVerdict.CLOSE
RULES = DecisionRules()


@pytest.mark.parametrize(
    ("mean", "single", "low", "expected"),
    [
        ("0.05", "0.01", 0.001, PASSED),  # genau 5 Prozentpunkte reichen
        ("0.0499", "0.01", 0.001, CLOSE),
        ("0.05", "0", 0.001, CLOSE),  # Einzelsignale müssen vorn liegen
        ("0.05", "0.01", 0.0, CLOSE),  # Intervall muss über null beginnen
        ("0.05", "0.01", None, CLOSE),
    ],
)
def test_verdict_at_the_limits(mean, single, low, expected):
    windows = m.Summary(100, D(mean), 0.8, 0.8)

    assert runs.verdict(windows, D(single), low, runs.WindowRule.FIVE_PP) is expected


def test_interval_cuts_two_and_a_half_percent_on_each_side(monkeypatch):
    monkeypatch.setattr(m, "bootstrap_means", lambda results, draws, seed: list(range(draws)))

    assert m.bootstrap_ci([], draws=1001) == (25, 975)


def test_percentage_fee_is_part_of_the_budget():
    costs = CostModel(fee_rate=D("0.01"), slippage_rate=D("0"), tax_rate=D("0"))

    # Bezahlt werden genau 1000 USD samt Gebühr, also ist alles weg.
    assert m.round_trip_return(D("10"), D("0"), costs, D("1000")) == pytest.approx(D("-1"))
    # 999 / 1,01 = 989,1089 USD in Aktien → 1186,9307 − 1 − 11,8693 = 1174,0614.
    assert m.round_trip_return(D("10"), D("12"), costs, D("1000")) == pytest.approx(D("0.1740614"))


def test_rule_limits_are_inclusive():
    assert m.eligible(bsignal(cap=RULES.max_market_cap), RULES)
    assert not m.eligible(bsignal(cap=RULES.max_market_cap + 1), RULES)
    assert m.eligible(bsignal(confidence=RULES.min_confidence), RULES)


def test_new_year_2019_belongs_to_the_second_half():
    first, last = date(2018, 12, 3), date(2019, 6, 28)
    prices = StaticPriceSource({t: series(first, last, "10") for t in ("ABC", "IWM")})
    old, new = bsignal(day=date(2018, 12, 31)), bsignal(day=date(2019, 1, 1))
    new = replace(new, signal=replace(new.signal, id="insider:neu"))
    r = runs.regelwerk_from_settings(
        Settings(rules=RULES, benchmark_ticker="IWM"), runs.WindowRule.FIVE_PP
    )
    starts = {Section.STRESS: [], Section.VERDICT: []}

    parts, _, _ = runs._measure(
        [old, new], prices, r, m.Tier.REALISTIC, "IWM", r.costs, starts, draws=10
    )

    for name in ("Urteil 2011–2018", "Urteil 2019–2026"):
        single = parts[name]["Einzelsignale"]
        assert (single["Anzahl"], single["weggefallen"]) == (1, 0)
