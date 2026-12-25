"""Makroreihen von FRED/ALFRED (St. Louis Fed), zwischengespeichert in SQLite.

Jeder Wert trägt, ab wann er bekannt war (`available_from`). ALFRED nennt nur
ein Datum, deshalb gilt alles erst ab dem Folgetag, 00:00 New York:

- Monatsreihen: ab der Erstveröffentlichung laut ALFRED. Spätere Revisionen
  ersetzen den Wert erst ab ihrem eigenen Datum.
- `DAILY_SERIES`: ab dem Tag nach der Beobachtung, mit dem heutigen Wert.
- `SAHMREALTIME`: ihre ALFRED-Vintages beginnen erst 2019. Das Datum kommt
  deshalb von der Erstveröffentlichung von `UNRATE` für denselben Monat, der
  Wert aus der ersten Vintage, damit keine spätere Revision unter dem alten
  Datum erscheint.

Nur `MacroStore.ensure` greift aufs Netz zu. Die Adresse enthält den
API-Schlüssel, deshalb wird sie nie geloggt und steht in keiner Meldung.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from finance_ai.config import fred_api_key
from finance_ai.core.storage import from_db_time, to_db_time
from finance_ai.data.sec_edgar import EASTERN

ALLOWED_SERIES = frozenset({"T10Y3M", "BAA10Y", "CPIAUCNS", "SAHMREALTIME", "UNRATE"})
DAILY_SERIES = frozenset({"T10Y3M", "BAA10Y"})

API_URL = "https://api.stlouisfed.org/fred/series/observations"
OPEN_END = "9999-12-31"  # realtime_end einer Vintage, die noch gilt
TIMEOUT_SECONDS = 30
API_LIMIT = 100_000  # Voreinstellung von FRED für `limit`


@dataclass(frozen=True, slots=True)
class Observation:
    series: str
    day: date
    value: Decimal
    available_from: datetime


Fetcher = Callable[[str], str]


class FredError(RuntimeError):
    pass


def fetch_alfred(series: str) -> str:
    """Antwort von `fred/series/observations` als JSON-Text (Netzwerkzugriff)."""
    _check_series(series)
    query = {"series_id": series, "api_key": fred_api_key(), "file_type": "json"}
    # Tagesreihen nur in der heutigen Fassung: Mit allen Vintages antwortet FRED mit 502.
    if series not in DAILY_SERIES:
        query |= {"realtime_start": "1776-07-04", "realtime_end": OPEN_END}
    try:
        with urlopen(f"{API_URL}?{urlencode(query)}", timeout=TIMEOUT_SECONDS) as response:
            return response.read().decode("utf-8")
    except HTTPError as error:
        reason = f"HTTP {error.code}"
    except (OSError, HTTPException, UnicodeDecodeError) as error:
        # Nur der Typ: Der Text der Ausnahme kann die Adresse enthalten.
        reason = f"Abruf gescheitert ({type(error).__name__})"
    # Erst nach dem except-Block: So hängt die Ausnahme mit der Adresse (und dem
    # Schlüssel) auch nicht als `__context__` an der Meldung.
    raise FredError(f"FRED {series}: {reason}")


# Nach einem Nachladen ohne neue Werte (leer, unlesbar, Fehler) frühestens so
# spät wieder versuchen, höchstens aber nach `refresh_after`.
RETRY_AFTER = timedelta(hours=3)


class MacroStore:
    """Zwischenspeicher der Makroreihen mit einer Zeile je Vintage."""

    def __init__(self, path: Path, fetcher: Fetcher = fetch_alfred):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path)
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS observations (
                series TEXT NOT NULL, day TEXT NOT NULL, value TEXT NOT NULL,
                available_from TEXT NOT NULL, valid_from TEXT NOT NULL, valid_until TEXT,
                PRIMARY KEY (series, day, valid_from));
            CREATE TABLE IF NOT EXISTS fetched (
                series TEXT PRIMARY KEY, fetched_at TEXT NOT NULL);
            -- Letzter Abrufversuch, auch ohne Ergebnis.
            CREATE TABLE IF NOT EXISTS attempted (
                series TEXT PRIMARY KEY, attempted_at TEXT NOT NULL);
            """
        )
        self._fetcher = fetcher

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> MacroStore:
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def ensure(self, series: str, *, refresh_after: timedelta | None = None) -> bool:
        """Lädt die Reihe beim ersten Mal oder wenn sie älter als `refresh_after` ist.

        True, wenn es Werte gibt. Eine leere Antwort ersetzt nichts. Nach einem
        Versuch ohne neue Werte wartet der nächste `RETRY_AFTER`. Scheitert bei
        SAHMREALTIME das Nachladen von UNRATE, wird SAHMREALTIME trotzdem
        geladen; danach kommt der Fehler, bei zwei Fehlern beide in einem.
        """
        _check_series(series)
        fehler: list[Exception] = []
        dated = True
        if series == "SAHMREALTIME":
            # SAHMREALTIME braucht UNRATE als Datumsquelle.
            try:
                dated = self.ensure("UNRATE", refresh_after=refresh_after)
            except Exception as error:  # noqa: BLE001  wird unten erneut geworfen
                fehler.append(error)
        row = self._conn.execute(
            "SELECT fetched_at FROM fetched WHERE series = ?", (series,)
        ).fetchone()
        if row is None or (refresh_after is not None and not self._fresh(series, row[0], refresh_after)):
            with self._conn:
                self._conn.execute(
                    "INSERT OR REPLACE INTO attempted VALUES (?, ?)",
                    (series, to_db_time(datetime.now(UTC))),
                )
            try:
                self._load(series)
            except Exception as error:
                if not fehler:
                    raise
                raise FredError(f"{fehler[0]}; {error}") from error
        if fehler:
            raise fehler[0]
        stored = self._conn.execute(
            "SELECT 1 FROM observations WHERE series = ? LIMIT 1", (series,)
        ).fetchone()
        return dated and stored is not None

    def _fresh(self, series: str, fetched_at: str, refresh_after: timedelta) -> bool:
        now = datetime.now(UTC)
        if now - from_db_time(fetched_at) < refresh_after:
            return True
        tried = self._conn.execute(
            "SELECT attempted_at FROM attempted WHERE series = ?", (series,)
        ).fetchone()
        return tried is not None and now - from_db_time(tried[0]) < min(refresh_after, RETRY_AFTER)

    def last_known(self, series: str, at: datetime) -> Observation | None:
        """Die jüngste Beobachtung, die zu `at` bekannt war, im damaligen Stand."""
        found = self.history(series, at, 1)
        return found[0] if found else None

    def history(self, series: str, at: datetime, n: int) -> list[Observation]:
        """Die letzten `n` zu `at` bekannten Beobachtungen, ältere zuerst."""
        _check_series(series)
        if at.utcoffset() is None:
            raise ValueError("`at` braucht eine Zeitzone")
        moment = to_db_time(at)
        if series == "SAHMREALTIME":
            sql = """
                SELECT s.day, s.value, u.first FROM observations s
                JOIN (SELECT day, MIN(available_from) AS first FROM observations
                      WHERE series = 'UNRATE' GROUP BY day) u ON u.day = s.day
                WHERE s.series = ? AND u.first <= ?
                ORDER BY s.day DESC LIMIT ?"""
            params = (series, moment, max(n, 0))
        else:
            sql = """
                SELECT day, value, available_from FROM observations
                WHERE series = ? AND valid_from <= ? AND (valid_until IS NULL OR valid_until > ?)
                ORDER BY day DESC LIMIT ?"""
            params = (series, moment, moment, max(n, 0))
        rows = self._conn.execute(sql, params).fetchall()
        return [
            Observation(series, date.fromisoformat(day), Decimal(value),
                        from_db_time(available).astimezone(EASTERN))
            for day, value, available in reversed(rows)
        ]

    def _load(self, series: str) -> None:
        text = self._fetcher(series)
        try:
            antwort = json.loads(text)
            rows = _parse(series, antwort["observations"])
            # Mehr Treffer als `limit`: FRED liefert dann nur den ersten Teil.
            anzahl = antwort.get("count", 0)
            limit = antwort.get("limit", API_LIMIT)
            abgeschnitten = anzahl > limit
        except (ValueError, KeyError, TypeError, ArithmeticError):
            raise FredError(f"FRED {series}: Antwort nicht lesbar") from None
        if abgeschnitten:
            raise FredError(f"FRED {series}: Antwort unvollständig ({anzahl} Werte, Limit {limit})")
        if not rows:
            return
        with self._conn:
            self._conn.execute("DELETE FROM observations WHERE series = ?", (series,))
            self._conn.executemany("INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?)", rows)
            self._conn.execute(
                "INSERT OR REPLACE INTO fetched VALUES (?, ?)",
                (series, to_db_time(datetime.now(UTC))),
            )


