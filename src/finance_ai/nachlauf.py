"""EDGAR-Nachlauf: Wie viele Insider-Signale entstehen pro Woche? (Bereich A)

    python -m finance_ai.nachlauf --von 2026q2 --bis 2026q3 --historie data/nachlauf.sqlite

Die Datei hinter `--historie` wird nur gelesen. Sie entsteht mit
`python -m finance_ai.betrieb --db data/nachlauf.sqlite historie-laden`.

Zweck nach docs/BEREICH-A.md, offener Punkt 4: Füllen sich die Plätze des
Portfolios überhaupt? Kritisch wäre weniger als etwa 1 Signal pro Woche.

**Gezählt wird nur. Dieses Programm rechnet keine Rendite und gibt keine aus.**
Es liest Meldungen aus dem zurückgehaltenen Zeitraum 2023–2026. Wer hier eine
Rendite ergänzt oder nach dem Ergebnis Regeln ändert, entwertet die einmalige
Auswertung dieses Zeitraums (Data Snooping).

Der Weg einer Meldung, in der Reihenfolge der Filter:

1. Form 4 im Zeitraum (Korrekturen 4/A zählen nicht, wie im Backtest).
2. Regeln des Insider-Experten ohne Branche (Kauf am Markt, Führungskraft,
   kein 10b5-1-Plan, Mindestbetrag).
3. Firmendaten der SEC vorhanden und Branche nicht ausgeschlossen: ein Signal.
4. Börsenwert am Meldetag bekannt und höchstens `max_market_cap` der
   Entscheidungsregeln. Er wird wie im Backtest aus damals öffentlichen Daten
   berechnet (Aktienzahl der SEC × Schlusskurs, ersatzweise × gemeldeter
   Kaufpreis). Der laufende Betrieb fragt dagegen den heutigen Wert bei Yahoo ab.
5. Einstufung als Routine, opportunistisch oder nicht einstufbar
   (core/insider_history.py). Das Haupt-Portfolio nimmt nur opportunistische.

Nicht abgebildet sind die Filter, die vom Zustand des Portfolios abhängen:
schon gehalten, kein Platz frei, Kurs über dem Budget, Signal älter als drei Tage.

Gemeinsame Meldungen mehrerer Führungskräfte: Die Meldung gilt als
opportunistisch, wenn eine von ihnen es ist, sonst als Routine, wenn eine es
ist, sonst als nicht einstufbar. Dieselbe Reihenfolge nutzt
latency/insider_type.py. Beschluss 15 legt sie für Signale noch nicht fest.
"""

from __future__ import annotations

import argparse
import http.client
import json
import logging
import sqlite3
import statistics
import time
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from finance_ai.core.models import EXCLUDED_PATTERNS, OPPORTUNISTIC, ROUTINE, UNCLASSIFIED
from finance_ai.data.sec_company import CompanyInfo
from finance_ai.data.sec_insider_datasets import DatasetFiling
from finance_ai.evaluation.backtest import (
    ANY_OPERATING_SIC,
    END,
    BacktestSignal,
    Prices,
    build_signals,
    insider_signal,
)
from finance_ai.experts.insider import EXPERT
from finance_ai.paper_trading.daily_prices import PriceCheck, PriceStatus

log = logging.getLogger(__name__)

# Einstufung einer Person bei einem Emittenten zum Zeitpunkt des Signals.
PatternOf = Callable[[str, str, datetime], str]

ALL, CAP_OK, MAIN = "alle Signale", "Börsenwert bis Grenze", "Haupt-Portfolio"
_PRIORITY = (OPPORTUNISTIC, ROUTINE)
# Abbruch, Zeitüberschreitung, abgeschnittene Antwort (IncompleteRead, halbes JSON)
_NETWORK_ERRORS = (OSError, http.client.HTTPException, json.JSONDecodeError)


@dataclass(frozen=True, slots=True)
class Candidate:
    """Ein Signal des Insider-Experten mit dem, was die Entscheidung dazu fragt."""

    accession: str
    day: date  # Meldetag
    ticker: str
    market_cap: Decimal | None
    cap_from_price: bool  # False: Börsenwert aus dem gemeldeten Kaufpreis
    pattern: str


