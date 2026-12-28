"""Kommandozeile des Daytraders.

    python -m finance_ai.daytrader lauf     [--modus schatten|paper] [--bis 16:05] [--probe] [--db ...] [--latenz-db ...]
    python -m finance_ai.daytrader bewerten [--tag JJJJ-MM-TT] [--db data/daytrader.sqlite]
    python -m finance_ai.daytrader status   [--db data/daytrader.sqlite]
    python -m finance_ai.daytrader urteil   [--db data/daytrader.sqlite]

`bewerten` ohne `--tag` holt alle Tage mit offenen Schattentrades bis heute nach.
`status` zeigt nur Zahlen. Erträge gibt es erst mit `urteil` nach dem Ende der Periode.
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
from finance_ai.daytrader import buch
from finance_ai.daytrader.bewertung import bewerten
from finance_ai.daytrader.lauf import lauf
from finance_ai.daytrader.regeln import tag
from finance_ai.daytrader.urteil import (
    FRUEHESTER_START,
    Gesperrt,
    bericht,
    periode,
    periode_starten,
)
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


def _lauf(args: argparse.Namespace, clock: Uhr) -> None:
    if args.modus == "paper":
        _abbruch("--modus paper gibt es noch nicht, bisher nur --modus schatten")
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

    with _buch(db) as conn:
        if not args.probe and periode(conn) is None:
            try:
                periode_starten(conn, heute)
            except ValueError as err:  # Tag ohne Handel oder Kalender zu kurz
                _abbruch(f"Periode nicht gestartet: {err}")
        try:
            lauf(
                conn,
                latenz_db,
                modus=args.modus,
                handel=None,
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
        tage = buch.tage(conn)
        gruende = buch.entscheidungen_je_grund(conn)
        staende = Counter(t.stand for t in buch.schattentrades(conn))
        sperren = {art: buch.sperre(conn, art) for art in ("halt", "abschaltung")}

    print(f"Modus: {tage[-1].modus if tage else 'noch nicht gelaufen'}")
    if p is None:
        print("Periode: noch nicht gestartet")
    else:
        verlaengert = " (verlängert)" if p.verlaengert else ""
        print(f"Periode: {p.start} bis {p.ende}{verlaengert}")
    print(f"Gelaufene Tage: {sum(ist_handelstag(t.tag) for t in tage)}")
    print("Entscheidungen:")
    for grund, anzahl in gruende.items():
        print(f"  {grund or 'Kauf'}: {anzahl}")
    print("Schattentrades:")
    for stand in ("offen", "bewertet", "ohne_kurs"):
        print(f"  {stand}: {staende[stand]}")
    print("Störungen:")
    for t in tage:
        for grund in t.stoerungen:
            print(f"  {t.tag} {grund}")
    print("Sperren:")
    for art, grund in sperren.items():
        if grund is not None:
            print(f"  {art}: {grund}")


def _urteil(args: argparse.Namespace, clock: Uhr) -> None:
    with _buch(_vorhanden(args.db)) as conn:
        try:
            print(bericht(conn, tag(clock())))
        except (Gesperrt, ValueError) as err:  # ValueError: Der Kalender endet zu früh.
            _abbruch(str(err))


def main(argv: list[str] | None = None, *, clock: Uhr = lambda: datetime.now(UTC)) -> None:
    parser = argparse.ArgumentParser(prog="python -m finance_ai.daytrader")
    sub = parser.add_subparsers(dest="command", required=True)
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
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args.handler(args, clock)


if __name__ == "__main__":
    main()
