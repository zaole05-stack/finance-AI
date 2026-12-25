"""Abschaltung bei −25 % (docs/WEG-ZUM-ECHTEN-GELD.md, Abschnitt 5).

Gemessen wird der Kontowert, den der Broker meldet, an der Einzahlung. Ab der
Grenze nimmt das Order-Journal keine Käufe mehr an. Die Abschaltung bleibt
bestehen, auch wenn sich das Konto erholt: Wie es weitergeht, entscheidet der
Kontoinhaber von Hand (`release_shutdown`).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from finance_ai.broker.api import Broker
from finance_ai.core.storage import from_db_time, to_db_time

MAX_LOSS = Decimal("0.25")


class TradingHalted(Exception):
    """Das Konto ist abgeschaltet, Käufe gehen nicht mehr hinaus."""


@dataclass(frozen=True, slots=True)
class Shutdown:
    account: str
    triggered_at: datetime
    account_value: Decimal
    deposit: Decimal


def check_shutdown(
    conn: sqlite3.Connection,
    broker: Broker,
    account: str,
    deposit: Decimal,
    now: datetime,
    max_loss: Decimal = MAX_LOSS,
) -> Shutdown | None:
    """Schaltet ab, wenn der Kontowert `max_loss` oder mehr unter der Einzahlung liegt.

    Gibt die Abschaltung zurück, auch eine frühere, sonst None. `max_loss` ist
    ein Anteil (0.25 = 25 %). Der Test auf dem Paper-Konto nutzt eine engere Grenze.
    """
    if deposit <= 0:
        raise ValueError("deposit muss größer als 0 sein")
    if not 0 < max_loss < 1:
        raise ValueError("max_loss muss zwischen 0 und 1 liegen")
    existing = shutdown_state(conn, account)
    if existing is not None:
        return existing
    value = broker.account_value()
    if value > deposit * (1 - max_loss):
        return None
    with conn:
        conn.execute(
            "INSERT INTO broker_shutdown (account, triggered_at, account_value, deposit)"
            " VALUES (?, ?, ?, ?)",
            (account, to_db_time(now), str(value), str(deposit)),
        )
    return shutdown_state(conn, account)


def shutdown_state(conn: sqlite3.Connection, account: str) -> Shutdown | None:
    row = conn.execute("SELECT * FROM broker_shutdown WHERE account = ?", (account,)).fetchone()
    if row is None:
        return None
    return Shutdown(
        row["account"], from_db_time(row["triggered_at"]),
        Decimal(row["account_value"]), Decimal(row["deposit"]),
    )


def release_shutdown(conn: sqlite3.Connection, account: str) -> None:
    """Hebt die Abschaltung auf. Nur auf Entscheidung des Kontoinhabers."""
    with conn:
        conn.execute("DELETE FROM broker_shutdown WHERE account = ?", (account,))
