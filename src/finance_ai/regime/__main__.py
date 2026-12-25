"""Regime-Check von Hand: `python -m finance_ai.regime check [--at ISO-ZEIT]`.

Lädt IWM und ^VIX von Yahoo und, mit `FRED_API_KEY`, die Makroreihen, wie der
Schritt im Lauf (`check.check_im_lauf`). Die Zwischenspeicher liegen neben der
Datenbank. Ein Fehler beim Laden kostet eine Zeile Ausgabe, gerechnet wird mit
dem, was da ist. Mit `--at` gilt der Snapshot als Rückblick (`historisch`) und
zählt nicht zu den Beobachtungen des Laufs.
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
from finance_ai.data.fred import fetch_alfred
from finance_ai.paper_trading.daily_prices import fetch_yahoo_daily
from finance_ai.regime.check import AbrufError, briefing_zeile, check_im_lauf, zitat_zeile

# Ältere Stände im Zwischenspeicher werden neu geladen.
PRICE_REFRESH = timedelta(hours=1)
MACRO_REFRESH = timedelta(hours=12)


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
        try:
            fred_api_key()
        except MissingSetting:
            print("Lauf ohne FRED_API_KEY: keine Makrodaten.")
        check_jetzt = check_im_lauf(
            db.parent, fetch_yahoo_daily, fetch_alfred,
            preise_neu_nach=PRICE_REFRESH, makro_neu_nach=MACRO_REFRESH,
        )
        try:
            # Mit `--at` ein Rückblick: getrennt von den Beobachtungen des Laufs.
            snapshot = check_jetzt(
                conn, args.at or datetime.now(UTC), historisch=args.at is not None
            )
        except AbrufError as error:
            print(f"{error}. Weiter mit dem Zwischenspeicher.")
            snapshot = error.snapshot
        print(briefing_zeile(snapshot))
        if snapshot.basisraten:
            # Abgeleitete Basisraten erscheinen nur mit Zitat (Plan, A.8).
            zitate = dict.fromkeys(r.quelle for r in snapshot.basisraten)
            print(f"Basisraten: {'; '.join(zitate)}")
            print(zitat_zeile())
        if snapshot.quellen:
            print(f"Quellen: {'; '.join(snapshot.quellen)}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
