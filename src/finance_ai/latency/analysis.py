"""Auswertung der Latenz-Messung mit dem vorab festgelegten Urteil.

Die Regeln stehen in docs/plans/2026-12-06-latenz-messung.md, Abschnitt
„Vorab festgelegtes Urteil“. Sie werden hier nur umgesetzt, nicht verändert.
"""

from __future__ import annotations

import random
from bisect import bisect_right
import sqlite3
import statistics
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from enum import Enum

from finance_ai.core.storage import from_db_time
from finance_ai.data.sec_edgar import EASTERN
from finance_ai.latency.insider_type import InsiderType, sighting_type
from finance_ai.latency.minute_prices import load_bars
from finance_ai.latency.sightings import Sighting, list_sightings
from finance_ai.paper_trading.costs import CostModel
from finance_ai.paper_trading.market_data import Bar

HORIZON = timedelta(minutes=30)
MAX_STALE = timedelta(minutes=5)
MIN_N = 30
LEVEL = 0.90
DRAWS = 10_000
OPEN = time(9, 30)
CLOSE = time(16, 0)

# NYSE-Kalender für den Messzeitraum (ICE/NYSE, „NYSE Group Announces 2026, 2027
# and 2028 Holiday and Early Closings Calendar“). Bei Messung nach Februar 2027
# ergänzen.
HOLIDAYS = {date(2026, 12, 25), date(2027, 1, 1), date(2027, 1, 18), date(2027, 2, 15)}
# Gestörte Tage (Nachträge vom 07.12. und 10.12.2026, nur für die Nebenangabe im Bericht).
# Die Fehlerquote zählt nicht mehr: Die SEC liefert den Feed oft erst nach Sekunden.
BLIND_PAUSE = 10.0  # s ohne erfolgreichen Abruf, ab der wir als blind gelten
MAX_BLIND = 300.0  # s blind pro Tag
EARLY_CLOSE = {date(2026, 11, 27): time(13, 0), date(2026, 12, 24): time(13, 0)}
# Messzeitraum (Nachtrag vom 13.12.2026): 20 Handelstage, bei „Offen“ einmal 40.
MEASURE_START = date(2026, 12, 7)
MEASURE_END = date(2027, 1, 5)
EXTENDED_END = date(2027, 2, 3)


def session_close(day: date) -> datetime | None:
    """Börsenschluss (ET) eines Handelstags, None an Wochenenden und Feiertagen."""
    if day.weekday() >= 5 or day in HOLIDAYS:
        return None
    return datetime.combine(day, EARLY_CLOSE.get(day, CLOSE), EASTERN)


def trading_days(start: date, end: date) -> list[date]:
    """Handelstage von `start` bis einschließlich `end`."""
    days = (start + timedelta(days=i) for i in range((end - start).days + 1))
    return [d for d in days if session_close(d) is not None]


class Verdict(Enum):
    WEITER = "WEITER"
    VERWORFEN = "VERWORFEN"
    OFFEN = "OFFEN"


@dataclass(frozen=True)
class Outcome:
    sighting: Sighting
    before: Decimal  # Einstieg / Kurs vorher − 1
    after: Decimal  # Ausstieg / Einstieg − 1


def hurdle(costs: CostModel = CostModel()) -> Decimal:
    """Kostenhürde: Slippage beim Kauf und beim Verkauf."""
    return 2 * costs.slippage_rate


def in_session(s: Sighting) -> bool:
    """Reguläre Handelszeit: angenommen ab 09:30 ET, gesehen + 30 min bis Börsenschluss, selber Tag."""
    if s.accepted_at is None:
        return False
    accepted, seen = s.accepted_at.astimezone(EASTERN), s.seen_at.astimezone(EASTERN)
    day = accepted.date()
    close = datetime.combine(day, EARLY_CLOSE.get(day, CLOSE), EASTERN)
    return (
        accepted.weekday() < 5
        and day not in HOLIDAYS
        and accepted.time() >= OPEN
        and seen.date() == accepted.date()
        and seen + HORIZON <= close
    )


