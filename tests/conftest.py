"""Gilt für alle Tests."""

import pytest


@pytest.fixture(autouse=True)
def no_real_heartbeat(monkeypatch):
    """Tests rufen `lauf` auf. Mit der Adresse aus der .env ginge ein echtes Lebenszeichen hinaus.

    Leer statt gelöscht: `load_dotenv` füllt nur Variablen, die es noch nicht gibt.
    """
    monkeypatch.setenv("FINANCE_AI_HEARTBEAT_URL", "")


@pytest.fixture(autouse=True)
def no_real_messages(monkeypatch):
    """Wie oben: Aus Tests geht keine Mail und kein Push hinaus."""
    for name in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "MAIL_FROM", "MAIL_TO",
                 "PUSH_URL"):
        monkeypatch.setenv(f"FINANCE_AI_{name}", "")
