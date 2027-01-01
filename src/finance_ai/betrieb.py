"""Einstiegsbefehl für den Dauerbetrieb eines Testlaufs (Bereich A, M6).

    python -m finance_ai.betrieb startklar
    python -m finance_ai.betrieb historie-laden
    python -m finance_ai.betrieb historie-nachladen
    python -m finance_ai.betrieb testlauf-anlegen --id insider-91d --name "…" --owner …
    python -m finance_ai.betrieb lauf --testlauf insider-91d
    python -m finance_ai.betrieb protokoll --testlauf insider-91d
    python -m finance_ai.betrieb bugfix --testlauf insider-91d --regel … --grund … --commit …
    python -m finance_ai.betrieb kurse-faktor --ticker ABC --faktor 0.5
    python -m finance_ai.betrieb testlauf-beenden --testlauf insider-91d --bestaetigen
    python -m finance_ai.betrieb backup-pruefen
    python -m finance_ai.betrieb waechter-pruefen

`historie-laden` füllt vor dem Teststart die Insider-Historie für den
Routine-Filter aus den Quartalsdatensätzen der SEC (Beschluss 14). Ohne Angabe
lädt es die drei Vorjahre und alle abgeschlossenen Quartale des laufenden Jahrs.

`lauf` ist für den stündlichen Aufruf durch die Windows-Aufgabenplanung
gedacht (docs/BETRIEB.md). Jeder Aufruf darf beliebig oft kommen:

1. tägliches Backup, falls fällig (Beschluss 8);
2. Scan der Form-4-Meldungen seit dem letzten gelungenen Scan. Gespeicherte
   Signale werden nicht doppelt angelegt. Reicht der Feed der SEC nicht so weit
   zurück, füllen die Tagesindizes die Lücke. Fehlt ein Index noch, steht das
   als Fehler im Protokoll, und der nächste Lauf scannt ab dem offenen Tag
   wieder. Scheitert der Abruf einer einzelnen Meldung, fehlt sie, und das
   steht mit ihrer Nummer als Fehler im Protokoll. Jedes Signal bekommt dabei
   aus der
   Tabelle `insider_trades` genau einen der Tags `routine`, `opportunistic`
   oder `unclassified` (Beschluss 15). Die Käufe und Verkäufe jeder gescannten
   Meldung kommen in diese Tabelle (Beschluss 14). Fehlen der Tabelle Werktage,
   die die Einstufung braucht, wartet der Scan, bis sie mit `historie-laden`
   oder `historie-nachladen` geladen sind;
3. Stundenkurse für offene Signale, Bestände, frisch Verkauftes und den ETF;
4. Entscheidung mit den eingefrorenen Regeln des Testlaufs, zum Zeitpunkt
   „jetzt“ (Beschluss 6, Variante A);
5. eine Zeile in `operation_runs`, auch wenn ein Schritt fehlschlägt;
6. der Schritt des Piloten (`pilot/lauf.py`), falls der Testlauf ein Konto hat;
7. Regime-Check (`regime/`): ordnet die Marktlage ein und speichert sie. Er
   beobachtet nur und wirkt auf keine Order. Er kommt zuletzt, damit seine
   Abrufe bei Yahoo und FRED das Senden der Orders nicht verzögern. Ein Fehler
   wird an die Zeile in `operation_runs` angehängt;
8. ein Lebenszeichen an den Wächter, falls eingerichtet (`waechter.py`).

Scheitert der Kursabruf, wird in diesem Lauf nicht entschieden. Sonst würde
mit veralteten Kursen gekauft. Fehlen nur für einzelne Ticker die Kurse,
bleiben deren Signale offen, bis sie zu alt sind.

Nach `testlauf-beenden` entfallen Scan, Entscheidung und Regime-Check. Backup
und Kurse für Bestände und ETF bleiben, bis die Aufgabe abgeschaltet ist: Die
Auswertung führt die letzten Orders erst mit dem nächsten Kursbalken aus.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sqlite3
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TYPE_CHECKING

from finance_ai import waechter
from finance_ai.core import insider_history, storage
from finance_ai.core.backup import BackupError, backup_if_due, latest_backup, restore
from finance_ai.core.backup import backup as write_backup
from finance_ai.core.bugfixes import BugFix, list_bugfixes, save_bugfix
from finance_ai.core.insider_history import (
    NEW_YORK,
    ROUTINE_YEARS,
    missing_quarters,
    quarters_between,
)
from finance_ai.core.models import Order, Signal
from finance_ai.core.settings import load_settings
from finance_ai.core.testrun import (
    TestRun,
    create_test_run,
    default_portfolios,
    end_test_run,
    get_test_run,
    list_test_runs,
)
from finance_ai.decision.agent import NO_MARKET_CAP, MarketCapLookup, holdings_from_orders
from finance_ai.decision.regelwerk import code_rules, fingerprint
from finance_ai.decision.run import download_recent_prices, run_test_run
from finance_ai.experts.insider import Classify, OnFiling
from finance_ai.paper_trading.engine import DEFAULT_APPROVAL_DELAY
from finance_ai.paper_trading.market_data import CachedPriceSource
from finance_ai.paper_trading.prices import NoPriceError

if TYPE_CHECKING:
    from finance_ai.data.sec_insider_history import QuarterLoad
    from finance_ai.regime.indicators import RegimeSnapshot

# Liefert die Signale aus Meldungen zwischen `since` und `now`.
Scan = Callable[[datetime, datetime], list[Signal]]


class IncompleteScan(Exception):
    """Ein `Scan` wirft das, wenn er nicht den ganzen Zeitraum sehen konnte.

    Der Lauf speichert `signals`. Der Scan-Zeitraum rückt nur bis
    `complete_until` vor, ohne Angabe gar nicht: Ab dort scannt der nächste Lauf.
    """

    def __init__(
        self, signals: list[Signal], reason: str, complete_until: datetime | None = None
    ) -> None:
        super().__init__(reason)
        self.signals = signals
        self.complete_until = complete_until


# So viele gescheiterte Meldungen nennt der Fehler im Protokoll mit Nummer. Bei
# einer Sperre der SEC scheitern alle, und die Zeile soll lesbar bleiben.
NAMED_FAILURES = 5

# Scheitern so viele Meldungen, bevor die erste ankommt, gilt das als Sperre oder Ausfall
# der SEC: Der Scan fragt nicht weiter, und der Zeitraum bleibt stehen.
BLOCKED_AFTER = 5

# So weit vor den letzten Scan liest jeder Scan den Feed noch einmal. Die SEC
# zeigt eine Meldung erst nach ihrem Zeitstempel: Am 18.12.2026 fehlte eine von
# 21:32:56 Uhr New York in einem späteren Abruf. Ohne Überlappung ginge sie verloren.
FEED_OVERLAP = timedelta(minutes=30)

# So lange wartet der Lauf auf eine gesperrte Datenbank. Mit den 5 Sekunden von
# sqlite3 fehlten sonst das Protokoll, der Pilot und das Lebenszeichen.
LOCK_WAIT_MS = 60_000


class _WatchedDownloads:
    """Reicht Abrufe von Meldungen an den Client weiter und merkt sich die gescheiterten.

    Der Experte überspringt eine Meldung, deren Abruf scheitert oder die er nicht
    lesen kann, mit einer Warnung, und eine, die es nicht gibt, ganz still. Ohne
    diese Liste erführe der Lauf nie, dass ihm eine fehlt.
    """

    def __init__(self, client) -> None:
        self._client = client
        self._fetched: set[str] = set()
        self.failed: dict[str, str] = {}  # Nummer der Meldung -> Grund
        self._errors = 0  # Netzfehler in Folge ab dem Beginn, -1 nach der ersten Antwort

    @property
    def blocked(self) -> bool:
        return self._errors >= BLOCKED_AFTER

    def get(self, url: str) -> str | None:
        accession = url.rsplit("/", 1)[-1].removesuffix(".txt")
        if self.blocked:
            self._missing(accession, "nicht mehr versucht")
            raise OSError("nicht mehr versucht, die SEC antwortet nicht")
        try:
            text = self._client.get(url)
        except OSError as error:
            if self._errors >= 0:
                self._errors += 1
            self._missing(accession, str(error))
            raise
        self._errors = -1
        if not text:
            self._missing(accession, "nicht gefunden, HTTP 404" if text is None else "leere Antwort")
        elif not _readable(accession, text):
            self._missing(accession, "nicht lesbar")
        else:
            self._fetched.add(accession)
            self.failed.pop(accession, None)
        return text

    def _missing(self, accession: str, why: str) -> None:
        """Steht eine Meldung im Tagesindex und im Feed, zählt der Abruf, der gelingt."""
        if accession not in self._fetched:
            self.failed[accession] = why

    def reason(self) -> str:
        count = len(self.failed)
        named = [f"{accession} ({why})" for accession, why in self.failed.items()]
        rest = count - NAMED_FAILURES
        more = f" und {rest} weitere" if rest > 0 else ""
        which = "1 Meldung ist gescheitert, sie fehlt" if count == 1 else (
            f"{count} Meldungen ist gescheitert, sie fehlen"
        )
        return f"Der Abruf von {which}: {', '.join(named[:NAMED_FAILURES])}{more}."


def _readable(accession: str, text: str) -> bool:
    """Kann der Experte die Meldung lesen? Was er nach der Branche ohnehin weglässt, zählt als gelesen."""
    from finance_ai.data.form4 import parse_form4
    from finance_ai.data.sec_edgar import FilingRef, parse_submission
    from finance_ai.experts.insider import EXCLUDED_SIC

    try:
        filing = parse_submission(FilingRef(accession, "", ""), text)
        if filing.issuer_sic is not None and filing.issuer_sic not in EXCLUDED_SIC:
            parse_form4(filing.xml)
    except (ValueError, ArithmeticError):
        return False
    return True


Clock = Callable[[], datetime]
# Ordnet die Marktlage zum Zeitpunkt ein und speichert sie (`regime.check.check_im_lauf`).
RegimeCheck = Callable[[sqlite3.Connection, datetime], "RegimeSnapshot"]

# Lädt die gewünschten Quartalsdatensätze und gibt die vorhandenen zurück.
QuarterDownload = Callable[[set[str]], dict[str, Path]]

DEFAULT_DB = Path("data") / "finance_ai.sqlite"
DEFAULT_RAW_DIR = Path("data") / "raw"
# So viele Tage zurück lädt jeder Lauf Kurse.
PRICE_DAYS = 7


@dataclass(frozen=True, slots=True)
class OperationRun:
    test_run: str
    started_at: datetime
    finished_at: datetime
    scan_since: datetime
    scan_until: datetime | None
    new_signals: int
    orders: int
    missing_prices: tuple[str, ...]
    backup: str | None
    error: str | None

    @property
    def ok(self) -> bool:
        return self.error is None


def scan_start(conn: sqlite3.Connection, run: TestRun) -> datetime:
    """Ende des letzten gelungenen Scans, sonst der Beginn des Testlaufs."""
    row = conn.execute(
        "SELECT MAX(scan_until) FROM operation_runs WHERE test_run = ?", (run.id,)
    ).fetchone()
    return storage.from_db_time(row[0]) if row[0] else run.started_at


def tracked_tickers(conn: sqlite3.Connection, run: TestRun, at: datetime) -> set[str]:
    """Ticker, für die der Lauf Kurse braucht: offene Signale, Bestände, frische Orders, ETF.

    Nach einem Verkauf ist der Bestand weg, aber der Balken, zu dem die Order
    ausgeführt wird, kommt erst danach. Deshalb zählen auch Ticker aus Orders,
    die noch kein gespeicherter Balken in beiden Depots ausführt. Orders der
    letzten `PRICE_DAYS` Tage zählen immer: Yahoo rechnet ältere Balken nach
    einem Split manchmal erst später um, und nur ein neuer Abruf zeigt das.

    Nach dem Ende entscheidet der Testlauf über kein Signal mehr. Offene
    Signale zählen dann nicht.
    """
    tickers = {run.settings.benchmark_ticker}
    for spec in run.portfolios:
        portfolio = run.portfolio(spec)
        if not run.is_ended:
            pending = storage.pending_signals(
                conn, portfolio, at, experts=spec.experts, since=run.started_at
            )
            tickers |= {s.ticker for s in pending}
        orders = storage.list_orders(conn, portfolio)
        tickers |= set(holdings_from_orders(orders))
        recent = at - timedelta(days=PRICE_DAYS)
        tickers |= {
            o.ticker for o in orders
            if o.created_at >= recent or not _has_bar_to_execute(conn, o)
        }
    return tickers


def _has_bar_to_execute(conn: sqlite3.Connection, order: Order) -> bool:
    """Ob ein Kurs da ist, der die Order auch im verzögerten Depot ausführt."""
    earliest = storage.to_db_time(order.created_at + DEFAULT_APPROVAL_DELAY)
    return conn.execute(
        "SELECT 1 FROM price_bars WHERE ticker = ? AND bar_start >= ? LIMIT 1",
        (order.ticker.strip().upper(), earliest),
    ).fetchone() is not None


def run_once(
    conn: sqlite3.Connection,
    run: TestRun,
    scan: Scan,
    prices: CachedPriceSource,
    market_cap: MarketCapLookup,
    backup_dir: Path,
    clock: Clock = lambda: datetime.now(UTC),
) -> OperationRun:
    """Ein Lauf: Backup, Scan, Kurse, Entscheidung, Protokoll. Wirft nicht.

    Fehler einzelner Schritte stehen im Protokoll. Netz und SEC werfen sehr
    verschiedene Ausnahmen, deshalb fängt jeder Schritt `Exception`.

    Für einen beendeten Testlauf entfallen Scan und Entscheidung. Das ist kein
    Fehler: `scan_until` bleibt leer, der Lauf gilt als gelungen.
    """
    now = clock()
    errors: list[str] = []

    backup = None
    try:
        path = backup_if_due(conn, backup_dir, now)
        backup = str(path) if path else None
    except Exception as error:  # noqa: BLE001
        errors.append(f"Backup: {error}")

    since, until, new = scan_start(conn, run), None, 0
    if not run.is_ended:
        try:
            try:
                signals, done = scan(since, now), now
            except IncompleteScan as gap:
                signals, done = gap.signals, max(since, gap.complete_until or since)
                errors.append(f"Scan: {gap}")
            new = storage.save_new_signals(conn, signals)
            until = done
        except Exception as error:  # noqa: BLE001
            errors.append(f"Scan: {error}")

    # Entschieden wird zur Zeit nach dem Scan: über alles, was er gelesen hat,
    # und mit Orders, die nicht älter sind als das Lesen der Meldung. Mit der
    # Zeit vom Beginn kaufte die Simulation nach einem langen Scan zu einem
    # Kurs, den das System nicht hätte bekommen können.
    at = max(now, clock())
    missing: list[str] = []
    orders = 0
    try:
        missing = download_recent_prices(prices, tracked_tickers(conn, run, at), at, PRICE_DAYS)
        etf = run.settings.benchmark_ticker
        if etf in missing:
            # yfinance meldet Störungen oft als leere Antwort. Ohne diese Prüfung
            # liefe die Entscheidung mit den Kursen der letzten gelungenen Stunde.
            raise NoPriceError(f"auch für den Vergleichs-ETF {etf} keine Kurse")
    except Exception as error:  # noqa: BLE001
        errors.append(f"Kurse: {error}. Keine Entscheidung in diesem Lauf.")
    else:
        if not run.is_ended:
            try:
                decisions = run_test_run(conn, run, at, prices, market_cap)
                orders = sum(len(d.orders) for d in decisions)
                unavailable = sorted({
                    d.signals[sid].ticker
                    for d in decisions for sid, reason in d.deferred if reason.startswith(NO_MARKET_CAP)
                })
                if unavailable:
                    errors.append(
                        f"Börsenwert: Abruf gescheitert für {', '.join(unavailable)}. "
                        "Die Signale bleiben offen."
                    )
            except Exception as error:  # noqa: BLE001
                errors.append(f"Entscheidung: {error}")

    errors += [f"Kurse: {message}." for _, message in sorted(prices.unclear.items())]

    result = OperationRun(
        test_run=run.id,
        started_at=now,
        finished_at=clock(),
        scan_since=since,
        scan_until=until,
        new_signals=new,
        orders=orders,
        missing_prices=tuple(missing),
        backup=backup,
        error=" | ".join(errors) or None,
    )
    _save(conn, result)
    return result


def _save(conn: sqlite3.Connection, r: OperationRun) -> None:
    with conn:
        conn.execute(
            "INSERT INTO operation_runs (test_run, started_at, finished_at, scan_since, scan_until, "
            "new_signals, orders, missing_prices, backup, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                r.test_run, storage.to_db_time(r.started_at), storage.to_db_time(r.finished_at),
                storage.to_db_time(r.scan_since),
                storage.to_db_time(r.scan_until) if r.scan_until else None,
                r.new_signals, r.orders, json.dumps(list(r.missing_prices)), r.backup, r.error,
            ),
        )


def regime_nach_dem_lauf(
    conn: sqlite3.Connection, run: TestRun, result: OperationRun, regime_check: RegimeCheck
) -> str | None:
    """Regime-Check zum Zeitpunkt des Laufs, nach Lauf und Pilot. Wirft nicht.

    Er kommt zuletzt, damit seine Abrufe bei Yahoo und FRED keine Order
    verzögern. Ein Fehler wird an die Zeile des Laufs in `operation_runs`
    angehängt und zurückgegeben. Für einen beendeten Testlauf entfällt er.
    """
    if run.is_ended:
        return None
    try:
        regime_check(conn, result.started_at)
    except Exception as error:  # noqa: BLE001
        fehler = f"Regime: {error}"
    else:
        return None
    with conn:
        conn.execute(
            "UPDATE operation_runs SET error = ? WHERE id = (SELECT MAX(id) FROM operation_runs "
            "WHERE test_run = ? AND started_at = ?)",
            (" | ".join(filter(None, (result.error, fehler))), result.test_run,
             storage.to_db_time(result.started_at)),
        )
    return fehler


def list_operation_runs(conn: sqlite3.Connection, run_id: str, limit: int = 20) -> list[OperationRun]:
    """Die letzten Läufe, neuester zuerst."""
    rows = conn.execute(
        "SELECT * FROM operation_runs WHERE test_run = ? ORDER BY started_at DESC, id DESC LIMIT ?",
        (run_id, limit),
    ).fetchall()
    return [
        OperationRun(
            test_run=r["test_run"],
            started_at=storage.from_db_time(r["started_at"]),
            finished_at=storage.from_db_time(r["finished_at"]),
            scan_since=storage.from_db_time(r["scan_since"]),
            scan_until=storage.from_db_time(r["scan_until"]) if r["scan_until"] else None,
            new_signals=r["new_signals"],
            orders=r["orders"],
            missing_prices=tuple(json.loads(r["missing_prices"])),
            backup=r["backup"],
            error=r["error"],
        )
        for r in rows
    ]


# --- Anbindung an SEC und Yahoo ------------------------------------------------------


def history_classifier(conn: sqlite3.Connection) -> Classify:
    """Stuft Insider aus der Tabelle `insider_trades` dieser Datenbank ein (Beschluss 15).

    Der Experte bleibt ohne Datenbank und bekommt diese Funktion gereicht.
    Stand der Einstufung ist der 01.01. des Signaljahrs: Was im Signaljahr
    selbst gemeldet wird, ändert sie nicht.
    """

    def classify(owner_cik: str, issuer_cik: str, at: datetime) -> str:
        return insider_history.classify_owner(conn, owner_cik, issuer_cik, at)

    return classify


_log = logging.getLogger(__name__)


def history_recorder(conn: sqlite3.Connection) -> OnFiling:
    """Schreibt die Käufe und Verkäufe einer Meldung in `insider_trades` (Beschluss 14).

    So kennt die Einstufung im nächsten Jahr auch, was seit dem letzten
    Quartalsdatensatz der SEC gemeldet wurde. Bekannte Trades bleiben
    unverändert, der Scan darf dieselbe Meldung also beliebig oft liefern.
    Grenzen: Der Scan sieht nur Meldungen ab dem Teststart und keine
    Korrekturen (4/A).

    Eine Meldung, die sich für die Historie nicht lesen lässt, wird nur
    gemeldet: Ihr Signal soll daran nicht hängen. Ein Fehler der Datenbank
    dagegen geht weiter nach oben und lässt den Scan scheitern.
    """

    from finance_ai.data import form4_history

    def record(filing) -> None:
        try:
            result = form4_history.filing_trades(filing)
        except ValueError as error:
            _log.warning(
                "Meldung %s nicht in die Insider-Historie übernommen: %s",
                filing.ref.accession, error,
            )
            return
        insider_history.save_trades(conn, result.trades)
        if result.skipped:
            _log.warning(
                "Meldung %s: %d Trades oder Personen für die Insider-Historie ausgelassen",
                filing.ref.accession, result.skipped,
            )

    return record


def edgar_scan(
    client,
    classify: Classify | None = None,
    on_filing: OnFiling | None = None,
    test_start: datetime | None = None,
) -> Scan:
    """Atom-Feed für die letzten Stunden, Tagesindizes für alles, was davor fehlt.

    Der Feed zeigt höchstens 3.000 Einträge, an vollen Tagen weniger als einen
    Tag. Gelesen wird er ab `FEED_OVERLAP` vor `since`, weil die SEC Meldungen
    verspätet zeigt, aber nicht vor `test_start`, dem Beginn des Testlaufs. Zeigt
    er nichts Älteres, fehlen Meldungen: Dann kommen die Tagesindizes der Tage
    von `since` bis zum ältesten Eintrag des Feeds dazu.
    Die Tage sind Tage in New York, so heißen die Indizes. Doppelte Signale
    sind unschädlich.

    Den Index eines Tages baut die SEC in der Nacht danach, ab etwa 22 Uhr New
    York über einige Stunden (sec.gov, „Accessing EDGAR Data“). Braucht der
    Scan den laufenden Tag, oder fehlt der Index von gestern oder enthält keine
    Form-4-Meldung, bleibt die Lücke offen: `IncompleteScan` mit den Signalen,
    die es schon gibt. Die Tage vor dem offenen Tag gelten als erledigt, der
    nächste Lauf lädt sie nicht noch einmal. Gewartet wird höchstens einen Tag.
    Ein älterer Tag ohne Index gilt als Feiertag, ein älterer Index ohne
    Form-4-Meldung bleibt mit einer Warnung aus. Sonst stünde der Scan-Zeitraum
    für immer.

    Scheitert der Abruf einer einzelnen Meldung (Netzfehler, HTTP 403, 429 oder
    5xx nach den Wiederholungen des Clients, 404, leere Antwort) oder lässt sie
    sich nicht lesen, zählen die übrigen trotzdem. Die Meldung fehlt dann, und der Scan ist unvollständig:
    Der Fehler nennt ihre Nummer, damit sich die Verluste zählen lassen. In der
    Überlappung kann er auch eine nennen, die der letzte Scan schon gelesen hat. Der
    Zeitraum rückt trotzdem vor. Ihn festzuhalten hieße, in jedem Lauf alles
    seit dem letzten vollständigen Scan neu zu laden, und jeder neue
    Abruffehler dabei hielte ihn weiter fest. Scheitern dagegen schon die ersten
    `BLOCKED_AFTER` Abrufe und kam noch keiner durch, ist die SEC gesperrt oder
    gestört: Der Scan fragt nicht weiter, und der Zeitraum bleibt stehen.

    Mit `classify` trägt jedes Signal einen Tag für das Handelsmuster. Scheitert
    die Einstufung, scheitert der ganze Scan und wird im nächsten Lauf
    wiederholt: Ein gespeichertes Signal bekäme den Tag nie mehr.

    `on_filing` bekommt jede abgerufene Meldung, auf beiden Wegen. Scheitert es
    an der Datenbank, scheitert der Scan ebenfalls und wird wiederholt.

    Die Tage kommen vor dem Feed, die älteren Meldungen also zuerst: Nach einer
    Pause über den Jahreswechsel soll ein Signal vom Januar die Meldungen vom
    Dezember schon kennen.
    """
    from finance_ai.data import sec_edgar
    from finance_ai.experts.insider import scan_filings

    def scan(since: datetime, now: datetime) -> list[Signal]:
        downloads = _WatchedDownloads(client)

        def check(refs) -> list[Signal]:
            return scan_filings(downloads, refs, classify=classify, on_filing=on_filing)

        read_from = since - FEED_OVERLAP
        if test_start is not None:
            read_from = max(read_from, test_start)
        feed = sec_edgar.read_form4_feed(client, read_from)
        signals: list[Signal] = []
        open_gap, done = None, None
        if not feed.reached:
            missing_before = (feed.oldest or now).astimezone(insider_history.NEW_YORK)
            today = now.astimezone(insider_history.NEW_YORK).date()
            day = since.astimezone(insider_history.NEW_YORK).date()
            while day <= missing_before.date() and open_gap is None:
                open_gap = _fill_from_index(client, day, today, check, signals)
                if open_gap:
                    done = datetime(
                        day.year, day.month, day.day, tzinfo=insider_history.NEW_YORK
                    ).astimezone(UTC)
                day += timedelta(days=1)
        signals += check(feed.refs)
        reasons = []
        if open_gap:
            reasons.append(
                f"Meldungen vor {missing_before:%d.%m.%Y %H:%M} Uhr New York fehlen: Der Feed "
                f"der SEC reicht nicht bis zum letzten Scan zurück, und {open_gap}. Der "
                "nächste Lauf versucht es wieder."
            )
        if downloads.failed:
            reasons.append(downloads.reason())
        if reasons:
            until = done if open_gap else now
            if downloads.blocked:
                reasons.append("Die SEC antwortet nicht. Der nächste Lauf holt den Zeitraum nach.")
                until = None
            raise IncompleteScan(signals, " ".join(reasons), complete_until=until)
        return signals

    return scan


def _fill_from_index(client, day, today, check, signals: list[Signal]) -> str | None:
    """Hängt die Signale aus dem Tagesindex von `day` an. Sagt, warum der Tag offen bleibt."""
    from finance_ai.data import sec_edgar

    name = f"der Tagesindex vom {day:%d.%m.%Y}"
    if day >= today:
        return f"{name} erscheint erst nach Tagesende"
    workday = day.weekday() < 5
    may_still_come = workday and day == today - timedelta(days=1)
    text = client.get(sec_edgar.daily_index_url(day))
    refs = sec_edgar.parse_form4_index(text) if text is not None else []
    if refs:
        signals += check(refs)
    elif text is None:
        return f"{name} ist noch nicht da" if may_still_come else None
    elif may_still_come:
        return f"{name} enthält keine Form-4-Meldung"
    elif workday:
        _log.warning(
            "Der Tagesindex vom %s enthält keine Form-4-Meldung, der Tag bleibt aus",
            f"{day:%d.%m.%Y}",
        )
    return None


# --- Befehlszeile ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HistoryLoad:
    loaded: list[QuarterLoad]
    unavailable: list[str]  # bei der SEC (noch) nicht veröffentlicht


def load_history(
    conn: sqlite3.Connection, first: str, last: str, download: QuarterDownload, now: datetime
) -> HistoryLoad:
    """Lädt die Insider-Historie der Quartale `first` bis `last` (Beschluss 14)."""
    from finance_ai.data.sec_insider_history import load_quarter

    wanted = quarters_between(first, last)
    paths = download(set(wanted))
    loaded = [load_quarter(conn, quarter, paths[quarter], now) for quarter in wanted
              if quarter in paths]
    return HistoryLoad(loaded, [quarter for quarter in wanted if quarter not in paths])


def _sec_downloader(raw_dir: Path) -> QuarterDownload:
    from finance_ai.config import sec_user_agent
    from finance_ai.data.sec_edgar import EdgarClient
    from finance_ai.data.sec_insider_datasets import download_quarters

    def download(only: set[str]) -> dict[str, Path]:
        paths = download_quarters(EdgarClient(sec_user_agent()), raw_dir, only=only)
        return {path.name.split("_")[0]: path for path in paths}

    return download


def _previous_quarter(day) -> str:
    quarter = (day.month - 1) // 3
    return f"{day.year - 1}q4" if quarter == 0 else f"{day.year}q{quarter}"


def _load_history(conn: sqlite3.Connection, args, now: datetime) -> int:
    today = now.astimezone(NEW_YORK).date()
    first = args.von or f"{today.year - ROUTINE_YEARS}q1"
    last = args.bis or _previous_quarter(today)
    try:
        result = load_history(conn, first, last, _sec_downloader(Path(args.daten)), now)
    except (ValueError, RuntimeError, OSError) as error:
        raise SystemExit(f"Historie nicht geladen: {error}") from error
    for entry in result.loaded:
        skipped = f", {entry.skipped} Zeilen ausgelassen" if entry.skipped else ""
        print(f"{entry.quarter}: {entry.new} neue Trades{skipped}")
    if result.unavailable:
        print(f"Bei der SEC noch nicht veröffentlicht: {', '.join(result.unavailable)}")
    missing = missing_quarters(conn, today.year)
    if missing:
        print(f"Für Einstufungen im Jahr {today.year} fehlen: {', '.join(missing)}")
    else:
        print(f"Historie für Einstufungen im Jahr {today.year} vollständig.")
    next_year = missing_quarters(conn, today.year + 1)
    if next_year:
        print(f"Für Einstufungen im Jahr {today.year + 1} fehlen noch: {', '.join(next_year)}")
    return 1 if missing else 0


def _day(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"Tag im Format JJJJ-MM-TT erwartet, nicht {text!r}"
        ) from None


def _factor(text: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation:
        value = None
    if value is None or not value.is_finite() or value <= 0:
        raise argparse.ArgumentTypeError(f"Faktor größer als 0 erwartet, nicht {text!r}")
    return value


def _set_price_factor(conn: sqlite3.Connection, args, now: datetime) -> int:
    """Löst die Sperre nach unklarer Kursanpassung (BETRIEB.md)."""
    prices = CachedPriceSource(conn, clock=lambda: now, adjust=True)
    ticker = args.ticker.strip().upper()
    try:
        count = prices.set_factor(ticker, args.faktor)
    except NoPriceError as e:
        print(f"{e}.")
        return 1
    print(f"{ticker}: Faktor {args.faktor} ab {now:%Y-%m-%d %H:%M} UTC, "
          f"{count} gespeicherte Balken umgerechnet.")
    return 0


def _after_last_quarter(conn: sqlite3.Connection) -> date | None:
    """Erster Tag nach dem jüngsten geladenen Quartal."""
    loaded = insider_history.loaded_quarters(conn)
    if not loaded:
        return None
    year, quarter = max(tuple(int(part) for part in entry.split("q")) for entry in loaded)
    return date(year + 1, 1, 1) if quarter == 4 else date(year, quarter * 3 + 1, 1)


def _backfill_history(conn: sqlite3.Connection, args, now: datetime) -> int:
    """Lädt die Insider-Historie tageweise aus den Tagesindizes der SEC nach.

    Gedacht für die Wochen zwischen dem letzten Quartalsdatensatz und dem
    Teststart, die weder `historie-laden` noch der Scan abdecken. Ohne Angabe:
    vom Tag nach dem jüngsten geladenen Quartal bis gestern (New York). Der
    Starttag des Testlaufs gehört dazu, weil der Scan ihn erst ab der
    Startuhrzeit sieht. Jeder Tag darf wiederholt werden. Jede Meldung wird
    einzeln abgerufen: Für ein ganzes Quartal sind das mehrere Stunden.

    Es gibt keinen Feiertagskalender. Ein Werktag ohne Tagesindex zwischen
    geladenen Tagen wird genannt, aber nicht als Fehler gewertet.

    Hat die SEC eine Meldung gelöscht (`DayLoad.deleted`), gilt der Tag trotzdem
    als geladen. Sonst bliebe die Lücke offen, bis der Quartalsdatensatz erscheint.
    """
    from finance_ai.config import sec_user_agent
    from finance_ai.data import form4_backfill, sec_edgar

    first = args.von or _after_last_quarter(conn)
    if first is None:
        raise SystemExit(
            "Kein Quartal geladen. Erst `historie-laden`, oder den ersten Tag mit --von angeben."
        )
    today = now.astimezone(NEW_YORK).date()
    last = args.bis or today - timedelta(days=1)
    if first > last:
        raise SystemExit(f"Der erste Tag {first} liegt nach dem letzten {last}.")
    try:
        user_agent = sec_user_agent()
    except RuntimeError as error:
        raise SystemExit(f"Historie nicht nachgeladen: {error}") from error
    client = sec_edgar.EdgarClient(user_agent, min_interval=form4_backfill.REQUEST_INTERVAL)
    print(f"Lade {first} bis {last} ({(last - first).days + 1} Tage).", flush=True)

    def repeat(entry) -> str:
        return f"--von {entry.day} --bis {entry.day}"

    days = []
    incomplete = []  # veröffentlichte Tage, denen Meldungen fehlen
    no_index = []  # Werktage ohne Index: Feiertag, sobald ein späterer Tag einen hat
    day = first
    while day <= last:
        try:
            result = form4_backfill.load_day(conn, client, day)
        except (OSError, sqlite3.Error) as error:
            before = "".join(f" Vorher unvollständig: {repeat(entry)}." for entry in incomplete)
            raise SystemExit(
                f"Abgebrochen am {day}: {error}. Was bis dahin geladen ist, bleibt. "
                f"Fortsetzen mit --von {day}.{before}"
            ) from error
        days.append(result)
        deleted = result.deleted(today)
        if result.published:
            for holiday in no_index:
                insider_history.mark_day_loaded(conn, holiday, filings=0, trades=0, at=now)
            no_index.clear()
        if result.published and result.filings and (deleted or not result.failed):
            insider_history.mark_day_loaded(
                conn, day, filings=result.filings, trades=result.new, at=now
            )
        if result.published and not result.filings:
            # An jedem Werktag gibt es Hunderte Form 4: Der Index ist unvollständig.
            print(f"{day}: Tagesindex ohne Form-4-Meldung", flush=True)
            incomplete.append(result)
        elif result.published:
            skipped = f", {result.skipped} ausgelassen" if result.skipped else ""
            why = "bei der SEC gelöscht" if deleted else "nicht geladen"
            failed = f", {len(result.failed)} {why}" if result.failed else ""
            print(f"{day}: {result.filings} Meldungen, {result.new} neue Trades{skipped}{failed}",
                  flush=True)
            # Gleich nennen: Ein späterer Abbruch überspringt den Schlussbericht.
            for reason in result.failed:
                print(f"  {reason}", flush=True)
            if result.failed and not deleted:
                incomplete.append(result)
        elif day.weekday() < 5:
            print(f"{day}: kein Tagesindex", flush=True)
            no_index.append(day)
        day += timedelta(days=1)

    loaded = [entry for entry in days if entry.published]
    print(f"{len(loaded)} Tage, {sum(entry.filings for entry in loaded)} Meldungen, "
          f"{sum(entry.new for entry in loaded)} neue Trades.")
    for entry in incomplete:
        start = entry.deleted_from()
        hint = f"; ab {start} gelten die fehlenden als gelöscht" if start else ""
        print(f"Unvollständig: {entry.day} (wiederholen mit {repeat(entry)}{hint})")
    # Tage ohne Index am Ende des Zeitraums: Ob Feiertag oder noch nicht
    # veröffentlicht, lässt sich erst sagen, wenn ein späterer Tag einen Index hat.
    waiting = []
    while days and not days[-1].published:
        entry = days.pop()
        if entry.day.weekday() < 5:
            waiting.append(entry.day)
    if waiting:
        print(f"Ab {waiting[-1]} gibt es keinen Tagesindex: Feiertag oder noch nicht "
              f"veröffentlicht. Später wiederholen mit --von {waiting[-1]}.")
    gaps = [str(e.day) for e in days if not e.published and e.day.weekday() < 5]
    if gaps:
        print(f"Werktage ohne Tagesindex: {', '.join(gaps)}. Feiertage sind in Ordnung, "
              "jeden anderen Tag einzeln wiederholen.")
    if first.year < today.year:
        print(f"Tage aus {first.year} zählen schon für die Einstufung. Signale, die vor "
              "diesem Lauf entstanden sind, behalten ihr Tag.")
    running = conn.execute(
        "SELECT id, started_at FROM test_runs WHERE ended_at IS NULL "
        "ORDER BY started_at DESC LIMIT 1"
    ).fetchone()
    if running:
        start_day = storage.from_db_time(running[1]).astimezone(NEW_YORK).date()
        if last < start_day:
            print(f"Testlauf {running[0]} sieht seinen Starttag {start_day} erst ab der "
                  f"Startuhrzeit. Bis dahin nachladen: --von {last + timedelta(days=1)} "
                  f"--bis {start_day}.")
    return 1 if incomplete or waiting else 0


def _paths(args) -> tuple[Path, Path]:
    db = Path(args.db or os.environ.get("FINANCE_AI_DB", DEFAULT_DB))
    backups = args.backup_dir or os.environ.get("FINANCE_AI_BACKUP_DIR")
    return db, Path(backups) if backups else db.parent / "backups"


def _require_run(conn: sqlite3.Connection, run_id: str) -> TestRun:
    run = get_test_run(conn, run_id)
    if run is None:
        raise SystemExit(f"Testlauf {run_id!r} gibt es nicht. Erst `testlauf-anlegen`.")
    return run


def _create(conn: sqlite3.Connection, args, now: datetime) -> int:
    from finance_ai.experts.insider import EXPERT

    if get_test_run(conn, args.id) is not None:
        raise SystemExit(f"Testlauf {args.id!r} gibt es schon. Eine andere --id wählen.")
    rules = code_rules()
    try:
        run = create_test_run(
            conn, args.id, args.name, args.owner, now, load_settings(conn),
            default_portfolios([EXPERT]), code_rules=rules,
        )
    except ValueError as error:
        raise SystemExit(f"Nicht angelegt: {error}") from error
    print(f"Testlauf {run.id} angelegt, Start {run.started_at:%Y-%m-%d %H:%M} UTC.")
    print(f"Portfolios: {', '.join(run.portfolio(s) for s in run.portfolios)}")
    print(f"Regeln im Code: {fingerprint(rules)[:12]}. Einstellungen sind eingefroren.")
    return 0


class IncompleteHistoryError(RuntimeError):
    """Der Insider-Historie fehlen Tage, die die Einstufung braucht."""


def day_ranges(days: Sequence[date]) -> str:
    """Fasst Werktage zu Spannen zusammen, ein Wochenende unterbricht sie nicht."""
    spans: list[list[date]] = []
    for day in days:
        if spans and _next_weekday(spans[-1][1]) == day:
            spans[-1][1] = day
        else:
            spans.append([day, day])
    return ", ".join(f"{a}" if a == b else f"{a} bis {b}" for a, b in spans)


def _next_weekday(day: date) -> date:
    day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def history_checked(conn: sqlite3.Connection, run: TestRun, scan: Scan) -> Scan:
    """Scannt erst, wenn die Insider-Historie für die Einstufung vollständig ist.

    Ein gespeichertes Signal behält seinen Tag. Fehlen der Historie Tage, wäre
    ein Routinekäufer für immer `unclassified` und käme ins Hauptportfolio.
    Deshalb wartet der Scan, bis die Lücke geladen ist; der Lauf meldet den
    Fehler, und der nächste Lauf scannt ab derselben Stelle (Beschluss 14).
    Geprüft werden alle Jahre, aus denen der Scan Signale liefern kann.
    """
    start_day = run.started_at.astimezone(NEW_YORK).date()

    def checked(since: datetime, now: datetime) -> list[Signal]:
        first = since.astimezone(NEW_YORK).year
        for year in range(first, now.astimezone(NEW_YORK).year + 1):
            gaps = insider_history.missing_days(conn, year, until=start_day)
            if gaps:
                raise IncompleteHistoryError(
                    f"Insider-Historie für Einstufungen im Jahr {year} unvollständig, es fehlen "
                    f"{day_ranges(gaps)}. Ganze Quartale mit `historie-laden`, einzelne Tage "
                    "mit `historie-nachladen --von … --bis …` nachladen. "
                    "Bis dahin wartet der Scan."
                )
        return scan(since, now)

    return checked


def next_year_gaps(conn: sqlite3.Connection, run: TestRun, now: datetime) -> str | None:
    """Was vor dem 01.01. noch nachzuladen ist, damit der Scan dann nicht wartet."""
    today = now.astimezone(NEW_YORK).date()
    start_day = run.started_at.astimezone(NEW_YORK).date()
    gaps = [day for day in insider_history.missing_days(conn, today.year + 1, until=start_day)
            if day < today]
    if not gaps:
        return None
    return (f"Vor dem 01.01.{today.year + 1} nachladen, sonst wartet dann der Scan: "
            f"{day_ranges(gaps)}.")


def _run(conn: sqlite3.Connection, args, backup_dir: Path, clock: Clock) -> int:
    from finance_ai.config import sec_user_agent
    from finance_ai.data.sec_edgar import EdgarClient
    from finance_ai.decision.market_cap import sec_market_cap
    from finance_ai.pilot.lauf import nach_dem_lauf
    from finance_ai.regime.check import check_im_lauf

    run = _require_run(conn, args.testlauf)
    prices = CachedPriceSource(conn, adjust=True)
    client = EdgarClient(sec_user_agent())
    companies = _paths(args)[0].parent / "betrieb_firmen"
    result = run_once(
        conn, run,
        history_checked(conn, run, edgar_scan(
            client, history_classifier(conn), history_recorder(conn),
            test_start=run.started_at,
        )),
        prices, sec_market_cap(conn, client, prices, companies), backup_dir,
    )
    print(_line(result, run))
    pilot = nach_dem_lauf(conn, run, prices, clock())
    if pilot:
        print(pilot)
    # Zuletzt: Die Abrufe des Regime-Checks dürfen keine Order verzögern.
    regime_fehler = regime_nach_dem_lauf(
        conn, run, result, check_im_lauf(_paths(args)[0].parent)
    )
    if regime_fehler:
        print(f"FEHLER {regime_fehler}")
    _heartbeat()
    if run.is_ended:
        print(f"Testlauf {run.id} ist seit {run.ended_at:%Y-%m-%d %H:%M} UTC beendet: nur noch "
              "Backup und Kurse. Die Aufgabe in der Windows-Aufgabenplanung abschalten, "
              "sobald die Auswertung steht.")
    else:
        later = next_year_gaps(conn, run, result.started_at)
        if later:
            print(later)
    return 0 if result.ok and regime_fehler is None else 1


def _heartbeat() -> None:
    """Meldet dem Wächter, dass der Lauf durch ist. Ein Fehler dabei ändert am Lauf nichts."""
    from finance_ai.config import MissingSetting, heartbeat_url

    try:
        url = heartbeat_url()
        if url:
            waechter.send_heartbeat(url)
    except MissingSetting as error:
        print(f"Wächter: {error}")
    except waechter.HeartbeatError as error:
        print(f"Wächter: Lebenszeichen nicht angekommen ({error}).")


def _check_heartbeat() -> int:
    """Sendet ein Lebenszeichen zur Probe. Anders als im Lauf ist ein Fehler hier einer."""
    from finance_ai.config import MissingSetting, heartbeat_url

    try:
        url = heartbeat_url()
        if url is None:
            print("FINANCE_AI_HEARTBEAT_URL ist nicht gesetzt (docs/BETRIEB.md, „Wächter“).")
            return 1
        waechter.send_heartbeat(url)
    except (MissingSetting, waechter.HeartbeatError) as error:
        print(f"FEHLER Wächter: {error}")
        return 1
    print("Lebenszeichen angekommen. Ab jetzt erwartet der Wächter das nächste.")
    return 0


def _bugfix(conn: sqlite3.Connection, args, now: datetime) -> int:
    run = _require_run(conn, args.testlauf)
    try:
        save_bugfix(conn, BugFix(run.id, now, args.regel, args.grund, args.commit))
    except (ValueError, sqlite3.IntegrityError) as error:
        raise SystemExit(f"Nicht gespeichert: {error}") from error
    print(f"Bug-Fix an {args.regel} für {run.id} protokolliert.")
    return 0


def _end(conn: sqlite3.Connection, args, now: datetime, backup_dir: Path) -> int:
    run = _require_run(conn, args.testlauf)
    if not args.bestaetigen:
        raise SystemExit(
            "Das Ende lässt sich nicht zurücknehmen. Zum Beenden --bestaetigen anhängen."
        )
    try:
        end_test_run(conn, run.id, now)
    except sqlite3.IntegrityError as error:
        raise SystemExit(f"Nicht beendet: {error}") from error
    print(f"Testlauf {run.id} beendet, Ende {now:%Y-%m-%d %H:%M} UTC.")
    # Der Endstand soll auch dann in der Kopie stehen, wenn danach kein Lauf mehr kommt.
    try:
        print(f"Backup des Endstands: {write_backup(conn, backup_dir, 'ende', now)}")
    except (OSError, sqlite3.Error, BackupError) as error:
        print(f"Backup des Endstands fehlgeschlagen: {error}", file=sys.stderr)
        return 1
    return 0


def _check_backup(backup_dir: Path) -> int:
    """Probelauf: jüngste Kopie in einen Wegwerf-Ordner zurückspielen und prüfen."""
    path = latest_backup(backup_dir)
    if path is None:
        raise SystemExit(f"Keine Kopie in {backup_dir}.")
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "restore.sqlite"
        try:
            counts = restore(path, target)
            storage.connect(target).close()  # Auch dieses Programm muss sie öffnen können.
        except (BackupError, storage.SchemaTooNewError, sqlite3.Error) as error:
            print(f"FEHLER {path.name}: {error}")
            return 1
    print(f"{path.name} lässt sich zurückspielen.")
    for table, rows in counts.items():
        print(f"  {table}: {rows} Zeilen")
    return 0


def _restore_problem(path: Path) -> str | None:
    """Spielt eine Kopie in einen Wegwerf-Ordner zurück. None: Sie ist brauchbar."""
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "restore.sqlite"
        try:
            restore(path, target)
            storage.connect(target).close()  # Auch dieses Programm muss sie öffnen können.
        except (BackupError, storage.SchemaTooNewError, sqlite3.Error) as error:
            return str(error)
    return None


@dataclass(frozen=True, slots=True)
class Check:
    status: str  # "OK", "WARNUNG" oder "FEHLT"
    name: str
    text: str


def readiness(
    conn: sqlite3.Connection, db: Path, backup_dir: Path, backup_chosen: bool, now: datetime
) -> list[Check]:
    """Was vor dem Start eines Testlaufs stimmen muss (BETRIEB.md, „Vor dem Start“).

    FEHLT verhindert einen verlässlichen Testlauf. WARNUNG ist heute noch kein
    Fehler, wird aber einer, wenn niemand handelt.
    """
    from finance_ai.config import MissingSetting, heartbeat_url, sec_user_agent
    from finance_ai.decision.regelwerk import changed_rules, code_rules

    checks: list[Check] = []
    try:
        sec_user_agent()
        checks.append(Check("OK", "SEC_USER_AGENT", "gesetzt"))
    except MissingSetting as error:
        checks.append(Check("FEHLT", "SEC_USER_AGENT", str(error)))

    try:
        if heartbeat_url():
            checks.append(Check("OK", "Wächter", "Adresse gesetzt, Probe mit `waechter-pruefen`"))
        else:
            checks.append(Check("WARNUNG", "Wächter", "FINANCE_AI_HEARTBEAT_URL ist nicht gesetzt. "
                                "Steht der Lauf still, meldet das niemand."))
    except MissingSetting as error:
        checks.append(Check("FEHLT", "Wächter", str(error)))

    if any("onedrive" in part.lower() for part in db.resolve().parts):
        checks.append(Check("FEHLT", "Datenbank", f"{db} liegt in OneDrive: Sperrfehler und "
                            "Konfliktkopien (Beschluss 8). Nur das Backup gehört dorthin."))
    else:
        checks.append(Check("OK", "Datenbank", str(db)))

    if not backup_chosen:
        checks.append(Check("FEHLT", "Backup-Ordner", "FINANCE_AI_BACKUP_DIR ist nicht gesetzt. "
                            "Die Kopie läge sonst auf demselben Laptop (Beschluss 8: OneDrive)."))
    elif not backup_dir.is_dir():
        checks.append(Check("FEHLT", "Backup-Ordner", f"{backup_dir} gibt es nicht."))
    else:
        checks.append(Check("OK", "Backup-Ordner", str(backup_dir)))
        latest = latest_backup(backup_dir)
        if latest is None:
            checks.append(Check("WARNUNG", "Backup zurückspielen", "noch keine Kopie. Der erste "
                                "`lauf` legt eine an, danach `backup-pruefen` (Offen 8)."))
        elif problem := _restore_problem(latest):
            checks.append(Check("FEHLT", "Backup zurückspielen", f"{latest.name}: {problem}"))
        else:
            checks.append(Check("OK", "Backup zurückspielen", f"{latest.name} lässt sich "
                                "zurückspielen"))

    today = now.astimezone(NEW_YORK).date()
    gaps = insider_history.missing_days(conn, today.year)
    name = f"Insider-Historie {today.year}"
    if gaps:
        checks.append(Check("FEHLT", name, f"Es fehlen {day_ranges(gaps)}. Ganze Quartale mit "
                            "`historie-laden`, einzelne Tage mit `historie-nachladen`."))
    else:
        checks.append(Check("OK", name, "vollständig für Einstufungen in diesem Jahr"))
    # Den Tagesindex von heute gibt es erst morgen; ab morgen liefert ihn der Scan.
    later = [day for day in insider_history.missing_days(conn, today.year + 1, until=today)
             if day < today]
    name = f"Insider-Historie {today.year + 1}"
    if later:
        checks.append(Check("WARNUNG", name, f"Vor dem 01.01. nachladen, sonst wartet dann der "
                            f"Scan: {day_ranges(later)} (`historie-nachladen`)."))
    else:
        checks.append(Check("OK", name, "bis gestern vollständig"))

    current = code_rules()
    for run in list_test_runs(conn):
        if run.is_ended:
            continue
        changed = changed_rules(json.loads(run.code_rules), current)
        if changed:
            checks.append(Check("FEHLT", f"Testlauf {run.id}", "Regeln im Code geändert: "
                                f"{', '.join(changed)}. Der Lauf entscheidet so nicht."))
        else:
            checks.append(Check("OK", f"Testlauf {run.id}", "Regeln im Code unverändert"))
    return checks


def _ready(conn: sqlite3.Connection, args, db: Path, backup_dir: Path, now: datetime) -> int:
    chosen = bool(args.backup_dir or os.environ.get("FINANCE_AI_BACKUP_DIR"))
    checks = readiness(conn, db, backup_dir, chosen, now)
    for check in checks:
        print(f"{check.status:<7} {check.name}: {check.text}")
    if any(check.status == "FEHLT" for check in checks):
        print("Nicht startklar.")
        return 1
    print("Startklar." if all(c.status == "OK" for c in checks)
          else "Startklar, aber die Warnungen oben beachten.")
    return 0


def _line(r: OperationRun, run: TestRun) -> str:
    if r.scan_until is not None:
        scan = f"{r.new_signals} neue Signale"
        if r.scan_until < r.started_at:
            scan = f"Scan unvollständig, {scan}"
    elif run.ended_at is not None and r.started_at >= run.ended_at:
        scan = "kein Scan (Testlauf beendet)"
    else:
        scan = "Scan fehlgeschlagen"
    parts = [f"{r.started_at:%Y-%m-%d %H:%M} UTC", scan, f"{r.orders} Orders"]
    if r.missing_prices:
        parts.append(f"ohne Kurs: {', '.join(r.missing_prices)}")
    if r.backup:
        parts.append("Backup angelegt")
    if r.error:
        parts.append(f"FEHLER {r.error}")
    return " · ".join(parts)


def main(argv: Sequence[str] | None = None, clock: Clock = lambda: datetime.now(UTC)) -> int:
    parser = argparse.ArgumentParser(prog="python -m finance_ai.betrieb")
    parser.add_argument("--db", help="Datenbank, sonst FINANCE_AI_DB oder data/finance_ai.sqlite")
    parser.add_argument("--backup-dir", help="sonst FINANCE_AI_BACKUP_DIR oder backups/ neben der DB")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("testlauf-anlegen", help="Testlauf mit den aktuellen Regeln einfrieren")
    create.add_argument("--id", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--owner", required=True)
    run = sub.add_parser("lauf", help="Backup, Scan, Kurse, Entscheidung, Regime-Check (stündlich)")
    run.add_argument("--testlauf", required=True)
    log = sub.add_parser("protokoll", help="Die letzten Läufe anzeigen")
    log.add_argument("--testlauf", required=True)
    log.add_argument("--anzahl", type=int, default=20)
    fix = sub.add_parser("bugfix", help="Bug-Fix am laufenden Testlauf protokollieren")
    fix.add_argument("--testlauf", required=True)
    fix.add_argument("--regel", required=True, help="betroffene Regel, z. B. Insider.Mindestbetrag")
    fix.add_argument("--grund", required=True, help="Was tat der Code anders als die Regel?")
    fix.add_argument("--commit", required=True, help="Hash des Commits mit der Korrektur")
    end = sub.add_parser("testlauf-beenden", help="Testlauf endgültig beenden")
    end.add_argument("--testlauf", required=True)
    end.add_argument("--bestaetigen", action="store_true")
    sub.add_parser("backup-pruefen", help="Jüngste Kopie probeweise zurückspielen")
    sub.add_parser("waechter-pruefen", help="Lebenszeichen an den Wächter zur Probe senden")
    sub.add_parser("startklar", help="Vor dem Start prüfen: Backup, Historie, Regeln")
    history = sub.add_parser("historie-laden", help="Insider-Historie für den Routine-Filter laden")
    history.add_argument("--von", help="erstes Quartal, z. B. 2023q1 (sonst: drei Vorjahre)")
    history.add_argument("--bis", help="letztes Quartal (sonst: das letzte abgeschlossene)")
    history.add_argument("--daten", default=str(DEFAULT_RAW_DIR),
                         help="Ordner für die ZIP-Dateien der SEC")
    backfill = sub.add_parser(
        "historie-nachladen", help="Insider-Historie tageweise aus den Tagesindizes ergänzen"
    )
    backfill.add_argument("--von", type=_day,
                          help="erster Tag, JJJJ-MM-TT (sonst: nach dem jüngsten geladenen Quartal)")
    backfill.add_argument("--bis", type=_day, help="letzter Tag (sonst: gestern in New York)")
    factor = sub.add_parser(
        "kurse-faktor", help="Gesperrten Ticker nach unklarer Kursanpassung freigeben"
    )
    factor.add_argument("--ticker", required=True)
    factor.add_argument("--faktor", required=True, type=_factor,
                        help="neuer Kurs durch alten, bei einem Split 2:1 also 0.5")
    args = parser.parse_args(argv)

    import finance_ai.config  # noqa: F401  lädt die .env, auch FINANCE_AI_BACKUP_DIR

    db, backup_dir = _paths(args)
    if args.command == "backup-pruefen":
        # Ohne die laufende Datenbank: Die kann im Ernstfall gerade fehlen.
        return _check_backup(backup_dir)
    if args.command == "waechter-pruefen":
        return _check_heartbeat()
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = storage.connect(db, backup_dir=backup_dir)
    conn.execute(f"PRAGMA busy_timeout = {LOCK_WAIT_MS}")
    try:
        if args.command == "startklar":
            return _ready(conn, args, db, backup_dir, clock())
        if args.command == "historie-laden":
            return _load_history(conn, args, clock())
        if args.command == "historie-nachladen":
            return _backfill_history(conn, args, clock())
        if args.command == "testlauf-anlegen":
            return _create(conn, args, clock())
        if args.command == "lauf":
            return _run(conn, args, backup_dir, clock)
        if args.command == "kurse-faktor":
            return _set_price_factor(conn, args, clock())
        if args.command == "bugfix":
            return _bugfix(conn, args, clock())
        if args.command == "testlauf-beenden":
            return _end(conn, args, clock(), backup_dir)
        run = _require_run(conn, args.testlauf)
        for entry in list_operation_runs(conn, args.testlauf, args.anzahl):
            print(_line(entry, run))
        for bug in list_bugfixes(conn, args.testlauf):
            print(
                f"Bug-Fix {bug.fixed_at:%Y-%m-%d %H:%M} UTC · {bug.rule} · {bug.reason} "
                f"({bug.commit[:7]})"
            )
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