def outcome(s: Sighting, bars: Sequence[Bar]) -> Outcome | None:
    """Bewegung vor und nach unserem frühestmöglichen Einstieg. None = ohne Kurs."""
    if s.accepted_at is None:
        return None
    before = next((b for b in reversed(bars) if b.end <= s.accepted_at), None)
    if before is None or s.accepted_at - before.end > MAX_STALE:
        return None
    entry = next((b for b in bars if b.start >= s.seen_at), None)
    if entry is None or entry.start - s.seen_at > MAX_STALE:
        return None
    target = entry.start + HORIZON
    exit_ = next((b for b in reversed(bars) if entry.start <= b.start and b.end <= target), None)
    if exit_ is None or target - exit_.end > MAX_STALE:
        return None
    return Outcome(s, entry.open / before.close - 1, exit_.close / entry.open - 1)


def bootstrap_mean_ci(
    by_day: Mapping[date, Sequence[float]], draws: int = DRAWS, seed: int = 0, level: float = LEVEL
) -> tuple[float, float]:
    """Intervall des Mittelwerts aus Ziehungen ganzer Handelstage."""
    blocks = [(sum(v), len(v)) for _, v in sorted(by_day.items()) if v]
    rng = random.Random(seed)
    means = []
    for _ in range(draws):
        drawn = rng.choices(blocks, k=len(blocks))
        means.append(sum(t for t, _ in drawn) / sum(n for _, n in drawn))
    means.sort()
    tail = (1 - level) / 2
    return means[int(tail * (draws - 1))], means[int((1 - tail) * (draws - 1))]


def verdict(outcomes: Sequence[Outcome], hurdle: Decimal) -> tuple[Verdict, tuple[float, float] | None]:
    if len(outcomes) < MIN_N:
        return Verdict.OFFEN, None
    by_day: dict[date, list[float]] = defaultdict(list)
    for o in outcomes:
        by_day[o.sighting.seen_at.astimezone(EASTERN).date()].append(float(o.after))
    lo, hi = bootstrap_mean_ci(by_day)
    if lo > float(hurdle):
        return Verdict.WEITER, (lo, hi)
    if hi < float(hurdle):
        return Verdict.VERWORFEN, (lo, hi)
    return Verdict.OFFEN, (lo, hi)


def backlog(conn: sqlite3.Connection) -> list[Sighting]:
    """Meldungen aus dem ersten Abruf jedes Laufs: Sie lagen schon vor dem Start im Feed.

    Ihre Verzögerung misst, wann der Poller gestartet wurde, nicht wie schnell
    wir sind. Sie zählen deshalb weder zur Latenz noch zur Messgruppe.
    """
    sightings = list_sightings(conn)
    firsts = set()
    for (started,) in conn.execute("SELECT started_at FROM runs"):
        start = from_db_time(started)
        first = min((s.seen_at for s in sightings if s.seen_at >= start), default=None)
        if first is not None:
            firsts.add(first)
    return [s for s in sightings if s.seen_at in firsts]


# --- Bericht -------------------------------------------------------------------------


def _pct(value: float | Decimal) -> str:
    return f"{float(value) * 100:+.2f} %"


def _delays(values: list[float]) -> str:
    if not values:
        return "– | – | –"
    ordered = sorted(values)
    p90 = ordered[int(0.9 * (len(ordered) - 1))]
    return f"{statistics.median(ordered):.1f} s | {p90:.1f} s | {ordered[-1]:.1f} s"


def _outcomes(conn: sqlite3.Connection, group: list[Sighting]) -> tuple[list[Outcome], int]:
    results, missing = [], 0
    for s in group:
        day = s.accepted_at.astimezone(EASTERN).date()
        o = outcome(s, load_bars(conn, s.ticker, day))
        if o is None:
            missing += 1
        else:
            results.append(o)
    return results, missing


def _moves(outcomes: list[Outcome]) -> str:
    if not outcomes:
        return "– | – | – | –"
    before = [float(o.before) for o in outcomes]
    after = [float(o.after) for o in outcomes]
    return (f"{_pct(statistics.mean(before))} | {_pct(statistics.median(before))} | "
            f"{_pct(statistics.mean(after))} | {_pct(statistics.median(after))}")


@dataclass(frozen=True)
class PollDay:
    """Abrufe eines Handelstags (ET) mit Fehlern und Zeit ohne erfolgreichen Abruf."""

    day: date
    polls: int
    failed: int
    longest_pause_s: float
    blind_s: float

    @property
    def disturbed(self) -> bool:
        return self.blind_s > MAX_BLIND


