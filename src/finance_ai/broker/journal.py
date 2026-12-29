"""Order-Journal: Jede Order geht höchstens einmal zum Broker.

Ablauf von `send`:
1. Absicht mit Client-Order-ID speichern (Status `pending`) und abschließen.
2. Order senden.
3. Antwort des Brokers speichern.

Scheitert Schritt 2 oder 3 (Zeitüberschreitung, Absturz), bleibt `pending`
stehen. Der nächste Lauf sendet dann nicht erneut, sondern fragt den Status
über die ID ab. Das ist nötig, weil ein Broker eine wiederholte Order ein
zweites Mal ausführt.

Kennt der Broker die ID nicht, gilt die Order als verloren (`lost`), aber erst
nach `LOST_AFTER` ab dem Speichern: Ein Broker listet eine eben angenommene
Order nicht immer sofort. Eine verlorene Order wird unter dieser ID nie
nachgesendet. Soll trotzdem gehandelt werden, braucht es eine neue Order mit
neuer ID.

Meldet der Broker `NotSent`, ging die Order sicher nicht hinaus. Dann wird die
Absicht gelöscht, und der nächste Lauf darf dieselbe Order senden.

Die Client-Order-ID ist `Order.id`.

Ist das Konto abgeschaltet (broker/abschaltung.py), nimmt `send` keine neuen
Käufe an. Verkäufe und das Klären schon gesendeter Orders bleiben möglich.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from finance_ai.broker.abschaltung import TradingHalted, shutdown_state
from finance_ai.broker.api import (
    ZERO,
    Broker,
    BrokerError,
    BrokerOrder,
    NotSent,
    OrderStatus,
    OutcomeUnknown,
)
from finance_ai.core.models import Order, Side
from finance_ai.core.storage import from_db_time, to_db_time


@dataclass(frozen=True, slots=True)
class JournalEntry:
    client_order_id: str
    account: str
    ticker: str
    side: Side
    quantity: Decimal
    status: OrderStatus
    filled_quantity: Decimal
    avg_price: Decimal | None
    reason: str
    broker_order_id: str | None
    created_at: datetime
    updated_at: datetime


class OrderJournal:
    """Journal eines Broker-Kontos, z. B. `paper` oder `live`."""

    # Karenzzeit, bevor eine unbekannte Order als verloren gilt. Der Wert ist
    # vorläufig: Wie schnell IBKR eine neue Order listet, ist ungeprüft.
    LOST_AFTER = timedelta(minutes=30)
    # Danach kommt für eine bestätigte Order, die der Broker nicht mehr kennt,
    # nichts mehr. Er führt sie wohl nur nicht mehr in seiner Liste.
    FORGOTTEN_AFTER = timedelta(days=1)

    def __init__(self, conn: sqlite3.Connection, broker: Broker, account: str):
        if not account.strip():
            raise ValueError("account darf nicht leer sein")
        self.conn = conn
        self.broker = broker
        self.account = account.strip()

    def send(self, order: Order, now: datetime) -> JournalEntry:
        """Sendet die Order, falls sie noch nie gesendet wurde, und gibt ihren Stand zurück.

        Steht die Order schon im Journal, wird nur ihr Status abgefragt.
        `TradingHalted` bei einem neuen Kauf, wenn das Konto abgeschaltet ist.
        `NotSent`, wenn sie nicht hinausging: Sie steht dann nicht im Journal und darf
        später erneut gesendet werden.
        Status `pending` im Ergebnis: Ausgang unbekannt, `sync` klärt ihn später.
        """
        known = self.get(order.id)
        if known is not None:
            if (known.ticker, known.side, known.quantity) != (order.ticker, order.side, order.quantity):
                raise ValueError(f"Unter der ID {order.id} steht eine andere Order im Journal")
            return self._refresh(known, now) or known

        if order.side is Side.BUY and shutdown_state(self.conn, self.account) is not None:
            raise TradingHalted(f"Konto {self.account} ist abgeschaltet, kein Kauf von {order.ticker}")

        time = to_db_time(now)
        with self.conn:
            self.conn.execute(
                "INSERT INTO broker_orders (client_order_id, account, ticker, side, quantity,"
                " status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (order.id, self.account, order.ticker, order.side.value, str(order.quantity),
                 OrderStatus.PENDING.value, time, time),
            )
        try:
            result = self.broker.place_order(order.id, order.ticker, order.side, order.quantity)
        except NotSent:
            with self.conn:
                self.conn.execute(
                    "DELETE FROM broker_orders"
                    " WHERE client_order_id = ? AND account = ? AND status = ?",
                    (order.id, self.account, OrderStatus.PENDING.value),
                )
            raise
        except OutcomeUnknown:
            return self.get(order.id)
        return self._store(result, now)

    def sync(self, now: datetime) -> list[JournalEntry]:
        """Fragt alle nicht abgeschlossenen Orders beim Broker ab. Gibt die geänderten zurück."""
        changed = []
        for entry in self.entries():
            if not entry.status.is_final:
                updated = self._refresh(entry, now)
                if updated is not None:
                    changed.append(updated)
        return changed

    def record(self, result: BrokerOrder, now: datetime) -> JournalEntry | None:
        """Übernimmt einen Stand, den der Broker schon gemeldet hat, etwa nach einem Storno.

        Spart die Abfrage von `sync`. None: nichts Neues oder die Order ist abgeschlossen.
        """
        entry = self.get(result.client_order_id)
        if entry.status.is_final or (
            (result.status, result.filled_quantity) == (entry.status, entry.filled_quantity)
        ):
            return None
        return self._store(result, now)

    def get(self, client_order_id: str) -> JournalEntry | None:
        row = self.conn.execute(
            "SELECT * FROM broker_orders WHERE client_order_id = ? AND account = ?",
            (client_order_id, self.account),
        ).fetchone()
        return None if row is None else _entry(row)

    def entries(self) -> list[JournalEntry]:
        rows = self.conn.execute(
            "SELECT * FROM broker_orders WHERE account = ? ORDER BY created_at, rowid",
            (self.account,),
        ).fetchall()
        return [_entry(row) for row in rows]

    def unresolved(self) -> list[JournalEntry]:
        """Orders, bei denen unklar ist, ob der Broker sie hat."""
        return [e for e in self.entries() if e.status is OrderStatus.PENDING]

    def running(self) -> list[JournalEntry]:
        """Orders, die noch ausgeführt werden können, auch solche mit unklarem Ausgang."""
        return [e for e in self.entries() if not e.status.is_final]

    def close_forgotten(self, now: datetime) -> None:
        """Schließt bestätigte Orders ab, die der Broker seit über einem Tag nicht weiterführt.

        Gezählt wird, was bisher ausgeführt ist, der erwartete Bestand bleibt gleich.
        """
        for entry in self.running():
            if entry.status is OrderStatus.PENDING or now - entry.updated_at < self.FORGOTTEN_AFTER:
                continue
            try:
                if self._ask(entry) is not None:
                    continue
            except BrokerError:
                continue
            self._store(BrokerOrder(
                entry.client_order_id, entry.ticker, entry.side, entry.quantity,
                OrderStatus.CANCELLED, filled_quantity=entry.filled_quantity,
                avg_price=entry.avg_price, reason="Der Broker führt die Order nicht mehr",
                broker_order_id=entry.broker_order_id,
            ), now)

    def settle(
        self, client_order_id: str, filled: Decimal, avg_price: Decimal | None, now: datetime
    ) -> JournalEntry:
        """Trägt den Ausgang einer Order von Hand ein. `filled` 0: Sie kam nie an."""
        entry = self.get(client_order_id)
        if filled == 0:
            status = OrderStatus.LOST
        elif filled == entry.quantity:
            status = OrderStatus.FILLED
        else:
            status = OrderStatus.CANCELLED
        return self._store(BrokerOrder(
            entry.client_order_id, entry.ticker, entry.side, entry.quantity, status,
            filled_quantity=filled, avg_price=avg_price, reason="Von Hand geklärt",
            broker_order_id=entry.broker_order_id,
        ), now)

    def expected_positions(self) -> dict[str, Decimal]:
        """Bestand je Ticker aus allen Ausführungen im Journal, auch teilweisen."""
        result: dict[str, Decimal] = {}
        for entry in self.entries():
            sign = 1 if entry.side is Side.BUY else -1
            result[entry.ticker] = result.get(entry.ticker, ZERO) + sign * entry.filled_quantity
        return {ticker: quantity for ticker, quantity in result.items() if quantity != 0}

    def _refresh(self, entry: JournalEntry, now: datetime) -> JournalEntry | None:
        """Holt den Status vom Broker. None: nichts Neues oder Broker nicht erreichbar."""
        if entry.status.is_final:
            return None
        try:
            result = self._ask(entry)
        except BrokerError:
            return None
        if result is None:
            if entry.status is not OrderStatus.PENDING:
                # Der Broker hatte die Order schon bestätigt. Dass er sie nicht
                # mehr kennt, klärt der Bestandsabgleich, nicht das Journal.
                return None
            if now - entry.created_at < self.LOST_AFTER:
                return None
            result = BrokerOrder(
                entry.client_order_id, entry.ticker, entry.side, entry.quantity,
                OrderStatus.LOST, reason="Der Broker kennt die Order nicht",
            )
        if (result.status, result.filled_quantity) == (entry.status, entry.filled_quantity):
            return None
        return self._store(result, now)

    def _ask(self, entry: JournalEntry) -> BrokerOrder | None:
        return self.broker.order_status(
            entry.client_order_id, seit=entry.created_at, stueck=entry.quantity
        )

    def _store(self, result: BrokerOrder, now: datetime) -> JournalEntry:
        with self.conn:
            self.conn.execute(
                "UPDATE broker_orders SET status = ?, filled_quantity = ?, avg_price = ?,"
                " reason = ?, broker_order_id = ?, updated_at = ?"
                " WHERE client_order_id = ? AND account = ?",
                (result.status.value, str(result.filled_quantity),
                 None if result.avg_price is None else str(result.avg_price),
                 result.reason, result.broker_order_id, to_db_time(now),
                 result.client_order_id, self.account),
            )
        return self.get(result.client_order_id)


def _entry(row: sqlite3.Row) -> JournalEntry:
    return JournalEntry(
        client_order_id=row["client_order_id"],
        account=row["account"],
        ticker=row["ticker"],
        side=Side(row["side"]),
        quantity=Decimal(row["quantity"]),
        status=OrderStatus(row["status"]),
        filled_quantity=Decimal(row["filled_quantity"]),
        avg_price=None if row["avg_price"] is None else Decimal(row["avg_price"]),
        reason=row["reason"],
        broker_order_id=row["broker_order_id"],
        created_at=from_db_time(row["created_at"]),
        updated_at=from_db_time(row["updated_at"]),
    )