@dataclass(frozen=True, slots=True)
class Week:
    monday: date
    signals: int
    tickers: int  # verschiedene Aktien: Die Entscheidung bündelt Signale je Aktie


@dataclass(frozen=True, slots=True)
class Stats:
    weeks: int
    total: int
    mean: float
    median: float
    minimum: int
    maximum: int
    empty_weeks: int
    tickers_mean: float
    tickers_minimum: int
    per_week: tuple[Week, ...] = ()


@dataclass(slots=True)
class Report:
    first: date
    last: date
    max_cap: Decimal
    signals: int
    cap_unknown: int
    cap_too_high: int
    cap_ok: int
    cap_from_reported_price: int  # unter allen Signalen mit Börsenwert
    patterns: dict[str, int]  # nur Signale mit Börsenwert bis zur Grenze
    groups: dict[str, Stats]
    filings: int = 0
    base_rules: int = 0
    no_company: int = 0
    failed_companies: list[str] = field(default_factory=list)
    failed_prices: int = 0


def filing_pattern(patterns: Iterable[str]) -> str:
    """Einstufung einer Meldung aus den Einstufungen ihrer Führungskräfte."""
    found = set(patterns)
    return next((p for p in _PRIORITY if p in found), UNCLASSIFIED)


def weekly(candidates: Iterable[Candidate], first: date, last: date) -> list[Week]:
    """Signale je Kalenderwoche. Nur ganze Wochen im Zeitraum, auch leere."""
    monday = first + timedelta(days=(7 - first.weekday()) % 7)
    by_week: dict[date, list[Candidate]] = {}
    while monday + timedelta(days=6) <= last:
        by_week[monday] = []
        monday += timedelta(days=7)
    for candidate in candidates:
        week = by_week.get(candidate.day - timedelta(days=candidate.day.weekday()))
        if week is not None:
            week.append(candidate)
    return [Week(monday, len(found), len({c.ticker for c in found}))
            for monday, found in by_week.items()]


def stats(weeks: Sequence[Week]) -> Stats:
    counts = [w.signals for w in weeks]
    tickers = [w.tickers for w in weeks]
    if not weeks:
        return Stats(0, 0, 0.0, 0.0, 0, 0, 0, 0.0, 0)
    return Stats(
        weeks=len(weeks),
        total=sum(counts),
        mean=statistics.fmean(counts),
        median=float(statistics.median(counts)),
        minimum=min(counts),
        maximum=max(counts),
        empty_weeks=counts.count(0),
        tickers_mean=statistics.fmean(tickers),
        tickers_minimum=min(tickers),
        per_week=tuple(weeks),
    )


def summarize(
    candidates: Sequence[Candidate], first: date, last: date, max_cap: Decimal
) -> Report:
    with_cap = [c for c in candidates if c.market_cap is not None]
    cap_ok = [c for c in with_cap if c.market_cap <= max_cap]
    counted = Counter(c.pattern for c in cap_ok)
    main = [c for c in cap_ok if c.pattern not in EXCLUDED_PATTERNS]
    return Report(
        first=first,
        last=last,
        max_cap=max_cap,
        signals=len(candidates),
        cap_unknown=len(candidates) - len(with_cap),
        cap_too_high=len(with_cap) - len(cap_ok),
        cap_ok=len(cap_ok),
        cap_from_reported_price=sum(1 for c in with_cap if not c.cap_from_price),
        patterns={p: counted[p] for p in (ROUTINE, OPPORTUNISTIC, UNCLASSIFIED)},
        groups={
            ALL: stats(weekly(candidates, first, last)),
            CAP_OK: stats(weekly(cap_ok, first, last)),
            MAIN: stats(weekly(main, first, last)),
        },
    )


