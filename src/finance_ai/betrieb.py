"""Einstiegsbefehl für den Dauerbetrieb eines Testlaufs (Bereich A, M6).

    python -m finance_ai.betrieb testlauf-anlegen --id insider-91d --name "…" --owner …
    python -m finance_ai.betrieb lauf --testlauf insider-91d
    python -m finance_ai.betrieb protokoll --testlauf insider-91d
    python -m finance_ai.betrieb bugfix --testlauf insider-91d --regel … --grund … --commit …
    python -m finance_ai.betrieb testlauf-beenden --testlauf insider-91d --bestaetigen
    python -m finance_ai.betrieb backup-pruefen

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
   Meldung kommen in diese Tabelle (Beschluss 14);
3. Stundenkurse für offene Signale, Bestände und den ETF;
4. Entscheidung mit den eingefrorenen Regeln des Testlaufs, zum Zeitpunkt
   „jetzt“ (Beschluss 6, Variante A);
5. eine Zeile in `operation_runs`, auch wenn ein Schritt fehlschlägt.

Scheitert der Kursabruf, wird in diesem Lauf nicht entschieden. Sonst würden
Signale wegen eines Netzfehlers dauerhaft mit „kein aktueller Kurs“ abgelehnt.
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
from datetime import UTC, datetime, timedelta
from pathlib import Path

from finance_ai.core import insider_history, storage
from finance_ai.core.backup import BackupError, backup_if_due, latest_backup, restore
from finance_ai.core.bugfixes import BugFix, list_bugfixes, save_bugfix
from finance_ai.core.models import Signal
from finance_ai.core.settings import load_settings
from finance_ai.core.testrun import (
    TestRun,
    create_test_run,
    default_portfolios,
    end_test_run,
    get_test_run,
)
from finance_ai.decision.agent import MarketCapLookup, holdings_from_orders
from finance_ai.decision.regelwerk import code_rules, fingerprint
from finance_ai.decision.run import download_recent_prices, run_test_run
from finance_ai.experts.insider import Classify, OnFiling
from finance_ai.paper_trading.market_data import CachedPriceSource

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

# So weit vor den letzten Scan liest jeder Scan den Feed noch einmal. Die SEC
# zeigt eine Meldung erst nach ihrem Zeitstempel: Am 18.12.2026 fehlte eine von
# 21:32:56 Uhr New York in einem späteren Abruf. Ohne Überlappung ginge sie verloren.
FEED_OVERLAP = timedelta(minutes=30)


class _WatchedDownloads:
    """Reicht Abrufe von Meldungen an den Client weiter und merkt sich die gescheiterten.

    Der Experte überspringt eine Meldung, deren Abruf scheitert, mit einer
    Warnung, und eine, die es nicht gibt, ganz still. Ohne diese Liste erführe
    der Lauf nie, dass ihm eine fehlt.
    """

    def __init__(self, client) -> None:
        self._client = client
        self._fetched: set[str] = set()
        self.failed: dict[str, str] = {}  # Nummer der Meldung -> Grund

    def get(self, url: str) -> str | None:
        accession = url.rsplit("/", 1)[-1].removesuffix(".txt")
        try:
            text = self._client.get(url)
        except OSError as error:
            self._missing(accession, str(error))
            raise
        if text:
            self._fetched.add(accession)
            self.failed.pop(accession, None)
        else:
            self._missing(accession, "nicht gefunden, HTTP 404" if text is None else "leere Antwort")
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


Clock = Callable[[], datetime]

DEFAULT_DB = Path("data") / "finance_ai.sqlite"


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
    """Ticker, für die der Lauf Kurse braucht: offene Signale, Bestände, ETF."""
    tickers = {run.settings.benchmark_ticker}
    for spec in run.portfolios:
        portfolio = run.portfolio(spec)
        pending = storage.pending_signals(
            conn, portfolio, at, experts=spec.experts, since=run.started_at
        )
        tickers |= {s.ticker for s in pending}
        tickers |= set(holdings_from_orders(storage.list_orders(conn, portfolio)))
    return tickers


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

    missing: list[str] = []
    orders = 0
    try:
        missing = download_recent_prices(prices, tracked_tickers(conn, run, now), now)
    except Exception as error:  # noqa: BLE001
        errors.append(f"Kurse: {error}. Keine Entscheidung in diesem Lauf.")
    else:
        try:
            decisions = run_test_run(conn, run, now, prices, market_cap)
            orders = sum(len(d.orders) for d in decisions)
        except Exception as error:  # noqa: BLE001
            errors.append(f"Entscheidung: {error}")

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
    client, classify: Classify | None = None, on_filing: OnFiling | None = None
) -> Scan:
    """Atom-Feed für die letzten Stunden, Tagesindizes für alles, was davor fehlt.

    Der Feed zeigt höchstens 3.000 Einträge, an vollen Tagen weniger als einen
    Tag. Gelesen wird er ab `FEED_OVERLAP` vor `since`, weil die SEC Meldungen
    verspätet zeigt. Zeigt er nichts Älteres, fehlen Meldungen: Dann kommen die
    Tagesindizes der Tage von `since` bis zum ältesten Eintrag des Feeds dazu.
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
    5xx nach den Wiederholungen des Clients, 404, leere Antwort), zählen die
    übrigen trotzdem. Die Meldung fehlt dann, und der Scan ist unvollständig:
    Der Fehler nennt ihre Nummer, damit sich die Verluste zählen lassen. In der
    Überlappung kann er auch eine nennen, die der letzte Scan schon gelesen hat. Der
    Zeitraum rückt trotzdem vor. Ihn festzuhalten hieße, in jedem Lauf alles
    seit dem letzten vollständigen Scan neu zu laden, und jeder neue
    Abruffehler dabei hielte ihn weiter fest.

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

        feed = sec_edgar.read_form4_feed(client, since - FEED_OVERLAP)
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
            raise IncompleteScan(
                signals, " ".join(reasons), complete_until=done if open_gap else now
            )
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

    rules = code_rules()
    run = create_test_run(
        conn, args.id, args.name, args.owner, now, load_settings(conn),
        default_portfolios([EXPERT]), code_rules=rules,
    )
    print(f"Testlauf {run.id} angelegt, Start {run.started_at:%Y-%m-%d %H:%M} UTC.")
    print(f"Portfolios: {', '.join(run.portfolio(s) for s in run.portfolios)}")
    print(f"Regeln im Code: {fingerprint(rules)[:12]}. Einstellungen sind eingefroren.")
    return 0


