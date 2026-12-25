"""Tageskurse von Yahoo Finance für den Backtest, zwischengespeichert in SQLite.

Yahoo liefert Stundenkurse nur für 730 Tage, deshalb arbeitet der Backtest mit
Tageskursen. Jeder Handelstag ergibt zwei Kurse für `PriceSource`:
Eröffnung um 09:30 und Schluss um 16:00 New York. So laufen `decide()` und
`simulate()` unverändert. Eine Order nach Börsenschluss wird am nächsten
Morgen zur Eröffnung ausgeführt.

Bereinigung (geprüft an AAPL rund um den 4:1-Split vom 31.8.2020):
- `Close` von Yahoo ist bereits um Splits bereinigt, `Adj Close` zusätzlich um
  Dividenden. Für Renditen gilt `Adj Close`, die Eröffnung wird im selben
  Verhältnis bereinigt.
- `Stock Splits` ist am Split-Tag der Faktor (4 bei 4:1), sonst 0.
- Den damaligen, unbereinigten Kurs ergibt `raw_close`: Schlusskurs mal alle
  späteren Split-Faktoren. Er wird für den Abgleich mit dem gemeldeten
  Kaufpreis und für den damaligen Börsenwert gebraucht.

Für pleitegegangene und delistete Firmen hat Yahoo meist keine Kurse. Auch
„nichts gefunden“ wird gespeichert, damit kein Ticker zweimal abgefragt wird.
Die Daten sind inoffiziell, nur für private Nutzung, und gehören nicht ins Repo.
"""

from __future__ import annotations

import logging
import math
import re
import sqlite3
import time as clock
from bisect import bisect_left, bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from enum import Enum
from pathlib import Path

from finance_ai.data.sec_company import CompanyInfo
from finance_ai.data.sec_edgar import EASTERN
from finance_ai.paper_trading.prices import NoPriceError, Quote

OPEN_TIME = time(9, 30)
CLOSE_TIME = time(16, 0)
PRICE_STEP = Decimal("0.000001")
PRICE_TOLERANCE = Decimal("0.25")  # Abweichung zum gemeldeten Kaufpreis

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DailyBar:
    day: date
    open: Decimal  # um Splits bereinigt
    close: Decimal  # um Splits bereinigt
    adj_close: Decimal  # um Splits und Dividenden bereinigt
    split: Decimal  # Faktor am Split-Tag, sonst 0


Fetcher = Callable[[str], list[DailyBar]]

# Nach einem Nachladen ohne neue Kurse (leer, gekürzt, Fehler) frühestens so
# spät wieder versuchen, höchstens aber nach `refresh_after`.
RETRY_AFTER = timedelta(hours=3)


class TruncatedHistory(RuntimeError):
    """Beim Nachladen begann die Antwort später als die gespeicherten Kurse."""


def yahoo_symbol(ticker: str) -> str:
    """Kürzel in Yahoo-Schreibweise: Aktiengattungen mit Bindestrich (BRK.B → BRK-B)."""
    return ticker.strip().upper().replace(".", "-").replace("/", "-")


_EXCHANGE_PREFIX = re.compile(r"^(NYSE\s*MKT|NYSE|NASDAQ|NASD|AMEX|OTCBB|OTC)\s*:\s*")
_OTC_SUFFIX = re.compile(r"[.:\-](OB|PK|OTC|OTCBB|QB|QX)$")
_SYMBOL = re.compile(r"^[A-Z]{1,5}(-[A-Z])?$")


