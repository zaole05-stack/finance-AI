"""Sichtungen: wann eine Form-4-Meldung im Feed stand und wann wir sie gesehen haben.

Alles liegt in einer eigenen SQLite-Datei (Standard `data/latency.sqlite`),
getrennt vom Schema in `core/storage.py`. Zeiten werden in UTC gespeichert.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from os import PathLike

from finance_ai.core.storage import from_db_time, to_db_time
from finance_ai.data.form4 import parse_form4
from finance_ai.data.sec_edgar import FeedEntry, FeedPage, Filing
from finance_ai.experts.insider import signal_from_filing

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sightings (
    accession     TEXT PRIMARY KEY,
    cik           TEXT NOT NULL,
    feed_updated  TEXT NOT NULL,
    seen_at       TEXT NOT NULL,
    accepted_at   TEXT,
    ticker        TEXT,
    is_p_buy      INTEGER NOT NULL,
    passes_rules  INTEGER NOT NULL,
    error         TEXT
);
CREATE TABLE IF NOT EXISTS gaps (
    seen_at       TEXT NOT NULL,
    page_size     INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS polls (
    started_at    TEXT NOT NULL,
    duration_s    REAL NOT NULL,
    status        TEXT NOT NULL,
    new_entries   INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    started_at    TEXT NOT NULL,
    clock_offset_s REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS insider_trades (
    owner_cik     TEXT NOT NULL,
    issuer_cik    TEXT NOT NULL,
    trans_date    TEXT NOT NULL,
    filing_date   TEXT NOT NULL,
    code          TEXT NOT NULL,
    PRIMARY KEY (owner_cik, issuer_cik, trans_date, filing_date, code)
);
CREATE TABLE IF NOT EXISTS history_quarters (
    quarter       TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS sighting_owners (
    accession     TEXT NOT NULL,
    owner_cik     TEXT NOT NULL,
    issuer_cik    TEXT NOT NULL,
    PRIMARY KEY (accession, owner_cik)
);
CREATE TABLE IF NOT EXISTS owner_lookups (
    accession     TEXT PRIMARY KEY,
    error         TEXT
);
CREATE TABLE IF NOT EXISTS minute_bars (
    ticker        TEXT NOT NULL,
    bar_start     TEXT NOT NULL,
    open          TEXT NOT NULL,
    close         TEXT NOT NULL,
    PRIMARY KEY (ticker, bar_start)
);
"""


@dataclass(frozen=True, slots=True)
class Sighting:
    accession: str
    cik: str
    feed_updated: datetime  # Zeitstempel des Feed-Eintrags
    seen_at: datetime  # Zeitpunkt direkt nach unserem Feed-Abruf
    accepted_at: datetime | None  # ACCEPTANCE-DATETIME der SEC, None bei Abruffehler
    ticker: str | None
    is_p_buy: bool  # mindestens ein Kauf mit Code P
    passes_rules: bool  # Kaufsignal nach den Regeln des Insider-Experten
    error: str | None


def connect(path: str | PathLike[str] = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    return conn


def new_entries(page: FeedPage, known: set[str]) -> list[FeedEntry]:
    return [e for e in page.entries if e.ref.accession not in known]


def classify(
    entry: FeedEntry, seen_at: datetime, filing: Filing | None, error: str | None = None
) -> Sighting:
    """Ordnet eine gesehene Meldung ein. Ohne `filing` bleibt nur der Fehler."""
    accepted_at = ticker = None
    is_p_buy = passes_rules = False
    if filing is not None:
        accepted_at = filing.accepted_at
        try:
            doc = parse_form4(filing.xml)
            ticker = doc.ticker
            is_p_buy = any(t.code == "P" and t.acquired for t in doc.transactions)
            passes_rules = signal_from_filing(filing, seen_at) is not None
        except ValueError as err:
            error = f"XML nicht lesbar: {err}"
            ticker, is_p_buy, passes_rules = None, False, False
    return Sighting(
        accession=entry.ref.accession,
        cik=entry.ref.cik,
        feed_updated=entry.updated,
        seen_at=seen_at,
        accepted_at=accepted_at,
        ticker=ticker,
        is_p_buy=is_p_buy,
        passes_rules=passes_rules,
        error=error,
    )


def save_sighting(conn: sqlite3.Connection, s: Sighting) -> None:
    """Speichert eine Sichtung. Eine schon bekannte Meldung bleibt unverändert."""
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO sightings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                s.accession,
                s.cik,
                to_db_time(s.feed_updated),
                to_db_time(s.seen_at),
                to_db_time(s.accepted_at) if s.accepted_at else None,
                s.ticker,
                int(s.is_p_buy),
                int(s.passes_rules),
                s.error,
            ),
        )


def known_accessions(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute("SELECT accession FROM sightings")}


def list_sightings(conn: sqlite3.Connection, since: datetime | None = None) -> list[Sighting]:
    """Alle Sichtungen, nach `seen_at` sortiert, auf Wunsch ab `since`."""
    query = "SELECT * FROM sightings"
    params: tuple = ()
    if since is not None:
        query += " WHERE seen_at >= ?"
        params = (to_db_time(since),)
    rows = conn.execute(query + " ORDER BY seen_at, accession", params)
    return [_from_row(r) for r in rows]


def _from_row(r: sqlite3.Row) -> Sighting:
    return Sighting(
        accession=r["accession"],
        cik=r["cik"],
        feed_updated=from_db_time(r["feed_updated"]),
        seen_at=from_db_time(r["seen_at"]),
        accepted_at=from_db_time(r["accepted_at"]) if r["accepted_at"] else None,
        ticker=r["ticker"],
        is_p_buy=bool(r["is_p_buy"]),
        passes_rules=bool(r["passes_rules"]),
        error=r["error"],
    )
