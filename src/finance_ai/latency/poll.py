"""Poller: fragt den Atom-Feed der SEC in kurzen Abständen ab und speichert Sichtungen.

`seen_at` ist der Zeitpunkt direkt nach dem Abruf der Feed-Seite, also der
frühestmögliche Moment, in dem wir von einer Meldung wissen konnten. Die
`.txt`-Abrufe danach verschieben ihn nicht.
"""

from __future__ import annotations

import http.client
import logging
import queue
import sqlite3
import threading
import time
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

from finance_ai.core.storage import to_db_time
from finance_ai.data.sec_edgar import (
    FeedEntry,
    Filing,
    current_feed_url,
    fetch_filing,
    parse_current_feed,
)
from finance_ai.latency.sightings import (
    classify,
    known_accessions,
    new_entries,
    save_sighting,
)

POLL_PAGE_SIZE = 40
MAX_CLOCK_OFFSET = timedelta(seconds=2)  # Date-Header hat nur ganze Sekunden
SEC_HOME = "https://www.sec.gov/"

# Abgebrochene Antworten (IncompleteRead) und Wartungsseiten statt XML (ValueError)
# dürfen den Poller nicht beenden.
FETCH_ERRORS = (OSError, ValueError, http.client.HTTPException)

log = logging.getLogger(__name__)
Clock = Callable[[], datetime]


@dataclass(frozen=True, slots=True)
class FeedResult:
    """Ein Abruf der Feed-Seite: Text oder Fehler, mit Zeitpunkt und Dauer."""

    seen_at: datetime  # direkt nach dem Abruf
    duration_s: float
    text: str | None
    error: str | None


class Recorder:
    """Schreibt Abrufe und Sichtungen. Läuft nur in einem Thread (SQLite).

    `feed` gibt die neuen Meldungen zum Laden der `.txt` heraus und merkt sie
    sich sofort, damit ein zweiter Abruf sie nicht noch einmal verteilt.
    Lücken werden erst ab der zweiten gelesenen Seite gezählt: Die erste
    Seite eines Laufs ist der Rückstand gegen den letzten Lauf.
    """

    def __init__(self, conn: sqlite3.Connection, check_first_gap: bool = False):
        self.conn = conn
        self.known = known_accessions(conn)
        self._check_gap = check_first_gap

    def feed(self, result: FeedResult) -> list[tuple[FeedEntry, datetime]]:
        status, fresh = result.error or "ok", []
        if result.error is None and result.text:
            try:
                page = parse_current_feed(result.text)
            except ValueError as err:
                status = f"ValueError: {err}"[:200]
            else:
                fresh = new_entries(page, self.known)
                if self._check_gap and self.known and page.entries and len(fresh) == len(page.entries):
                    log.warning("Lücke im Feed: keine bekannte Meldung unter %d Einträgen", page.size)
                    with self.conn:
                        self.conn.execute(
                            "INSERT INTO gaps VALUES (?, ?)", (to_db_time(result.seen_at), page.size)
                        )
                self.known.update(e.ref.accession for e in fresh)
                self._check_gap = True
        started = result.seen_at - timedelta(seconds=result.duration_s)
        with self.conn:
            self.conn.execute(
                "INSERT INTO polls VALUES (?, ?, ?, ?)",
                (to_db_time(started), result.duration_s, status, len(fresh)),
            )
        return [(e, result.seen_at) for e in fresh]

    def filing(self, entry: FeedEntry, seen_at: datetime, filing: Filing | None, error: str | None) -> None:
        save_sighting(self.conn, classify(entry, seen_at, filing, error))


def fetch_feed(client, clock: Clock) -> FeedResult:
    """Ruft die erste Feed-Seite ab. Fehler landen im Ergebnis, nicht als Ausnahme."""
    started = time.monotonic()
    text, error = None, None
    try:
        text = client.get(current_feed_url(start=0, count=POLL_PAGE_SIZE))
    except FETCH_ERRORS as err:
        error = f"{type(err).__name__}: {err}"[:200]
    return FeedResult(clock(), time.monotonic() - started, text, error)


def fetch_entry(client, entry: FeedEntry) -> tuple[Filing | None, str | None]:
    try:
        filing = fetch_filing(client, entry.ref)
    except FETCH_ERRORS as err:
        return None, f"Abruf fehlgeschlagen: {err}"
    return (filing, None) if filing is not None else (None, "Meldung nicht gefunden (404)")


