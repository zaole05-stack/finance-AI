"""Konstanten und die fünf Kaufregeln, ohne Datenbank."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal

from finance_ai.boersenzeiten import boerse_offen, sitzung
from finance_ai.core.insider_history import NEW_YORK
from finance_ai.latency.sightings import Sighting

BUDGET = Decimal(5000)
JE_KAUF = Decimal(500)
MAX_KAEUFE = 10
TAGESVERLUST = Decimal(100)
ABSCHALTUNG = Decimal(500)
HALTEN = timedelta(minutes=30)
FRISCH = timedelta(seconds=120)  # accepted_at bis seen_at
VERARBEITET = timedelta(seconds=30)  # seen_at bis zur Entscheidung
KURS_ALTER = timedelta(seconds=60)  # älter: kein Paper-Kauf, der Kurs trägt die Grenze nicht
KAUF_BIS = timedelta(minutes=45)  # vor Börsenschluss
RAEUMEN = timedelta(minutes=10)  # vor Börsenschluss
KOSTEN = Decimal("0.01")

_TICKER = re.compile(r"[A-Z]{1,6}(\.[A-Z]{1,2})?")


def tag(now: datetime) -> date:
    """Datum in New York."""
    return now.astimezone(NEW_YORK).date()


def kaufgrund(s: Sighting, now: datetime, heute_gekauft: Sequence[str]) -> str | None:
    """None heißt kaufen, sonst der erste zutreffende Grund dagegen."""
    if not s.passes_rules:
        return "kein_signal"
    if s.ticker is None or not _TICKER.fullmatch(s.ticker):
        return "kein_ticker"
    if s.accepted_at is None or s.seen_at - s.accepted_at > FRISCH or now - s.seen_at > VERARBEITET:
        return "nicht_frisch"
    if not _im_handelsfenster(now):
        return "handelsfenster"
    if s.ticker in heute_gekauft:
        return "schon_gekauft"
    if len(heute_gekauft) >= MAX_KAEUFE:
        return "tageslimit"
    return None


def _im_handelsfenster(now: datetime) -> bool:
    # boerse_offen schließt Tage ohne Sitzung aus, danach gibt es `sitzung` sicher.
    return boerse_offen(now) and now <= sitzung(tag(now))[1] - KAUF_BIS
