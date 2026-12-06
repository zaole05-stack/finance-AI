"""Poller: fragt den Atom-Feed der SEC in kurzen Abständen ab und speichert Sichtungen.

`seen_at` ist der Zeitpunkt direkt nach dem Abruf der Feed-Seite, also der
frühestmögliche Moment, in dem wir von einer Meldung wissen konnten. Die
`.txt`-Abrufe danach verschieben ihn nicht.
"""

from __future__ import annotations

import http.client
import logging
import sqlite3
import time
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

from finance_ai.core.storage import to_db_time
from finance_ai.data.sec_edgar import current_feed_url, fetch_filing, parse_current_feed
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


def poll_once(client, conn: sqlite3.Connection, clock: Clock, check_gap: bool = True) -> int:
    """Ein Abruf der ersten Feed-Seite. Gibt die Zahl neu gespeicherter Sichtungen zurück.

    Mit `check_gap` wird eine Lücke gezählt, wenn die Seite keine schon bekannte
    Meldung mehr enthält: Dann kamen seit dem letzten Abruf mehr Einträge, als
    auf eine Seite passen.
    """
    text = client.get(current_feed_url(start=0, count=POLL_PAGE_SIZE))
    seen_at = clock()
    if not text:
        return 0
    page = parse_current_feed(text)
    known = known_accessions(conn)
    fresh = new_entries(page, known)
    if check_gap and known and page.entries and len(fresh) == len(page.entries):
        log.warning("Lücke im Feed: keine bekannte Meldung unter %d Einträgen", page.size)
        with conn:
            conn.execute("INSERT INTO gaps VALUES (?, ?)", (to_db_time(seen_at), page.size))
    for entry in fresh:
        filing, error = None, None
        try:
            filing = fetch_filing(client, entry.ref)
            if filing is None:
                error = "Meldung nicht gefunden (404)"
        except FETCH_ERRORS as err:
            error = f"Abruf fehlgeschlagen: {err}"
        save_sighting(conn, classify(entry, seen_at, filing, error))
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
    client,
    conn: sqlite3.Connection,
    interval: float,
    clock: Clock,
    stop: Callable[[], bool],
    measure_offset: Callable[[], timedelta],
) -> None:
    """Prüft die Uhr, merkt sich die Abweichung und fragt den Feed ab, bis `stop()` zutrifft."""
    offset = measure_offset()
    if abs(offset) > MAX_CLOCK_OFFSET:
        raise RuntimeError(
            f"Uhr weicht {offset.total_seconds():+.1f} s von der SEC ab "
            f"(erlaubt ±{MAX_CLOCK_OFFSET.total_seconds():.0f} s). Zeit synchronisieren."
        )
    log.info("Uhr weicht %+.1f s von der SEC ab", offset.total_seconds())
    with conn:
        conn.execute("INSERT INTO runs VALUES (?, ?)", (to_db_time(clock()), offset.total_seconds()))
    first = True
    while not stop():
        try:
            n = poll_once(client, conn, clock, check_gap=not first)
            if n:
                log.info("%d neue Meldungen", n)
            first = False
        except FETCH_ERRORS as err:  # Netzfehler oder kaputte Antwort: nächster Durchlauf
            log.warning("Abruf fehlgeschlagen (%s): %s", type(err).__name__, err)
        time.sleep(interval)
