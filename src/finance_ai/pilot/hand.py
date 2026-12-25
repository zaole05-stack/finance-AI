"""Eingriffe von Hand am Pilot-Konto."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime

from finance_ai.boersenzeiten import boerse_offen
from finance_ai.broker import Broker
from finance_ai.broker.api import ZERO, OrderStatus
from finance_ai.broker.journal import JournalEntry, OrderJournal
from finance_ai.core.models import MAIN_PORTFOLIO, Order, Side
from finance_ai.core.storage import to_db_time
from finance_ai.core.testrun import portfolio_name
from finance_ai.pilot.konto import PilotKonto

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
    if any(e.ticker == ticker and not e.status.is_final for e in journal.entries()):
        raise NichtMoeglich(f"Für {ticker} läuft noch eine Order")
    stueck = broker.positions().get(ticker, ZERO)
    if stueck <= 0:
        raise NichtMoeglich(f"{ticker}: kein Bestand beim Broker")
    order = Order(
        portfolio_name(konto.test_run, MAIN_PORTFOLIO), ticker, Side.SELL, stueck, now,
        ("notverkauf",), "Notverkauf von Hand",
    )
    return journal.send(order, now)


def bestand_uebernehmen(
    conn: sqlite3.Connection, broker: Broker, konto: PilotKonto, now: datetime
) -> list[str]:
    """Trägt den Bestand des Brokers als Korrektur ins Journal ein.

    Für alles, was das Journal nicht kennen kann: Splits, Trades von Hand in der
    App des Brokers. Vorher klären, woher die Abweichung kommt.
    """
    journal = OrderJournal(conn, broker, konto.account)
    journal.sync(now)
    if journal.unresolved():
        raise NichtMoeglich("Der Ausgang mindestens einer Order ist noch unklar")
    erwartet, echt = journal.expected_positions(), broker.positions()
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
            zeilen.append(f"{ticker}: {soll} → {ist} Stück")
    return zeilen
