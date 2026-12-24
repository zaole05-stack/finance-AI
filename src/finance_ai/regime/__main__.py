"""Regime-Check von Hand: `python -m finance_ai.regime check [--at ISO-ZEIT]`.

Lädt IWM und ^VIX von Yahoo und, mit `FRED_API_KEY`, die Makroreihen. Ein
Fehler beim Laden kostet eine Zeile Ausgabe, gerechnet wird mit dem, was da ist.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from finance_ai.betrieb import DEFAULT_DB
from finance_ai.config import MissingSetting, fred_api_key
from finance_ai.core import storage
from finance_ai.data.fred import FredError, MacroStore, fetch_alfred
from finance_ai.paper_trading.daily_prices import DailyPriceStore, fetch_yahoo_daily
from finance_ai.regime.check import bars_aus_cache, briefing_zeile, run_check
from finance_ai.regime.indicators import RegimeRules

MACRO_CACHE = Path("data") / "macro.sqlite"
PRICE_CACHE = Path("data") / "regime_prices.sqlite"
# Ältere Stände im Zwischenspeicher werden neu geladen.
PRICE_REFRESH = timedelta(hours=1)
MACRO_REFRESH = timedelta(hours=12)
# UNRATE lädt der Speicher zusammen mit SAHMREALTIME.
MACRO_SERIES = ("T10Y3M", "BAA10Y", "CPIAUCNS", "SAHMREALTIME")


def _zeitpunkt(text: str) -> datetime:
    try:
        at = datetime.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"ISO-Zeit erwartet, nicht {text!r}") from None
    if at.utcoffset() is None:
        raise argparse.ArgumentTypeError(
            f"Zeitzone fehlt, z. B. 2026-12-20T12:00:00-05:00, nicht {text!r}"
        )
    return at


def _prices(store: DailyPriceStore) -> None:
    rules = RegimeRules()
    for ticker in (rules.benchmark, rules.vix):
        try:
            store.ensure(ticker, refresh_after=PRICE_REFRESH)
        except Exception as error:  # noqa: BLE001  yfinance wirft sehr verschiedene Ausnahmen
            print(f"Kurse {ticker}: {error}. Weiter mit dem Zwischenspeicher.")


def _macro() -> MacroStore | None:
    """Der geladene Makrospeicher, sonst None mit einer Zeile Begründung."""
    try:
        fred_api_key()
    except MissingSetting:
        print("Lauf ohne FRED_API_KEY: keine Makrodaten.")
        return None
    macro = MacroStore(MACRO_CACHE, fetch_alfred)
    try:
        for series in MACRO_SERIES:
            macro.ensure(series, refresh_after=MACRO_REFRESH)
    except FredError as error:
        macro.close()
        print(f"{error}. Weiter ohne Makrodaten.")
        return None
    return macro


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m finance_ai.regime")
    parser.add_argument("--db", help="Datenbank, sonst FINANCE_AI_DB oder data/finance_ai.sqlite")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="Marktlage einordnen und speichern")
    check.add_argument("--at", type=_zeitpunkt,
                       help="Wissensstand, ISO mit Zeitzone (sonst: jetzt)")
    args = parser.parse_args(argv)

    # Umgeleitete Ausgabe unter Windows (cp1252) kennt „−“ und „≥“ nicht.
    try:
        "−≥".encode(sys.stdout.encoding or "ascii")
    except UnicodeEncodeError:
        sys.stdout.reconfigure(encoding="utf-8")

    db = Path(args.db or os.environ.get("FINANCE_AI_DB", DEFAULT_DB))
    backups = os.environ.get("FINANCE_AI_BACKUP_DIR") or db.parent / "backups"
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = storage.connect(db, backup_dir=backups)
    try:
        with DailyPriceStore(PRICE_CACHE, fetch_yahoo_daily) as prices:
            _prices(prices)
            macro = _macro()
            try:
                snapshot = run_check(
                    conn, args.at or datetime.now(UTC), bars_aus_cache(prices), macro
                )
            finally:
                if macro:
                    macro.close()
        print(briefing_zeile(snapshot))
        if snapshot.basisraten:
            # Abgeleitete Basisraten erscheinen nur mit Zitat (Plan, A.8).
            zitate = dict.fromkeys(r.quelle for r in snapshot.basisraten)
            print(f"Basisraten: {'; '.join(zitate)}")
        if snapshot.quellen:
            print(f"Quellen: {'; '.join(snapshot.quellen)}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
