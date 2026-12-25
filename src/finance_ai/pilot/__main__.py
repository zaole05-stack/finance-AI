"""Befehle zum Pilot-Konto: `python -m finance_ai.pilot <befehl>` (docs/PILOT.md)."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from finance_ai.betrieb import _paths
from finance_ai.boersenzeiten import boerse_offen, kalender_bis
from finance_ai.broker import Broker, BrokerError
from finance_ai.broker.abschaltung import release_shutdown, shutdown_state
from finance_ai.broker.journal import OrderJournal
from finance_ai.core import storage
from finance_ai.core.settings import load_settings
from finance_ai.core.testrun import create_test_run, default_portfolios, get_test_run
from finance_ai.decision.regelwerk import code_rules
from finance_ai.meldungen import (
    ABSCHALTUNG,
    MAIL,
    PUSH,
    geld,
    kanaele_aus_env,
    offene,
    zu_alt,
    zuruecknehmen,
)
from finance_ai.pilot import hand
from finance_ai.pilot import konto as konten
from finance_ai.pilot.adapter import IBKR_PAPER, NAMEN, OFFEN, broker_fuer, verbunden
from finance_ai.pilot.konto import PilotKonto

SPIELGELD = "paper"  # Anfang des Namens. Nur diese Konten dürfen abkürzen.
GRENZE = Decimal("0.25")


def _zahl(text: str) -> Decimal:
    try:
        return Decimal(text)
    except InvalidOperation as error:
        raise argparse.ArgumentTypeError(f"{text!r} ist keine Zahl") from error


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m finance_ai.pilot")
    parser.add_argument("--db", help="Datenbank, sonst FINANCE_AI_DB oder data/finance_ai.sqlite")
    parser.add_argument(
        "--backup-dir", help="sonst FINANCE_AI_BACKUP_DIR oder backups/ neben der DB"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def befehl(name: str, hilfe: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=hilfe)
        p.add_argument("--konto", required=True, type=str.strip, help="z. B. paper")
        return p

    neu = befehl("konto-anlegen", "Konto und eigenen Testlauf anlegen")
    neu.add_argument("--testlauf", required=True, help="ID des neuen Testlaufs")
    neu.add_argument("--name", required=True)
    neu.add_argument("--owner", required=True)
    neu.add_argument("--adapter", default=OFFEN, choices=NAMEN, help="Broker-Adapter")
    neu.add_argument("--einzahlung", required=True, type=_zahl, help="zugleich Startkapital")
    neu.add_argument("--haltedauer-tage", type=int, help="verkürzt, nur für den technischen Test")
    neu.add_argument("--abschaltgrenze", type=_zahl, default=GRENZE,
                     help="Verlust ab der Einzahlung, 0.25 heißt 25 %%")
    befehl("status", "Zustand des Kontos anzeigen")
    verkauf = befehl("notverkauf", "Ganzen Bestand einer Aktie sofort verkaufen")
    verkauf.add_argument("--ticker", required=True)
    verkauf.add_argument("--bestaetigen", action="store_true")
    weiter = befehl("fortsetzen", "Nach einer geklärten Abweichung wieder senden")
    weiter.add_argument("--bestand-uebernehmen", action="store_true",
                        help="Bestand des Brokers ins Journal eintragen (Split, Trade von Hand)")
    weiter.add_argument("--bestaetigen", action="store_true")
    klaeren = befehl("order-klaeren", "Ausgang einer unklaren Order von Hand eintragen")
    klaeren.add_argument("--id", required=True, help="aus dem Befehl status")
    ausgang = klaeren.add_mutually_exclusive_group(required=True)
    ausgang.add_argument("--nicht-angekommen", action="store_true")
    ausgang.add_argument("--ausgefuehrt", type=_zahl, help="Stück laut Broker")
    klaeren.add_argument("--kurs", type=_zahl, help="Durchschnittskurs der Ausführung")
    klaeren.add_argument("--bestaetigen", action="store_true")
    frei = befehl("freigeben", "Abschaltung aufheben")
    frei.add_argument("--bestaetigen", action="store_true")
    einzahlung = befehl("einzahlung", "Summe aller Einzahlungen neu setzen, nach der Buchung")
    einzahlung.add_argument("--summe", required=True, type=_zahl)
    einzahlung.add_argument("--bestaetigen", action="store_true")
    sub.add_parser("meldung-testen", help="Probe an Mail und Push senden")
    return parser


def main(
    argv: Sequence[str] | None = None, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
) -> int:
    args = _parser().parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        # Umgeleitet schreibt Windows cp1252. Ein Zeichen, das dort fehlt, darf
        # keinen Befehl abbrechen, der schon etwas geändert hat.
        sys.stdout.reconfigure(errors="replace")

    import finance_ai.config  # noqa: F401  lädt die .env

    if args.command == "meldung-testen":
        return _meldung_testen()
    db, backup_dir = _paths(args)
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = storage.connect(db, backup_dir=backup_dir)
    try:
        if args.command == "konto-anlegen":
            return _anlegen(conn, args, clock())
        konto = konten.laden(conn, args.konto)
        if konto is None:
            raise SystemExit(f"Konto {args.konto!r} gibt es nicht")
        return BEFEHLE[args.command](conn, args, konto, clock())
    except (hand.NichtMoeglich, BrokerError, ValueError) as error:
        raise SystemExit(f"Nicht ausgeführt: {error}") from error
    finally:
        conn.close()


def _anlegen(conn: sqlite3.Connection, args, now: datetime) -> int:
    from finance_ai.experts.insider import EXPERT

    # Alles vorher prüfen: `create_test_run` schreibt sofort.
    konten.pruefen(args.konto, args.einzahlung, args.abschaltgrenze)
    if get_test_run(conn, args.testlauf) is not None:
        raise SystemExit(f"Testlauf {args.testlauf!r} gibt es schon")
    if konten.laden(conn, args.konto) is not None:
        raise SystemExit(f"Konto {args.konto!r} gibt es schon")
    settings = load_settings(conn)
    rules = replace(settings.rules, start_cash=args.einzahlung)
    if args.haltedauer_tage is not None:
        if args.haltedauer_tage < 1:
            raise SystemExit("Haltedauer muss mindestens 1 Tag sein")
        rules = replace(rules, holding_period=timedelta(days=args.haltedauer_tage))
    if not args.konto.lower().startswith(SPIELGELD) and (
        rules.holding_period != settings.rules.holding_period or args.abschaltgrenze != GRENZE
    ):
        raise SystemExit("Kurze Haltedauer und andere Abschaltgrenze gibt es nur für Konten, "
                         "deren Name mit paper beginnt")
    if args.adapter == IBKR_PAPER and not args.konto.lower().startswith(SPIELGELD):
        raise SystemExit("ibkr-paper gibt es nur für Konten, deren Name mit paper beginnt")
    run = create_test_run(
        conn, args.testlauf, args.name, args.owner, now, replace(settings, rules=rules),
        default_portfolios([EXPERT]), code_rules=code_rules(),
    )
    konto = konten.anlegen(
        conn, args.konto, run, args.adapter, args.einzahlung, args.abschaltgrenze, now
    )
    print(f"Konto {konto.account} mit Testlauf {run.id} angelegt.")
    print(f"Haltedauer {rules.holding_period.days} Tage, Abschaltung bei "
          f"{geld(konto.deposit * (1 - konto.max_loss))}.")
    return 0


def _status(conn: sqlite3.Connection, args, konto: PilotKonto, now: datetime) -> int:
    aus = shutdown_state(conn, konto.account)
    journal = OrderJournal(conn, None, konto.account)
    kanaele, hinweise = kanaele_aus_env()
    wartend = offene(conn, konto.account)
    lauf = conn.execute(
        "SELECT * FROM pilot_laeufe WHERE account = ? ORDER BY at DESC LIMIT 1", (konto.account,)
    ).fetchone()
    print(f"Konto {konto.account}, Testlauf {konto.test_run}, "
          f"Einzahlung {geld(konto.deposit)}, Höchststand {geld(konto.hoechststand)}")
    print(f"Abschaltung: {f'ausgelöst {aus.triggered_at:%Y-%m-%d %H:%M} UTC' if aus else 'nein'}, "
          f"Grenze {geld(konto.deposit * (1 - konto.max_loss))}")
    print(f"Handel: {f'angehalten, {konto.halt_reason}' if konto.halted_at else 'nicht angehalten'}")
    if lauf is None:
        print("Letzter Lauf: noch keiner")
    else:
        print(f"Letzter Lauf: {lauf['at']}, Kontowert {lauf['wert'] or 'unbekannt'}, "
              f"{lauf['fehler'] or 'ohne Fehler'}")
    for ticker, stueck in sorted(journal.expected_positions().items()):
        print(f"Bestand laut Journal: {ticker} {stueck}")
    for e in journal.entries():
        if not e.status.is_final:
            print(f"Laufende Order: {e.side.value} {e.ticker} {e.quantity} ({e.status.value}), "
                  f"ID {e.client_order_id}")
    print("Adapter: vorhanden" if broker_fuer(konto) else f"Kein Adapter für {konto.adapter!r}")
    for name, kanal in (("Mail", MAIL), ("Push", PUSH)):
        print(f"{name}: {'eingerichtet' if kanal in kanaele else 'nicht eingerichtet'}")
    for hinweis in hinweise:
        print(hinweis)
    print(f"{len(wartend)} {'Meldung' if len(wartend) == 1 else 'Meldungen'} nicht zugestellt")
    for m in wartend:
        grund = "zu alt, wird nicht mehr gesendet" if zu_alt(m, now) else "wartet"
        print(f"  {m.kanal}: {m.betreff} ({grund}{f', {m.last_error}' if m.last_error else ''})")
    print(f"Börse {'offen' if boerse_offen(now) else 'geschlossen'}, "
          f"Handelskalender bis {kalender_bis():%d.%m.%Y}")
    return 0


@contextmanager
def _broker(konto: PilotKonto) -> Iterator[Broker]:
    with verbunden(broker_fuer(konto)) as broker:
        if broker is None:
            raise SystemExit(
                f"Kein Adapter für {konto.adapter!r}. Solange direkt beim Broker handeln."
            )
        yield broker


def _notverkauf(conn: sqlite3.Connection, args, konto: PilotKonto, now: datetime) -> int:
    with _broker(konto) as broker:
        if not args.bestaetigen:
            raise SystemExit(f"Verkauft den ganzen Bestand {args.ticker.upper()} auf "
                             f"{konto.account}. Zum Ausführen --bestaetigen anhängen.")
        e = hand.notverkauf(conn, broker, konto, args.ticker, now)
    print(f"Verkauf {e.ticker}: {e.filled_quantity} von {e.quantity} Stück, {e.status.value} "
          f"{e.reason}".strip())
    return 0


def _fortsetzen(conn: sqlite3.Connection, args, konto: PilotKonto, now: datetime) -> int:
    if args.bestand_uebernehmen:
        with _broker(konto) as broker:
            if not args.bestaetigen:
                raise SystemExit(f"Trägt den Bestand des Brokers ins Journal ein "
                                 f"({konto.halt_reason or 'kein Halt'}). "
                                 "Zum Ausführen --bestaetigen anhängen.")
            for zeile in hand.bestand_uebernehmen(conn, broker, konto, now):
                print(zeile)
    else:
        konten.fortsetzen(conn, konto.account)
    print("Halt aufgehoben. Weicht der Bestand noch ab, hält der nächste Lauf wieder an.")
    if shutdown_state(conn, konto.account):
        print("Das Konto ist noch abgeschaltet und sendet nichts (`freigeben`).")
    return 0


def _order_klaeren(conn: sqlite3.Connection, args, konto: PilotKonto, now: datetime) -> int:
    stueck = Decimal(0) if args.nicht_angekommen else args.ausgefuehrt
    if args.ausgefuehrt == 0:
        raise SystemExit("Nichts ausgeführt heißt --nicht-angekommen")
    if not args.bestaetigen:
        journal = OrderJournal(conn, None, konto.account)
        e = hand.pruefen_klaerbar(journal, args.id, stueck, args.kurs)
        ausgang = f"{stueck} von {e.quantity} Stück ausgeführt" if stueck else "nie angekommen"
        raise SystemExit(f"Trägt ein: {e.side.value} {e.ticker}, {ausgang}. Vorher in der "
                         "Oberfläche des Brokers nachsehen. Zum Ausführen --bestaetigen anhängen.")
    with verbunden(broker_fuer(konto)) as broker:
        e = hand.order_klaeren(conn, broker, konto, args.id, stueck, args.kurs, now)
    print(f"{e.side.value} {e.ticker}: {e.filled_quantity} von {e.quantity} Stück, "
          f"{e.status.value}")
    print("Der nächste Lauf vergleicht den Bestand und hält an, wenn das nicht stimmt.")
    return 0


def _freigeben(conn: sqlite3.Connection, args, konto: PilotKonto, now: datetime) -> int:
    if not args.bestaetigen:
        raise SystemExit("Hebt die Abschaltung auf. Zum Ausführen --bestaetigen anhängen.")
    release_shutdown(conn, konto.account)
    with conn:
        zuruecknehmen(conn, konto.account, ABSCHALTUNG)
    print("Abschaltung aufgehoben. Liegt der Kontowert noch unter der Grenze, "
          "löst sie der nächste Lauf wieder aus.")
    return 0


def _einzahlung(conn: sqlite3.Connection, args, konto: PilotKonto, now: datetime) -> int:
    with _broker(konto) as broker:
        wert = broker.account_value()
    if not args.bestaetigen:
        raise SystemExit(
            f"Setzt die Einzahlung von {geld(konto.deposit)} auf {geld(args.summe)} und den "
            f"Höchststand von {geld(konto.hoechststand)} auf den Kontowert {geld(wert)}. Erst "
            "ausführen, wenn das Geld gebucht ist. Dann --bestaetigen anhängen."
        )
    konten.einzahlung_setzen(conn, konto.account, args.summe, wert)
    neu = konten.laden(conn, konto.account)
    print(f"Einzahlung {geld(neu.deposit)}, Höchststand {geld(neu.hoechststand)}")
    return 0


def _meldung_testen() -> int:
    kanaele, hinweise = kanaele_aus_env()
    for hinweis in hinweise:
        print(hinweis)
    ok = {MAIL, PUSH} <= kanaele.keys()
    for name, kanal in kanaele.items():
        try:
            kanal.send("finance-AI: Probe", "Diese Meldung ist ein Test.")
            print(f"{name}: gesendet")
        except Exception as error:  # noqa: BLE001
            ok = False
            print(f"{name}: FEHLER {error}")
    for name in sorted({MAIL, PUSH} - kanaele.keys()):
        print(f"{name}: nicht eingerichtet (.env.example)")
    return 0 if ok else 1


BEFEHLE = {
    "status": _status, "notverkauf": _notverkauf, "fortsetzen": _fortsetzen,
    "order-klaeren": _order_klaeren,
    "freigeben": _freigeben, "einzahlung": _einzahlung,
}


if __name__ == "__main__":
    sys.exit(main())
