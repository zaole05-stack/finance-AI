"""Echte Kurse: Stundenbalken von Yahoo Finance, zwischengespeichert in SQLite.

Regeln gegen Vorausschau (Lookahead), damit das Paper Trading nicht mit
Kursen rechnet, die es zum jeweiligen Zeitpunkt noch nicht gab:
- Eine Order wird zum **Eröffnungskurs** des ersten Balkens ausgeführt, der zu
  oder nach dem Ausführungszeitpunkt beginnt. Eine Order um 10:45 läuft also
  zum Eröffnungskurs um 11:30, eine Order nach Börsenschluss am nächsten Morgen.
- Ein Schlusskurs ist erst ab dem Ende seines Balkens bekannt.
- Balken, die beim Abruf noch nicht abgeschlossen sind, werden nicht gespeichert.

Kurse sind um Splits und Dividenden bereinigt (`auto_adjust=True`). Ein neuer
Abruf überschreibt ältere Werte. Ergebnisse deshalb immer per `simulate` über
die aktuelle Kursreihe neu berechnen, nicht aus alten Fills fortschreiben.

Nach einem Split liefert Yahoo die letzten Tage in neuer Größe, ältere
gespeicherte Balken stehen aber noch in alter. `download` erkennt das an den
überlappenden Balken: Weichen die ältesten davon alle um denselben Faktor ab,
werden alle älteren gespeicherten Balken mit ihm umgerechnet und der Faktor in
`price_adjustments` vermerkt. `split_factor_since` gibt ihn an `Account`
weiter, der damit die Stückzahl alter Orders umrechnet.

Ist eine große Anpassung zu sehen, aber kein einheitlicher Faktor (etwa Split
und Dividende auf einmal), speichert `download` nichts und wirft
`UnclearAdjustmentError`. Sonst stünden alte und neue Größe nebeneinander, und
ab dem nächsten Abruf fiele das nicht mehr auf. Der Ticker bekommt bis zur
Klärung keine neuen Kurse. Damit die Überlappung auch nach längerer Pause
reicht, beginnt jeder Abruf spätestens eine Woche vor dem letzten gespeicherten
Balken.

Yahoo liefert Stundenkurse nur für die letzten 730 Tage. Die Daten sind
inoffiziell und nur für private Nutzung gedacht.
"""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from statistics import median

from finance_ai.core.storage import from_db_time, to_db_time
from finance_ai.paper_trading.prices import NoPriceError, Quote

HOUR = timedelta(hours=1)
PRICE_STEP = Decimal("0.000001")
# Ab dieser Abweichung gilt ein überlappender Balken als angepasst.
ADJUSTMENT_TOLERANCE = Decimal("0.001")
# So viele älteste Balken müssen denselben Faktor zeigen. Ein einzelner
# korrigierter Balken ist eine Korrektur, keine Anpassung der Reihe.
MIN_ADJUSTED_BARS = 3
# Die jüngsten Balken der Überlappung dürfen ohne Muster abweichen.
RECENT_REVISED_BARS = 2
# Ab dieser Abweichung sperrt eine Anpassung ohne klaren Faktor den Ticker.
# Darunter liegen kleine Korrekturen und übliche Dividenden, darüber Splits.
UNCLEAR_THRESHOLD = Decimal("0.03")
# So weit reicht ein Abruf vor den letzten gespeicherten Balken zurück.
OVERLAP = timedelta(days=7)
# Älter liefert Yahoo keine Stundenkurse (730 Tage, ein Tag Reserve).
MAX_AGE = timedelta(days=729)


class UnclearAdjustmentError(NoPriceError):
    """Die Kursreihe wurde angepasst, der Faktor ist aber nicht eindeutig.

    Ein `NoPriceError`, damit ein gesperrter Ticker die anderen nicht aufhält.
    """


