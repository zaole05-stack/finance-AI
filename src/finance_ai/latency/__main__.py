"""Kommandozeile der Latenz-Messung.

    python -m finance_ai.latency poll   [--interval 1.0] [--db data/latency.sqlite]
    python -m finance_ai.latency prices [--day YYYY-MM-DD] [--db data/latency.sqlite]
    python -m finance_ai.latency report [--db data/latency.sqlite] [--out docs/LATENZ-MESSUNG.md]
"""

from __future__ import annotations

import argparse
import logging
from datetime import UTC, date, datetime
from pathlib import Path

DEFAULT_DB = Path("data/latency.sqlite")


def _poll(args: argparse.Namespace) -> None:
    from finance_ai.config import sec_user_agent
    from finance_ai.data.sec_edgar import EdgarClient
    from finance_ai.latency.poll import clock_offset, run
    from finance_ai.latency.sightings import connect

    user_agent = sec_user_agent()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(args.db)
    try:
        run(
            EdgarClient(user_agent),
            conn,
            args.interval,
            clock=lambda: datetime.now(UTC),
            stop=lambda: False,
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


def _report(args: argparse.Namespace) -> None:
    from finance_ai.latency.analysis import render_report
    from finance_ai.latency.sightings import connect

    conn = connect(args.db)
    try:
        text = render_report(conn)
    finally:
        conn.close()
    args.out.write_text(text, encoding="utf-8")
    print(f"Bericht geschrieben: {args.out}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m finance_ai.latency")
    sub = parser.add_subparsers(dest="command", required=True)
    poll = sub.add_parser("poll", help="Atom-Feed der SEC abfragen (Strg+C beendet)")
    poll.add_argument("--interval", type=float, default=1.0, help="Sekunden zwischen Abrufen")
    poll.add_argument("--db", type=Path, default=DEFAULT_DB)
    poll.set_defaults(handler=_poll)
    prices = sub.add_parser("prices", help="Minutenkurse für die Sichtungen eines Tages laden")
    prices.add_argument("--day", type=date.fromisoformat, default=None, help="Standard: heute (ET)")
    prices.add_argument("--db", type=Path, default=DEFAULT_DB)
    prices.set_defaults(handler=_prices)
    report = sub.add_parser("report", help="Bericht mit vorab festgelegtem Urteil schreiben")
    report.add_argument("--db", type=Path, default=DEFAULT_DB)
    report.add_argument("--out", type=Path, default=Path("docs/LATENZ-MESSUNG.md"))
    report.set_defaults(handler=_report)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args.handler(args)


if __name__ == "__main__":
    main()
