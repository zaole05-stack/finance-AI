"""Insider-Typ nach Cohen, Malloy & Pomorski (Journal of Finance 2012, Abschnitt II).

Eingestuft wird zu Beginn des Kalenderjahrs Y aus Käufen und Verkäufen (P, S)
der Jahre Y−3 bis Y−1, die vor dem 01.01.Y gemeldet wurden. Routine: In einem
Kalendermonat wurde in allen drei Jahren gehandelt. Opportunistisch: drei Jahre
mit Trades, aber kein solcher Monat. Einheit ist das Paar aus Insider und
Emittent. Regeln: docs/plans/2026-12-06-insider-typ.md, Abschnitt „Regel“.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from enum import Enum

from finance_ai.latency.insider_history import loaded_quarters, quarters

LOOKBACK = 3


class InsiderType(Enum):
    ROUTINE = "Routine"
    OPPORTUNISTISCH = "opportunistisch"
    OHNE_HISTORIE = "ohne Historie"
    DATEN_FEHLEN = "Daten fehlen"


def history_complete(conn: sqlite3.Connection, year: int) -> bool:
    """Sind alle Quartale von (Y−3)q1 bis (Y−1)q4 geladen?"""
    needed = quarters(f"{year - LOOKBACK}q1", f"{year - 1}q4")
    return set(needed) <= loaded_quarters(conn)


def classify_insider(conn: sqlite3.Connection, owner_cik: str, issuer_cik: str, year: int) -> InsiderType:
    if not history_complete(conn, year):
        return InsiderType.DATEN_FEHLEN
    rows = conn.execute(
        """
        SELECT trans_date FROM insider_trades
        WHERE owner_cik = ? AND issuer_cik = ? AND code IN ('P', 'S')
          AND filing_date < ? AND trans_date >= ? AND trans_date < ?
        """,
        (owner_cik, issuer_cik, date(year, 1, 1).isoformat(),
         date(year - LOOKBACK, 1, 1).isoformat(), date(year, 1, 1).isoformat()),
    )
    months: dict[int, set[int]] = {y: set() for y in range(year - LOOKBACK, year)}
    for (day,) in rows:
        d = date.fromisoformat(day)
        months[d.year].add(d.month)
    if not all(months.values()):
        return InsiderType.OHNE_HISTORIE
    if set.intersection(*months.values()):
        return InsiderType.ROUTINE
    return InsiderType.OPPORTUNISTISCH


# Rangfolge, wenn eine Meldung mehrere Insider hat: der erste Treffer gilt.
_PRIORITY = (InsiderType.OPPORTUNISTISCH, InsiderType.ROUTINE, InsiderType.DATEN_FEHLEN)


def sighting_type(conn: sqlite3.Connection, accession: str, year: int) -> InsiderType | None:
    """Typ einer Sichtung aus ihren Officers und Directors. None = noch keine erfolgreiche Abfrage."""
    lookup = conn.execute("SELECT error FROM owner_lookups WHERE accession = ?", (accession,)).fetchone()
    if lookup is None or lookup[0] is not None:
        return None
    owners = conn.execute(
        "SELECT owner_cik, issuer_cik FROM sighting_owners WHERE accession = ?", (accession,)
    ).fetchall()
    types = {classify_insider(conn, o, i, year) for o, i in owners}
    return next((t for t in _PRIORITY if t in types), InsiderType.OHNE_HISTORIE)
