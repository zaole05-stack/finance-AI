"""Sichtungen aus `latency.sqlite`, nur lesend: Die Datei gehört der Latenz-Messung."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from finance_ai.latency.sightings import Sighting, list_sightings


class QuelleNichtLesbar(Exception):
    """Die Datei fehlt, ist gesperrt oder keine lesbare Datenbank."""


def neue_sichtungen(pfad: Path, bekannt: set[str], seit: datetime) -> list[Sighting]:
    """Sichtungen ab `seit`, über die noch nicht entschieden ist."""
    try:
        # mode=ro legt eine fehlende Datei nicht an. Kurzer Timeout: Die nächste Runde kommt gleich.
        # as_uri maskiert #, ? und %: Sonst fiele mode=ro weg.
        uri = pfad.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=1)) as conn:
            conn.row_factory = sqlite3.Row
            sichtungen = list_sightings(conn, since=seit)
    except sqlite3.Error as err:
        raise QuelleNichtLesbar(str(err)) from err
    return [s for s in sichtungen if s.accession not in bekannt]
