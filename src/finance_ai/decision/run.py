"""Ein Entscheidungslauf über Haupt-Portfolio und Schattenportfolios.

Das Haupt-Portfolio entscheidet über die Signale aller Experten. Jedes
Schattenportfolio bekommt nur die Signale eines Experten und dieselben Regeln.
So zeigt der Vergleich, ob die Kombination besser ist als jeder Experte allein.
"""

from __future__ import annotations

import sqlite3
import json
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal

from finance_ai.core import storage
from finance_ai.core.models import EXCLUDED_PATTERNS, MAIN_PORTFOLIO, Order, shadow_portfolio
from finance_ai.core.testrun import PortfolioSpec, TestRun
from finance_ai.decision.agent import (
    Decision,
    DecisionRules,
    MarketCapLookup,
    MarketCapUnavailable,
    decide,
    holdings_from_orders,
)
from finance_ai.decision.regelwerk import CodeRulesChangedError, changed_rules, code_rules
from finance_ai.paper_trading.costs import CostModel
from finance_ai.paper_trading.engine import simulate
from finance_ai.paper_trading.market_data import CachedPriceSource
from finance_ai.paper_trading.prices import NoPriceError, PriceSource


class ConcurrentRunError(RuntimeError):
    """Ein zweiter Lauf hat dieselben Portfolios gleichzeitig bearbeitet."""


def run_decisions(
    conn: sqlite3.Connection,
    at: datetime,
    prices: PriceSource,
    experts: Iterable[str],
    rules: DecisionRules = DecisionRules(),
    market_cap: MarketCapLookup | None = None,
    costs: CostModel = CostModel(),
) -> list[Decision]:
    """Entscheidet für alle Portfolios über offene Signale und speichert das Ergebnis.

    Portfolios ohne Testlauf (`main`, `shadow:<experte>`). Für einen Testlauf
    `run_test_run` verwenden.
    """
    # Beschluss 16 und E3: gilt auch im Lauf ohne Testlauf.
    portfolios = [(MAIN_PORTFOLIO, PortfolioSpec(MAIN_PORTFOLIO, exclude_tags=EXCLUDED_PATTERNS))]
    for e in experts:
        name = shadow_portfolio(e)
        spec = PortfolioSpec(name, experts=frozenset({e}), exclude_tags=EXCLUDED_PATTERNS)
        portfolios.append((name, spec))
    return _decide_all(conn, at, prices, portfolios, rules, costs, market_cap, since=None)


def run_test_run(
    conn: sqlite3.Connection,
    run: TestRun,
    at: datetime,
    prices: PriceSource,
    market_cap: MarketCapLookup | None = None,
) -> list[Decision]:
    """Entscheidungslauf für einen Testlauf mit dessen eingefrorenen Regeln.

    Nur Signale ab Beginn des Testlaufs zählen. Ein beendeter Testlauf nimmt
    keine Entscheidungen mehr an. Weichen die Regeln im Code vom Stand beim
    Anlegen ab, auch nicht: Dann misst der Testlauf eine andere Strategie.
    """
    if run.is_ended:
        raise ValueError(f"Testlauf {run.id} ist beendet")
    changed = changed_rules(json.loads(run.code_rules), code_rules())
    if changed:
        raise CodeRulesChangedError(
            f"Testlauf {run.id}: Regeln im Code geändert seit dem Start ({', '.join(changed)}). "
            "Neuen Testlauf anlegen oder die Änderung zurücknehmen."
        )
    if at < run.started_at:
        raise ValueError(f"Testlauf {run.id} beginnt erst {run.started_at.isoformat()}")
    if run.settings.rules.max_market_cap is not None and market_cap is None:
        # Ohne Abfrage prüft decide() den Börsenwert nicht. Der Testlauf liefe
        # dann still ohne die eingefrorene Grenze.
        raise ValueError(
            f"Testlauf {run.id} hat eine Börsenwert-Grenze, aber keine Börsenwert-Abfrage"
        )
    portfolios = [(run.portfolio(spec), spec) for spec in run.portfolios]
    return _decide_all(
        conn, at, prices, portfolios, run.settings.rules, run.settings.costs, market_cap,
        since=run.started_at,
    )


def _decide_all(
    conn: sqlite3.Connection,
    at: datetime,
    prices: PriceSource,
    portfolios: Iterable[tuple[str, PortfolioSpec]],
    rules: DecisionRules,
    costs: CostModel,
    market_cap: MarketCapLookup | None,
    since: datetime | None,
) -> list[Decision]:
    if market_cap is not None:
        market_cap = _once_per_ticker(market_cap)
    decisions = []
    for portfolio, spec in portfolios:
        pending = storage.pending_signals(conn, portfolio, at, experts=spec.experts, since=since)
        reasons = {s.id: spec.tag_rejection(s) for s in pending}
        signals = [s for s in pending if reasons[s.id] is None]
        orders = storage.list_orders(conn, portfolio)
        holdings = holdings_from_orders(orders)
        equity = _equity(orders, at, prices, rules, costs)
        decision = decide(portfolio, signals, holdings, at, prices, rules, market_cap, equity)
        filtered = [s for s in pending if reasons[s.id] is not None]
        if filtered:
            decision = replace(
                decision,
                outcomes=decision.outcomes + [(s.id, None, reasons[s.id]) for s in filtered],
                signals=decision.signals | {s.id: s for s in filtered},
            )
        with conn:
            # Entschieden wird ohne Sperre, denn der Börsenwert kommt aus dem Netz.
            # Hat inzwischen ein anderer Lauf Orders angelegt, stimmt der Bestand
            # nicht mehr, und dieselbe Position würde zweimal verkauft.
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            if storage.list_orders(conn, portfolio) != orders:
                raise ConcurrentRunError(
                    f"{portfolio}: Ein anderer Lauf hat inzwischen Orders angelegt. "
                    "Nichts gespeichert, der nächste Lauf entscheidet neu."
                )
            storage.save_decision(conn, portfolio, at, decision.orders, decision.outcomes)
        decisions.append(decision)
    return decisions


def _equity(
    orders: list[Order], at: datetime, prices: PriceSource, rules: DecisionRules, costs: CostModel
) -> Decimal:
    """Depotwert nach Verkauf aller Bestände, Stand `at`.

    Maßgeblich ist das verzögerte Konto: Es bildet die Freigabe durch den Nutzer ab.
    """
    if not orders:
        return rules.start_cash
    accounts = simulate(orders, prices, rules.start_cash, costs, until=at)
    return accounts[orders[0].portfolio].delayed.liquidation_value(at, prices)


def _once_per_ticker(lookup: MarketCapLookup) -> MarketCapLookup:
    """Ein Abruf je Ticker und Lauf. Alle Portfolios bekommen dieselbe Antwort, auch den Fehler."""
    answers: dict[str, Decimal | None | MarketCapUnavailable] = {}

    def cached(ticker: str) -> Decimal | None:
        if ticker not in answers:
            try:
                answers[ticker] = lookup(ticker)
            except MarketCapUnavailable as error:
                answers[ticker] = error
        answer = answers[ticker]
        if isinstance(answer, MarketCapUnavailable):
            raise answer
        return answer

    return cached


def download_recent_prices(
    source: CachedPriceSource, tickers: Iterable[str], at: datetime, days: int = 7
) -> list[str]:
    """Lädt Stundenkurse der letzten Tage. Gibt die Ticker ohne Kurse zurück."""
    missing = []
    for ticker in sorted(set(tickers)):
        try:
            source.download(ticker, at - timedelta(days=days), at)
        except NoPriceError:
            missing.append(ticker)
    return missing