def count(
    filings: Iterable[DatasetFiling],
    company_for: Callable[[str], CompanyInfo | None],
    prices: Prices,
    owners: Mapping[str, Sequence[str]],
    pattern_of: PatternOf,
    first: date,
    last: date,
    max_cap: Decimal,
    now: datetime,
) -> Report:
    """Zählt die Signale aus `filings` mit Meldetag von `first` bis `last`.

    `owners` nennt je Meldung die Owner-CIKs der Führungskräfte.
    """
    if last > END:
        # build_signals zählt spätere Meldungen nur und wertet sie nicht aus.
        raise ValueError(f"Der Backtest endet am {END:%d.%m.%Y}, der Zeitraum reicht darüber hinaus")
    total = 0
    eligible = []
    for filing in filings:
        if not first <= filing.filing_date <= last:
            continue
        total += 1
        if insider_signal(filing, ANY_OPERATING_SIC, now) is not None:
            eligible.append(filing)
    # Die Haltedauer bestimmt nur den Status eines Signals, und den liest hier niemand.
    found = build_signals(eligible, company_for, prices, timedelta(0), now)
    report = summarize([_candidate(s, owners, pattern_of) for s in found.signals],
                       first, last, max_cap)
    report.filings, report.base_rules, report.no_company = total, len(eligible), found.no_company
    return report


def _candidate(
    signal: BacktestSignal, owners: Mapping[str, Sequence[str]], pattern_of: PatternOf
) -> Candidate:
    accession = signal.signal.id.removeprefix(f"{EXPERT}:")
    at = signal.signal.observed_at
    issuer = str(int(signal.issuer_cik))
    return Candidate(
        accession=accession,
        day=signal.filing_date,
        ticker=signal.signal.ticker,
        market_cap=signal.market_cap,
        cap_from_price=signal.market_cap_source == "Yahoo",
        pattern=filing_pattern(pattern_of(owner, issuer, at) for owner in owners.get(accession, ())),
    )


class NoPrices:
    """`Prices` ohne Netz: Der Börsenwert kommt dann aus dem gemeldeten Kaufpreis."""

    def check(self, ticker, info, day, price) -> PriceCheck:
        return PriceCheck(PriceStatus.MISSING, None)

    def last_bar_day(self, ticker) -> date | None:
        return None

    def raw_close(self, ticker, day) -> Decimal | None:
        return None


class TolerantPrices:
    """Reicht an `inner` weiter. Scheitert der Abruf, gilt der Kurs als fehlend."""

    def __init__(self, inner: Prices, give_up_after: int = 50):
        self._inner = inner
        self._give_up_after = give_up_after
        self._worked = False
        self.failed = 0

    def check(self, ticker, info, day, price) -> PriceCheck:
        try:
            result = self._inner.check(ticker, info, day, price)
        except Exception as error:  # yfinance wirft sehr verschiedene Ausnahmen
            self.failed += 1
            log.warning("Kursabruf %s gescheitert: %s", ticker, type(error).__name__)
            # Scheitert jeder Abruf, liegt es nicht an einzelnen Aktien, sondern am
            # Code oder an Yahoo. Dann würden alle Signale still als „ohne Kurs“ zählen.
            if not self._worked and self.failed >= self._give_up_after:
                raise RuntimeError(
                    f"Bisher ist jeder Kursabruf gescheitert ({self.failed}), "
                    f"zuletzt mit {type(error).__name__}"
                ) from error
            return PriceCheck(PriceStatus.MISSING, None)
        self._worked = True
        return result

    def last_bar_day(self, ticker) -> date | None:
        return self._inner.last_bar_day(ticker)

    def raw_close(self, ticker, day) -> Decimal | None:
        return self._inner.raw_close(ticker, day)


def retrying(
    lookup: Callable[[str], object],
    failed: list[str],
    attempts: int = 3,
    pause: Callable[[float], None] = time.sleep,
) -> Callable[[str], object]:
    """Wiederholt `lookup` bei Netzfehlern. Bleibt er, kommt None und der Schlüssel in `failed`.

    Andere Fehler (etwa ein `KeyError` im Parser) brechen ab. Sonst zählten sie
    still als „ohne Firmendaten“.
    """

    def wrapped(key: str):
        for attempt in range(attempts):
            try:
                return lookup(key)
            except _NETWORK_ERRORS as error:
                log.warning("Abruf %s, Versuch %d: %s", key, attempt + 1, type(error).__name__)
                if attempt + 1 < attempts:
                    pause(2.0 * 2**attempt)
        failed.append(key)
        return None

    return wrapped


