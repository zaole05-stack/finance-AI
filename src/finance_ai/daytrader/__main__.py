"""Kommandozeile des Daytraders.

    python -m finance_ai.daytrader startfreigabe --urteil WEITER|VERWORFEN|OFFEN [--bestaetigen] [--db PFAD]
    python -m finance_ai.daytrader lauf     [--modus schatten|paper] [--bis 16:05] [--probe] [--db ...] [--latenz-db ...]
    python -m finance_ai.daytrader bewerten [--tag JJJJ-MM-TT] [--db data/daytrader.sqlite]
    python -m finance_ai.daytrader status   [--db data/daytrader.sqlite]
    python -m finance_ai.daytrader urteil   [--db data/daytrader.sqlite]
    python -m finance_ai.daytrader notverkauf --ticker ABC [--bestaetigen] [--db PFAD]
    python -m finance_ai.daytrader ausbuchen  --ticker ABC [--bestaetigen] [--db PFAD]
    python -m finance_ai.daytrader freigeben  [--bestaetigen] [--db PFAD]

`startfreigabe` hält das endgültige Urteil der Latenz-Messung fest. Ohne sie startet kein
gewerteter Lauf.
`bewerten` ohne `--tag` holt alle Tage mit offenen Schattentrades bis heute nach.
`status` zeigt nur Zahlen. Erträge gibt es erst mit `urteil` nach dem Ende der Periode.
`startfreigabe`, `notverkauf`, `ausbuchen` und `freigeben` nennen ohne `--bestaetigen` nur,
was sie täten (docs/BROKER.md).
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime
from datetime import time as uhrzeit
from pathlib import Path
from typing import NoReturn

from finance_ai.boersenzeiten import ist_handelstag
from finance_ai.broker.alpaca import AlpacaBroker
from finance_ai.broker.api import BrokerError
from finance_ai.broker.journal import OrderJournal
from finance_ai.config import MissingSetting, alpaca_zugang
from finance_ai.core.models import Side
from finance_ai.daytrader import buch, regeln
from finance_ai.daytrader.bewertung import bewerten
from finance_ai.daytrader.lauf import lauf
from finance_ai.daytrader.paper import (
    KONTO,
    NichtAusgebucht,
    NichtVerkauft,
    PaperHandel,
    papertrades,
)
from finance_ai.daytrader.regeln import tag
from finance_ai.daytrader.urteil import (
    FRUEHESTER_START,
    MIN_PAPER,
    Gesperrt,
    bericht,
    freigabe_pruefen,
    paper_stand,
    periode,
    periode_starten,
    start_freigeben,
    startfreigabe,
)
from finance_ai.latency.analysis import Verdict
from finance_ai.latency.minute_prices import fetch_yahoo_minutes

DEFAULT_DB = Path("data/daytrader.sqlite")
DEFAULT_LATENZ_DB = Path("data/latency.sqlite")

Uhr = Callable[[], datetime]


def _abbruch(text: str) -> NoReturn:
    print(text, file=sys.stderr)
    raise SystemExit(2)


def _vorhanden(pfad: Path) -> Path:
    """Wer nur liest, legt keine Datenbank an."""
    if not pfad.exists():
        _abbruch(f"Datenbank nicht gefunden: {pfad}")
    return pfad


@contextmanager
def _buch(pfad: Path) -> Iterator[sqlite3.Connection]:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    with closing(buch.connect(pfad)) as conn:
        yield conn


def _broker() -> AlpacaBroker:
    """Das Paper-Konto. Nur hier entsteht ein echter Broker."""
    try:
        return AlpacaBroker(
            alpaca_zugang(), je_kauf=regeln.JE_KAUF, kurs_alter=regeln.KURS_ALTER)
    except MissingSetting as err:  # nennt nur den Namen der Variablen
        _abbruch(str(err))


def _startfreigabe(args: argparse.Namespace, clock: Uhr) -> None:
    messurteil = Verdict(args.urteil)
    now = clock()
    warnung = (
        " Achtung: Nach VERWORFEN ruht der Modus laut docs/WEG-ZUM-ECHTEN-GELD.md. Ob der"
        " Testlauf trotzdem startet, entscheidet der Kontoinhaber."
        if messurteil is Verdict.VERWORFEN else ""
    )
    try:
        if args.bestaetigen:
            with _buch(args.db) as conn:
                start_freigeben(conn, messurteil, now)
            print(f"Freigegeben: Messung ergab {messurteil.value}.{warnung}")
            return
        freigabe_pruefen(messurteil, tag(now))
    except ValueError as err:
        _abbruch(f"Nicht freigegeben: {err}")
    _abbruch(
        f"Würde den gewerteten Start freigeben, mit {messurteil.value} als endgültigem Urteil"
        f" der Latenz-Messung.{warnung} Ausführen mit --bestaetigen"
    )


def _lauf(args: argparse.Namespace, clock: Uhr) -> None:
    heute = tag(clock())
    if args.probe:
        if args.db is None or args.latenz_db is None:
            _abbruch("--probe braucht --db und --latenz-db, am besten auf Kopien")
    elif heute < FRUEHESTER_START:
        _abbruch(f"Kein gewerteter Lauf vor dem {FRUEHESTER_START}. Zum Ausprobieren: --probe")

    db = args.db or DEFAULT_DB
    latenz_db = args.latenz_db or DEFAULT_LATENZ_DB
    if db.resolve() == latenz_db.resolve():
        _abbruch("--db und --latenz-db zeigen auf dieselbe Datei")
    if args.probe and db.resolve() == DEFAULT_DB.resolve():
        _abbruch(f"Ein Probelauf schreibt nicht in {DEFAULT_DB}, bitte eine Kopie angeben")

    broker = _broker() if args.modus == "paper" else None
    with _buch(db) as conn:
        if not args.probe and periode(conn) is None:
            try:
                periode_starten(conn, heute)
            except ValueError as err:  # keine Freigabe, Tag ohne Handel, Kalender zu kurz
                _abbruch(f"Periode nicht gestartet: {err}")
            if broker is None:
                print(
                    "Achtung: Die Periode startet im Schattenmodus, dabei entstehen keine"
                    f" Paper-Trades. WEITER braucht mindestens {MIN_PAPER} verkaufte, also"
                    " Läufe mit --modus paper (Aufgabe: -Modus paper).",
                    file=sys.stderr,
                )
        try:
            lauf(
                conn,
                latenz_db,
                modus=args.modus,
                handel=None if broker is None else PaperHandel(conn, broker, kurse=broker),
                clock=clock,
                sleep=time.sleep,
                bis=args.bis,
                probe=args.probe,
            )
        except KeyboardInterrupt:
            logging.getLogger(__name__).info("Beendet")


def _bewerten(args: argparse.Namespace, clock: Uhr) -> None:
    now = clock()
    with _buch(args.db) as conn:
        handelstage = [args.tag] if args.tag else buch.tage_mit_offenen(conn, tag(now))
        if not handelstage:
            print(f"Keine offenen Schattentrades bis {tag(now)}")
        for handelstag in handelstage:
            # Mit `now` bleibt offen, was noch läuft.
            zahlen = bewerten(conn, handelstag, fetch_yahoo_minutes, now=now)
            print(
                f"{handelstag}: bewertet: {zahlen['bewertet']},"
                f" ohne_kurs: {zahlen['ohne_kurs']}, offen: {zahlen['offen']}"
            )


def _status(args: argparse.Namespace, clock: Uhr) -> None:
    with _buch(_vorhanden(args.db)) as conn:
        p = periode(conn)
        verkauft = None if p is None else paper_stand(conn, p)
        freigabe = startfreigabe(conn)
        tage = buch.tage(conn)
        gruende = buch.entscheidungen_je_grund(conn)
        staende = Counter(t.stand for t in buch.schattentrades(conn))
        sperren = _sperren(conn)
        paper = papertrades(conn)
        orders = Counter(e.side for e in OrderJournal(conn, None, KONTO).entries())

    print(f"Modus: {tage[-1].modus if tage else 'noch nicht gelaufen'}")
    print(f"Startfreigabe: {f'Messung ergab {freigabe.value}' if freigabe else 'fehlt'}")
    if p is None:
        print("Periode: noch nicht gestartet")
    else:
        verlaengert = " (verlängert)" if p.verlaengert else ""
        print(f"Periode: {p.start} bis {p.ende}{verlaengert}")
        print(verkauft)
    print(f"Gelaufene Tage: {sum(ist_handelstag(t.tag) for t in tage)}")
    print("Entscheidungen:")
    for grund, anzahl in gruende.items():
        print(f"  {grund or 'Kauf'}: {anzahl}")
    print("Schattentrades:")
    for stand in ("offen", "bewertet", "ohne_kurs"):
        print(f"  {stand}: {staende[stand]}")
    if paper:
        print("Paper-Orders:")
        print(f"  Käufe: {orders[Side.BUY]}")
        print(f"  Verkäufe: {orders[Side.SELL]}")
        print(f"  Offene Positionen: {sum(t.offen for t in paper)}")
        ausgebucht = [t.ticker for t in paper if t.ausgebucht_at is not None]
        if ausgebucht:
            print(f"  Ausgebucht: {len(ausgebucht)} ({', '.join(ausgebucht)})")
        print("Kein Paper-Trade:")
        for grund, anzahl in Counter(t.ohne_order for t in paper if t.ohne_order).items():
            print(f"  {grund}: {anzahl}")
    print("Störungen:")
    for t in tage:
        for grund in t.stoerungen:
            print(f"  {t.tag} {grund}")
    print("Sperren:")
    for art, grund in sperren.items():
        print(f"  {art}: {grund}")


def _urteil(args: argparse.Namespace, clock: Uhr) -> None:
    with _buch(_vorhanden(args.db)) as conn:
        try:
            print(bericht(conn, tag(clock())))
        except (Gesperrt, ValueError) as err:  # ValueError: Der Kalender endet zu früh.
            _abbruch(str(err))


def _sperren(conn: sqlite3.Connection) -> dict[str, str]:
    """Grund je gesetzter Sperre."""
    gruende = {art: buch.sperre(conn, art) for art in ("halt", "abschaltung")}
    return {art: grund for art, grund in gruende.items() if grund is not None}


def _notverkauf(args: argparse.Namespace, clock: Uhr) -> None:
    ticker = args.ticker.strip().upper()
    db = _vorhanden(args.db)
    if not args.bestaetigen:
        _abbruch(
            f"Würde alle offenen Orders in {ticker} stornieren und den ganzen Bestand auf dem"
            " Paper-Konto sofort verkaufen. Ausführen mit --bestaetigen"
        )
    broker = _broker()
    fehler = None
    with _buch(db) as conn:
        try:
            print(PaperHandel(conn, broker, kurse=broker, pause=False).notverkauf(ticker, clock()))
        except NichtVerkauft as err:
            fehler = str(err)
        except BrokerError as err:
            fehler = f"Notverkauf nicht abgeschlossen: {err}"
        for art, grund in _sperren(conn).items():
            print(f"Sperre bleibt, {art}: {grund}")
    if fehler is not None:
        _abbruch(fehler)


def _ausbuchen(args: argparse.Namespace, clock: Uhr) -> None:
    ticker = args.ticker.strip().upper()
    db = _vorhanden(args.db)
    if not args.bestaetigen:
        with _buch(db) as conn:
            offen = sum(t.offen and t.ticker == ticker for t in papertrades(conn))
        _abbruch(
            f"Würde {offen} offene Papertrades in {ticker} ohne Erlös ausbuchen, falls Alpaca den"
            " Bestand nicht mehr hält und keine Order offen ist. Es geht keine Order hinaus."
            " Rückgängig machen lässt es sich nicht. Ausführen mit --bestaetigen"
        )
    broker = _broker()
    fehler = None
    with _buch(db) as conn:
        try:
            print(PaperHandel(conn, broker, kurse=broker, pause=False).ausbuchen(ticker, clock()))
        except NichtAusgebucht as err:
            fehler = str(err)
        except BrokerError as err:
            fehler = f"Nichts ausgebucht: {err}"
        for art, grund in _sperren(conn).items():
            print(f"Sperre bleibt, {art}: {grund}")
    if fehler is not None:
        _abbruch(fehler)


def _freigeben(args: argparse.Namespace, clock: Uhr) -> None:
    with _buch(_vorhanden(args.db)) as conn:
        sperren = _sperren(conn)
        text = ", ".join(f"{art} ({grund})" for art, grund in sperren.items()) or "keine Sperre"
        if not args.bestaetigen:
            zaehlung = "ab dann neu" if "abschaltung" in sperren else "weiter"
            _abbruch(
                f"Würde aufheben: {text}. Der Verlust bis zur Abschaltung zählt {zaehlung}."
                " Ausführen mit --bestaetigen"
            )
        if not sperren:
            print("Keine Sperre gesetzt, nichts geändert")
            return
        buch.freigeben(conn, clock())
        print(f"Aufgehoben: {text}")


def main(argv: list[str] | None = None, *, clock: Uhr = lambda: datetime.now(UTC)) -> None:
    parser = argparse.ArgumentParser(prog="python -m finance_ai.daytrader")
    sub = parser.add_subparsers(dest="command", required=True)
    p_start = sub.add_parser(
        "startfreigabe", help="Gewerteten Start nach dem Urteil der Latenz-Messung freigeben"
    )
    p_start.add_argument("--urteil", required=True, choices=[v.value for v in Verdict],
                         help="endgültiges Urteil der Latenz-Messung")
    p_start.set_defaults(handler=_startfreigabe)
    p_lauf = sub.add_parser("lauf", help="Neue Sichtungen entscheiden (Strg+C beendet)")
    p_lauf.add_argument("--modus", choices=("schatten", "paper"), default="schatten")
    p_lauf.add_argument("--bis", type=uhrzeit.fromisoformat, default=None,
                        help="Uhrzeit in New York (z. B. 16:05), zu der der Lauf selbst endet")
    p_lauf.add_argument("--probe", action="store_true",
                        help="Probelauf ohne Periode; braucht --db und --latenz-db")
    p_lauf.add_argument("--db", type=Path, default=None, help=f"Standard: {DEFAULT_DB}")
    p_lauf.add_argument("--latenz-db", type=Path, default=None,
                        help=f"nur gelesen, Standard: {DEFAULT_LATENZ_DB}")
    p_lauf.set_defaults(handler=_lauf)
    p_bewerten = sub.add_parser("bewerten", help="Offene Schattentrades bewerten")
    p_bewerten.add_argument("--tag", type=date.fromisoformat, default=None,
                            help="nur dieser Tag; Standard: alle offenen bis heute")
    p_bewerten.add_argument("--db", type=Path, default=DEFAULT_DB)
    p_bewerten.set_defaults(handler=_bewerten)
    p_status = sub.add_parser("status", help="Zahlen zum Betrieb, ohne Erträge")
    p_status.add_argument("--db", type=Path, default=DEFAULT_DB)
    p_status.set_defaults(handler=_status)
    p_urteil = sub.add_parser("urteil", help="Bericht mit Urteil, erst nach dem Ende der Periode")
    p_urteil.add_argument("--db", type=Path, default=DEFAULT_DB)
    p_urteil.set_defaults(handler=_urteil)
    p_notverkauf = sub.add_parser("notverkauf", help="Bestand eines Tickers sofort verkaufen")
    p_notverkauf.add_argument("--ticker", required=True)
    p_notverkauf.set_defaults(handler=_notverkauf)
    p_ausbuchen = sub.add_parser(
        "ausbuchen", help="Trades schließen, deren Bestand bei Alpaca fehlt"
    )
    p_ausbuchen.add_argument("--ticker", required=True)
    p_ausbuchen.set_defaults(handler=_ausbuchen)
    p_freigeben = sub.add_parser("freigeben", help="Halt und Abschaltung aufheben")
    p_freigeben.set_defaults(handler=_freigeben)
    for p in (p_start, p_notverkauf, p_ausbuchen, p_freigeben):
        p.add_argument("--bestaetigen", action="store_true", help="ohne: nur anzeigen")
        p.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args.handler(args, clock)


if __name__ == "__main__":
    main()
