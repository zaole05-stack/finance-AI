"""Hält den Lauf unter der Abfragegrenze des Brokers und protokolliert dessen Fehler.

Alpaca erlaubt 200 Abfragen je Minute und Konto. Jeder Aufruf zählt hier mit den
Abfragen, die der Alpaca-Adapter dafür höchstens stellt. Ist das Guthaben verbraucht,
setzt der Lauf Schritte aus, bis es nachgewachsen ist. Käufe zählen mit, warten aber
nicht: Eine Meldung ist nach 30 Sekunden wertlos. Fehlt nach dem Start oder einem 429
noch ein Schritt und läuft ein Verkauf, entfällt der Kauf bei verbrauchtem Guthaben.
Nach einem 429 geht 20 Sekunden lang gar keine Abfrage hinaus, auch nicht für einen Kauf.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from finance_ai.broker.api import AbfrageLimit, BrokerError, KuendbarerBroker, NotSent
from finance_ai.core.models import Side

# Höchstens VORRAT + 60 * JE_SEKUNDE + ein überzogener Schritt je Minute. Ein Schritt mit
# zehn hängenden Orders braucht gut 60 Abfragen.
VORRAT = 30.0
JE_SEKUNDE = 1.5
PAUSE = timedelta(seconds=20)  # nach einem 429

log = logging.getLogger(__name__)


class Bremse:
    def __init__(self, *, pause: bool = True) -> None:
        self._pause = pause  # False: Nach einem 429 geht die nächste Abfrage trotzdem hinaus
        self._guthaben = VORRAT
        self._stand: datetime | None = None
        self._gemeldet: str | None = None
        self._limit: str | None = None  # Text des 429, solange die Pause dauert
        self._limit_seit: datetime | None = None  # ab dem nächsten Schritt oder Kauf
        self.fehler = 0  # Zahl der gescheiterten Aufrufe, auch der vom Journal abgefangenen
        # Nach dem Start und nach einem 429 fehlt, was inzwischen beim Broker geschah.
        self.schritt_vor_kauf = True

    def weiter(self, now: datetime) -> None:
        """Stellt die Uhr: Guthaben wächst nach, eine abgelaufene Pause endet."""
        if self._stand is not None:
            vergangen = max((now - self._stand).total_seconds(), 0.0)
            self._guthaben = min(VORRAT, self._guthaben + vergangen * JE_SEKUNDE)
        self._stand = now
        if self._limit is not None:
            self._limit_seit = self._limit_seit or now
            if now - self._limit_seit >= PAUSE:
                self._limit = self._limit_seit = None

    @property
    def pausiert(self) -> bool:
        return self._limit is not None

    def frei(self, now: datetime) -> bool:
        """Ob jetzt ein Schritt laufen darf."""
        self.weiter(now)
        return not self.pausiert and self._guthaben > 0

    def pruefen(self) -> None:
        """Wirft `AbfrageLimit`, solange die Pause nach einem 429 dauert."""
        if self._limit is not None:
            raise AbfrageLimit(self._limit)

    def rufen[T](self, abfragen: int, aufruf: Callable[..., T], *args, **kwargs) -> T:
        self.pruefen()
        self._guthaben -= abfragen
        try:
            ergebnis = aufruf(*args, **kwargs)
        except BrokerError as error:
            self.fehler += 1
            if isinstance(error, AbfrageLimit) or isinstance(error.__cause__, AbfrageLimit):
                self._guthaben = min(self._guthaben, -PAUSE.total_seconds() * JE_SEKUNDE)
                self.schritt_vor_kauf = True
                if self._pause:
                    self._limit, self._limit_seit = str(error), None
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
        try:
            self._bremse.pruefen()
        except AbfrageLimit as error:
            # Nur so weiß das Journal, dass die Order nachweislich nicht hinausging.
            raise NotSent(str(error)) from error
        # Vorher liest der Adapter beim Kauf Kurs und Bargeld, beim Verkauf den Bestand.
        abfragen = 3 if side is Side.BUY else 2
        return self._bremse.rufen(
            abfragen, self._broker.place_order, client_order_id, ticker, side, quantity)

    def order_status(self, client_order_id, **kwargs):
        return self._bremse.rufen(1, self._broker.order_status, client_order_id, **kwargs)

    def cancel_order(self, client_order_id):
        # Stand, Storno, Stand.
        return self._bremse.rufen(3, self._broker.cancel_order, client_order_id)
