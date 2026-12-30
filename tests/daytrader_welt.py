"""Gemeinsame Testhilfe für die Daytrader-Tests."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from finance_ai.daytrader import urteil
from finance_ai.latency.analysis import Verdict
from finance_ai.latency.sightings import Sighting
from finance_ai.paper_trading.market_data import Bar

T0 = datetime(2027, 1, 6, 15, 0, tzinfo=UTC)  # Mittwoch, 10:00 in New York


def sichtung(**aenderung) -> Sighting:
    werte = dict(accession="0001-27-000001", cik="1", feed_updated=T0, seen_at=T0,
                 accepted_at=T0 - timedelta(seconds=60), ticker="ABC",
                 is_p_buy=True, passes_rules=True, error=None)
    return Sighting(**(werte | aenderung))


def balken(minute: int, open_: str, close: str) -> Bar:  # Minuten nach 10:00 ET
    start = T0 + timedelta(minutes=minute)
    return Bar("ABC", start, start + timedelta(minutes=1), Decimal(open_), Decimal(close))


def starten(conn, start: date) -> urteil.Periode:
    """Periode nach einer Freigabe mit dem Messurteil WEITER."""
    urteil.start_freigeben(conn, Verdict.WEITER, T0)
    return urteil.periode_starten(conn, start)