def ticker_candidates(raw: str) -> list[str]:
    """Yahoo-Kürzel aus dem gemeldeten Feld, in der gemeldeten Reihenfolge.

    Die Meldungen sind uneinheitlich, besonders vor 2012: OTC-Zusätze
    (PFLC.OB, SOSI:OB, SWWI.PK), mehrere Kürzel (ISCA, ISCB), Börsenpräfix
    (NYSE: RPT), Klammern und Anführungszeichen, Namensreste (LEE ENT).
    """
    text = raw.strip().upper().translate(str.maketrans("", "", "\"'()"))
    candidates: list[str] = []
    for part in re.split(r"[,;]", text):
        part = _OTC_SUFFIX.sub("", _EXCHANGE_PREFIX.sub("", part.strip()))
        if not part:
            continue
        part = part.split()[0] if " " in part and "/" not in part else part
        if "/" in part:
            left, _, right = (p.strip() for p in part.partition("/"))
            # TRX/B ist eine Aktiengattung, TRY/TRYB sind zwei Kürzel.
            pieces = [f"{left}-{right}"] if len(right) == 1 else [left, right]
        else:
            pieces = [part]
        for piece in pieces:
            symbol = yahoo_symbol(_OTC_SUFFIX.sub("", piece))
            if _SYMBOL.match(symbol) and symbol not in candidates:
                candidates.append(symbol)
    return candidates


def bars_from_frame(frame) -> list[DailyBar]:
    """pandas-DataFrame von `yfinance.Ticker.history(auto_adjust=False, actions=True)`."""
    bars = []
    for timestamp, row in frame.iterrows():
        values = [row.get(name) for name in ("Open", "Close", "Adj Close")]
        if any(v is None or (isinstance(v, float) and math.isnan(v)) or v <= 0 for v in values):
            continue
        split = row.get("Stock Splits") or 0.0
        bars.append(DailyBar(
            timestamp.date(),
            *(_decimal(v) for v in values),
            _decimal(0.0 if math.isnan(split) else split),
        ))
    return bars


def _yahoo_frame(ticker: str):
    """Der Abruf selbst. Fehler kommen als Ausnahme, nicht als leere Tabelle.

    In der Voreinstellung schluckt yfinance jeden Fehler. Dann sieht eine
    Zeitüberschreitung aus wie ein Ticker ohne Kurse, und der Speicher merkt
    sich das für immer.
    """
    import yfinance as yf

    debug = getattr(getattr(yf, "config", None), "debug", None)
    hidden = getattr(debug, "hide_exceptions", None)
    if hidden is not None:
        debug.hide_exceptions = False
    try:
        return yf.Ticker(ticker).history(
            period="max", interval="1d", auto_adjust=False, actions=True
        )
    finally:
        if hidden is not None:
            debug.hide_exceptions = hidden


def _unknown_to_yahoo(error: Exception) -> bool:
    """Eindeutige Antwort „diesen Ticker gibt es nicht (mehr)“, keine Störung."""
    from yfinance import exceptions as yfe

    if isinstance(error, (yfe.YFTickerMissingError, yfe.YFInvalidPeriodError)):
        return True
    return getattr(getattr(error, "response", None), "status_code", None) == 404


def fetch_yahoo_daily(ticker: str, retries: int = 3, backoff: float = 2.0) -> list[DailyBar]:
    """Alle Tageskurse eines Tickers (Netzwerkzugriff). Leer, wenn Yahoo ihn nicht kennt.

    Scheitert der Abruf nach allen Versuchen, kommt die Ausnahme durch. Der
    Speicher merkt sich dann nichts und fragt beim nächsten Mal wieder.
    """
    for attempt in range(retries + 1):
        try:
            return bars_from_frame(_yahoo_frame(ticker))
        except Exception as error:  # yfinance wirft je nach Fehler sehr verschiedene Ausnahmen
            if _unknown_to_yahoo(error):
                return []
            if attempt == retries:
                raise
            log.warning("Yahoo %s, Versuch %d: %s", ticker, attempt + 1, error)
            clock.sleep(backoff * 2**attempt)
    raise AssertionError("unerreichbar")