def _ok_pauses(conn: sqlite3.Connection) -> list[tuple[datetime, float]]:
    """Pausen ohne erfolgreichen Abruf innerhalb eines Laufs, je mit dem späteren Zeitpunkt.

    Gezählt wird zwischen aufeinanderfolgenden Enden erfolgreicher Abrufe, dazu
    vom Laufbeginn bis zum ersten Erfolg und vom letzten Erfolg bis zum Ende des
    letzten Versuchs. So zählt auch ein Ausfall ohne zweiten Erfolg als blind.
    Endet ein Lauf vor Börsenschluss und startet an dem Tag keiner mehr (poll
    abgestürzt), ist auch der Rest bis zum Schluss blind.
    Sortiert nach dem Ende, weil zwei Threads überlappen: Ein früh gestarteter,
    langsamer Abruf kann nach einem später gestarteten enden. Zum Lauf gehört
    ein Abruf nach seinem Beginn. Über Nacht und zwischen Neustarts zählt keine
    Pause, die Meldungen danach landen ohnehin im Rückstand beim Start.
    """
    starts = sorted(from_db_time(r[0]) for r in conn.execute("SELECT started_at FROM runs"))
    ends: defaultdict[int, list[datetime]] = defaultdict(list)
    last_end: dict[int, datetime] = {}
    for s, d, status in conn.execute("SELECT started_at, duration_s, status FROM polls"):
        start = from_db_time(s)
        run = bisect_right(starts, start) - 1
        if run < 0:
            continue
        end = start + timedelta(seconds=d)
        last_end[run] = max(last_end.get(run, end), end)
        if status == "ok":
            ends[run].append(end)
    pauses = []
    for run, last in last_end.items():
        points = [starts[run], *sorted(ends[run])]
        if last > points[-1]:
            points.append(last)
        close = session_close(points[-1].astimezone(EASTERN).date())
        next_start = starts[run + 1] if run + 1 < len(starts) else None
        if close and points[-1] < close and (next_start is None or next_start >= close):
            points.append(close)
        pauses += [(b, (b - a).total_seconds()) for a, b in zip(points, points[1:])]
    return pauses


def poll_days(conn: sqlite3.Connection) -> list[PollDay]:
    """Abrufe je Handelstag (ET), sortiert. Blind = Summe der Pausen über BLIND_PAUSE."""
    polls: Counter[date] = Counter()
    failed: Counter[date] = Counter()
    for started, status in conn.execute("SELECT started_at, status FROM polls"):
        day = from_db_time(started).astimezone(EASTERN).date()
        polls[day] += 1
        failed[day] += status != "ok"
    longest: defaultdict[date, float] = defaultdict(float)
    blind: defaultdict[date, float] = defaultdict(float)
    for at, pause in _ok_pauses(conn):
        day = at.astimezone(EASTERN).date()
        longest[day] = max(longest[day], pause)
        if pause > BLIND_PAUSE:
            blind[day] += pause
    return [PollDay(d, polls[d], failed[d], longest[d], blind[d]) for d in sorted(polls)]


def _polls(conn: sqlite3.Connection, days: list[PollDay]) -> str:
    """Abrufe des Feeds: Dauer, Fehler und längste Pause ohne erfolgreichen Abruf.

    Die Pause zählt nur innerhalb eines Laufs, nicht über Nacht.
    """
    rows = [(from_db_time(s), d, status) for s, d, status in
            conn.execute("SELECT started_at, duration_s, status FROM polls ORDER BY started_at")]
    failures = Counter(status.split(":")[0] for _, _, status in rows if status != "ok")
    failed = sum(failures.values())
    detail = f" ({', '.join(f'{k} {v}' for k, v in failures.most_common())})" if failed else ""
    longest = max([d.longest_pause_s for d in days], default=0.0)
    day_rows = "\n".join(
        f"| {d.day} | {d.polls} | {f'{d.failed} ({100 * d.failed / d.polls:.1f} %)' if d.polls else '–'} | {d.blind_s:.0f} s | {d.longest_pause_s:.1f} s | {'ja' if d.disturbed else 'nein'} |"
        for d in days)
    return f"""| Kennzahl | Wert |
|---|---|
| Abrufe | {len(rows)} |
| fehlgeschlagen | {failed}{detail} |
| längste Pause zwischen erfolgreichen Abrufen | {longest:.1f} s |

| Abstand | Median | 90. Perzentil | Maximum |
|---|---|---|---|
| Dauer | {_delays([d for _, d, _ in rows])} |

Gestört ist ein Tag mit mehr als {MAX_BLIND:.0f} s blind (Summe der Pausen über {BLIND_PAUSE:.0f} s ohne
erfolgreichen Abruf, ab Laufbeginn bis zum letzten Versuch). Fehlgeschlagene Abrufe allein machen
einen Tag nicht gestört: Die SEC liefert den Feed oft erst nach Sekunden, der zweite Thread fängt das ab.

| Tag (ET) | Abrufe | fehlgeschlagen | blind | längste Pause | gestört |
|---|---|---|---|---|---|
{day_rows}"""


