"""Schattenbuch, Handelstage, Sperren und die Tabellen der Paper-Trades in `daytrader.sqlite`.

Zeiten werden in UTC als Text gespeichert, Beträge als Text (`Decimal`).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from os import PathLike

from finance_ai.core import storage
from finance_ai.core.storage import from_db_time, to_db_time
from finance_ai.daytrader import regeln
from finance_ai.latency.sightings import Sighting

# minute_bars wie in latency/sightings.py, damit save_bars und load_bars darauf laufen.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS dt_entscheidungen (
    accession      TEXT PRIMARY KEY,
    ticker         TEXT,
    entschieden_at TEXT NOT NULL,
    grund          TEXT
);
CREATE TABLE IF NOT EXISTS dt_schatten (
    accession      TEXT PRIMARY KEY,
    ticker         TEXT NOT NULL,
    tag            TEXT NOT NULL,
    entschieden_at TEXT NOT NULL,
    einstieg       TEXT,
    ausstieg       TEXT,
    ertrag         TEXT,
    etf_ertrag     TEXT,
    stand          TEXT NOT NULL CHECK (stand IN ('offen', 'bewertet', 'ohne_kurs'))
);
CREATE TABLE IF NOT EXISTS dt_tage (
    tag            TEXT PRIMARY KEY,
    modus          TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dt_stoerungen (
    tag            TEXT NOT NULL,
    grund          TEXT NOT NULL,
    UNIQUE (tag, grund)
);
CREATE TABLE IF NOT EXISTS dt_sperren (
    art            TEXT PRIMARY KEY CHECK (art IN ('halt', 'abschaltung')),
    grund          TEXT NOT NULL,
    seit           TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dt_freigaben (
    freigegeben_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dt_periode (
    id             INTEGER PRIMARY KEY CHECK (id = 1),
    start          TEXT NOT NULL,
    ende           TEXT NOT NULL,
    verlaengert    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS dt_startfreigabe (
    id             INTEGER PRIMARY KEY CHECK (id = 1),
    messurteil     TEXT NOT NULL CHECK (messurteil IN ('WEITER', 'VERWORFEN', 'OFFEN')),
    freigegeben_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dt_paper (
    accession      TEXT PRIMARY KEY,
    ticker         TEXT NOT NULL,
    tag            TEXT NOT NULL,
    kauf_id        TEXT,
    stueck         TEXT NOT NULL DEFAULT '0',
    kosten         TEXT NOT NULL DEFAULT '0',
    gekauft_at     TEXT,
    erloes         TEXT,
    verkauft_at    TEXT,
    ohne_order     TEXT,
    preis_alter_s  REAL,
    preis_dauer_s  REAL,
    ausgebucht_at  TEXT
);
CREATE TABLE IF NOT EXISTS dt_verkaeufe (
    order_id       TEXT PRIMARY KEY,
    accession      TEXT NOT NULL,
    gesendet_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS minute_bars (
    ticker         TEXT NOT NULL,
    bar_start      TEXT NOT NULL,
    open           TEXT NOT NULL,
    close          TEXT NOT NULL,
    PRIMARY KEY (ticker, bar_start)
);
"""


_TRENNER = "; "  # zwischen mehreren Gründen einer Sperre


@dataclass(frozen=True, slots=True)
class Schattentrade:
    accession: str
    ticker: str
    tag: date  # Handelstag in New York
    entschieden_at: datetime
    einstieg: Decimal | None
    ausstieg: Decimal | None
    ertrag: Decimal | None
    etf_ertrag: Decimal | None  # Vergleichsindex im selben Zeitfenster
    stand: str  # "offen", "bewertet" oder "ohne_kurs"


@dataclass(frozen=True, slots=True)
class Tag:
    tag: date
    modus: str
    stoerungen: tuple[str, ...]


def connect(path: str | PathLike[str] = ":memory:") -> sqlite3.Connection:
    """`core.storage.connect` (für das Order-Journal) plus die Tabellen des Daytraders."""
    conn = storage.connect(path)
    conn.executescript(_SCHEMA)
    # Datenbanken aus der Zeit vor `ausbuchen`, etwa von einem Probelauf.
    if not any(r["name"] == "ausgebucht_at" for r in conn.execute("PRAGMA table_info(dt_paper)")):
        conn.execute("ALTER TABLE dt_paper ADD COLUMN ausgebucht_at TEXT")
    return conn


def bekannt(conn: sqlite3.Connection) -> set[str]:
    """Accessions, über die schon entschieden ist."""
    return {row[0] for row in conn.execute("SELECT accession FROM dt_entscheidungen")}


def entscheidung_speichern(
    conn: sqlite3.Connection, s: Sighting, now: datetime, grund: str | None
) -> bool:
    """False, wenn schon entschieden. Ohne `grund` entsteht zugleich ein Schattentrade."""
    with conn:
        neu = conn.execute(
            "INSERT OR IGNORE INTO dt_entscheidungen VALUES (?, ?, ?, ?)",
            (s.accession, s.ticker, to_db_time(now), grund),
        ).rowcount
        if neu and grund is None:
            conn.execute(
                "INSERT INTO dt_schatten (accession, ticker, tag, entschieden_at, stand)"
                " VALUES (?, ?, ?, ?, 'offen')",
                (s.accession, s.ticker, regeln.tag(now).isoformat(), to_db_time(now)),
            )
    return bool(neu)


