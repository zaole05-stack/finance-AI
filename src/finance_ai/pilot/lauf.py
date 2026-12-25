"""Anbindung an den stündlichen Lauf (`betrieb lauf`)."""

from __future__ import annotations

import logging
import sqlite3
import sys
from datetime import datetime

from finance_ai.core.testrun import TestRun
from finance_ai.meldungen import geld, kanaele_aus_env, zustellen
from finance_ai.paper_trading.prices import PriceSource
from finance_ai.pilot import konto as konten
from finance_ai.pilot import tagesmail
from finance_ai.pilot.adapter import broker_fuer, verbunden
from finance_ai.pilot.konto import PilotKonto
from finance_ai.pilot.schritt import pilot_step

logger = logging.getLogger(__name__)


def nach_dem_lauf(
    conn: sqlite3.Connection, run: TestRun, prices: PriceSource, now: datetime
) -> str | None:
    """Handelt und meldet für das Konto des Testlaufs. None, wenn er keines hat.

    Wirft nicht: Ein Fehler hier darf den Lauf und sein Lebenszeichen nicht aufhalten.
    """
    try:
        konto = konten.fuer_testlauf(conn, run.id)
    except Exception as error:  # noqa: BLE001
        logger.exception("Pilot-Konto nicht lesbar")
        return f"Pilot: FEHLER {type(error).__name__}: {error}"
    if konto is None:
        return None
    zeile = f"Pilot {konto.account}"
    for teil in (_handeln, _tagesmail, _zustellen):
        try:
            zeile += teil(conn, run, konto, prices, now)
        except Exception as error:  # noqa: BLE001
            logger.exception("Pilot: %s gescheitert", teil.__name__)
            zeile += f" · FEHLER {type(error).__name__}: {error}"
    # Texte vom Broker können Zeichen enthalten, an denen `print` in eine Datei
    # scheitert. Dann bliebe das Lebenszeichen aus.
    encoding = sys.stdout.encoding or "utf-8"
    return zeile.encode(encoding, "replace").decode(encoding)


def _handeln(conn, run, konto: PilotKonto, prices, now) -> str:
    with verbunden(broker_fuer(konto)) as broker:
        ergebnis = pilot_step(conn, run, broker, konto, prices, now)
    wert = "unbekannt" if ergebnis.wert is None else geld(ergebnis.wert)
    teile = [f"Kontowert {wert}", f"{ergebnis.gesendet} Orders gesendet", *ergebnis.hinweise]
    teile += [f"FEHLER {f}" for f in ergebnis.fehler]
    return "".join(f" · {t}" for t in teile)


def _tagesmail(conn, run, konto: PilotKonto, prices, now) -> str:
    # Neu laden: Der Schritt eben kann das Konto angehalten haben.
    aktuell = konten.laden(conn, konto.account)
    return " · Tagesmail" if tagesmail.ablegen(conn, run, aktuell, prices, now) else ""


def _zustellen(conn, run, konto, prices, now) -> str:
    kanaele, hinweise = kanaele_aus_env()
    anzahl = zustellen(conn, kanaele, now)
    teile = [*hinweise, *([f"{anzahl} Meldungen zugestellt"] if anzahl else [])]
    return "".join(f" · {t}" for t in teile)
