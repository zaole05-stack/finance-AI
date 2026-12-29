"""Einstellungen aus Umgebungsvariablen oder einer lokalen `.env`-Datei.

Die `.env` liegt im Projektordner und ist von Git ausgeschlossen. Vorlage:
`.env.example`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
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


@dataclass(frozen=True, slots=True)
class MailSettings:
    host: str
    port: int
    user: str
    password: str = field(repr=False)
    sender: str
    to: str


def mail_settings() -> MailSettings | None:
    """Zugang zum Mailserver. None: keine Mail eingerichtet.

    Fehlermeldungen nennen nur den Namen der Variablen, nie ihren Wert.
    """
    names = ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "MAIL_TO")
    values = {n: os.environ.get(f"FINANCE_AI_{n}", "").strip() for n in names}
    if not any(values.values()):
        return None
    for name, value in values.items():
        placeholder = name != "SMTP_PASSWORD" and any(c.isspace() or c in "<>" for c in value)
        if not value or placeholder or (name == "MAIL_TO" and "@" not in value):
            raise MissingSetting(f"FINANCE_AI_{name} fehlt oder ist nicht brauchbar.")
    port = os.environ.get("FINANCE_AI_SMTP_PORT", "").strip() or "587"
    if port not in ("465", "587"):
        raise MissingSetting("FINANCE_AI_SMTP_PORT muss 587 (STARTTLS) oder 465 (TLS) sein.")
    sender = os.environ.get("FINANCE_AI_MAIL_FROM", "").strip() or values["SMTP_USER"]
    if "@" not in sender:
        raise MissingSetting("FINANCE_AI_MAIL_FROM fehlt, FINANCE_AI_SMTP_USER ist keine Adresse.")
    return MailSettings(values["SMTP_HOST"], int(port), values["SMTP_USER"],
                        values["SMTP_PASSWORD"], sender, values["MAIL_TO"])


@dataclass(frozen=True, slots=True)
class IbkrZugang:
    konto: str = field(repr=False)
    port: int


def ibkr_zugang() -> IbkrZugang:
    """Paper-Konto und Port des IB Gateways auf diesem Rechner.

    Fehlermeldungen nennen nur den Namen der Variablen, nie ihren Wert.
    """
    konto = os.environ.get("FINANCE_AI_IBKR_ACCOUNT", "").strip()
    if not konto.isalnum():
        raise MissingSetting("FINANCE_AI_IBKR_ACCOUNT fehlt oder ist nicht brauchbar.")
    port = os.environ.get("FINANCE_AI_IBKR_PORT", "").strip() or "4002"
    if port not in ("4002", "7497"):
        raise MissingSetting("FINANCE_AI_IBKR_PORT muss 4002 (Gateway) oder 7497 (TWS) sein, "
                             "die Paper-Ports.")
    return IbkrZugang(konto, int(port))


@dataclass(frozen=True, slots=True)
class AlpacaZugang:
    key: str = field(repr=False)
    secret: str = field(repr=False)

    def __post_init__(self) -> None:
        for name, wert in (("ALPACA_API_KEY", self.key), ("ALPACA_SECRET_KEY", self.secret)):
            # Andere Zeichen wiese `http.client` ab, mit dem Schlüssel in der Meldung.
            if not wert or not all("!" <= c <= "~" for c in wert):
                raise MissingSetting(f"{name} fehlt oder ist nicht brauchbar.")


def alpaca_zugang() -> AlpacaZugang:
    """Schlüssel des Paper-Kontos bei Alpaca.

    Fehlermeldungen nennen nur den Namen der Variablen, nie ihren Wert.
    """
    return AlpacaZugang(os.environ.get("ALPACA_API_KEY", "").strip(),
                        os.environ.get("ALPACA_SECRET_KEY", "").strip())


def push_url() -> str | None:
    """Geheime Adresse des Push-Diensts. None: kein Push eingerichtet."""
    value = os.environ.get("FINANCE_AI_PUSH_URL", "").strip()
    if not value:
        return None
    try:
        parts = urlsplit(value)
        parts.port  # wirft ValueError, wenn der Port keine Zahl ist
        usable = parts.scheme == "https" and bool(parts.hostname) and not any(
            c.isspace() or c in "<>" for c in value
        )
    except ValueError:
        usable = False
    if not usable:
        raise MissingSetting("FINANCE_AI_PUSH_URL ist nicht brauchbar. Erwartet wird https://…")
    return value
