"""Kommandozeile der Latenz-Messung.

    python -m finance_ai.latency poll   [--interval 1.0] [--workers 2] [--timeout 2.0] [--until 16:05] [--db ...]
    python -m finance_ai.latency history --from 2023q1 --to 2026q3 [--db ...]
    python -m finance_ai.latency prices [--day YYYY-MM-DD] [--db data/latency.sqlite]
    python -m finance_ai.latency owners [--db data/latency.sqlite]
    python -m finance_ai.latency report [--verlaengert] [--db data/latency.sqlite] [--out docs/LATENZ-MESSUNG.md]
"""

from __future__ import annotations

import argparse
import csv
import http.client
import logging
import zipfile
from datetime import UTC, date, datetime, time
from typing import Callable
from pathlib import Path

DEFAULT_DB = Path("data/latency.sqlite")
SEC_MAX_RATE = 10.0  # Abrufe pro Sekunde, Vorgabe der SEC
FILING_INTERVAL = 0.2  # .txt-Abrufe: höchstens 5 pro Sekunde
OWNER_INTERVAL = 0.5  # Eigentümer nachladen: höchstens 2 pro Sekunde
# Poller-Grenze: neben owners (2/s) bleibt 1/s Reserve für Uhrprüfung und history.
MAX_POLL_RATE = SEC_MAX_RATE - 1 / OWNER_INTERVAL - 1


def poll_rate(workers: int, interval: float) -> float:
    """Abrufe pro Sekunde des Pollers: Feed plus .txt-Abrufe."""
    return workers / interval + 1 / FILING_INTERVAL


def stop_at(until: time | None, clock: Callable[[], datetime]) -> Callable[[], bool]:
    """Stopp-Bedingung für `poll --until`: wahr ab dieser Uhrzeit in ET. Ohne Zeit nie."""
    if until is None:
        return lambda: False
    from finance_ai.data.sec_edgar import EASTERN

    return lambda: clock().astimezone(EASTERN).time() >= until


def _poll(args: argparse.Namespace) -> None:
    from finance_ai.config import sec_user_agent
    from finance_ai.latency.keepalive import KeepAliveClient
    from finance_ai.latency.poll import clock_offset, run
    from finance_ai.latency.sightings import connect

    user_agent = sec_user_agent()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(args.db)
    try:
        run(
            conn,
            [KeepAliveClient(user_agent, timeout=args.timeout, min_interval=0)
             for _ in range(args.workers)],
            KeepAliveClient(user_agent, timeout=10.0, min_interval=FILING_INTERVAL, retries=1),
            args.interval,
            clock=lambda: datetime.now(UTC),
            stop=stop_at(args.until, lambda: datetime.now(UTC)),
            measure_offset=lambda: clock_offset(user_agent),
        )
    except KeyboardInterrupt:
        logging.getLogger(__name__).info("Beendet")
    finally:
        conn.close()


def _prices(args: argparse.Namespace) -> None:
    from finance_ai.data.sec_edgar import EASTERN
    from finance_ai.latency.minute_prices import download_day
    from finance_ai.latency.sightings import connect

    day = args.day or datetime.now(EASTERN).date()
    conn = connect(args.db)
    try:
        result = download_day(conn, day)
    finally:
        conn.close()
    for ticker, outcome in result.items():
        print(f"{ticker:8} {outcome}")
    print(f"{len(result)} Ticker für {day}")


def _history(args: argparse.Namespace) -> None:
    from finance_ai import config
    from finance_ai.latency import insider_history as history
    from finance_ai.latency.sightings import connect

    user_agent = config.sec_user_agent()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(args.db)
    try:
        wanted = history.quarters(args.first, args.last)
        done = history.loaded_quarters(conn)
        for quarter in wanted:
            if quarter in done:
                continue
            try:
                trades = history.parse_form345(history.download_quarter(quarter, user_agent))
            except (OSError, ValueError, KeyError, zipfile.BadZipFile, http.client.HTTPException,
                    csv.Error) as err:  # fehlendes oder kaputtes Quartal bricht die anderen nicht ab
                print(f"{quarter}  Fehler: {err}")
                continue
            print(f"{quarter}  {len(trades)} Trades, {history.save_quarter(conn, quarter, trades)} neu")
    finally:
        conn.close()


