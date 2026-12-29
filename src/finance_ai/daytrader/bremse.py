"""Hält den Lauf unter der Abfragegrenze des Brokers und protokolliert dessen Fehler.

Alpaca erlaubt 200 Abfragen je Minute und Konto. Jeder Aufruf zählt hier mit den
Abfragen, die der Alpaca-Adapter dafür höchstens stellt. Ist das Guthaben verbraucht,
setzt der Lauf Schritte aus, bis es nachgewachsen ist. Käufe zählen mit, warten aber
nicht: Eine Meldung ist nach 30 Sekunden wertlos.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from finance_ai.broker.api import AbfrageLimit, BrokerError, KuendbarerBroker
from finance_ai.core.models import Side

# Höchstens VORRAT + 60 * JE_SEKUNDE + ein überzogener Schritt je Minute. Ein Schritt mit
# zehn hängenden Orders braucht gut 60 Abfragen.
VORRAT = 30.0
JE_SEKUNDE = 1.5
PAUSE = timedelta(seconds=20)  # nach einem 429

log = logging.getLogger(__name__)


class Bremse:
    def __init__(self) -> None:
        self._guthaben = VORRAT
        self._stand: datetime | None = None
        self._gemeldet: str | None = None

    def frei(self, now: datetime) -> bool:
        """Ob jetzt ein Schritt laufen darf."""
        if self._stand is not None:
            vergangen = max((now - self._stand).total_seconds(), 0.0)
            self._guthaben = min(VORRAT, self._guthaben + vergangen * JE_SEKUNDE)
        self._stand = now
        return self._guthaben > 0

    def rufen[T](self, abfragen: int, aufruf: Callable[..., T], *args, **kwargs) -> T:
        self._guthaben -= abfragen
        try:
            ergebnis = aufruf(*args, **kwargs)
        except BrokerError as error:
            if isinstance(error, AbfrageLimit) or isinstance(error.__cause__, AbfrageLimit):
                self._guthaben = min(self._guthaben, -PAUSE.total_seconds() * JE_SEKUNDE)
            # Auch das Journal fängt Fehler ab. Ein anhaltender soll nicht jede Sekunde dastehen.
            if str(error) != self._gemeldet:
                self._gemeldet = str(error)
                log.warning("Broker: %s", error)
            raise
        self._gemeldet = None
        return ergebnis


class GebremsterBroker:
    """`KuendbarerBroker`, dessen Aufrufe die Bremse zählt."""

    def __init__(self, broker: KuendbarerBroker, bremse: Bremse):
        self._broker = broker
        self._bremse = bremse

    def account_value(self):
        return self._bremse.rufen(1, self._broker.account_value)

    def cash(self):
        return self._bremse.rufen(1, self._broker.cash)

    def positions(self):
        return self._bremse.rufen(1, self._broker.positions)

    def place_order(self, client_order_id, ticker, side, quantity):
        # Vorher liest der Adapter beim Kauf Kurs und Bargeld, beim Verkauf den Bestand.
        abfragen = 3 if side is Side.BUY else 2
        return self._bremse.rufen(
            abfragen, self._broker.place_order, client_order_id, ticker, side, quantity)

    def order_status(self, client_order_id, **kwargs):
        return self._bremse.rufen(1, self._broker.order_status, client_order_id, **kwargs)

    def cancel_order(self, client_order_id):
        # Stand, Storno, Stand.
        return self._bremse.rufen(3, self._broker.cancel_order, client_order_id)