def schattentrades(conn: sqlite3.Connection, tag: date | None = None) -> list[Schattentrade]:
    """Alle Schattentrades, auf Wunsch eines Tages, in der Reihenfolge der Entscheidungen."""
    query = "SELECT * FROM dt_schatten"
    params: tuple = ()
    if tag is not None:
        query += " WHERE tag = ?"
        params = (tag.isoformat(),)
    rows = conn.execute(query + " ORDER BY entschieden_at, accession", params)
    return [
        Schattentrade(
            accession=r["accession"],
            ticker=r["ticker"],
            tag=date.fromisoformat(r["tag"]),
            entschieden_at=from_db_time(r["entschieden_at"]),
            einstieg=_betrag(r["einstieg"]),
            ausstieg=_betrag(r["ausstieg"]),
            ertrag=_betrag(r["ertrag"]),
            etf_ertrag=_betrag(r["etf_ertrag"]),
            stand=r["stand"],
        )
        for r in rows
    ]


def ohne_paper(conn: sqlite3.Connection) -> dict[str, date]:
    """Schattentrades aus Paper-Tagen ohne Zeile in `dt_paper`: Accession und Handelstag.

    Sie bleiben zurück, wenn der Lauf zwischen Entscheidung und Kauf endet.
    """
    rows = conn.execute(
        "SELECT s.accession, s.tag FROM dt_schatten s JOIN dt_tage t ON t.tag = s.tag"
        " WHERE t.modus = 'paper'"
        " AND NOT EXISTS (SELECT 1 FROM dt_paper p WHERE p.accession = s.accession)"
    )
    return {r["accession"]: date.fromisoformat(r["tag"]) for r in rows}


def tage_mit_offenen(conn: sqlite3.Connection, bis: date) -> list[date]:
    """Tage bis `bis` mit noch offenen Schattentrades, älteste zuerst."""
    rows = conn.execute(
        "SELECT DISTINCT tag FROM dt_schatten WHERE stand = 'offen' AND tag <= ? ORDER BY tag",
        (bis.isoformat(),),
    )
    return [date.fromisoformat(r["tag"]) for r in rows]


def gekauft(conn: sqlite3.Connection, tag: date) -> list[str]:
    """Ticker der Schattentrades des Tages."""
    return [t.ticker for t in schattentrades(conn, tag)]


def entscheidungen_je_grund(conn: sqlite3.Connection) -> dict[str | None, int]:
    """Zahl der Entscheidungen je Grund, None steht für einen Kauf."""
    return dict(
        conn.execute("SELECT grund, COUNT(*) FROM dt_entscheidungen GROUP BY grund ORDER BY grund")
    )


def tag_merken(conn: sqlite3.Connection, tag: date, modus: str) -> None:
    """Hält fest, dass an `tag` gelaufen wurde. Der erste Modus des Tages bleibt."""
    with conn:
        conn.execute("INSERT OR IGNORE INTO dt_tage VALUES (?, ?)", (tag.isoformat(), modus))


def stoerung(conn: sqlite3.Connection, tag: date, grund: str) -> None:
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO dt_stoerungen VALUES (?, ?)", (tag.isoformat(), grund)
        )


def tage(conn: sqlite3.Connection) -> list[Tag]:
    """Gemerkte Tage mit ihren Störungen, älteste zuerst."""
    stoerungen: dict[str, list[str]] = {}
    for row in conn.execute("SELECT tag, grund FROM dt_stoerungen ORDER BY rowid"):
        stoerungen.setdefault(row["tag"], []).append(row["grund"])
    return [
        Tag(date.fromisoformat(r["tag"]), r["modus"], tuple(stoerungen.get(r["tag"], ())))
        for r in conn.execute("SELECT tag, modus FROM dt_tage ORDER BY tag")
    ]


def sperren(conn: sqlite3.Connection, art: str, grund: str, now: datetime) -> None:
    """Setzt die Sperre `art`. Besteht sie schon, bleiben erster Grund und Zeitpunkt."""
    with conn:
        # ON CONFLICT statt OR IGNORE: Eine unbekannte `art` soll scheitern.
        conn.execute(
            "INSERT INTO dt_sperren VALUES (?, ?, ?) ON CONFLICT (art) DO NOTHING",
            (art, grund, to_db_time(now)),
        )


def sperre(conn: sqlite3.Connection, art: str) -> str | None:
    """Grund der Sperre `art`, None ohne Sperre."""
    row = conn.execute("SELECT grund FROM dt_sperren WHERE art = ?", (art,)).fetchone()
    return row["grund"] if row else None


def sperrgrund_ergaenzen(conn: sqlite3.Connection, art: str, grund: str, now: datetime) -> None:
    """Wie `sperren`, hängt einen neuen Grund aber an eine bestehende Sperre an."""
    gruende = sperrgruende(conn, art)
    if not gruende:
        sperren(conn, art, grund, now)
    elif grund not in gruende:
        with conn:
            conn.execute(
                "UPDATE dt_sperren SET grund = grund || ? WHERE art = ?", (_TRENNER + grund, art)
            )


def sperrgruende(conn: sqlite3.Connection, art: str) -> list[str]:
    """Die einzelnen Gründe der Sperre `art`, leer ohne Sperre."""
    grund = sperre(conn, art)
    return [] if grund is None else grund.split(_TRENNER)


def freigeben(conn: sqlite3.Connection, now: datetime) -> None:
    """Hebt alle Sperren auf. Nur nach einer Abschaltung zählt der Verlust ab `now` neu."""
    with conn:
        conn.execute(
            "INSERT INTO dt_freigaben"
            " SELECT ? WHERE EXISTS (SELECT 1 FROM dt_sperren WHERE art = 'abschaltung')",
            (to_db_time(now),),
        )
        conn.execute("DELETE FROM dt_sperren")


def freigegeben_seit(conn: sqlite3.Connection) -> datetime | None:
    """Zeitpunkt der letzten Freigabe nach einer Abschaltung."""
    value = conn.execute("SELECT MAX(freigegeben_at) FROM dt_freigaben").fetchone()[0]
    return from_db_time(value) if value else None


def _betrag(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)
