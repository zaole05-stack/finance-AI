"""Handelskalender der NYSE: Wann darf eine Order hinaus, wie lange gilt ein Kauf?

Quelle der Tage: ICE/NYSE, „NYSE Group Announces 2026, 2027 and 2028 Holiday
and Early Closings Calendar“ vom 23.12.2025, verglichen mit
nyse.com/markets/hours-calendars am 25.12.2026. Ein Jahr ohne Eintrag gilt als
geschlossen: lieber nicht handeln als am Feiertag eine Order liegen lassen.
Unterbrechungen während des Tages kennt der Kalender nicht.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from finance_ai.core.insider_history import NEW_YORK

OPEN = time(9, 30)
CLOSE = time(16, 0)
EARLY = time(13, 0)
# Abstand zu Eröffnung und Schluss. Eine Market-Order kurz vor Schluss bliebe
# sonst womöglich über Nacht liegen.
MARGIN = timedelta(minutes=5)

HOLIDAYS: dict[int, frozenset[date]] = {
    2026: frozenset({
        date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16), date(2026, 4, 3),
        date(2026, 5, 25), date(2026, 6, 19), date(2026, 7, 3), date(2026, 9, 7),
        date(2026, 11, 26), date(2026, 12, 25),
    }),
    2027: frozenset({
        date(2027, 1, 1), date(2027, 1, 18), date(2027, 2, 15), date(2027, 3, 26),
        date(2027, 5, 31), date(2027, 6, 18), date(2027, 7, 5), date(2027, 9, 6),
        date(2027, 11, 25), date(2027, 12, 24),
    }),
    # Neujahr 2028 fällt auf einen Samstag und wird nicht nachgeholt.
    2028: frozenset({
        date(2028, 1, 17), date(2028, 2, 21), date(2028, 4, 14), date(2028, 5, 29),
        date(2028, 6, 19), date(2028, 7, 4), date(2028, 9, 4), date(2028, 11, 23),
        date(2028, 12, 25),
    }),
}
EARLY_CLOSES = frozenset({
    date(2026, 11, 27), date(2026, 12, 24), date(2027, 11, 26),
    date(2028, 7, 3), date(2028, 11, 24),
})


def kalender_bis() -> date:
    """Letzter Tag, für den der Kalender gilt."""
    return date(max(HOLIDAYS), 12, 31)


def ist_handelstag(day: date) -> bool:
    return day.year in HOLIDAYS and day.weekday() < 5 and day not in HOLIDAYS[day.year]


def sitzung(day: date) -> tuple[datetime, datetime] | None:
    """Eröffnung und Schluss in New Yorker Zeit, None an Tagen ohne Handel."""
    if not ist_handelstag(day):
        return None
    close = EARLY if day in EARLY_CLOSES else CLOSE
    return datetime.combine(day, OPEN, NEW_YORK), datetime.combine(day, close, NEW_YORK)


def boerse_offen(now: datetime) -> bool:
    """Ob jetzt eine Order hinausgehen darf."""
    local = _new_york(now)
    hours = sitzung(local.date())
    return hours is not None and hours[0] + MARGIN <= local < hours[1] - MARGIN


def kaufschluss(created_at: datetime) -> datetime | None:
    """Schluss der ersten Sitzung, die nach `created_at` beginnt: So lange gilt ein Kauf.

    None, wenn der Kalender vorher endet.
    """
    local = _new_york(created_at)
    day = local.date()
    while day <= kalender_bis():
        hours = sitzung(day)
        if hours is not None and hours[0] > local:
            return hours[1]
        day += timedelta(days=1)
    return None


def _new_york(when: datetime) -> datetime:
    if when.utcoffset() is None:
        raise ValueError("Zeitpunkt braucht eine Zeitzone")
    return when.astimezone(NEW_YORK)