def _run(conn: sqlite3.Connection, args, backup_dir: Path) -> int:
    from finance_ai.config import sec_user_agent
    from finance_ai.data.sec_edgar import EdgarClient
    from finance_ai.decision.agent import yahoo_market_cap

    run = _require_run(conn, args.testlauf)
    result = run_once(
        conn, run,
        edgar_scan(EdgarClient(sec_user_agent()), history_classifier(conn), history_recorder(conn)),
        CachedPriceSource(conn),
        yahoo_market_cap, backup_dir,
    )
    print(_line(result))
    return 0 if result.ok else 1


def _bugfix(conn: sqlite3.Connection, args, now: datetime) -> int:
    run = _require_run(conn, args.testlauf)
    try:
        save_bugfix(conn, BugFix(run.id, now, args.regel, args.grund, args.commit))
    except (ValueError, sqlite3.IntegrityError) as error:
        raise SystemExit(f"Nicht gespeichert: {error}") from error
    print(f"Bug-Fix an {args.regel} für {run.id} protokolliert.")
    return 0


def _end(conn: sqlite3.Connection, args, now: datetime) -> int:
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


def _line(r: OperationRun) -> str:
    scan = f"{r.new_signals} neue Signale"
    if r.scan_until is None:
        scan = "Scan fehlgeschlagen"
    elif r.scan_until < r.started_at:
        scan = f"Scan unvollständig, {scan}"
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
    run = sub.add_parser("lauf", help="Backup, Scan, Kurse, Entscheidung (stündlich)")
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
    args = parser.parse_args(argv)

    import finance_ai.config  # noqa: F401  lädt die .env, auch FINANCE_AI_BACKUP_DIR

    db, backup_dir = _paths(args)
    if args.command == "backup-pruefen":
        # Ohne die laufende Datenbank: Die kann im Ernstfall gerade fehlen.
        return _check_backup(backup_dir)
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = storage.connect(db, backup_dir=backup_dir)
    try:
        if args.command == "testlauf-anlegen":
            return _create(conn, args, clock())
        if args.command == "lauf":
            return _run(conn, args, backup_dir)
        if args.command == "bugfix":
            return _bugfix(conn, args, clock())
        if args.command == "testlauf-beenden":
            return _end(conn, args, clock())
        _require_run(conn, args.testlauf)
        for entry in list_operation_runs(conn, args.testlauf, args.anzahl):
            print(_line(entry))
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
