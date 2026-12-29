"""Schnittstelle zu einem Broker, unabhängig vom Anbieter.

Der Rest des Systems kennt nur diese Schnittstelle, jeder Anbieter ist eine
eigene Klasse. Gewählt ist Interactive Brokers (`ibkr.py`).

Jede Order trägt eine eigene Client-Order-ID. Über sie fragt das System später
den Status ab, auch wenn die Antwort auf das Senden nie ankam.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Protocol, runtime_checkable

from finance_ai.core.models import Side

ZERO = Decimal(0)


class OrderStatus(StrEnum):
    # Nur im Journal: Absicht gespeichert, Ausgang beim Broker unbekannt.
    PENDING = "pending"
    # Nur im Journal: Der Broker kennt die ID nicht, die Order kam nie an.
    LOST = "lost"
    OPEN = "open"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    REJECTED = "rejected"
    CANCELLED = "cancelled"

    @property
    def is_final(self) -> bool:
        """Ändert sich nicht mehr. Eine teilweise ausgeführte Order ist noch offen."""
        return self in _FINAL


_FINAL = frozenset(
    {OrderStatus.LOST, OrderStatus.FILLED, OrderStatus.REJECTED, OrderStatus.CANCELLED}
)


@dataclass(frozen=True, slots=True)
class BrokerOrder:
    """Stand einer Order beim Broker."""

    client_order_id: str
    ticker: str
    side: Side
    quantity: Decimal
    status: OrderStatus
    filled_quantity: Decimal = ZERO
    # Durchschnittskurs der bisher ausgeführten Stück.
    avg_price: Decimal | None = None
    reason: str = ""
    broker_order_id: str | None = None


class BrokerError(Exception):
    """Der Broker ist nicht erreichbar oder antwortet mit einem Fehler."""


class AbfrageLimit(BrokerError):
    """Zu viele Abfragen je Minute. Wer weiter fragt, bleibt gesperrt."""


class OutcomeUnknown(BrokerError):
    """Die Order ging hinaus, die Antwort fehlt: unklar, ob der Broker sie hat.

    Wer das fängt, darf die Order nicht erneut senden, sondern muss den Status
    über die Client-Order-ID abfragen.
    """


class NotProvable(BrokerError):
    """Der Broker ist erreichbar, kann aber nicht mehr belegen, was aus einer Order wurde.

    Dann bleibt nur, den Ausgang von Hand einzutragen (`order-klaeren`).
    """


FREMD = "FREMD:"  # Anfang des Schlüssels für Bestand, der keine US-Aktie ist


class NotSent(BrokerError):
    """Die Order ging nachweislich nicht hinaus, das Hindernis ist vorübergehend.

    Wer das fängt, darf sie unter derselben Client-Order-ID später noch einmal senden.
    """


@runtime_checkable
class Broker(Protocol):
    def account_value(self) -> Decimal:
        """Bargeld plus Bestände, wie der Broker sie bewertet."""

    def cash(self) -> Decimal: ...

    def positions(self) -> dict[str, Decimal]:
        """Stückzahl je Ticker. Ticker ohne Bestand fehlen."""

    def place_order(
        self, client_order_id: str, ticker: str, side: Side, quantity: Decimal
    ) -> BrokerOrder:
        """Gibt eine Market-Order auf.

        Eine Ablehnung kommt als Status `REJECTED` zurück, nicht als Fehler. Sie ist
        endgültig. `NotSent`, wenn gerade nichts hinausgehen konnte (Störung, Börse zu).
        `OutcomeUnknown`, wenn unklar bleibt, ob die Order ankam.
        """

    def order_status(
        self, client_order_id: str, *, seit: datetime | None = None,
        stueck: Decimal | None = None,
    ) -> BrokerOrder | None:
        """Stand der Order. None: Der Broker kennt die ID nicht.

        None ist eine Zusage, das Journal gibt die Order daraufhin auf. Reicht die
        Auskunft des Brokers nicht bis `seit` (Zeitpunkt des Sendens) zurück, muss
        er stattdessen `BrokerError` werfen. `stueck` ist die bestellte Menge.
        """


@runtime_checkable
class KuendbarerBroker(Broker, Protocol):
    """Broker, der offene Orders auch stornieren kann."""

    def cancel_order(self, client_order_id: str) -> BrokerOrder | None:
        """Storniert den offenen Rest. Gibt den Stand danach zurück.

        Der Stand kann noch offen sein, wenn der Broker die Stornierung erst
        annimmt. Eine abgeschlossene Order bleibt, wie sie ist. None: Der
        Broker kennt die ID nicht.
        """