def _insider_types(conn: sqlite3.Connection, results: list[Outcome], h: Decimal) -> str:
    """Messgruppe nach Insider-Typ, mit vorab festgelegtem Nebenurteil für opportunistische Käufe."""
    groups: dict[InsiderType | None, list[Outcome]] = defaultdict(list)
    for o in results:
        year = o.sighting.accepted_at.astimezone(EASTERN).year
        groups[sighting_type(conn, o.sighting.accession, year)].append(o)
    opportunistic = groups[InsiderType.OPPORTUNISTISCH]
    decision, ci = verdict(opportunistic, h)
    ci_text = f"{_pct(ci[0])} bis {_pct(ci[1])}" if ci else "nicht berechnet (n < 30)"
    labels = [(t, t.value) for t in InsiderType] + [(None, "ohne Eigentümer-Abfrage")]
    rows = "\n".join(f"| {label} | {len(groups[t])} | {_moves(groups[t])} |" for t, label in labels)
    return f"""**{decision.value}** für opportunistische Käufe: n = {len(opportunistic)}, 90-%-Intervall
des Mittelwerts von `nachher`: {ci_text}. Das Haupturteil oben hat Vorrang.

| Insider-Typ | Anzahl mit Kurs | vorher Mittel | vorher Median | nachher Mittel | nachher Median |
|---|---|---|---|---|---|
{rows}"""


def weekly_counts(outcomes: Sequence[Outcome]) -> list[tuple[date, int, int]]:
    """Messfälle je Woche (Montag, ET): Handelstage mit Messfällen und Zahl der Messfälle."""
    days: dict[date, set[date]] = {}
    counts: dict[date, int] = {}
    for o in outcomes:
        day = o.sighting.seen_at.astimezone(EASTERN).date()
        monday = day - timedelta(days=day.weekday())
        days.setdefault(monday, set()).add(day)
        counts[monday] = counts.get(monday, 0) + 1
    return [(monday, len(days[monday]), counts[monday]) for monday in sorted(counts)]


def _weeks(outcomes: Sequence[Outcome]) -> str:
    rows = "\n".join(f"| {monday.isoformat()} | {n_days} | {n} |"
                     for monday, n_days, n in weekly_counts(outcomes))
    return ("| Woche ab | Handelstage mit Messfällen | Messfälle mit Kurs |\n|---|---|---|\n"
            + (rows or "| – | 0 | 0 |"))