def markdown(report: Report) -> str:
    cap = f"{report.max_cap / Decimal(10**9):.0f} Mrd. USD"
    lines = [
        f"# EDGAR-Nachlauf: Signale pro Woche, {report.first:%d.%m.%Y} bis {report.last:%d.%m.%Y}",
        "",
        "Reine Zählung nach docs/BEREICH-A.md, offener Punkt 4. Keine Rendite, kein Kurserfolg.",
        "",
        "## Weg der Meldungen durch die Filter",
        "",
        "| Stufe | Anzahl |",
        "|---|---:|",
        f"| Form 4 im Zeitraum | {report.filings} |",
        f"| erfüllen die Regeln des Insider-Experten (ohne Branche) | {report.base_rules} |",
        f"| davon ohne Firmendaten der SEC | {report.no_company} |",
        f"| Signale (Branche zulässig) | {report.signals} |",
        f"| davon Börsenwert unbekannt | {report.cap_unknown} |",
        f"| davon Börsenwert über {cap} | {report.cap_too_high} |",
        f"| davon Börsenwert bis {cap} | {report.cap_ok} |",
        f"| … Routine (im Haupt-Portfolio ausgeschlossen) | {report.patterns[ROUTINE]} |",
        f"| … opportunistisch | {report.patterns[OPPORTUNISTIC]} |",
        f"| … nicht einstufbar | {report.patterns[UNCLASSIFIED]} |",
        "",
        f"Börsenwert aus dem gemeldeten Kaufpreis statt aus dem Schlusskurs: "
        f"{report.cap_from_reported_price} Signale.",
    ]
    if report.failed_companies or report.failed_prices:
        lines.append(
            f"Abrufe gescheitert: Firmendaten bei {len(report.failed_companies)} Firmen "
            f"(zählen oben als „ohne Firmendaten“), Kurse bei {report.failed_prices} Signalen."
        )
    lines += [
        "",
        "## Signale pro Woche",
        "",
        "Nur ganze Kalenderwochen. „Aktien“ sind verschiedene Kürzel je Woche.",
        "",
        "| Gruppe | Wochen | Summe | Mittel | Median | Min. | Max. | Wochen ohne Signal "
        "| Aktien im Mittel | Aktien Min. |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, s in report.groups.items():
        lines.append(
            f"| {name} | {s.weeks} | {s.total} | {s.mean:.1f} | {s.median:.1f} | {s.minimum} "
            f"| {s.maximum} | {s.empty_weeks} | {s.tickers_mean:.1f} | {s.tickers_minimum} |"
        )
    lines += ["", "## Je Woche", "", f"| Montag | {' | '.join(report.groups)} |",
              "|---|" + "---:|" * len(report.groups)]
    columns = [s.per_week for s in report.groups.values()]
    for row in zip(*columns, strict=True):
        lines.append(f"| {row[0].monday:%d.%m.%Y} | {' | '.join(str(w.signals) for w in row)} |")
    return "\n".join(lines) + "\n"


def _quarter_days(first: str, last: str) -> tuple[date, date]:
    year, quarter = int(first[:4]), int(first[5])
    end_year, end_quarter = int(last[:4]), int(last[5])
    following = date(end_year + 1, 1, 1) if end_quarter == 4 else date(end_year, end_quarter * 3 + 1, 1)
    return date(year, quarter * 3 - 2, 1), following - timedelta(days=1)


def open_history(path: Path, first: date, last: date) -> sqlite3.Connection:
    """Öffnet die Insider-Historie nur lesend und prüft, dass sie vollständig ist.

    Bewusst nicht über `storage.connect`: Das würde jede übergebene Datei
    sichern und auf das neueste Schema bringen, auch eine falsche.
    """
    from finance_ai.core.insider_history import missing_quarters

    if not path.exists():
        raise SystemExit(f"{path} fehlt. Erst `betrieb historie-laden`.")
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        missing = sorted({quarter for year in range(first.year, last.year + 1)
                          for quarter in missing_quarters(conn, year)})
    except sqlite3.Error as error:
        conn.close()
        raise SystemExit(
            f"{path} enthält keine Insider-Historie ({error}). Erst `betrieb historie-laden`."
        ) from error
    if missing:
        conn.close()
        raise SystemExit(f"Insider-Historie unvollständig, es fehlen: {', '.join(missing)}")
    return conn


def read_leaders(paths: Iterable[Path]) -> dict[str, tuple[str, ...]]:
    """Führungskräfte je Meldung aus allen Quartalsdateien.

    Eine kaputte Datei (meist eine Fehlerseite der SEC) wird gelöscht, damit
    der nächste Aufruf sie neu lädt. Der Download lädt vorhandene Dateien nie neu.
    """
    from finance_ai.data.sec_insider_history import leading_owners

    owners: dict[str, tuple[str, ...]] = {}
    for path in paths:
        try:
            owners.update(leading_owners(path))
        except zipfile.BadZipFile as error:
            path.unlink(missing_ok=True)
            raise SystemExit(
                f"{path.name} ist keine ZIP-Datei und wurde gelöscht. Bitte erneut starten."
            ) from error
        except KeyError as error:
            raise SystemExit(f"{path.name}: {error} fehlt (Format geändert?)") from error
    return owners


def report_paths(wanted: Path | None, data: Path) -> tuple[Path, Path]:
    """Dateien für den Bericht und für die Zahlen als JSON, nie dieselbe."""
    report = wanted or data / "nachlauf.md"
    if report.suffix.lower() == ".json":
        report = report.with_suffix(".md")
    return report, report.with_suffix(".json")


def main(argv: list[str] | None = None) -> int:
    from datetime import UTC

    from finance_ai.config import sec_user_agent
    from finance_ai.core.insider_history import classify_owner, quarters_between
    from finance_ai.data.sec_company import load_company
    from finance_ai.data.sec_edgar import EdgarClient
    from finance_ai.data.sec_insider_datasets import download_quarters, read_quarter
    from finance_ai.decision.agent import DecisionRules
    from finance_ai.evaluation.backtest import StorePrices
    from finance_ai.paper_trading.daily_prices import DailyPriceStore

    parser = argparse.ArgumentParser(prog="python -m finance_ai.nachlauf",
                                     description=__doc__.split("\n\n")[0])
    parser.add_argument("--von", required=True, help="erstes Quartal, z. B. 2026q2")
    parser.add_argument("--bis", required=True, help="letztes Quartal")
    parser.add_argument("--historie", type=Path, required=True,
                        help="Datenbank mit geladener Insider-Historie (betrieb historie-laden)")
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--ausgabe", type=Path, help="sonst <data>/nachlauf.md")
    parser.add_argument("--ohne-kurse", action="store_true",
                        help="kein Yahoo: Börsenwert nur aus dem gemeldeten Kaufpreis")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    wanted = quarters_between(args.von, args.bis)
    if not wanted:
        raise SystemExit("--von liegt nach --bis")
    first, last = _quarter_days(wanted[0], wanted[-1])
    history = open_history(args.historie, first, last)

    client = EdgarClient(sec_user_agent())
    paths = download_quarters(client, args.data / "raw", only=set(wanted))
    if len(paths) != len(wanted):
        raise SystemExit("Nicht alle Quartale sind bei der SEC veröffentlicht.")
    owners = read_leaders(paths)

    failed: list[str] = []
    companies: dict[str, CompanyInfo | None] = {}
    load = retrying(lambda cik: load_company(client, cik, args.data / "raw" / "companies"), failed)

    def company_for(cik: str) -> CompanyInfo | None:
        if cik not in companies:
            companies[cik] = load(cik)
            if len(companies) % 100 == 0:
                log.info("%d Firmen geladen", len(companies))
        return companies[cik]

    max_cap = DecisionRules().max_market_cap
    if max_cap is None:
        raise SystemExit("Die Entscheidungsregeln haben keine Grenze für den Börsenwert.")
    now = datetime.now(UTC)
    filings = (f for path in paths for f in read_quarter(path))

    def run(prices: Prices) -> Report:
        return count(filings, company_for, prices, owners,
                     lambda owner, issuer, at: classify_owner(history, owner, issuer, at),
                     first, last, max_cap, now)

    if args.ohne_kurse:
        report = run(NoPrices())
    else:
        with DailyPriceStore(args.data / "prices_daily.sqlite") as store:
            tolerant = TolerantPrices(StorePrices(store))
            report = run(tolerant)
            report.failed_prices = tolerant.failed
    report.failed_companies = failed
    history.close()

    text = markdown(report)
    target, numbers = report_paths(args.ausgabe, args.data)
    target.write_text(text, encoding="utf-8")
    numbers.write_text(json.dumps(asdict(report), indent=1, default=str), encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