def _parse(series: str, observations: list[dict]) -> list[tuple]:
    """Zeilen für die Tabelle `observations`. "." heißt: kein Wert."""
    # Älteste Vintage zuerst, damit die erste je Tag die Erstveröffentlichung ist.
    valued = sorted(
        (o for o in observations if o["value"] != "."),
        key=lambda o: (o["date"], o["realtime_start"]),
    )
    if series in DAILY_SERIES or series == "SAHMREALTIME":
        # Eine Zeile je Tag. Die Realtime-Daten sagen hier nichts darüber, wann
        # der Wert bekannt wurde. Tagesreihen kommen nur in der heutigen Fassung,
        # bei SAHMREALTIME zählt die erste Vintage.
        values: dict[str, str] = {}
        for o in valued:
            values.setdefault(o["date"], str(Decimal(o["value"])))
        # Nachtrag A.10: FRED veröffentlicht den Tageswert von d erst im Laufe
        # von d+1, ohne Uhrzeit. Wie bei den Monatsreihen gilt der
        # Veröffentlichungstag noch nicht als bekannt, also ab d+2, 00:00 ET.
        lag = 2 if series in DAILY_SERIES else 1
        rows = []
        for day, value in values.items():
            known = _known_from(day, lag)
            rows.append((series, day, value, known, known, None))
        return rows
    first: dict[str, str] = {}
    rows = []
    for o in valued:
        day = o["date"]
        start = _known_from(o["realtime_start"], 1)
        # realtime_end zählt mit, und auch die Nachfolgerin gilt erst einen Tag
        # später. Deshalb endet eine Vintage zwei Tage nach realtime_end.
        end = None if o["realtime_end"] == OPEN_END else _known_from(o["realtime_end"], 2)
        rows.append(
            (series, day, str(Decimal(o["value"])), first.setdefault(day, start), start, end)
        )
    return rows


def _known_from(day: str, days_later: int) -> str:
    """00:00 New York, `days_later` Tage nach `day`, im Format der Datenbank."""
    later = date.fromisoformat(day) + timedelta(days=days_later)
    return to_db_time(datetime.combine(later, time(), tzinfo=EASTERN))


def _check_series(series: str) -> None:
    if series not in ALLOWED_SERIES:
        raise ValueError(f"Unbekannte FRED-Reihe: {series!r}")