class DailyPriceStore:
    """Zwischenspeicher der Tageskurse. Nur `ensure` greift aufs Netz zu."""

    def __init__(self, path: Path, fetcher: Fetcher = fetch_yahoo_daily):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path)
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS daily_bars (
                ticker TEXT NOT NULL, day TEXT NOT NULL, open TEXT NOT NULL,
                close TEXT NOT NULL, adj_close TEXT NOT NULL, split TEXT NOT NULL,
                PRIMARY KEY (ticker, day));
            CREATE TABLE IF NOT EXISTS fetched (
                ticker TEXT PRIMARY KEY, fetched_at TEXT NOT NULL, bars INTEGER NOT NULL);
            -- Letzter Abrufversuch, auch ohne Ergebnis. `fetched_at` bleibt der
            -- Zeitpunkt der gespeicherten Kurse.
            CREATE TABLE IF NOT EXISTS attempted (
                ticker TEXT PRIMARY KEY, attempted_at TEXT NOT NULL);
            """
        )
        self._fetcher = fetcher
        self._series: dict[str, list[DailyBar]] = {}

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> DailyPriceStore:
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def ensure(self, ticker: str, *, refresh_after: timedelta | None = None) -> bool:
        """Lädt die Kurse beim ersten Mal. True, wenn es Kurse gibt.

        Mit `refresh_after` auch dann neu, wenn der letzte Abruf älter ist.
        Eine leere Antwort ersetzt dabei keine vorhandenen Kurse. Beginnt die
        Antwort später als die gespeicherten Kurse, ist sie gekürzt: Die Kurse
        bleiben, und es kommt `TruncatedHistory`. Nach einem solchen Versuch
        wartet der nächste `RETRY_AFTER`.
        """
        key = yahoo_symbol(ticker)
        row = self._conn.execute(
            "SELECT bars, fetched_at FROM fetched WHERE ticker = ?", (key,)
        ).fetchone()
        if row is not None and (refresh_after is None or self._fresh(key, row[1], refresh_after)):
            return row[0] > 0
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO attempted VALUES (?, ?)",
                (key, datetime.now(UTC).isoformat(timespec="seconds")),
            )
        bars = self._fetcher(key)
        if not bars and row is not None and row[0] > 0:
            return True
        if bars and row is not None and row[0] > 0:
            (first,) = self._conn.execute(
                "SELECT MIN(day) FROM daily_bars WHERE ticker = ?", (key,)
            ).fetchone()
            start = min(b.day for b in bars)
            if first is not None and start > date.fromisoformat(first):
                raise TruncatedHistory(
                    f"Yahoo {key}: Antwort beginnt erst am {start.isoformat()}, "
                    f"gespeichert ab {first}. Die gespeicherten Kurse bleiben"
                )
        with self._conn:
            self._conn.execute("DELETE FROM daily_bars WHERE ticker = ?", (key,))
            self._conn.executemany(
                "INSERT OR REPLACE INTO daily_bars VALUES (?, ?, ?, ?, ?, ?)",
                [(key, b.day.isoformat(), str(b.open), str(b.close), str(b.adj_close), str(b.split))
                 for b in bars],
            )
            self._conn.execute(
                "INSERT OR REPLACE INTO fetched VALUES (?, ?, ?)",
                (key, datetime.now(UTC).isoformat(timespec="seconds"), len(bars)),
            )
        self._series.pop(key, None)
        return bool(bars)

    def _fresh(self, key: str, fetched_at: str, refresh_after: timedelta) -> bool:
        now = datetime.now(UTC)
        if now - datetime.fromisoformat(fetched_at) < refresh_after:
            return True
        tried = self._conn.execute(
            "SELECT attempted_at FROM attempted WHERE ticker = ?", (key,)
        ).fetchone()
        return tried is not None and now - datetime.fromisoformat(tried[0]) < min(
            refresh_after, RETRY_AFTER
        )

    def bars(self, ticker: str) -> list[DailyBar]:
        key = yahoo_symbol(ticker)
        if key not in self._series:
            rows = self._conn.execute(
                "SELECT day, open, close, adj_close, split FROM daily_bars "
                "WHERE ticker = ? ORDER BY day", (key,),
            ).fetchall()
            self._series[key] = [
                DailyBar(date.fromisoformat(d), Decimal(o), Decimal(c), Decimal(a), Decimal(s))
                for d, o, c, a, s in rows
            ]
        return self._series[key]

    def raw_close(self, ticker: str, day: date) -> Decimal | None:
        """Damaliger, unbereinigter Schlusskurs am letzten Handelstag bis `day`."""
        bars = self.bars(ticker)
        i = bisect_right([b.day for b in bars], day)
        if i == 0:
            return None
        factor = Decimal(1)
        for later in bars[i:]:
            if later.split > 0:
                factor *= later.split
        return bars[i - 1].close * factor

    def source(self) -> DailyPriceSource:
        return DailyPriceSource(self)


class DailyPriceSource:
    """`PriceSource` mit Eröffnung (09:30) und Schluss (16:00) je Handelstag."""

    def __init__(self, store: DailyPriceStore):
        self._store = store
        self._quotes: dict[str, tuple[list[datetime], list[Decimal]]] = {}

    def first_at_or_after(self, ticker: str, when: datetime) -> Quote:
        times, prices = self._series(ticker)
        i = bisect_left(times, when)
        if i == len(times):
            raise NoPriceError(f"Kein Kurs für {ticker} ab {when.isoformat()}")
        return times[i], prices[i]

    def last_at_or_before(self, ticker: str, when: datetime) -> Quote:
        times, prices = self._series(ticker)
        i = bisect_right(times, when)
        if i == 0:
            raise NoPriceError(f"Kein Kurs für {ticker} bis {when.isoformat()}")
        return times[i - 1], prices[i - 1]

    def _series(self, ticker: str) -> tuple[list[datetime], list[Decimal]]:
        key = yahoo_symbol(ticker)
        if key not in self._quotes:
            times, prices = [], []
            for bar in self._store.bars(key):
                ratio = bar.adj_close / bar.close
                times += [datetime.combine(bar.day, OPEN_TIME, tzinfo=EASTERN),
                          datetime.combine(bar.day, CLOSE_TIME, tzinfo=EASTERN)]
                prices += [(bar.open * ratio).quantize(PRICE_STEP), bar.adj_close]
            if not times:
                raise NoPriceError(f"Keine Kurse für {ticker}")
            self._quotes[key] = (times, prices)
        return self._quotes[key]


class PriceStatus(Enum):
    OK = "ok"
    MISSING = "kein Kurs"
    MISMATCH = "Kurs passt nicht"


@dataclass(frozen=True, slots=True)
class PriceCheck:
    status: PriceStatus
    ticker: str | None  # das Kürzel, unter dem die Kurse gefunden wurden
    via_current_ticker: bool = False


def check_price(
    store: DailyPriceStore,
    ticker: str,
    company: CompanyInfo | None,
    day: date,
    reported_price: Decimal,
    tolerance: Decimal = PRICE_TOLERANCE,
) -> PriceCheck:
    """Gibt es Kurse, und gehören sie zur gemeldeten Firma?

    Versucht zuerst das damalige Kürzel, dann die heutigen der Firma (Firmen
    ändern ihr Kürzel). Passt der damalige Kurs nicht zum gemeldeten
    Kaufpreis, gehört das Kürzel vermutlich einer anderen Firma.
    """
    reported = ticker_candidates(ticker)
    current = [yahoo_symbol(t) for t in (company.tickers if company else ())]
    candidates = reported + [t for t in current if t not in reported]
    had_prices = False
    for position, candidate in enumerate(candidates):
        if not store.ensure(candidate):
            continue
        raw = store.raw_close(candidate, day)
        if raw is None:
            continue
        had_prices = True
        if abs(raw - reported_price) <= tolerance * reported_price:
            return PriceCheck(PriceStatus.OK, candidate, position >= len(reported))
    return PriceCheck(PriceStatus.MISMATCH if had_prices else PriceStatus.MISSING, None)


def _decimal(value) -> Decimal:
    return Decimal(str(float(value)))
