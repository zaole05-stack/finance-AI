"""Minutenkurse von Yahoo Finance für die Tickers der Sichtungen eines Tages.

yfinance liefert 1-Minuten-Balken nur für kurze Zeiträume (höchstens 8 Tage
pro Abruf, nur innerhalb der letzten Wochen). Darum jeden Handelstag nach
Börsenschluss laden. Nur reguläre Handelszeit (`prepost=False`). Minuten ohne
Handel fehlen bei Yahoo einfach. Die Auswertung behandelt das als Lücke.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from finance_ai.core.storage import from_db_time, to_db_time
from finance_ai.data.sec_edgar import EASTERN
from finance_ai.latency.sightings import list_sightings
from finance_ai.paper_trading.market_data import Bar, bars_from_frame

MINUTE = timedelta(minutes=1)
OPEN = time(9, 30)
CLOSE = time(16, 0)

Fetcher = Callable[[str, datetime, datetime], list[Bar]]


def fetch_yahoo_minutes(ticker: str, start: datetime, end: datetime) -> list[Bar]:
    """Lädt 1-Minuten-Balken über yfinance (Netzwerkzugriff)."""
    import yfinance as yf

    frame = yf.Ticker(ticker).history(
        start=start, end=end, interval="1m", auto_adjust=True, prepost=False
    )
    return bars_with_trades(ticker, frame)


def bars_with_trades(ticker: str, frame) -> list[Bar]:
    """Nur Minuten mit Umsatz. Ein Balken mit Volumen 0 trägt einen alten Kurs fort
    und darf in der Auswertung nicht als frischer Kurs gelten."""
    if "Volume" in frame.columns:
        frame = frame[frame["Volume"] > 0]
    return bars_from_frame(ticker, frame, MINUTE)


def save_bars(conn: sqlite3.Connection, bars: Iterable[Bar]) -> int:
    rows = [(b.ticker, to_db_time(b.start), str(b.open), str(b.close)) for b in bars]
    with conn:
        conn.executemany(
            """
            INSERT INTO minute_bars VALUES (?, ?, ?, ?)
            ON CONFLICT (ticker, bar_start) DO UPDATE SET open = excluded.open, close = excluded.close
            """,
            rows,
        )
    return len(rows)


def _day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time(0), EASTERN)
    return start, start + timedelta(days=1)


def load_bars(conn: sqlite3.Connection, ticker: str, day: date) -> list[Bar]:
    """Balken eines Tickers an einem Handelstag (ET), nach Beginn sortiert."""
    start, end = _day_bounds(day)
    rows = conn.execute(
        "SELECT bar_start, open, close FROM minute_bars"
        " WHERE ticker = ? AND bar_start >= ? AND bar_start < ? ORDER BY bar_start",
        (ticker.upper(), to_db_time(start), to_db_time(end)),
    )
    return [
        Bar(ticker, (s := from_db_time(r[0])), s + MINUTE, Decimal(r[1]), Decimal(r[2]))
        for r in rows
    ]


def download_day(
    conn: sqlite3.Connection, day: date, fetcher: Fetcher = fetch_yahoo_minutes
) -> dict[str, int | str]:
    """Lädt die Balken 09:30–16:00 ET für jeden Ticker mit Sichtung an `day`.

    Ergebnis je Ticker: Zahl gespeicherter Balken oder der Fehlertext.
    """
    start, end = _day_bounds(day)
    tickers = sorted({
        s.ticker for s in list_sightings(conn)
        if s.ticker and start <= (s.accepted_at or s.seen_at) < end
    })
    session = (datetime.combine(day, OPEN, EASTERN), datetime.combine(day, CLOSE, EASTERN))
    result: dict[str, int | str] = {}
    for ticker in tickers:
        try:
            result[ticker] = save_bars(conn, fetcher(ticker, *session))
        except Exception as err:  # yfinance wirft je nach Fehler sehr verschiedene Ausnahmen
            result[ticker] = f"Fehler: {err}"
    return result