def _owners(args: argparse.Namespace) -> None:
    from finance_ai import config
    from finance_ai.latency import keepalive, owners
    from finance_ai.latency.sightings import connect

    # Höchstens 2 Abrufe/s: Mit dem Poller (höchstens MAX_POLL_RATE = 7/s) bleiben 1/s Reserve unter 10/s.
    client = keepalive.KeepAliveClient(config.sec_user_agent(), timeout=10.0,
                                       min_interval=OWNER_INTERVAL, retries=1)
    conn = connect(args.db)
    try:
        result = owners.backfill_owners(conn, client)
    finally:
        client.close()
        conn.close()
    for accession, outcome in result.items():
        print(f"{accession}  {outcome}")
    print(f"{len(result)} Meldungen abgefragt")


def today_et() -> date:
    from finance_ai.data.sec_edgar import EASTERN

    return datetime.now(EASTERN).date()


def _report(args: argparse.Namespace) -> None:
    from finance_ai.latency.analysis import EXTENDED_END, MEASURE_END, MEASURE_START, render_report
    from finance_ai.latency.sightings import connect

    end = EXTENDED_END if args.verlaengert else MEASURE_END
    if today_et() <= end:  # kein früher Blick (Nachtrag vom 13.12.2026)
        raise SystemExit(f"Die Messung läuft bis {end}. report erst ab dem Tag danach.")
    conn = connect(args.db)
    try:
        text = render_report(conn, start=MEASURE_START, end=end)
    finally:
        conn.close()
    args.out.write_text(text, encoding="utf-8")
    print(f"Bericht geschrieben: {args.out}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m finance_ai.latency")
    sub = parser.add_subparsers(dest="command", required=True)
    poll = sub.add_parser("poll", help="Atom-Feed der SEC abfragen (Strg+C beendet)")
    poll.add_argument("--interval", type=float, default=1.0,
                      help="Sekunden zwischen zwei Abrufen eines Threads")
    poll.add_argument("--workers", type=int, default=2,
                      help="Feed-Threads, gegeneinander versetzt (2 → alle 0,5 s ein Abruf)")
    poll.add_argument("--timeout", type=float, default=2.0, help="Abbruch hängender Feed-Abrufe (s)")
    poll.add_argument("--until", type=time.fromisoformat, default=None,
                      help="Uhrzeit in ET (z. B. 16:05), zu der der Poller selbst endet")
    poll.add_argument("--db", type=Path, default=DEFAULT_DB)
    poll.set_defaults(handler=_poll)
    prices = sub.add_parser("prices", help="Minutenkurse für die Sichtungen eines Tages laden")
    prices.add_argument("--day", type=date.fromisoformat, default=None, help="Standard: heute (ET)")
    prices.add_argument("--db", type=Path, default=DEFAULT_DB)
    prices.set_defaults(handler=_prices)
    history = sub.add_parser("history", help="Insider-Vorgeschichte aus den SEC-Quartalsdatensätzen laden")
    history.add_argument("--from", dest="first", required=True, help="erstes Quartal, z. B. 2023q1")
    history.add_argument("--to", dest="last", required=True, help="letztes Quartal, z. B. 2026q3")
    history.add_argument("--db", type=Path, default=DEFAULT_DB)
    history.set_defaults(handler=_history)
    owners = sub.add_parser("owners", help="Insider-CIKs der Käufe nachladen (nach Börsenschluss)")
    owners.add_argument("--db", type=Path, default=DEFAULT_DB)
    owners.set_defaults(handler=_owners)
    report = sub.add_parser("report", help="Bericht mit vorab festgelegtem Urteil schreiben")
    report.add_argument("--verlaengert", action="store_true",
                        help="Zeitraum bis zum 40. Handelstag (nur nach dem Urteil OFFEN)")
    report.add_argument("--db", type=Path, default=DEFAULT_DB)
    report.add_argument("--out", type=Path, default=Path("docs/LATENZ-MESSUNG.md"))
    report.set_defaults(handler=_report)
    args = parser.parse_args(argv)
    if args.command == "poll" and (
        args.workers < 1 or args.interval <= 0
        or poll_rate(args.workers, args.interval) > MAX_POLL_RATE
    ):
        parser.error("zu viele Abrufe pro Sekunde für die SEC (Poller höchstens 7/s: 10/s minus 2/s owners minus 1/s Reserve)")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args.handler(args)


if __name__ == "__main__":
    main()
