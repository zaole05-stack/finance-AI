"""Schatten-Ertrag aus Minutenkursen, daneben der Vergleichsindex im selben Zeitfenster."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from finance_ai.boersenzeiten import sitzung
from finance_ai.core.settings import DEFAULT_BENCHMARK
from finance_ai.data.sec_edgar import EASTERN
from finance_ai.daytrader import buch
from finance_ai.daytrader.regeln import HALTEN, KOSTEN
from finance_ai.latency.analysis import MAX_STALE
from finance_ai.latency.minute_prices import Fetcher, fetch_yahoo_minutes, load_bars, save_bars
from finance_ai.paper_trading.market_data import Bar

# So lange nach Tagesende (New York) gilt eine leere Kursantwort noch als vorläufig.
KURS_FRIST = timedelta(days=5)


def schatten_ertrag(
    entschieden_at: datetime, bars: Sequence[Bar]
) -> tuple[Decimal, Decimal, Decimal] | None:
    """(Einstieg, Ausstieg, Ertrag nach Kosten), None ohne brauchbaren Kurs."""
    fenster = _fenster(entschieden_at, bars)
    if fenster is None:
        return None
    einstieg, ausstieg = fenster[0].open, fenster[1].close
    return einstieg, ausstieg, _rendite(einstieg, ausstieg) - KOSTEN


def bewerten(
    conn: sqlite3.Connection,
    tag: date,
    fetcher: Fetcher = fetch_yahoo_minutes,
    *,
    now: datetime | None = None,
) -> dict[str, int]:
    """Bewertet die noch nicht bewerteten Schattentrades des Tages.

    Mit `now` bleibt ein Trade unberührt, dessen Fenster noch nicht sicher vorbei ist.
    Scheitert der Abruf oder liefert er keine Balken, behält der Trade seinen Stand;
    ab `KURS_FRIST` nach dem Tag wird eine leere Antwort zu `ohne_kurs`.
    Die Zahlen zählen den Stand dieser Trades nach dem Lauf.
    """
    zahlen = {"bewertet": 0, "ohne_kurs": 0, "offen": 0}
    ergebnisse = []  # (Trade, Beginn des Einstiegsbalkens, Einstieg, Ausstieg, Ertrag)
    je_ticker: dict[str, list[Bar] | None] = {}
    frist_ende = datetime.combine(tag + timedelta(days=1), time(), EASTERN) + KURS_FRIST
    frist_um = now is not None and now >= frist_ende
    for t in buch.schattentrades(conn, tag):
        if t.stand == "bewertet":
            continue
        # MAX_STALE: So viel später als die Entscheidung darf der Einstieg liegen.
        if now is not None and now < t.entschieden_at + HALTEN + MAX_STALE:
            zahlen[t.stand] += 1
            continue
        if t.ticker not in je_ticker:
            je_ticker[t.ticker] = _balken(conn, t.ticker, tag, fetcher)
        bars = je_ticker[t.ticker]
        if bars is None or (not bars and not frist_um):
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
            start = _fenster(t.entschieden_at, bars)[0].start
            ergebnisse.append((t, start, *ergebnis))
    if not ergebnisse:
        return zahlen
    etf = _balken(conn, DEFAULT_BENCHMARK, tag, fetcher) or []
    with conn:
        for t, start, einstieg, ausstieg, ertrag in ergebnisse:
            vergleich = _fenster(start, etf)
            conn.execute(
                "UPDATE dt_schatten SET einstieg = ?, ausstieg = ?, ertrag = ?, etf_ertrag = ?,"
                " stand = 'bewertet' WHERE accession = ?",
                (
                    str(einstieg),
                    str(ausstieg),
                    str(ertrag),
                    None
                    if vergleich is None
                    else str(_rendite(vergleich[0].open, vergleich[1].close)),
                    t.accession,
                ),
            )
    return zahlen


def _fenster(ab: datetime, bars: Sequence[Bar]) -> tuple[Bar, Bar] | None:
    """Einstiegs- und Ausstiegsbalken: erste Eröffnung ab `ab`, letzter Schluss bis `HALTEN`."""
    danach = (b for b in bars if b.start >= ab)
    einstieg = min(danach, key=lambda b: b.start, default=None)
    if einstieg is None or einstieg.start - ab > MAX_STALE:
        return None
    ziel = einstieg.start + HALTEN
    ausstieg = max(
        (b for b in bars if b.start >= einstieg.start and b.end <= ziel),
        key=lambda b: b.end,
        default=None,
    )
    if ausstieg is None or ziel - ausstieg.end > MAX_STALE:
        return None
    return einstieg, ausstieg


def _rendite(einstieg: Decimal, ausstieg: Decimal) -> Decimal:
    return ausstieg / einstieg - 1


def _balken(
    conn: sqlite3.Connection, ticker: str, tag: date, fetcher: Fetcher
) -> list[Bar] | None:
    """Lädt und speichert die Balken der Sitzung, None wenn der Abruf scheitert."""
    try:
        bars = fetcher(ticker, *sitzung(tag))
    except Exception:  # yfinance wirft je nach Fehler sehr verschiedene Ausnahmen
        return None
    save_bars(conn, bars)
    return load_bars(conn, ticker, tag)
