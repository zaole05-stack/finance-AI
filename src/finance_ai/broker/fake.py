"""Schein-Broker im Speicher, nur für Tests.

Führt Market-Orders sofort zum hinterlegten Kurs aus, ohne Gebühren. Kein
Kredit, keine Leerverkäufe. Wie ein echter Broker erkennt er Wiederholungen nicht:
Dieselbe Client-Order-ID zweimal gesendet wird zweimal ausgeführt.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

from finance_ai.broker.api import ZERO, BrokerOrder, NotSent, OrderStatus, OutcomeUnknown
from finance_ai.core.models import Side


class FakeBroker:
    def __init__(self, cash: Decimal, prices: dict[str, Decimal]):
        self._cash = Decimal(cash)
        # Kurse je Ticker. Ein Test ändert sie, um den Kontowert zu bewegen.
        self.prices = {ticker.upper(): Decimal(price) for ticker, price in prices.items()}
        self._positions: dict[str, Decimal] = {}
        self._orders: dict[str, BrokerOrder] = {}
        # Client-Order-IDs aller Orders, die den Broker erreicht haben.
        self.received: list[str] = []
        self._reject_reason: str | None = None
        self._refuse_reason: str | None = None
        self._timeout = False
        self._drop = False
        self._partial: Decimal | None = None
        self._hold = False

    # Störungen, jeweils nur für die nächste Order.

    def reject_next(self, reason: str) -> None:
        self._reject_reason = reason

    def refuse_next(self, reason: str) -> None:
        """Die Order geht gar nicht erst hinaus, ein neuer Versuch ist erlaubt."""
        self._refuse_reason = reason

    def timeout_next(self) -> None:
        """Der Broker nimmt die Order an und führt sie aus, die Antwort geht verloren."""
        self._timeout = True

    def drop_next(self) -> None:
        """Die Order geht auf dem Weg verloren und erreicht den Broker nie."""
        self._drop = True

    def fill_next_partially(self, quantity: Decimal) -> None:
        """Nur `quantity` Stück werden ausgeführt, der Rest bleibt offen."""
        self._partial = Decimal(quantity)

    def hold_next(self) -> None:
        """Die Order wird angenommen und bleibt ohne Ausführung offen."""
        self._hold = True

    def fill_rest(self, client_order_id: str) -> None:
        """Führt den offenen Rest aus. Eine abgeschlossene Order bleibt, wie sie ist."""
        order = self._orders[client_order_id]
        if order.status.is_final:
            return
        self._trade(order.ticker, order.side, order.quantity - order.filled_quantity)
        self._orders[client_order_id] = replace(
            order, status=OrderStatus.FILLED, filled_quantity=order.quantity,
            # Ohne frühere Ausführung zählt der Kurs von jetzt.
            avg_price=order.avg_price or self.prices[order.ticker],
        )

    # Schnittstelle `KuendbarerBroker`.

    def account_value(self) -> Decimal:
        return self._cash + sum(
            (quantity * self.prices[ticker] for ticker, quantity in self._positions.items()), ZERO
        )

    def cash(self) -> Decimal:
        return self._cash

    def positions(self) -> dict[str, Decimal]:
        return dict(self._positions)

    def place_order(
        self, client_order_id: str, ticker: str, side: Side, quantity: Decimal
    ) -> BrokerOrder:
        if self._refuse_reason is not None:
            reason, self._refuse_reason = self._refuse_reason, None
            raise NotSent(reason)
        if self._drop:
            self._drop = False
            raise OutcomeUnknown("Zeitüberschreitung beim Senden")
        self.received.append(client_order_id)
        order = self._execute(client_order_id, ticker.strip().upper(), Side(side), Decimal(quantity))
        self._orders[client_order_id] = order
        if self._timeout:
            self._timeout = False
            raise OutcomeUnknown("Zeitüberschreitung nach dem Senden")
        return order

    def order_status(self, client_order_id: str, **_: object) -> BrokerOrder | None:
        return self._orders.get(client_order_id)

    def cancel_order(self, client_order_id: str) -> BrokerOrder | None:
        order = self._orders.get(client_order_id)
        if order is None or order.status.is_final:
            return order
        self._orders[client_order_id] = replace(order, status=OrderStatus.CANCELLED)
        return self._orders[client_order_id]

    def _execute(
        self, client_order_id: str, ticker: str, side: Side, quantity: Decimal
    ) -> BrokerOrder:
        order = BrokerOrder(
            client_order_id, ticker, side, quantity, OrderStatus.REJECTED,
            broker_order_id=f"fake-{len(self.received)}",
        )
        reason, self._reject_reason = self._reject_reason, None
        fill, self._partial = self._partial, None
        hold, self._hold = self._hold, False
        if fill is None or hold:
            fill = quantity
        price = self.prices.get(ticker)
        if reason is None:
            if price is None:
                reason = f"Unbekannter Ticker {ticker}"
            elif side is Side.BUY and fill * price > self._cash:
                reason = "Nicht genug Bargeld"
            elif side is Side.SELL and quantity > self._positions.get(ticker, ZERO):
                reason = "Nicht genug Bestand"
        if reason is not None:
            return replace(order, reason=reason)
        if hold:
            return replace(order, status=OrderStatus.OPEN)
        self._trade(ticker, side, fill)
        status = OrderStatus.FILLED if fill == quantity else OrderStatus.PARTIALLY_FILLED
        return replace(order, status=status, filled_quantity=fill, avg_price=price)

    def _trade(self, ticker: str, side: Side, quantity: Decimal) -> None:
        sign = 1 if side is Side.BUY else -1
        self._cash -= sign * quantity * self.prices[ticker]
        rest = self._positions.get(ticker, ZERO) + sign * quantity
        if rest == 0:
            self._positions.pop(ticker, None)
        else:
            self._positions[ticker] = rest
