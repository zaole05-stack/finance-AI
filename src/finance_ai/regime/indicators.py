"""Ordnet die Marktlage aus Werten ein, die zum Zeitpunkt `at` bekannt waren.

Größen, Schwellen und Vorrang stehen in den Abschnitten A.2 bis A.4 von
docs/plans/2026-12-24-regime-check.md und sind eingefroren. Die Einordnung
beobachtet nur und wirkt auf keine Order. IWM-Trend und VIX sind Kontext und
klassifizieren nicht. Dieses Modul greift nicht aufs Netz zu: Es liest, was
`MacroStore.ensure` und `DailyPriceStore.ensure` vorher geladen haben.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from types import MappingProxyType

from finance_ai.data.fred import MacroStore, Observation
from finance_ai.data.sec_edgar import EASTERN
from finance_ai.paper_trading.daily_prices import CLOSE_TIME, DailyBar, yahoo_symbol
from finance_ai.regime.basisraten import ZUORDNUNG, Basisrate, lade_basisraten

# Genug für m, m-12 und m-24, auch wenn einzelne Monate fehlen.
CPI_MONATE = 30


class Regime(StrEnum):
    REZESSIONSRISIKO = "rezessionsrisiko"
    INFLATION = "inflation"
    STRAFFUNG = "straffung"
    NORMAL = "normal"
    UNBEKANNT = "unbekannt"


# Ab wann der Tagesbalken von Tag d als Schluss gilt (A.2). ^VIX wird bis
# 16:15 ET berechnet (Cboe, VIX-Methodik, Abschnitt 4), Nachtrag A.11.
SCHLUSSZEIT = {"^VIX": time(16, 15)}


def schluss(ticker: str, tag: date) -> datetime:
    """Zeitpunkt, ab dem der Balken von `tag` für `ticker` ein Schlusskurs ist."""
    zeit = SCHLUSSZEIT.get(yahoo_symbol(ticker), CLOSE_TIME)
    return datetime.combine(tag, zeit, tzinfo=EASTERN)


@dataclass(frozen=True, slots=True)
class RegimeRules:
    sahm: Decimal = Decimal("0.50")
    kredit_pp: Decimal = Decimal("0.50")
    kredit_tage: int = 63
    cpi: Decimal = Decimal("0.05")
    kurve_tage: int = 20
    trend_tage: int = 200
    max_alter_monat: int = 100
    max_alter_tag: int = 10
    benchmark: str = "IWM"
    vix: str = "^VIX"


BarLookup = Callable[[str], Sequence[DailyBar]]


@dataclass(frozen=True, slots=True)
class RegimeSnapshot:
    at: datetime
    regime: Regime
    gruende: tuple[str, ...]  # je erfüllter Bedingung ein Satz
    werte: Mapping[str, Decimal | None]
    verstaerker_aktiv: int
    verstaerker_messbar: int
    basisraten: tuple[Basisrate, ...]
    quellen: tuple[str, ...]  # je vorhandenem Wert Quelle und Datenstand


def format_de(value: Decimal, places: int) -> str:
    """Deutsche Schreibweise: Dezimalkomma, Minuszeichen U+2212."""
    rounded = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return f"{rounded:f}".replace(".", ",").replace("-", "−")


def compute_regime(
    at: datetime,
    bars: BarLookup | None,
    macro: MacroStore | None,
    rules: RegimeRules = RegimeRules(),
    raten: Sequence[Basisrate] | None = None,
) -> RegimeSnapshot:
    """Einordnung mit dem Wissensstand von `at`. Fehlende Werte bleiben `None`."""
    if at.utcoffset() is None:
        raise ValueError("`at` braucht eine Zeitzone")
    heute = at.astimezone(EASTERN).date()
    quellen: list[str] = []

    def frisch(tag: date, max_alter: int) -> bool:
        return (heute - tag).days <= max_alter

    def makro(serie: str, n: int, max_alter: int) -> list[Observation]:
        """Die letzten `n` bekannten Werte; leer, wenn der jüngste veraltet ist."""
        werte = macro.history(serie, at, n) if macro is not None else []
        return werte if werte and frisch(werte[-1].day, max_alter) else []

    def quelle(anbieter: str, reihe: str, tag: date) -> None:
        quellen.append(f"{anbieter} {reihe} bis {tag.isoformat()}")

    sahm = kredit = cpi_jahr = kurve = None
    cpi_steigend = False

    werte = makro("SAHMREALTIME", 1, rules.max_alter_monat)
    if werte:
        sahm = werte[-1].value
        quelle("FRED", "SAHMREALTIME", werte[-1].day)

    werte = makro("BAA10Y", rules.kredit_tage + 1, rules.max_alter_tag)
    if len(werte) == rules.kredit_tage + 1:
        kredit = werte[-1].value - werte[0].value
        quelle("FRED", "BAA10Y", werte[-1].day)

    werte = makro("CPIAUCNS", CPI_MONATE, rules.max_alter_monat)
    if werte:
        monat = werte[-1].day
        index = {o.day: o.value for o in werte}
        vorjahr = index.get(monat.replace(year=monat.year - 1))
        zwei_jahre = index.get(monat.replace(year=monat.year - 2))
        if vorjahr is not None and zwei_jahre is not None:
            cpi_jahr = werte[-1].value / vorjahr - 1
            cpi_steigend = cpi_jahr > vorjahr / zwei_jahre - 1
            quelle("FRED", "CPIAUCNS", monat)

    werte = makro("T10Y3M", rules.kurve_tage, rules.max_alter_tag)
    if len(werte) == rules.kurve_tage:
        kurve = sum(o.value for o in werte) / rules.kurve_tage
        quelle("FRED", "T10Y3M", werte[-1].day)

    def sichtbar(ticker: str) -> list[DailyBar]:
        """Balken, deren Schluss zu `at` vorlag; leer, wenn der jüngste veraltet ist."""
        alle = bars(ticker) if bars else []
        bekannt = [b for b in alle if schluss(ticker, b.day) <= at]
        return bekannt if bekannt and frisch(bekannt[-1].day, rules.max_alter_tag) else []

    iwm_trend = vix = None
    balken = sichtbar(rules.benchmark)
    if len(balken) >= rules.trend_tage:
        # Heute geladene `adj_close` taugen auch für einen Rückblick: Spätere
        # Dividenden und Splits skalieren alle Balken bis `at` gleich und kürzen
        # sich im Quotienten (test_spaetere_dividende_aendert_iwm_trend_nicht).
        schnitt = sum(b.adj_close for b in balken[-rules.trend_tage:]) / rules.trend_tage
        iwm_trend = balken[-1].adj_close / schnitt - 1
        quelle("Yahoo", rules.benchmark, balken[-1].day)
    balken = sichtbar(rules.vix)
    if balken:
        vix = balken[-1].close
        quelle("Yahoo", rules.vix, balken[-1].day)

    gruende: list[str] = []
    r1 = sahm is not None and sahm >= rules.sahm
    if r1:
        gruende.append(f"Sahm {format_de(sahm, 2)} ≥ {format_de(rules.sahm, 2)}")
    r2 = kredit is not None and kredit >= rules.kredit_pp
    if r2:
        gruende.append(
            f"Baa-Spread +{format_de(kredit, 2)} pp in {rules.kredit_tage} Tagen "
            f"≥ {format_de(rules.kredit_pp, 2)}"
        )
    inflation = cpi_jahr is not None and cpi_jahr >= rules.cpi and cpi_steigend
    if inflation:
        gruende.append(
            f"Inflation {format_de(cpi_jahr * 100, 1)} % ≥ "
            f"{format_de(rules.cpi * 100, 1)} %, steigend"
        )
    straffung = kurve is not None and kurve < 0
    if straffung:
        gruende.append(f"Kurve {rules.kurve_tage} Tage {format_de(kurve, 2)} pp < 0")

    if r1 or r2:
        regime = Regime.REZESSIONSRISIKO
    elif inflation:
        regime = Regime.INFLATION
    elif straffung:
        regime = Regime.STRAFFUNG
    elif None in (sahm, kredit, cpi_jahr, kurve):
        regime = Regime.UNBEKANNT
    else:
        regime = Regime.NORMAL

    nach_klasse = {r.klasse: r for r in (lade_basisraten() if raten is None else raten)}
    return RegimeSnapshot(
        at=at,
        regime=regime,
        gruende=tuple(gruende),
        werte=MappingProxyType({
            "sahm": sahm, "kredit_63": kredit, "cpi_jahr": cpi_jahr,
            "kurve_20": kurve, "iwm_trend": iwm_trend, "vix": vix,
        }),
        verstaerker_aktiv=int(r1 or r2) + int(inflation),
        verstaerker_messbar=2,
        basisraten=tuple(
            nach_klasse[k] for k in ZUORDNUNG.get(regime.value, ()) if k in nach_klasse
        ),
        quellen=tuple(quellen),
    )
