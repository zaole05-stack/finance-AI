"""Verbindung vom Konto zum Broker-Adapter."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from finance_ai.broker import Broker
from finance_ai.broker.ibkr import IbkrBroker
from finance_ai.config import ibkr_zugang
from finance_ai.pilot.konto import PilotKonto

OFFEN = "offen"  # Konto ohne Broker: Der Pilot meldet, sendet aber nichts.
IBKR_PAPER = "ibkr-paper"
NAMEN = (OFFEN, IBKR_PAPER)


def broker_fuer(konto: PilotKonto) -> Broker | None:
    """Adapter des Kontos, None ohne Broker. Verbindet noch nicht."""
    return IbkrBroker(ibkr_zugang) if konto.adapter == IBKR_PAPER else None


@contextmanager
def verbunden(broker: Broker | None) -> Iterator[Broker | None]:
    """Trennt die Verbindung am Ende. Der Schein-Broker hat keine."""
    try:
        yield broker
    finally:
        close = getattr(broker, "close", None)
        if close is not None:
            close()