@dataclass(frozen=True, slots=True)
class Bar:
    ticker: str
    start: datetime
    end: datetime
    open: Decimal
    close: Decimal

    def __post_init__(self) -> None:
        object.__setattr__(self, "ticker", self.ticker.strip().upper())
        for name in ("start", "end"):
            value = getattr(self, name)
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"{name} braucht eine Zeitzone")
        if self.end <= self.start:
            raise ValueError("end muss nach start liegen")
        if self.open <= 0 or self.close <= 0:
            raise ValueError("Kurse müssen größer als 0 sein")


Fetcher = Callable[[str, datetime, datetime], list[Bar]]


def fetch_yahoo_hourly(ticker: str, start: datetime, end: datetime) -> list[Bar]:
    """Lädt Stundenbalken über yfinance (Netzwerkzugriff)."""
    import yfinance as yf

    frame = yf.Ticker(ticker).history(start=start, end=end, interval="1h", auto_adjust=True)
    return bars_from_frame(ticker, frame, HOUR)


def bars_from_frame(ticker: str, frame, interval: timedelta) -> list[Bar]:
    """Wandelt einen pandas-DataFrame mit Zeitindex und Spalten Open/Close in Balken um."""
    bars = []
    for timestamp, row in frame.iterrows():
        open_, close = row["Open"], row["Close"]
        if any(v is None or (isinstance(v, float) and math.isnan(v)) for v in (open_, close)):
            continue
        start = timestamp.to_pydatetime()
        bars.append(Bar(ticker, start, start + interval, _to_decimal(open_), _to_decimal(close)))
    return bars


