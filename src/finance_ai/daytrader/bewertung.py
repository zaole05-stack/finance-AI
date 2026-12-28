"""Schatten-Ertrag aus Minutenkursen, daneben der Vergleichsindex im selben Zeitfenster."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal

from finance_ai.boersenzeiten import sitzung
from finance_ai.core.settings import DEFAULT_BENCHMARK
from finance_ai.daytrader import buch
from finance_ai.daytrader.regeln import HALTEN, KOSTEN
from finance_ai.latency.analysis import MAX_STALE
from finance_ai.latency.minute_prices import Fetcher, fetch_yahoo_minutes, load_bars, save_bars
from finance_ai.paper_trading.market_data import Bar


def schatten_ertrag(
    entschieden_at: datetime, bars: Sequence[Bar]
) -> tuple[Decimal, Decimal, Decimal] | None:
    """(Einstieg, Ausstieg, Ertrag nach Kosten), None ohne brauchbaren Kurs."""
    kurse = _kurse(entschieden_at, bars)
    if kurse is None:
        return None
    einstieg, ausstieg = kurse
    return einstieg, ausstieg, _rendite(einstieg, ausstieg) - KOSTEN


def bewerten(
    conn: sqlite3.Connection, tag: date, fetcher: Fetcher = fetch_yahoo_minutes
) -> dict[str, int]:
    """Bewertet die noch nicht bewerteten Schattentrades des Tages.

    Die Zahlen zählen den Stand dieser Trades nach dem Lauf.
    """
    zahlen = {"bewertet": 0, "ohne_kurs": 0, "offen": 0}
    ergebnisse = []  # (Trade, Einstieg, Ausstieg, Ertrag)
    for t in buch.schattentrades(conn, tag):
        if t.stand == "bewertet":
            continue
        bars = _balken(conn, t.ticker, tag, fetcher)
        if bars is None:
            zahlen[t.stand] += 1
            continue
        ergebnis = schatten_ertrag(t.entschieden_at, bars)
        if ergebnis is None:
            zahlen["ohne_kurs"] += 1
            with conn:
                conn.execute(
                    "UPDATE dt_schatten SET stand = 'ohne_kurs' WHERE accession = ?",
                    (t.accession,),
                )
        else:
            zahlen["bewertet"] += 1
            ergebnisse.append((t, *ergebnis))
    if not ergebnisse:
        return zahlen
    etf = _balken(conn, DEFAULT_BENCHMARK, tag, fetcher) or []
    with conn:
        for t, einstieg, ausstieg, ertrag in ergebnisse:
            kurse = _kurse(t.entschieden_at, etf)
            conn.execute(
                "UPDATE dt_schatten SET einstieg = ?, ausstieg = ?, ertrag = ?, etf_ertrag = ?,"
                " stand = 'bewertet' WHERE accession = ?",
                (
                    str(einstieg),
                    str(ausstieg),
                    str(ertrag),
                    None if kurse is None else str(_rendite(*kurse)),
                    t.accession,
                ),
            )
    return zahlen


def _kurse(entschieden_at: datetime, bars: Sequence[Bar]) -> tuple[Decimal, Decimal] | None:
    """Kauf zur ersten Eröffnung nach der Entscheidung, Verkauf zum letzten Schluss bis `HALTEN`."""
    danach = (b for b in bars if b.start >= entschieden_at)
    einstieg = min(danach, key=lambda b: b.start, default=None)
    if einstieg is None or einstieg.start - entschieden_at > MAX_STALE:
        return None
    ziel = einstieg.start + HALTEN
    ausstieg = max(
        (b for b in bars if b.start >= einstieg.start and b.end <= ziel),
        key=lambda b: b.end,
        default=None,
    )
    if ausstieg is None or ziel - ausstieg.end > MAX_STALE:
        return None
    return einstieg.open, ausstieg.close


def _rendite(einstieg: Decimal, ausstieg: Decimal) -> Decimal:
    return ausstieg / einstieg - 1


def _balken(
    conn: sqlite3.Connection, ticker: str, tag: date, fetcher: Fetcher
) -> list[Bar] | None:
    """Lädt und speichert die Balken der Sitzung, None wenn der Abruf scheitert."""
    try:
        save_bars(conn, fetcher(ticker, *sitzung(tag)))
    except Exception:  # yfinance wirft je nach Fehler sehr verschiedene Ausnahmen
        return None
    return load_bars(conn, ticker, tag)
