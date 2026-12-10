"""Eigentümer der Sichtungen: CIK der meldenden Insider und des Emittenten.

`form4.Owner` hat kein Feld für die CIK, darum wird sie hier selbst aus dem XML
gelesen. Geladen wird nach Börsenschluss für Sichtungen mit einem Kauf (Code P),
nicht im Poller. So wird die Messung nicht langsamer.
"""

from __future__ import annotations

import sqlite3
import xml.etree.ElementTree as ET

from finance_ai.data.sec_edgar import FilingRef, fetch_filing
from finance_ai.latency.insider_history import normalize_cik
from finance_ai.latency.poll import FETCH_ERRORS

_TRUE = {"1", "true"}


def _flag(node: ET.Element, path: str) -> bool:
    return (node.findtext(path) or "").strip().lower() in _TRUE


def owners_from_xml(xml: str) -> list[tuple[str, str]]:
    """Paare (Insider-CIK, Emittenten-CIK) aller Eigentümer, die Officer oder Director sind."""
    root = ET.fromstring(xml)
    issuer = normalize_cik(root.findtext("issuer/issuerCik", "").strip())
    pairs = []
    for node in root.findall("reportingOwner"):
        rel = "reportingOwnerRelationship/"
        if _flag(node, rel + "isOfficer") or _flag(node, rel + "isDirector"):
            pairs.append((normalize_cik(node.findtext("reportingOwnerId/rptOwnerCik", "").strip()), issuer))
    return pairs


def _pending(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    return [tuple(r) for r in conn.execute(
        """
        SELECT accession, cik FROM sightings
        WHERE is_p_buy = 1 AND error IS NULL
          AND accession NOT IN (SELECT accession FROM owner_lookups WHERE error IS NULL)
        ORDER BY seen_at, accession
        """
    )]


def _lookup(client, accession: str, cik: str) -> list[tuple[str, str]] | str:
    ref = FilingRef(accession, cik, f"edgar/data/{int(cik)}/{accession}.txt")
    try:
        filing = fetch_filing(client, ref)
        if filing is None:
            return "Meldung nicht gefunden (404)"
        return owners_from_xml(filing.xml)
    except FETCH_ERRORS as err:
        return f"Abruf fehlgeschlagen: {err}"[:200]
    except ET.ParseError as err:
        return f"XML nicht lesbar: {err}"[:200]


def backfill_owners(conn: sqlite3.Connection, client) -> dict[str, int | str]:
    """Lädt die Eigentümer aller noch offenen Käufe. Ergebnis: Zahl der Insider oder Fehlertext.

    Fehler werden gespeichert und beim nächsten Lauf erneut versucht.
    """
    result: dict[str, int | str] = {}
    for accession, cik in _pending(conn):
        found = _lookup(client, accession, cik)
        error = found if isinstance(found, str) else None
        with conn:
            if error is None:
                conn.executemany(
                    "INSERT OR IGNORE INTO sighting_owners VALUES (?, ?, ?)",
                    [(accession, o, i) for o, i in found],
                )
            conn.execute(
                "INSERT INTO owner_lookups VALUES (?, ?)"
                " ON CONFLICT (accession) DO UPDATE SET error = excluded.error",
                (accession, error),
            )
        result[accession] = error if error is not None else len(found)
    return result
