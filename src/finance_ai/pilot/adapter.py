"""Verbindung vom Konto zum Broker-Adapter."""

from __future__ import annotations

from finance_ai.broker import Broker
from finance_ai.pilot.konto import PilotKonto


def broker_fuer(konto: PilotKonto) -> Broker | None:
    """Adapter des Kontos. Heute immer None: Der Broker ist noch nicht gewählt (E2)."""
    return None
