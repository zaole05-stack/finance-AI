"""Historische Basisraten je Marktlage, mit Fallzahl und Belastbarkeit.

Die Zahlen sind in Abschnitt A.5 von docs/plans/2026-12-24-regime-check.md
festgelegt. `basisraten.csv` neben diesem Modul ist eine Kopie der Fixture
`tests/fixtures/regime/basisraten.csv`.
"""

from __future__ import annotations

import csv
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType

BASISRATEN_PFAD = Path(__file__).with_name("basisraten.csv")

# Zitat zu den abgeleiteten Basisraten (Plan, A.8). Die Spalte `quelle` der CSV
# nennt nur die Datei der Herleitung.
ZITAT = (
    "Robert J. Shiller (Yale), monatliche US-Börsendaten zu „Irrational Exuberance“; "
    "Jordà, Schularick, Taylor (2017), „Macrofinancial History and the New Business "
    "Cycle Facts“, NBER Macroeconomics Annual 31 (JST Macrohistory Database, "
    "Bankenkrisen); NBER Business Cycle Dates (Rezessionen)"
)

# Regime-Wert -> Klassen. "unbekannt" bekommt keine.
ZUORDNUNG: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "rezessionsrisiko": ("baer_mit_rezession", "baer_mit_bankenkrise"),
        "inflation": ("inflation_5_steigend",),
        "straffung": ("baer_ohne_rezession",),
        "normal": ("baer_ohne_rezession",),
    }
)


class Messung(StrEnum):
    MONAT_RTR = "monat_rtr"  # reale Gesamtrendite, Monatswerte
    TAG_KURS = "tag_kurs"


class Belastbarkeit(StrEnum):
    ROBUST = "robust"
    MITTEL = "mittel"
    ANEKDOTISCH = "anekdotisch"


@dataclass(frozen=True, slots=True)
class Basisrate:
    klasse: str
    n_episoden: int
    tiefe_median: Decimal | None
    erholung_median_monate: Decimal | None
    rendite_1j: Decimal | None
    rendite_10j: Decimal | None
    messung: Messung
    belastbarkeit: Belastbarkeit
    zeitraum: str
    quelle: str


def _zahl(text: str) -> Decimal | None:
    return None if text in ("", "–") else Decimal(text)


def _pruefe_belastbarkeit(rate: Basisrate) -> None:
    """Unter 5 Episoden nur `anekdotisch`, bei 5 bis 9 höchstens `mittel`."""
    zu_hoch = (rate.n_episoden < 5 and rate.belastbarkeit is not Belastbarkeit.ANEKDOTISCH) or (
        rate.n_episoden < 10 and rate.belastbarkeit is Belastbarkeit.ROBUST
    )
    if zu_hoch:
        raise ValueError(
            f"Basisrate {rate.klasse}: {rate.n_episoden} Episoden reichen nicht "
            f"für Belastbarkeit '{rate.belastbarkeit}'"
        )


def lade_basisraten(path: Path = BASISRATEN_PFAD) -> tuple[Basisrate, ...]:
    """Liest die Basisraten; `ValueError` bei verletzter Belastbarkeitsregel."""
    with path.open(encoding="utf-8", newline="") as datei:
        raten = tuple(
            Basisrate(
                klasse=zeile["klasse"],
                n_episoden=int(zeile["n_episoden"]),
                tiefe_median=_zahl(zeile["tiefe_median"]),
                erholung_median_monate=_zahl(zeile["erholung_median_monate"]),
                rendite_1j=_zahl(zeile["rendite_1j"]),
                rendite_10j=_zahl(zeile["rendite_10j"]),
                messung=Messung(zeile["messung"]),
                belastbarkeit=Belastbarkeit(zeile["belastbarkeit"]),
                zeitraum=zeile["zeitraum"],
                quelle=zeile["quelle"],
            )
            for zeile in csv.DictReader(datei)
        )
    for rate in raten:
        _pruefe_belastbarkeit(rate)
    return raten
