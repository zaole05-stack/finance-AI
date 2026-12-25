"""Pilot-Konto: ein Konto beim Broker und der Testlauf, der darauf handelt."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from finance_ai.core.storage import from_db_time, to_db_time
from finance_ai.core.testrun import TestRun
from finance_ai.meldungen import ABWEICHUNG, geld, zuruecknehmen


@dataclass(frozen=True, slots=True)
class PilotKonto:
    account: str
    test_run: str
    adapter: str
    deposit: Decimal
    max_loss: Decimal
    started_at: datetime
    hoechststand: Decimal
    warnstufe: int
    halted_at: datetime | None
    halt_reason: str | None


def pruefen(account: str, deposit: Decimal, max_loss: Decimal) -> None:
    if not account.strip():
        raise ValueError("Kontoname fehlt")
    if not (deposit.is_finite() and deposit > 0):
        raise ValueError("Einzahlung muss größer als 0 sein")
    if not (max_loss.is_finite() and 0 < max_loss < 1):
        raise ValueError("Abschaltgrenze muss zwischen 0 und 1 liegen")


def anlegen(
    conn: sqlite3.Connection, account: str, run: TestRun, adapter: str,
    deposit: Decimal, max_loss: Decimal, now: datetime,
) -> PilotKonto:
    """Verbindet das Konto mit dem Testlauf. Gehandelt wird ab jetzt, nichts rückwirkend."""
    pruefen(account, deposit, max_loss)
    account = account.strip()
    with conn:
        conn.execute(
            "INSERT INTO pilot_konten (account, test_run, adapter, deposit, max_loss, started_at,"
            " hoechststand) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (account, run.id, adapter, str(deposit), str(max_loss), to_db_time(now), str(deposit)),
        )
    return laden(conn, account)


def laden(conn: sqlite3.Connection, account: str) -> PilotKonto | None:
    return _aus_zeile(
        conn.execute("SELECT * FROM pilot_konten WHERE account = ?", (account,)).fetchone()
    )


def fuer_testlauf(conn: sqlite3.Connection, run_id: str) -> PilotKonto | None:
    return _aus_zeile(
        conn.execute("SELECT * FROM pilot_konten WHERE test_run = ?", (run_id,)).fetchone()
    )


def warnstand_setzen(
    conn: sqlite3.Connection, account: str, hoechststand: Decimal, warnstufe: int
) -> None:
    with conn:
        conn.execute(
            "UPDATE pilot_konten SET hoechststand = ?, warnstufe = ? WHERE account = ?",
            (str(hoechststand), warnstufe, account),
        )


def anhalten(conn: sqlite3.Connection, account: str, grund: str, now: datetime) -> None:
    """Sendet nichts mehr, bis `fortsetzen` kommt. Ein früherer Halt bleibt stehen."""
    with conn:
        conn.execute(
            "UPDATE pilot_konten SET halted_at = ?, halt_reason = ?"
            " WHERE account = ? AND halted_at IS NULL",
            (to_db_time(now), grund, account),
        )


def fortsetzen(conn: sqlite3.Connection, account: str) -> None:
    with conn:
        halt_aufheben(conn, account)


def halt_aufheben(conn: sqlite3.Connection, account: str) -> None:
    """Wie `fortsetzen`, aber in der Transaktion des Aufrufers."""
    conn.execute(
        "UPDATE pilot_konten SET halted_at = NULL, halt_reason = NULL WHERE account = ?",
        (account,),
    )
    zuruecknehmen(conn, account, ABWEICHUNG)


def einzahlung_setzen(
    conn: sqlite3.Connection, account: str, deposit: Decimal, wert: Decimal
) -> None:
    """Neue Summe der Einzahlungen, nachdem das Geld beim Broker gebucht ist.

    `wert` ist der Kontowert danach. Er wird der neue Höchststand, die
    Warnstufen beginnen von vorn. Sonst sähe eine Auszahlung aus wie ein Verlust.
    """
    konto = laden(conn, account)
    pruefen(account, deposit, konto.max_loss)
    if not (wert.is_finite() and wert > 0):
        raise ValueError(f"Der Broker meldet einen Kontowert von {wert}")
    if wert <= deposit * (1 - konto.max_loss):
        raise ValueError(
            f"Kontowert {geld(wert)}: Bei einer Einzahlung von {geld(deposit)} würde das Konto "
            "sofort abgeschaltet. Vermutlich ist das Geld noch nicht beim Broker"
        )
    with conn:
        conn.execute(
            "UPDATE pilot_konten SET deposit = ?, hoechststand = ?, warnstufe = 0"
            " WHERE account = ?", (str(deposit), str(wert), account),
        )


def _aus_zeile(row: sqlite3.Row | None) -> PilotKonto | None:
    if row is None:
        return None
    return PilotKonto(
        row["account"], row["test_run"], row["adapter"], Decimal(row["deposit"]),
        Decimal(row["max_loss"]), from_db_time(row["started_at"]), Decimal(row["hoechststand"]),
        row["warnstufe"], from_db_time(row["halted_at"]) if row["halted_at"] else None,
        row["halt_reason"],
    )