class CachedPriceSource:
    """Kursquelle auf dem SQLite-Zwischenspeicher.

    Abfragen greifen nie selbst aufs Netz zu. Kurse kommen nur über
    `download` in den Speicher, damit klar ist, wann Netzwerkzugriffe passieren.
    """

    def __init__(
        self,
        conn: sqlite3.Connection,
        fetcher: Fetcher = fetch_yahoo_hourly,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._conn = conn
        self._fetcher = fetcher
        self._clock = clock
        # Ticker, deren letzter Abruf wegen unklarer Anpassung nicht gespeichert
        # wurde, mit der Meldung dazu.
        self.unclear: dict[str, str] = {}

    def download(self, ticker: str, start: datetime, end: datetime) -> int:
        """Lädt Balken und speichert die abgeschlossenen. Gibt deren Anzahl zurück.

        Wirft `UnclearAdjustmentError` und speichert nichts, wenn die Reihe
        angepasst wurde und der Faktor nicht eindeutig ist (Modultext).
        """
        now = self._clock()
        start = self._start_with_overlap(ticker, start, now)
        bars = [bar for bar in self._fetcher(ticker, start, end) if bar.end <= now]
        if not bars:
            raise NoPriceError(
                f"Keine abgeschlossenen Kurse für {ticker} zwischen {start.isoformat()} "
                f"und {end.isoformat()} (Stundenkurse gibt es nur für die letzten 730 Tage)"
            )
        with self._conn:
            # Sperrt schon vor dem Vergleich. Sonst sähen Dashboard und Lauf, die
            # gleichzeitig laden, beide die alten Balken und rechneten sie zweimal um.
            if not self._conn.in_transaction:
                self._conn.execute("BEGIN IMMEDIATE")
            clear = self._apply_adjustment(bars, min(now, end))
            if clear:
                self._conn.executemany(
                    """
                    INSERT INTO price_bars VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT (ticker, bar_start) DO UPDATE SET
                        bar_end = excluded.bar_end, open = excluded.open, close = excluded.close
                    """,
                    [
                        (b.ticker, to_db_time(b.start), to_db_time(b.end), str(b.open), str(b.close))
                        for b in bars
                    ],
                )
        # Erst hier werfen: Im Block nähme die Ausnahme auch zurück, was der
        # Aufrufer in derselben Transaktion schon geschrieben hat.
        if not clear:
            message = (
                f"{_key(ticker)}: Kursreihe angepasst, Faktor nicht eindeutig. "
                "Neue Kurse nicht gespeichert, bitte prüfen"
            )
            self.unclear[_key(ticker)] = message
            raise UnclearAdjustmentError(message)
        self.unclear.pop(_key(ticker), None)
        return len(bars)

    def _start_with_overlap(self, ticker: str, start: datetime, now: datetime) -> datetime:
        """Beginn des Abrufs, vorgezogen bis eine Woche vor den letzten gespeicherten Balken."""
        last = self._conn.execute(
            "SELECT MAX(bar_start) FROM price_bars WHERE ticker = ?", (_key(ticker),)
        ).fetchone()[0]
        if last is None:
            return start
        return min(start, max(from_db_time(last) - OVERLAP, now - MAX_AGE))

    def _apply_adjustment(self, bars: list[Bar], seen_at: datetime) -> bool:
        """Rechnet ältere Balken um, wenn die neuen eine Anpassung zeigen (Modultext).

        `False` heißt: große Anpassung ohne eindeutigen Faktor, nichts speichern.

        `seen_at` ist das Ende des Abrufs: Ab dann rechnet ein Lauf mit den neuen
        Kursen. Stand ein Balken schon vorher in neuer Größe da, gilt sein Ende:
        Vorher wird er nicht gespeichert, ein Lauf rechnet also noch mit den alten.
        """
        bars = sorted(bars, key=lambda b: b.start)
        ticker = bars[0].ticker
        stored = dict(
            self._conn.execute(
                "SELECT bar_start, close FROM price_bars WHERE ticker = ? "
                "AND bar_start BETWEEN ? AND ?",
                (ticker, to_db_time(bars[0].start), to_db_time(bars[-1].start)),
            ).fetchall()
        )
        overlap = [
            (bar, bar.close / Decimal(stored[key]))
            for bar in bars
            if (key := to_db_time(bar.start)) in stored
        ]
        changed = 0
        while changed < len(overlap) and abs(overlap[changed][1] - 1) > ADJUSTMENT_TOLERANCE:
            changed += 1
        # Nur ein Block am Anfang darf abweichen, danach muss alles unverändert
        # sein. Ausgenommen sind die jüngsten Balken, die Yahoo oft nachträglich
        # korrigiert. Sonst bliebe ein Split für immer unerkannt, denn ab dem
        # nächsten Abruf stimmt die Überlappung wieder.
        settled = overlap[changed : max(changed, len(overlap) - RECENT_REVISED_BARS)]
        rest_unchanged = all(abs(r - 1) <= ADJUSTMENT_TOLERANCE for _, r in settled)
        if changed == 0 or (changed < MIN_ADJUSTED_BARS and changed < len(overlap) and rest_unchanged):
            return True  # nichts angepasst oder nur einzelne Balken korrigiert
        ratios = [r for _, r in overlap[:changed]]
        factor = median(ratios)
        uniform = all(abs(r / factor - 1) <= ADJUSTMENT_TOLERANCE for r in ratios)
        if changed < MIN_ADJUSTED_BARS or not rest_unchanged or not uniform:
            return all(abs(r - 1) <= UNCLEAR_THRESHOLD for r in ratios)
        factor = _snap(factor)
        if changed < len(overlap):
            first_new = overlap[changed][0]
            boundary = first_new.start
            effective = min(first_new.end, seen_at)
        else:
            boundary = bars[-1].start + HOUR
            effective = seen_at
        older = self._conn.execute(
            "SELECT bar_start, open, close FROM price_bars WHERE ticker = ? AND bar_start < ?",
            (ticker, to_db_time(boundary)),
        ).fetchall()
        self._conn.executemany(
            "UPDATE price_bars SET open = ?, close = ? WHERE ticker = ? AND bar_start = ?",
            [
                (str(_scale(o, factor)), str(_scale(c, factor)), ticker, start)
                for start, o, c in older
            ],
        )
        # Liefert Yahoo nach einem Split noch einmal alte Kurse, gelten Hin- und
        # Rückrechnung ab demselben Balken. Dann zählt ihr Produkt.
        known = self._conn.execute(
            "SELECT factor FROM price_adjustments WHERE ticker = ? AND effective_from = ?",
            (ticker, to_db_time(effective)),
        ).fetchone()
        if known is not None:
            factor *= Decimal(known[0])
        self._conn.execute(
            "INSERT OR REPLACE INTO price_adjustments VALUES (?, ?, ?)",
            (ticker, to_db_time(effective), str(factor)),
        )
        return True

    def adjustments(self, ticker: str) -> list[tuple[datetime, Decimal]]:
        """Erkannte Anpassungen: (ab wann die Kurse in neuer Größe galten, Faktor)."""
        return [
            (from_db_time(at), Decimal(f))
            for at, f in self._conn.execute(
                "SELECT effective_from, factor FROM price_adjustments WHERE ticker = ? "
                "ORDER BY effective_from",
                (_key(ticker),),
            )
        ]

    def split_factor_since(self, ticker: str, when: datetime) -> Decimal:
        """Produkt der Faktoren, die erst nach `when` galten (1 ohne Anpassung).

        Eine Order von `when` rechnet in Stück zu den damaligen Kursen. Geteilt
        durch diesen Faktor ergibt sie Stück zur heutigen Kursreihe.
        """
        result = Decimal(1)
        for at, factor in self.adjustments(ticker):
            if at > when:
                result *= factor
        return result

    def first_at_or_after(self, ticker: str, when: datetime) -> Quote:
        row = self._conn.execute(
            "SELECT bar_start, open FROM price_bars WHERE ticker = ? AND bar_start >= ? "
            "ORDER BY bar_start LIMIT 1",
            (_key(ticker), to_db_time(when)),
        ).fetchone()
        if row is None:
            raise NoPriceError(f"Kein Kurs für {ticker} ab {when.isoformat()}")
        return from_db_time(row[0]), Decimal(row[1])

    def last_at_or_before(self, ticker: str, when: datetime) -> Quote:
        key, at = _key(ticker), to_db_time(when)
        opened = self._conn.execute(
            "SELECT bar_start, open FROM price_bars WHERE ticker = ? AND bar_start <= ? "
            "ORDER BY bar_start DESC LIMIT 1",
            (key, at),
        ).fetchone()
        closed = self._conn.execute(
            "SELECT bar_end, close FROM price_bars WHERE ticker = ? AND bar_end <= ? "
            "ORDER BY bar_end DESC LIMIT 1",
            (key, at),
        ).fetchone()
        candidates = [row for row in (opened, closed) if row is not None]
        if not candidates:
            raise NoPriceError(f"Kein Kurs für {ticker} bis {when.isoformat()}")
        # Bei gleichem Zeitpunkt gewinnt der Eröffnungskurs des neuen Balkens,
        # denn er entsteht nach dem Schluss des vorherigen.
        time, price = max(candidates, key=lambda row: (row[0], row is opened))
        return from_db_time(time), Decimal(price)


def _snap(factor: Decimal) -> Decimal:
    """Rundet auf ein einfaches Verhältnis wie 1/2 oder 10, wenn es so gut wie passt.

    Gerundete Kurse machen aus einem Split 2:1 sonst 0.4999998. Faktoren von
    Dividenden passen zu keinem einfachen Verhältnis und bleiben, wie sie sind.
    """
    simple = Fraction(factor).limit_denominator(100)
    if simple.numerator <= 100 and abs(Decimal(simple.numerator) / simple.denominator / factor - 1) < Decimal("0.0005"):
        return Decimal(simple.numerator) / Decimal(simple.denominator)
    return factor


def _scale(price: str, factor: Decimal) -> Decimal:
    return (Decimal(price) * factor).quantize(PRICE_STEP)


def _key(ticker: str) -> str:
    return ticker.strip().upper()


def _to_decimal(value) -> Decimal:
    return Decimal(str(float(value))).quantize(PRICE_STEP)
