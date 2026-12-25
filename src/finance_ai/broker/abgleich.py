"""Bestandsabgleich: Bestände beim Broker gegen die aus den eigenen Orders.

Jede Abweichung ist ein Grund anzuhalten, bis sie geklärt ist
(docs/WEG-ZUM-ECHTEN-GELD.md, Abschnitt 6). Das Anhalten selbst und der Push
gehören in den Lauf, nicht hierher.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from finance_ai.broker.api import ZERO
from finance_ai.broker.journal import OrderJournal


@dataclass(frozen=True, slots=True)
class Difference:
    ticker: str
    expected: Decimal  # aus den eigenen Orders
    actual: Decimal  # beim Broker


@dataclass(frozen=True, slots=True)
class Reconciliation:
    differences: tuple[Difference, ...] = ()
    # Client-Order-IDs mit unbekanntem Ausgang. Solange es sie gibt, ist der
    # erwartete Bestand nicht sicher.
    unresolved: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.differences and not self.unresolved

    def describe(self) -> str:
        """Ein Satz je Befund, für Protokoll und Benachrichtigung."""
        if self.ok:
            return "Bestände stimmen überein"
        lines = [
            f"{d.ticker}: erwartet {d.expected}, beim Broker {d.actual}" for d in self.differences
        ]
        if self.unresolved:
            lines.append("Ausgang unbekannt bei Order " + ", ".join(self.unresolved))
        return "; ".join(lines)


def reconcile(
    expected: Mapping[str, Decimal],
    actual: Mapping[str, Decimal],
    unresolved: Iterable[str] = (),
) -> Reconciliation:
    """Vergleicht Stückzahlen je Ticker genau, ohne Toleranz."""
    differences = tuple(
        Difference(ticker, expected.get(ticker, ZERO), actual.get(ticker, ZERO))
        for ticker in sorted(expected.keys() | actual.keys())
        if expected.get(ticker, ZERO) != actual.get(ticker, ZERO)
    )
    return Reconciliation(differences, tuple(unresolved))


def reconcile_journal(journal: OrderJournal, now: datetime) -> Reconciliation:
    """Klärt erst offene Orders beim Broker, vergleicht dann die Bestände."""
    journal.sync(now)
    return reconcile(
        journal.expected_positions(),
        journal.broker.positions(),
        (entry.client_order_id for entry in journal.unresolved()),
    )
