"""Eine Runde (neue Sichtungen entscheiden) und die Schleife darum."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Protocol

from finance_ai.core.insider_history import NEW_YORK
from finance_ai.daytrader import buch
from finance_ai.daytrader.quelle import QuelleNichtLesbar, neue_sichtungen
from finance_ai.daytrader.regeln import kaufgrund, tag
from finance_ai.latency.sightings import Sighting

TAKT_S = 1
AUSFALL = timedelta(seconds=60)  # länger am Stück ohne Quelle gilt als Störung


class Handel(Protocol):
    """Die Orders neben dem Schattenbuch."""

    def vorbereiten(self, now: datetime) -> bool: ...

    def kaufen(self, s: Sighting, now: datetime) -> str | None: ...

    def absagen(self, s: Sighting, now: datetime, grund: str) -> None: ...

    def schritt(self, now: datetime) -> None: ...


def runde(
    conn: sqlite3.Connection, latenz_db: Path, now: datetime, handel: Handel | None = None,
    *, clock: Callable[[], datetime] | None = None, wartend: Iterable[Sighting] = (),
) -> bool:
    """Entscheidet jede neue Sichtung des Tages. False, wenn die Quelle nicht lesbar war.

    Ein Kauf kann Sekunden dauern. Damit er dem Schattenbuch keinen Trade nimmt, fallen erst
    alle Entscheidungen, und nach jedem Kauf kommen die inzwischen neuen Sichtungen dran. Ist
    eine Sichtung bis zu ihrem Kauf zu alt, entfällt nur die Order. Mit `clock` zählt jeweils
    die laufende Uhrzeit, sonst `now`.

    Käufe, die währenddessen dazukommen, warten auf den nächsten Schritt des Handels: Fällige
    Verkäufe und die Verlustgrenzen gehen vor. Auch ein Schritt kann Sekunden dauern, darum
    wird nach ihm ebenfalls entschieden, bevor der nächste Kauf beginnt. `wartend` sind Käufe
    aus einem früheren Lauf.
    """
    clock = clock or (lambda: now)
    mitternacht = _mitternacht(tag(now))
    gelesen, kaeufe = _entscheiden(conn, latenz_db, mitternacht, clock)
    if handel is None:
        return gelesen
    kaeufe = [*wartend, *kaeufe]
    while True:
        spaeter = []
        for s in kaeufe:
            jetzt = clock()
            # Bestand und Tageslimit hat die Entscheidung schon geprüft.
            grund = kaufgrund(s, jetzt, ())
            if grund is None and handel.vorbereiten(jetzt):
                gelesen, neue = _entscheiden(conn, latenz_db, mitternacht, clock)
                spaeter += neue
                jetzt = clock()
                grund = kaufgrund(s, jetzt, ())
            if grund is None:
                handel.kaufen(s, jetzt)
            else:
                handel.absagen(s, jetzt, grund)
            gelesen, neue = _entscheiden(conn, latenz_db, mitternacht, clock)
            spaeter += neue
        # Auch ohne Quelle: Offene Positionen müssen weiter verkauft werden.
        handel.schritt(clock())
        if not spaeter:
            return gelesen
        gelesen, neue = _entscheiden(conn, latenz_db, mitternacht, clock)
        kaeufe = spaeter + neue


def _mitternacht(handelstag: date) -> datetime:
    return datetime.combine(handelstag, time(), NEW_YORK)


def _entscheiden(
    conn: sqlite3.Connection, latenz_db: Path, mitternacht: datetime,
    clock: Callable[[], datetime],
) -> tuple[bool, list[Sighting]]:
    """Ob die Quelle lesbar war, und die neuen Schattentrades."""
    try:
        neue = neue_sichtungen(latenz_db, buch.bekannt(conn), mitternacht)
    except QuelleNichtLesbar:
        return False, []
    kaeufe = []
    for s in neue:
        # Je Sichtung neu lesen: Ein Trade dieser Runde zählt für die nächste Entscheidung.
        jetzt = clock()
        grund = kaufgrund(s, jetzt, buch.gekauft(conn, tag(jetzt)))
        if buch.entscheidung_speichern(conn, s, jetzt, grund) and grund is None:
            kaeufe.append(s)
    return True, kaeufe


def _liegengeblieben(conn: sqlite3.Connection, latenz_db: Path) -> list[Sighting]:
    """Entschiedene Käufe ohne Order und ohne Grund, weil ein früherer Lauf vorher endete."""
    offen = buch.ohne_paper(conn)
    if not offen:
        return []
    seit = _mitternacht(min(offen.values()))
    return [s for s in neue_sichtungen(latenz_db, set(), seit) if s.accession in offen]


def lauf(
    conn: sqlite3.Connection,
    latenz_db: Path,
    *,
    modus: str,
    handel: Handel | None,
    clock: Callable[[], datetime],
    sleep: Callable[[float], None],
    bis: time | None,
    probe: bool,  # hier ohne Wirkung: Die Periode startet `__main__`
) -> None:
    """Jede Sekunde eine Runde, bis es in New York `bis` ist (ohne `bis` endlos)."""
    unlesbar_seit: datetime | None = None
    nachholen = handel is not None  # einmal genügt: Ein Abbruch beendet den ganzen Lauf
    while True:
        now = clock()
        if bis is not None and now.astimezone(NEW_YORK).time() >= bis:
            return
        # Vor der Störung: `buch.tage` zeigt sie nur an gemerkten Tagen.
        buch.tag_merken(conn, tag(now), modus)
        wartend: list[Sighting] = []
        if nachholen:
            try:
                wartend = _liegengeblieben(conn, latenz_db)
                nachholen = False
            except QuelleNichtLesbar:
                pass  # nächste Runde noch einmal
        if runde(conn, latenz_db, now, handel, clock=clock, wartend=wartend):
            unlesbar_seit = None
        else:
            unlesbar_seit = unlesbar_seit or now
            if now - unlesbar_seit > AUSFALL:
                buch.stoerung(conn, tag(now), "Signalquelle nicht lesbar")
        sleep(TAKT_S)
