"""Daten für den Dashboard-Tab „Testläufe“, ohne Streamlit (BEREICH-A.md, Offen 7).

Liest nur. Ausgewertet werden allein die Orders des Testlaufs, mit seinen
eingefrorenen Einstellungen. Die Übersicht rechnet dagegen mit den heutigen
Einstellungen, ihre Zahlen können deshalb abweichen.

Das Urteil aus `evaluate` fehlt hier mit Absicht: Es folgt noch der Regel mit
6 Monaten und 20 % Verlustgrenze, die seit dem 25.12.2026 überholt ist.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from finance_ai.betrieb import OperationRun, list_operation_runs
from finance_ai.core import storage
from finance_ai.core.bugfixes import BugFix, list_bugfixes
from finance_ai.core.models import Order, Side
from finance_ai.core.testrun import PortfolioSpec, TestRun, list_test_runs
from finance_ai.decision.regelwerk import changed_rules, code_rules
from finance_ai.evaluation.report import PortfolioReport, evaluate
from finance_ai.paper_trading.engine import DEFAULT_APPROVAL_DELAY, has_quote
from finance_ai.paper_trading.prices import NoPriceError, PriceSource

WITHOUT_QUOTE_AFTER = timedelta(days=7)  # etwa 5 Handelstage


@dataclass(frozen=True, slots=True)
class PortfolioRow:
    key: str
    signals: str  # welche Signale das Portfolio bekommt
    counts_for_verdict: bool
    report: PortfolioReport | None  # None: noch keine Orders oder Kurse fehlen


@dataclass(frozen=True, slots=True)
class TestRunView:
    __test__ = False  # Kein Test, auch wenn der Name so beginnt.

    run: TestRun
    at: datetime
    portfolios: list[PortfolioRow]
    rules: list[dict[str, str]]
    changed_rules: list[str]  # Regeln im Code, die vom eingefrorenen Stand abweichen
    operations: list[OperationRun]
    bugfixes: list[BugFix]
    without_quote: list[str]  # Orders, die schon lange auf einen Kurs warten
    error: str | None


def list_runs(conn: sqlite3.Connection) -> list[TestRun]:
    """Alle Testläufe, neuester zuerst."""
    return list_test_runs(conn)[::-1]


def view(conn: sqlite3.Connection, run: TestRun, prices: PriceSource, at: datetime) -> TestRunView:
    """Stand zum Zeitpunkt `at`, bei einem beendeten Testlauf der Endstand."""
    settings = run.settings
    orders = [o for s in run.portfolios for o in storage.list_orders(conn, run.portfolio(s))]
    without_quote = _without_quote(orders, prices, at)
    if run.is_ended:
        at = _final(run, orders, prices, at)
    reports: dict[str, PortfolioReport] = {}
    missing: dict[str, None] = {}  # jede Meldung einmal, in der Reihenfolge der Portfolios
    for portfolio in map(run.portfolio, run.portfolios):
        try:
            for report in evaluate(
                storage.list_orders(conn, portfolio), prices, settings.benchmark_ticker,
                run.started_at, at, settings.rules.start_cash, settings.costs,
            ):
                reports[portfolio] = report
        except NoPriceError as error:
            missing[str(error)] = None
    frozen = json.loads(run.code_rules)
    return TestRunView(
        run=run,
        at=at,
        portfolios=[
            PortfolioRow(s.key, _signals(s), s.counts_for_verdict, reports.get(run.portfolio(s)))
            for s in run.portfolios
        ],
        rules=_rules(run, frozen),
        changed_rules=changed_rules(frozen, code_rules()),
        operations=list_operation_runs(conn, run.id),
        bugfixes=list_bugfixes(conn, run.id),
        without_quote=without_quote,
        error=f"Kurse fehlen: {' '.join(missing)}" if missing else None,
    )


def _final(run: TestRun, orders: list[Order], prices: PriceSource, at: datetime) -> datetime:
    """Endstand: sobald die letzte Order ausgeführt ist, frühestens das Ende des Testlaufs.

    Orders kurz vor dem Ende laufen erst mit dem nächsten Kursbalken danach. Ohne diese
    Grenze schwankte das Ergebnis weiter mit den Kursen.
    """
    final = run.ended_at
    for order in orders:
        for shift in (timedelta(0), DEFAULT_APPROVAL_DELAY):
            try:
                final = max(final, prices.first_at_or_after(order.ticker, order.created_at + shift)[0])
            except NoPriceError:
                pass  # bleibt offen, zählt auch später nicht mit
    return min(final, at)


def _without_quote(orders: list[Order], prices: PriceSource, at: datetime) -> list[str]:
    """Orders, die nach 7 Tagen keinen Kurs haben, etwa nach einem Delisting."""
    late = {
        f"{o.ticker} ({'Kauf' if o.side is Side.BUY else 'Verkauf'} vom {o.created_at:%d.%m.%Y})": None
        for o in orders
        if o.created_at <= at - WITHOUT_QUOTE_AFTER
        and not has_quote(prices, o.ticker, o.created_at + DEFAULT_APPROVAL_DELAY, at)
    }
    return list(late)


def _signals(spec: PortfolioSpec) -> str:
    parts = [", ".join(sorted(spec.experts)) if spec.experts else "alle Experten"]
    if spec.include_tags:
        parts.append(f"nur {' oder '.join(sorted(spec.include_tags))}")
    if spec.exclude_tags:
        parts.append(f"ohne {', '.join(sorted(spec.exclude_tags))}")
    return ", ".join(parts)


def _rules(run: TestRun, frozen: dict) -> list[dict[str, str]]:
    rules, costs = run.settings.rules, run.settings.costs
    cap = rules.max_market_cap
    rows = [
        ("Vergleichs-ETF", run.settings.benchmark_ticker),
        ("Startkapital", f"{_number(rules.start_cash)} USD"),
        ("Positionen höchstens", str(rules.max_positions)),
        ("Haltedauer", f"{rules.holding_period.days} Tage"),
        ("Signal höchstens so alt", f"{rules.max_signal_age.days} Tage"),
        ("Mindest-Konfidenz", str(rules.min_confidence)),
        ("Börsenwert höchstens", "keine Grenze" if cap is None else f"{_number(cap)} USD"),
        ("Gebühr je Order", f"{_number(costs.fee_fixed)} USD"),
        ("Gebühr vom Volumen", _percent(costs.fee_rate)),
        ("Slippage", _percent(costs.slippage_rate)),
        ("Steuer auf Gewinne", _percent(costs.tax_rate)),
    ]
    for group, entries in frozen.items():
        rows += [
            (f"{group}.{name}", ", ".join(map(str, v)) if isinstance(v, list) else str(v))
            for name, v in entries.items()
        ]
    return [{"Regel": name, "Wert": value} for name, value in rows]


def _number(value: Decimal) -> str:
    return f"{value.normalize():f}"


def _percent(value: Decimal) -> str:
    return f"{_number(value * 100)} %"
