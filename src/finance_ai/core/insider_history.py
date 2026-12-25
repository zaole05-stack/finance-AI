"""Historie aller Insider-Trades und Einstufung als Routine oder opportunistisch.

Grundlage: docs/BEREICH-A.md, Beschlüsse 13 bis 15, nach Cohen, Malloy &
Pomorski (2012), "Decoding Inside Information", Journal of Finance 67(3).

- Die Tabelle `insider_trades` (Migration 4 in core/storage.py) enthält alle
  Trades, auch Verkäufe und kleine Käufe. Personen werden an der Owner-CIK
  erkannt, nicht am Namen.
- Gemeinsame Meldungen mehrerer Insider stehen je Person einmal in der Tabelle.
- Kein Look-ahead: Eingestuft wird zum 01.01. des Signaljahrs (New York). Es
  zählen nur Meldungen, die davor veröffentlicht waren (`filed_at`). Eine
  verspätete Meldung ändert die Einstufung im laufenden Jahr also nie.

Die Regel folgt dem Volltext der Studie (Abschnitt II, S. 11–12), wie in
docs/plans/2026-12-06-insider-typ.md, Abschnitt „Regel“:

- Einheit ist das Paar aus Insider (Owner-CIK) und Emittent (Issuer-CIK).
- Vorgeschichte: in jedem der drei Jahre Y−3 bis Y−1 mindestens ein Kauf oder
  Verkauf am Markt (P, S). Sonst `unclassified`.
- Routine: Es gibt einen Kalendermonat, in dem in allen drei Jahren gehandelt
  wurde. Der Monat des neuen Trades spielt keine Rolle.
- Opportunistisch: Vorgeschichte vorhanden, aber kein solcher Monat.

Dieselbe Regel setzt latency/insider_type.py für die Latenz-Messung um. Ein
Test in tests/test_core_insider_history.py prüft, dass beide übereinstimmen.

**Grenze:** Fehlt in der Tabelle ein Quartal, erkennt `classify_owner` das nicht.
Ein Routine-Händler kann dann als opportunistisch erscheinen. Deshalb wird die
Historie vor dem Teststart vollständig geladen (Beschluss 14, Befehl
`betrieb historie-laden`). `missing_quarters` nennt, was noch fehlt. Die Wochen
zwischen dem letzten Quartalsdatensatz und dem Teststart kommen tageweise aus
den Tagesindizes (`betrieb historie-nachladen`); `missing_days` nennt die
Werktage, die keine der beiden Quellen abdeckt, und der Lauf scannt erst, wenn
sie geladen sind. Die Parameter
(`ROUTINE_YEARS`, `OPEN_MARKET_CODES`) stehen im eingefrorenen Regelwerk
(decision/regelwerk.py).
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from finance_ai.core.models import OPPORTUNISTIC, ROUTINE, UNCLASSIFIED
from finance_ai.core.storage import from_db_time, to_db_time

# Käufe und Verkäufe am offenen Markt (Form-4-Codes P und S).
OPEN_MARKET_CODES = frozenset({"P", "S"})
# Vorjahre, in denen gehandelt sein muss (Cohen, Malloy & Pomorski: drei).
ROUTINE_YEARS = 3
# Stichtag und Jahr eines Signals gelten in der Zeitzone der SEC.
NEW_YORK = ZoneInfo("America/New_York")
_QUARTER = re.compile(r"\d{4}q[1-4]")


@dataclass(frozen=True, slots=True)
class InsiderTrade:
    """Eine Transaktion aus einer Form-4-Meldung, einer Person zugeordnet.

    `line` ist die Position der Transaktion in der Meldung. Zusammen mit
    Meldungsnummer und Owner-CIK ist sie eindeutig.
    """

    accession: str
    line: int
    owner_cik: str
    issuer_cik: str
    ticker: str | None
    code: str
    acquired: bool
    shares: Decimal
    price: Decimal
    trade_date: date
    filed_at: datetime

    def __post_init__(self) -> None:
        for name in ("accession", "owner_cik", "issuer_cik", "code"):
            if not getattr(self, name).strip():
                raise ValueError(f"{name} darf nicht leer sein")
        if not self.owner_cik.isdigit():
            raise ValueError("owner_cik besteht nur aus Ziffern")
        if self.line < 0:
            raise ValueError("line darf nicht negativ sein")
        if self.filed_at.utcoffset() is None:
            raise ValueError("filed_at braucht eine Zeitzone")
        if self.trade_date > self.filed_at.date():
            raise ValueError("Handelsdatum nach der Meldung")
        # Führende Nullen entfernen: EDGAR schreibt die CIK mal mit, mal ohne.
        object.__setattr__(self, "owner_cik", str(int(self.owner_cik)))
        object.__setattr__(self, "issuer_cik", str(int(self.issuer_cik)))


def save_trades(conn: sqlite3.Connection, trades: Iterable[InsiderTrade]) -> int:
    """Speichert neue Trades, bekannte bleiben unverändert. Gibt die Anzahl neuer zurück.

    So können Vorab-Laden und laufender Scan dieselbe Meldung liefern.
    """
    with conn:
        before = conn.total_changes
        conn.executemany(
            "INSERT OR IGNORE INTO insider_trades (accession, line, owner_cik, issuer_cik, ticker, "
            "code, acquired, shares, price, trade_date, filed_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    t.accession,
                    t.line,
                    t.owner_cik,
                    t.issuer_cik,
                    t.ticker,
                    t.code,
                    int(t.acquired),
                    str(t.shares),
                    str(t.price),
                    t.trade_date.isoformat(),
                    to_db_time(t.filed_at),
                )
                for t in trades
            ],
        )
        return conn.total_changes - before


def owner_trades(conn: sqlite3.Connection, owner_cik: str, known_at: datetime) -> list[InsiderTrade]:
    """Alle Trades einer Person, deren Meldung bis `known_at` veröffentlicht war."""
    rows = conn.execute(
        "SELECT * FROM insider_trades WHERE owner_cik = ? AND filed_at <= ? "
        "ORDER BY trade_date, accession, line",
        (str(int(owner_cik)), to_db_time(known_at)),
    )
    return [
        InsiderTrade(
            accession=r["accession"],
            line=r["line"],
            owner_cik=r["owner_cik"],
            issuer_cik=r["issuer_cik"],
            ticker=r["ticker"],
            code=r["code"],
            acquired=bool(r["acquired"]),
            shares=Decimal(r["shares"]),
            price=Decimal(r["price"]),
            trade_date=date.fromisoformat(r["trade_date"]),
            filed_at=from_db_time(r["filed_at"]),
        )
        for r in rows
    ]


def require_quarter(quarter: str) -> str:
    if not _QUARTER.fullmatch(quarter):
        raise ValueError(f"Quartal im Format JJJJqN erwartet, nicht {quarter!r}")
    return quarter


def quarters_between(first: str, last: str) -> list[str]:
    """Alle Quartale von `first` bis `last`, beide eingeschlossen."""
    year, quarter = (int(part) for part in require_quarter(first).split("q"))
    end = tuple(int(part) for part in require_quarter(last).split("q"))
    result = []
    while (year, quarter) <= end:
        result.append(f"{year}q{quarter}")
        year, quarter = (year + 1, 1) if quarter == 4 else (year, quarter + 1)
    return result


def mark_quarter_loaded(conn: sqlite3.Connection, quarter: str, trades: int, at: datetime) -> None:
    """Merkt ein Quartal (z. B. '2025q4') als vollständig geladen. Der erste Eintrag bleibt."""
    require_quarter(quarter)
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO insider_history_quarters (quarter, loaded_at, trades) "
            "VALUES (?, ?, ?)",
            (quarter, to_db_time(at), trades),
        )


def loaded_quarters(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT quarter FROM insider_history_quarters")}


def missing_quarters(conn: sqlite3.Connection, year: int, years: int = ROUTINE_YEARS) -> list[str]:
    """Quartale, die für Einstufungen im Kalenderjahr `year` gebraucht werden und fehlen.

    Leer heißt: Die `years` Vorjahre sind vollständig geladen. Solange etwas
    fehlt, kann ein Routine-Händler als opportunistisch erscheinen.
    """
    loaded = loaded_quarters(conn)
    needed = [f"{y}q{q}" for y in range(year - years, year) for q in (1, 2, 3, 4)]
    return [quarter for quarter in needed if quarter not in loaded]


def mark_day_loaded(
    conn: sqlite3.Connection, day: date, filings: int, trades: int, at: datetime
) -> None:
    """Merkt einen Tag aus dem Tagesindex als vollständig geladen. Der erste Eintrag bleibt.

    Nur für Tage, deren Meldungen alle gelesen wurden (außer wenigen, die die SEC
    gelöscht hat, siehe `data/form4_backfill.py`; `filings` zählt sie mit), oder
    für Werktage ohne Index vor einem Tag mit Index (Feiertag, `filings = 0`).
    Hat ein solcher Tag später doch einen Index, ersetzt der Eintrag mit
    Meldungen den leeren.
    """
    with conn:
        conn.execute(
            "INSERT INTO insider_history_days (day, loaded_at, filings, trades) "
            "VALUES (?, ?, ?, ?) ON CONFLICT (day) DO UPDATE SET "
            "loaded_at = excluded.loaded_at, filings = excluded.filings, trades = excluded.trades "
            "WHERE insider_history_days.filings = 0 AND excluded.filings > 0",
            (day.isoformat(), to_db_time(at), filings, trades),
        )


def loaded_days(conn: sqlite3.Connection) -> set[date]:
    return {date.fromisoformat(r[0]) for r in conn.execute("SELECT day FROM insider_history_days")}


def missing_days(
    conn: sqlite3.Connection, year: int, until: date | None = None, years: int = ROUTINE_YEARS
) -> list[date]:
    """Werktage, die Einstufungen im Jahr `year` brauchen und die keine Quelle abdeckt.

    Abgedeckt ist ein Tag durch sein geladenes Quartal oder durch den
    Tagesindex (`mark_day_loaded`). Tage nach `until` liefert der Scan des
    Testlaufs; `until` ist also sein Starttag, den der Scan erst ab der
    Startuhrzeit sieht. Wochenenden zählen nicht: Die SEC nimmt dann keine
    Meldungen an. Leer heißt: Die Historie ist so vollständig, wie diese
    Quellen es erlauben (ohne Korrekturen 4/A und ohne abgeschnittene Indizes).
    """
    quarters = loaded_quarters(conn)
    days = loaded_days(conn)
    last = date(year - 1, 12, 31) if until is None else min(until, date(year - 1, 12, 31))
    missing = []
    day = date(year - years, 1, 1)
    while day <= last:
        quarter = f"{day.year}q{(day.month - 1) // 3 + 1}"
        if day.weekday() < 5 and quarter not in quarters and day not in days:
            missing.append(day)
        day += timedelta(days=1)
    return missing


def year_start(year: int) -> datetime:
    """Stichtag der Einstufung: 01.01. des Jahres, 0 Uhr in New York."""
    return datetime(year, 1, 1, tzinfo=NEW_YORK)


def classify_trade_pattern(
    history: Iterable[InsiderTrade],
    year: int,
    years: int = ROUTINE_YEARS,
    codes: frozenset[str] = OPEN_MARKET_CODES,
) -> str:
    """Stuft ein Paar aus Insider und Emittent für das Kalenderjahr `year` ein.

    Ergebnis: routine, opportunistic oder unclassified (Regel im Modulkopf).
    `history` muss schon auf das Paar beschränkt sein. Trades außerhalb der
    `years` Vorjahre und Meldungen ab dem Stichtag werden ignoriert.
    """
    if years < 1:
        raise ValueError("years muss mindestens 1 sein")
    cutoff = year_start(year)
    months_by_year: dict[int, set[int]] = {y: set() for y in range(year - years, year)}
    for trade in history:
        if trade.code in codes and trade.trade_date.year in months_by_year and trade.filed_at < cutoff:
            months_by_year[trade.trade_date.year].add(trade.trade_date.month)
    if not all(months_by_year.values()):
        return UNCLASSIFIED
    if set.intersection(*months_by_year.values()):
        return ROUTINE
    return OPPORTUNISTIC


def classify_owner(
    conn: sqlite3.Connection,
    owner_cik: str,
    issuer_cik: str,
    at: datetime,
    years: int = ROUTINE_YEARS,
    codes: frozenset[str] = OPEN_MARKET_CODES,
) -> str:
    """Einstufung eines Insiders bei einem Emittenten für ein Signal zum Zeitpunkt `at`.

    Das Jahr ist das Kalenderjahr von `at` in New York. Gelesen wird nur, was
    vor dem 01.01. dieses Jahres gemeldet war.
    """
    if at.utcoffset() is None:
        raise ValueError("at braucht eine Zeitzone")
    year = at.astimezone(NEW_YORK).year
    issuer = str(int(issuer_cik))
    known = owner_trades(conn, owner_cik, year_start(year))
    return classify_trade_pattern((t for t in known if t.issuer_cik == issuer), year, years, codes)
