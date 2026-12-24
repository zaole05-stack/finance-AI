"""Einstellungen aus Umgebungsvariablen oder einer lokalen `.env`-Datei.

Die `.env` liegt im Projektordner und ist von Git ausgeschlossen. Vorlage:
`.env.example`.
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit

from dotenv import load_dotenv

load_dotenv()


class MissingSetting(RuntimeError):
    pass


def sec_user_agent() -> str:
    """User-Agent für SEC EDGAR. Die SEC verlangt Name und Kontakt, z. B. 'Max Muster max@example.org'."""
    value = os.environ.get("SEC_USER_AGENT", "").strip()
    if not value or "@" not in value:
        raise MissingSetting(
            "SEC_USER_AGENT fehlt oder enthält keine E-Mail-Adresse. "
            "In .env eintragen, z. B.: SEC_USER_AGENT=\"Vorname Nachname name@example.org\""
        )
    return value


def fred_api_key() -> str:
    """API-Schlüssel für FRED/ALFRED. Die Meldung wiederholt ihn nie."""
    value = os.environ.get("FRED_API_KEY", "").strip()
    if not value:
        raise MissingSetting(
            "FRED_API_KEY fehlt. Kostenlos bei fred.stlouisfed.org anlegen und in .env eintragen."
        )
    return value


def heartbeat_url() -> str | None:
    """Adresse für das Lebenszeichen an den Wächter. None: kein Wächter eingerichtet.

    Die Fehlermeldung wiederholt die Adresse nicht: Wer sie kennt, kann selbst
    Lebenszeichen senden und so einen Ausfall verdecken.
    """
    value = os.environ.get("FINANCE_AI_HEARTBEAT_URL", "").strip()
    if not value:
        return None
    try:
        parts = urlsplit(value)
        last = parts.path.rstrip("/").rpartition("/")[2]
        parts.port  # wirft ValueError, wenn der Port keine Zahl ist
        # Spitze Klammern: der Platzhalter aus .env.example wurde nicht ersetzt.
        usable = parts.scheme == "https" and bool(parts.hostname) and not any(
            c.isspace() or c in "<>" for c in value
        )
    except ValueError:
        usable, last = False, ""
    # Endungen wie /fail oder /1 melden einen Fehler, /start und /log kein Lebenszeichen.
    if not usable or not last or last in ("fail", "start", "log") or last.isdigit():
        raise MissingSetting(
            "FINANCE_AI_HEARTBEAT_URL ist nicht brauchbar. Erwartet wird die Ping-Adresse "
            "des Wächters mit https:// und ohne Endung wie /fail oder /start."
        )
    return value
