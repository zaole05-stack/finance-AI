"""Eingriffe von Hand am Pilot-Konto."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime
from decimal import Decimal

from finance_ai.boersenzeiten import boerse_offen
from finance_ai.broker import Broker, NotProvable
from finance_ai.broker.api import FREMD, ZERO, OrderStatus
from finance_ai.broker.journal import JournalEntry, OrderJournal
from finance_ai.core.models import MAIN_PORTFOLIO, Order, Side
from finance_ai.core.storage import to_db_time
from finance_ai.core.testrun import portfolio_name
from finance_ai.pilot.konto import PilotKonto, halt_aufheben

KORREKTUR = "korrektur-"  # Anfang der Order-ID eines übernommenen Bestands


class NichtMoeglich(RuntimeError):
    """Der Eingriff geht gerade nicht, der Text sagt warum."""


def notverkauf(
    conn: sqlite3.Connection, broker: Broker, konto: PilotKonto, ticker: str, now: datetime
) -> JournalEntry:
    """Verkauft den ganzen Bestand einer Aktie, auch nach Abschaltung oder Halt.

    Die Simulation erfährt davon nichts. Ihr eigener Verkauf entfällt später,
    weil beim Broker nichts mehr liegt.
    """
    ticker = ticker.strip().upper()
    if not boerse_offen(now):
        raise NichtMoeglich("Die Börse ist geschlossen")
    journal = OrderJournal(conn, broker, konto.account)
    journal.sync(now)
    journal.close_forgotten(now)
    # Ein laufender Kauf hält den Notverkauf nicht auf. Füllt er sich danach
    # weiter, liegt wieder Bestand da, den der Verkauf der Simulation abbaut.
    if any(e.ticker == ticker and e.side is Side.SELL for e in journal.running()):
        raise NichtMoeglich(f"Für {ticker} läuft noch ein Verkauf. Eilt es, direkt beim Broker "
                            "nachsehen und dort verkaufen")
    stueck = broker.positions().get(ticker, ZERO)
    if stueck <= 0:
        raise NichtMoeglich(f"{ticker}: kein Bestand beim Broker")
    order = Order(
        portfolio_name(konto.test_run, MAIN_PORTFOLIO), ticker, Side.SELL, stueck, now,
        ("notverkauf",), "Notverkauf von Hand",
    )
    return journal.send(order, now)


def order_klaeren(
    conn: sqlite3.Connection, broker: Broker | None, konto: PilotKonto, order_id: str,
    ausgefuehrt: Decimal, kurs: Decimal | None, now: datetime,
) -> JournalEntry:
    """Trägt ein, was die Oberfläche des Brokers über eine unklare Order zeigt.

    Der letzte Ausweg, wenn der Broker sie über die Schnittstelle nicht mehr
    belegen kann. Kann er es doch, gilt seine Auskunft. `ausgefuehrt` 0: Die
    Order kam nie an.
    """
    journal = OrderJournal(conn, broker, konto.account)
    entry = _ungeklaert(journal, order_id)
    if broker is not None:
        journal.sync(now)
        entry = _ungeklaert(journal, order_id)
        try:
            stand = broker.order_status(order_id, seit=entry.created_at, stueck=entry.quantity)
        except NotProvable:
            # Genau dafür ist der Befehl da. Jeder andere Fehler (Gateway aus,
            # Client-ID belegt) bricht ab: Dann weiß der Broker es vielleicht doch.
            stand = None
        if stand is not None:
            raise NichtMoeglich(f"Die Order läuft noch beim Broker ({stand.status.value})")
    pruefen_klaerbar(journal, order_id, ausgefuehrt, kurs)
    return journal.settle(order_id, ausgefuehrt, kurs, now)


def _ungeklaert(journal: OrderJournal, order_id: str) -> JournalEntry:
    entry = journal.get(order_id)
    if entry is None:
        raise NichtMoeglich(f"Eine Order {order_id} gibt es nicht")
    if entry.status.is_final:
        raise NichtMoeglich(f"Die Order ist schon geklärt ({entry.status.value}, "
                            f"{entry.filled_quantity} Stück)")
    return entry


def pruefen_klaerbar(
    journal: OrderJournal, order_id: str, ausgefuehrt: Decimal, kurs: Decimal | None
) -> JournalEntry:
    entry = _ungeklaert(journal, order_id)
    if not ausgefuehrt.is_finite() or not entry.filled_quantity <= ausgefuehrt <= entry.quantity:
        raise NichtMoeglich(f"Ausgeführt sein können {entry.filled_quantity} bis "
                            f"{entry.quantity} Stück")
    if ausgefuehrt and (kurs is None or not kurs.is_finite() or kurs <= 0):
        raise NichtMoeglich("Zu einer Ausführung gehört ihr Kurs")
    return entry


def bestand_uebernehmen(
    conn: sqlite3.Connection, broker: Broker, konto: PilotKonto, now: datetime
) -> list[str]:
    """Trägt den Bestand des Brokers als Korrektur ins Journal ein und hebt den Halt auf.

    Für alles, was das Journal nicht kennen kann: Splits, Trades von Hand in der
    App des Brokers. Vorher klären, woher die Abweichung kommt.
    """
    journal = OrderJournal(conn, broker, konto.account)
    journal.sync(now)
    journal.close_forgotten(now)
    laufend = sorted({e.ticker for e in journal.running()})
    if laufend:
        # Ihre spätere Ausführung käme zur Korrektur noch dazu.
        raise NichtMoeglich(f"Es läuft noch eine Order für {', '.join(laufend)}")
    erwartet, echt = journal.expected_positions(), broker.positions()
    fremd = sorted(t for t in echt if t.startswith(FREMD))
    if fremd:
        # Im Journal belegte sie einen Platz, und kein Halt wiese mehr auf sie hin.
        raise NichtMoeglich(f"Beim Broker liegt etwas anderes als US-Aktien: {', '.join(fremd)}. "
                            "Erst dort auflösen")
    zeilen = []
    with conn:
        for ticker in sorted(erwartet.keys() | echt.keys()):
            soll, ist = erwartet.get(ticker, ZERO), echt.get(ticker, ZERO)
            if soll == ist:
                continue
            seite, stueck = (Side.BUY if ist > soll else Side.SELL), str(abs(ist - soll))
            conn.execute(
                "INSERT INTO broker_orders (client_order_id, account, ticker, side, quantity,"
                " status, filled_quantity, reason, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (KORREKTUR + uuid.uuid4().hex, konto.account, ticker, seite.value, stueck,
                 OrderStatus.FILLED.value, stueck, "Bestand vom Broker übernommen",
                 to_db_time(now), to_db_time(now)),
            )
            zeilen.append(f"{ticker}: {soll} -> {ist} Stück")
        halt_aufheben(conn, konto.account)
    return zeilen
