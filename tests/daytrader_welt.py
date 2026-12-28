"""Gemeinsame Testhilfe für die Daytrader-Tests."""

from datetime import UTC, datetime, timedelta

from finance_ai.latency.sightings import Sighting

T0 = datetime(2027, 1, 6, 15, 0, tzinfo=UTC)  # Mittwoch, 10:00 in New York


def sichtung(**aenderung) -> Sighting:
    werte = dict(accession="0001-27-000001", cik="1", feed_updated=T0, seen_at=T0,
                 accepted_at=T0 - timedelta(seconds=60), ticker="ABC",
                 is_p_buy=True, passes_rules=True, error=None)
    return Sighting(**(werte | aenderung))
