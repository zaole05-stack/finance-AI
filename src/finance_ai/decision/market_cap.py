"""Börsenwert im Betrieb: Aktienzahl laut SEC mal letzter Kurs (Entscheidung E8).

Der Backtest rechnet genauso (`evaluation/backtest.py`). Deshalb gelten auch hier
dieselben Grenzen: Nach einem Split stimmt der Wert erst wieder mit dem nächsten
Bericht, und ohne aktuelle Aktienzahl ist er unbekannt.

Der Emittent kommt aus der Form-4-Meldung des Signals, nicht aus dem Kürzel. Führt
die SEC das Kürzel nicht bei diesem Emittenten, gilt der Börsenwert als unbekannt
und `decide()` lehnt ab. Sonst kaufte ein Tippfehler in der Meldung eine fremde Aktie.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from finance_ai.core.storage import to_db_time
from finance_ai.data.sec_company import Client, load_company
from finance_ai.data.sec_edgar import EASTERN
from finance_ai.decision.agent import MarketCapLookup, MarketCapUnavailable
from finance_ai.paper_trading.prices import PriceSource

# Täglich neu laden: Ein neuer Bericht ändert die Aktienzahl, ein Umzug das Kürzel.
CACHE_AGE = timedelta(days=1)
# Nur Signale, über die noch entschieden wird (`max_signal_age`, 3 Tage, plus Puffer).
# Eine ältere Meldung mit falschem Kürzel soll gültige Signale nicht sperren.
RECENT = timedelta(days=4)


def sec_market_cap(
    conn: sqlite3.Connection,
    client: Client,
    prices: PriceSource,
    cache_dir: Path,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> MarketCapLookup:
    """Abfrage für `decide()`. None heißt unbekannt, `NoPriceError` noch kein Kurs."""

    def lookup(ticker: str) -> Decimal | None:
        now = clock()
        issuers = _issuers(conn, ticker, now - RECENT)
        if len(issuers) != 1:
            return None  # keine Meldung bekannt oder mehrere Firmen unter einem Kürzel
        try:
            info = load_company(client, issuers.pop(), cache_dir, CACHE_AGE)
        except Exception as error:  # noqa: BLE001 – Netz und SEC werfen sehr verschiedene Ausnahmen
            raise MarketCapUnavailable(type(error).__name__) from error
        if info is None or _plain(ticker) not in {_plain(t) for t in info.tickers}:
            return None
        shares = info.shares_at(now.astimezone(EASTERN).date())
        if not shares or shares < 0:
            return None
        return shares * prices.last_at_or_before(ticker, now)[1]

    return lookup


def _issuers(conn: sqlite3.Connection, ticker: str, since: datetime) -> set[str]:
    """Emittenten der jüngsten Insider-Signale zu diesem Kürzel."""
    rows = conn.execute(
        "SELECT DISTINCT t.issuer_cik FROM signals s "
        "JOIN insider_trades t ON s.id = 'insider:' || t.accession "
        "WHERE s.ticker = ? AND s.observed_at >= ?",
        (ticker, to_db_time(since)),
    )
    return {str(int(row[0])) for row in rows}


def _plain(ticker: str) -> str:
    """BRK.B, BRK/B und BRK-B sind dasselbe Kürzel."""
    return ticker.upper().replace(".", "-").replace("/", "-")