def render_report(conn: sqlite3.Connection, *, start: date, end: date) -> str:
    """Bericht als Markdown: Zählungen, Verzögerungen, Kursbewegungen, Urteil.

    Nur Sichtungen mit `seen_at` (ET) von `start` bis `end` zählen. Handelstage
    im Zeitraum ohne jeden Lauf stehen als ganz blind in der Tagestabelle.
    """
    sightings = [s for s in list_sightings(conn)
                 if start <= s.seen_at.astimezone(EASTERN).date() <= end]
    late_start = {s.accession for s in backlog(conn)}
    live = [s for s in sightings if s.accession not in late_start]
    errors = [s for s in sightings if s.error]
    gaps = conn.execute("SELECT COUNT(*) FROM gaps").fetchone()[0]
    offsets = [row[0] for row in conn.execute("SELECT clock_offset_s FROM runs")]

    candidates = [s for s in sightings if s.passes_rules and not s.error]
    measured = [s for s in candidates if s.accession not in late_start and in_session(s)]
    outside = [s for s in candidates if s.accession not in late_start and not in_session(s)]
    compare = [s for s in live if s.is_p_buy and s.ticker and not s.error and in_session(s)]
    results, missing = _outcomes(conn, measured)
    compare_results, _ = _outcomes(conn, compare)

    h = hurdle()
    decision, ci = verdict(results, h)
    ci_text = f"{_pct(ci[0])} bis {_pct(ci[1])}" if ci else "nicht berechnet (n < 30)"
    days = [d for d in poll_days(conn) if start <= d.day <= end]
    seen_days = {d.day for d in days}
    for day in trading_days(start, end):
        if day not in seen_days:
            session = (session_close(day) - datetime.combine(day, OPEN, EASTERN)).total_seconds()
            days.append(PollDay(day, 0, 0, session, session))
    days.sort(key=lambda d: d.day)
    disturbed = {d.day for d in days if d.disturbed}
    clean = [o for o in results if o.sighting.seen_at.astimezone(EASTERN).date() not in disturbed]
    clean_decision, clean_ci = verdict(clean, h)
    clean_ci_text = (f"Intervall {_pct(clean_ci[0])} bis {_pct(clean_ci[1])}" if clean_ci
                     else "Intervall nicht berechnet")
    seen_delay = [(s.seen_at - s.accepted_at).total_seconds() for s in live if s.accepted_at]
    feed_delay = [(s.feed_updated - s.accepted_at).total_seconds() for s in live if s.accepted_at]
    clock = (f"{min(offsets):+.1f} s bis {max(offsets):+.1f} s über {len(offsets)} Läufe"
             if offsets else "keine Läufe gespeichert")

    return f"""# Latenz-Messung am SEC-Atom-Feed

Plan und vorab festgelegtes Urteil: `docs/plans/2026-12-06-latenz-messung.md`.
Messzeitraum {start} bis {end} (Tag von `seen_at`, ET; Nachtrag vom 13.12.2026).

## Urteil

**{decision.value}**: n = {len(results)}, 90-%-Intervall des Mittelwerts von `nachher`:
{ci_text}, Kostenhürde {_pct(h)}.

Ohne gestörte Tage ({len(disturbed)} von {len(days)} Tagen gestört, ändert das Urteil nicht): **{clean_decision.value}**, n = {len(clean)}, {clean_ci_text}.

## Zählungen

| Gruppe | Anzahl |
|---|---|
| alle Sichtungen | {len(sightings)} |
| Abruffehler | {len(errors)} |
| Lücken im Feed | {gaps} |
| Kaufsignale nach den Insider-Regeln | {len(candidates)} |
| Rückstand beim Start | {len([s for s in candidates if s.accession in late_start])} |
| außerhalb der Handelszeit | {len(outside)} |
| Messgruppe mit Kurs | {len(results)} |
| Messgruppe ohne Kurs | {missing} |
| Vergleichsgruppe mit Kurs (alle Käufe Code P, Handelszeit) | {len(compare_results)} |

## Messgruppe je Woche

Zeigt, ob das Ergebnis an wenigen Tagen hängt (Sperrfristen der Insider um das
Quartalsende, Nachtrag vom 13.12.2026). Ändert das Urteil nicht.

{_weeks(results)}

## Verzögerung

Ohne den Rückstand beim Start. Die Annahmezeit der SEC hat nur ganze Sekunden,
die Werte sind also auf ±1 s genau. Uhr gegen SEC: {clock}.

| Abstand | Median | 90. Perzentil | Maximum |
|---|---|---|---|
| seen_at − accepted_at | {_delays(seen_delay)} |
| feed_updated − accepted_at | {_delays(feed_delay)} |

## Abrufe

Ein Abruf, der länger als der Timeout hängt, wird abgebrochen und zählt als
fehlgeschlagen. Lange Pausen zeigen, wann wir blind waren.

{_polls(conn, days)}

## Kursbewegung

`vorher` = Einstieg / letzter Kurs vor der Annahme − 1, `nachher` = Kurs 30 min
nach dem Einstieg / Einstieg − 1. Vor Kosten.

| Gruppe | vorher Mittel | vorher Median | nachher Mittel | nachher Median |
|---|---|---|---|---|
| Messgruppe | {_moves(results)} |
| Vergleichsgruppe | {_moves(compare_results)} |

## Insider-Typ (Nebenauswertung)

Einstufung nach Cohen, Malloy & Pomorski (*Journal of Finance* 2012): Routine =
in einem Kalendermonat in jedem der drei Vorjahre gehandelt. Das Paper misst
Monatsrenditen; ob der Unterschied in 30 Minuten auftritt, prüft erst diese
Messung. Regeln: `docs/plans/2026-12-06-insider-typ.md`.

{_insider_types(conn, results, h)}
"""