def poll_once(client, conn: sqlite3.Connection, clock: Clock, check_gap: bool = True) -> int:
    """Ein Abruf der Feed-Seite und aller neuen `.txt`, nacheinander. Zahl neuer Sichtungen."""
    recorder = Recorder(conn, check_first_gap=check_gap)
    fresh = recorder.feed(fetch_feed(client, clock))
    for entry, seen_at in fresh:
        recorder.filing(entry, seen_at, *fetch_entry(client, entry))
    return len(fresh)


def clock_offset(user_agent: str) -> timedelta:
    """Lokale Uhr minus Uhr der SEC, aus dem `Date`-Header einer HEAD-Anfrage.

    Der Header hat nur ganze Sekunden. Die wahre Serverzeit liegt also in
    [Date, Date + 1 s). Geschätzt wird die Mitte.
    """
    request = urllib.request.Request(SEC_HOME, method="HEAD", headers={"User-Agent": user_agent})
    with urllib.request.urlopen(request, timeout=10) as response:
        local = datetime.now(UTC)
        server = parsedate_to_datetime(response.headers["Date"]) + timedelta(milliseconds=500)
    return local - server


def run(
    conn: sqlite3.Connection,
    feed_clients: Sequence,
    filing_client,
    interval: float,
    clock: Clock,
    stop: Callable[[], bool],
    measure_offset: Callable[[], timedelta],
) -> None:
    """Prüft die Uhr und fragt den Feed ab, bis `stop()` zutrifft.

    Jeder Feed-Client fragt alle `interval` Sekunden in einem eigenen Thread
    ab, gegeneinander versetzt: Bei zwei Clients kommt alle `interval / 2` ein
    Abruf, und ein hängender Abruf hält den anderen nicht auf. Die `.txt`
    lädt ein eigener Thread, damit sie den Feed nicht bremsen. Geschrieben
    wird nur in diesem Thread.
    """
    offset = measure_offset()
    if abs(offset) > MAX_CLOCK_OFFSET:
        raise RuntimeError(
            f"Uhr weicht {offset.total_seconds():+.1f} s von der SEC ab "
            f"(erlaubt ±{MAX_CLOCK_OFFSET.total_seconds():.0f} s). Zeit synchronisieren."
        )
    log.info("Uhr weicht %+.1f s von der SEC ab", offset.total_seconds())
    with conn:
        conn.execute("INSERT INTO runs VALUES (?, ?)", (to_db_time(clock()), offset.total_seconds()))

    events: queue.Queue = queue.Queue()
    to_fetch: queue.Queue = queue.Queue()
    halt = threading.Event()

    def feed_worker(client, delay: float) -> None:
        next_at = time.monotonic() + delay
        while not halt.wait(max(0.0, next_at - time.monotonic())):
            next_at = max(next_at + interval, time.monotonic())  # nach Hängern kein Nachholen
            try:
                events.put(("feed", fetch_feed(client, clock)))
            except Exception:  # der Thread darf nie still sterben
                log.exception("Feed-Abruf: unerwarteter Fehler")

    def filing_worker() -> None:
        while not halt.is_set():
            try:
                entry, seen_at = to_fetch.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                events.put(("filing", entry, seen_at, *fetch_entry(filing_client, entry)))
            except Exception as err:
                events.put(("filing", entry, seen_at, None, f"Abruf fehlgeschlagen: {err}"))

    n = len(feed_clients)
    threads = [
        threading.Thread(target=feed_worker, args=(c, i * interval / n), daemon=True)
        for i, c in enumerate(feed_clients)
    ] + [threading.Thread(target=filing_worker, daemon=True)]
    for thread in threads:
        thread.start()

    recorder = Recorder(conn)
    try:
        while not stop():
            try:
                event = events.get(timeout=0.05)
            except queue.Empty:
                continue
            try:
                _handle(recorder, event, to_fetch)
            except Exception:
                log.exception("Speichern fehlgeschlagen")
    finally:
        halt.set()
        for thread in threads:
            thread.join(timeout=0.2)
        while not events.empty():  # schon geladene Meldungen nicht wegwerfen
            event = events.get_nowait()
            if event[0] == "filing":
                _handle(recorder, event, to_fetch)


def _handle(recorder: Recorder, event: tuple, to_fetch: queue.Queue) -> None:
    if event[0] == "feed":
        result: FeedResult = event[1]
        if result.error:
            log.warning("Abruf fehlgeschlagen nach %.1f s: %s", result.duration_s, result.error)
        fresh = recorder.feed(result)
        if fresh:
            log.info("%d neue Meldungen", len(fresh))
        for item in fresh:
            to_fetch.put(item)
    else:
        recorder.filing(*event[1:])
