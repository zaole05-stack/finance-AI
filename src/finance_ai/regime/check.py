"""Regime-Check berechnen, speichern und als Briefing-Zeile ausgeben.

Die Snapshots stehen in der Tabelle `regime_snapshots` (Migration 13). Sie
beobachten nur: Keine Order und kein Fingerabdruck hängt daran.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType

from finance_ai.config import MissingSetting, fred_api_key
from finance_ai.core.storage import from_db_time, to_db_time
from finance_ai.data import fred
from finance_ai.data.fred import MacroStore
from finance_ai.paper_trading.daily_prices import (
    DailyBar,
    DailyPriceStore,
    fetch_yahoo_daily,
    yahoo_symbol,
)
from finance_ai.regime.basisraten import ZITAT, Basisrate, Messung, lade_basisraten
from finance_ai.regime.indicators import (
    BarLookup,
    Regime,
    RegimeRules,
    RegimeSnapshot,
    compute_regime,
    format_de,
    schluss,
)

PLAN = "2026-12-24-regime-check"
# Dateinamen der Zwischenspeicher, neben der Datenbank unter `data/`.
PRICE_CACHE_NAME = "regime_prices.sqlite"
MACRO_CACHE_NAME = "macro.sqlite"
# UNRATE lädt der Speicher zusammen mit SAHMREALTIME.
MACRO_SERIES = ("T10Y3M", "BAA10Y", "CPIAUCNS", "SAHMREALTIME")
# Ältere Stände lädt der Schritt im stündlichen Lauf neu.
RUN_REFRESH = timedelta(hours=12)

_KLASSEN = {
    "baer_mit_rezession": "Bären mit Rezession",
    "baer_ohne_rezession": "Bären ohne Rezession",
    "baer_mit_bankenkrise": "Bären mit Bankenkrise",
    "inflation_5_steigend": "Inflation ≥ 5 % und steigend",
}
_MESSUNG = {
    Messung.MONAT_RTR: "real mit Dividenden, Monatswerte",
    Messung.TAG_KURS: "Kurse ohne Dividenden, Tageswerte",
}
# Die vier Größen, ohne die `NORMAL` nicht feststeht (A.4).
_GROESSEN = {
    "sahm": "Sahm",
    "kredit_63": "Kreditsprung",
    "cpi_jahr": "Inflation",
    "kurve_20": "Kurve",
}


def bars_aus_cache(store: DailyPriceStore) -> BarLookup:
    """`store.bars`, ohne Balken, die vor ihrem Börsenschluss geladen wurden.

    Ein solcher Balken kann ein Zwischenstand aus dem laufenden Handel sein,
    sein `close` ist dann kein Schlusskurs.
    """

    def lookup(ticker: str) -> list[DailyBar]:
        # Nur lesend: Der Speicher gibt den Abrufzeitpunkt nicht selbst heraus.
        row = store._conn.execute(
            "SELECT fetched_at FROM fetched WHERE ticker = ?", (yahoo_symbol(ticker),)
        ).fetchone()
        if row is None:
            return []
        geladen = datetime.fromisoformat(row[0])
        return [
            b for b in store.bars(ticker)
            if geladen >= schluss(ticker, b.day)
        ]

    return lookup


def run_check(
    conn: sqlite3.Connection,
    at: datetime,
    bars: BarLookup | None,
    macro: MacroStore | None,
    *,
    historisch: bool = False,
) -> RegimeSnapshot:
    """Berechnet die Einordnung zum Zeitpunkt `at` und speichert sie (siehe `save_snapshot`)."""
    snapshot = compute_regime(at, bars, macro, raten=lade_basisraten())
    save_snapshot(conn, snapshot, historisch=historisch)
    return snapshot


class AbrufError(RuntimeError):
    """Kurse oder Makroreihen ließen sich nicht laden. Der Snapshot ist gespeichert."""

    def __init__(self, meldung: str, snapshot: RegimeSnapshot):
        super().__init__(meldung)
        self.snapshot = snapshot


def check_im_lauf(
    data_dir: Path,
    fetch_preise: Callable[[str], list[DailyBar]] | None = None,
    fetch_makro: fred.Fetcher | None = None,
    preise_neu_nach: timedelta = RUN_REFRESH,
    makro_neu_nach: timedelta = RUN_REFRESH,
) -> Callable[..., RegimeSnapshot]:
    """Der Regime-Schritt für `betrieb.run_once` und die CLI, Zwischenspeicher in `data_dir`.

    Erst der Aufruf öffnet die Speicher und lädt. Scheitert ein Abruf, wird mit
    dem Zwischenspeicher gerechnet und gespeichert, danach kommt `AbrufError`
    fürs Protokoll. Ohne `FRED_API_KEY` wird ohne Makrodaten gerechnet, das ist
    kein Fehler. `historisch=True` markiert einen Rückblick von Hand.
    """

    def check(conn: sqlite3.Connection, at: datetime, *, historisch: bool = False) -> RegimeSnapshot:
        fehler: list[str] = []
        rules = RegimeRules()
        with DailyPriceStore(data_dir / PRICE_CACHE_NAME, fetch_preise or fetch_yahoo_daily) as preise:
            for ticker in (rules.benchmark, rules.vix):
                try:
                    preise.ensure(ticker, refresh_after=preise_neu_nach)
                except Exception as error:  # noqa: BLE001  yfinance wirft sehr verschiedene Ausnahmen
                    fehler.append(f"Kurse {ticker}: {error}")
            try:
                fred_api_key()
            except MissingSetting:
                snapshot = run_check(conn, at, bars_aus_cache(preise), None, historisch=historisch)
            else:
                with MacroStore(data_dir / MACRO_CACHE_NAME, fetch_makro or fred.fetch_alfred) as makro:
                    for series in MACRO_SERIES:
                        try:
                            makro.ensure(series, refresh_after=makro_neu_nach)
                        except Exception as error:  # noqa: BLE001
                            fehler.append(str(error))
                    snapshot = run_check(conn, at, bars_aus_cache(preise), makro, historisch=historisch)
        if fehler:
            raise AbrufError("; ".join(fehler), snapshot)
        return snapshot

    return check


_INHALT = (
    "regime", "gruende", "werte", "verstaerker_aktiv", "verstaerker_messbar",
    "basisraten", "quellen", "plan",
)


def save_snapshot(conn: sqlite3.Connection, s: RegimeSnapshot, *, historisch: bool = False) -> None:
    """Speichert die Einordnung. `historisch=True` für einen Rückblick von Hand (`check --at`).

    Im Lauf entfällt die Zeile, wenn sie inhaltlich dem letzten Snapshot des Laufs
    gleicht (alles außer `at`) und nicht älter ist. Die Tabelle hält so die
    Änderungen fest, nicht jede stündliche Wiederholung. Ein neuer Datenstand ändert
    `quellen` und gilt als Änderung. Rückblicke werden immer gespeichert.
    """
    zeile = {
        "at": to_db_time(s.at),
        "regime": s.regime.value,
        "gruende": json.dumps(list(s.gruende), ensure_ascii=False),
        "werte": json.dumps({k: None if v is None else str(v) for k, v in s.werte.items()}),
        "verstaerker_aktiv": s.verstaerker_aktiv,
        "verstaerker_messbar": s.verstaerker_messbar,
        "basisraten": json.dumps([r.klasse for r in s.basisraten]),
        "quellen": json.dumps(list(s.quellen), ensure_ascii=False),
        "plan": PLAN,
        "historisch": int(historisch),
    }
    with conn:
        if not historisch:
            letzter = conn.execute(
                "SELECT at, " + ", ".join(_INHALT) + " FROM regime_snapshots "
                "WHERE historisch = 0 ORDER BY at DESC, id DESC LIMIT 1"
            ).fetchone()
            if (
                letzter is not None
                and s.at >= from_db_time(letzter["at"])
                and all(letzter[k] == zeile[k] for k in _INHALT)
            ):
                return
        conn.execute(
            "INSERT INTO regime_snapshots (" + ", ".join(zeile) + ") "
            "VALUES (" + ", ".join("?" * len(zeile)) + ")",
            tuple(zeile.values()),
        )


def list_snapshots(
    conn: sqlite3.Connection, limit: int = 30, *, historisch: bool | None = False
) -> list[RegimeSnapshot]:
    """Die letzten Einordnungen nach `at`, neueste zuerst.

    Standard: nur die des Laufs. `historisch=True` nur Rückblicke von Hand,
    `None` alle. Die Basisraten kommen aus der Fixture. `ValueError`, wenn eine gespeicherte
    Klasse dort fehlt.
    """
    if historisch is None:
        rows = conn.execute(
            "SELECT * FROM regime_snapshots ORDER BY at DESC, id DESC LIMIT ?", (limit,)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM regime_snapshots WHERE historisch = ? "
            "ORDER BY at DESC, id DESC LIMIT ?", (int(historisch), limit),
        ).fetchall()
    raten = {r.klasse: r for r in lade_basisraten()}

    def rate(klasse: str) -> Basisrate:
        if klasse not in raten:
            raise ValueError(f"Unbekannte Basisraten-Klasse im Snapshot: {klasse!r}")
        return raten[klasse]

    return [
        RegimeSnapshot(
            at=from_db_time(row["at"]),
            regime=Regime(row["regime"]),
            gruende=tuple(json.loads(row["gruende"])),
            werte=MappingProxyType({
                k: None if v is None else Decimal(v) for k, v in json.loads(row["werte"]).items()
            }),
            verstaerker_aktiv=row["verstaerker_aktiv"],
            verstaerker_messbar=row["verstaerker_messbar"],
            basisraten=tuple(rate(k) for k in json.loads(row["basisraten"])),
            quellen=tuple(json.loads(row["quellen"])),
        )
        for row in rows
    ]


def briefing_zeile(s: RegimeSnapshot) -> str:
    """Eine Zeile fürs Briefing: Einordnung, Gründe, Verstärker und Basisraten.

    Steht eine Vorrangklasse fest, obwohl Größen fehlen, nennt die Zeile sie am Ende.
    """
    fehlt = ", ".join(name for key, name in _GROESSEN.items() if s.werte.get(key) is None)
    kopf = f"Regime: {s.regime.value.capitalize()}"
    if s.gruende:
        kopf += f" ({'; '.join(s.gruende)})"
    elif s.regime is Regime.UNBEKANNT:
        kopf += f" (fehlt: {fehlt})"
    saetze = [
        kopf,
        f"Verstärker: {s.verstaerker_aktiv} von {s.verstaerker_messbar} messbaren, "
        "Bankenkrise nicht in Echtzeit messbar",
        *(_basisrate(r) for r in s.basisraten),
    ]
    if fehlt and s.regime is not Regime.UNBEKANNT:
        saetze.append(f"Fehlend: {fehlt}")
    return ". ".join(saetze) + "."


def zitat_zeile() -> str:
    """Gehört zu jeder Ausgabe mit Basisraten (Plan, A.8)."""
    return f"Zitat: {ZITAT}"


def _basisrate(r: Basisrate) -> str:
    teile = []
    if r.tiefe_median is not None:
        teile.append(f"Median {format_de(r.tiefe_median * 100, 1)} %")
    if r.erholung_median_monate is not None:
        monate = r.erholung_median_monate
        stellen = 0 if monate == monate.to_integral_value() else 1
        teile.append(f"Erholung {format_de(monate, stellen)} Monate")
    if r.rendite_1j is not None:
        teile.append(f"Mittel 1 Jahr danach {format_de(r.rendite_1j * 100, 1)} %")
    if r.rendite_10j is not None:
        # Die 10-Jahres-Rendite der Quelle ist je Jahr gerechnet.
        teile.append(f"10 Jahre danach {format_de(r.rendite_10j * 100, 1)} % p. a.")
    teile += [f"n = {r.n_episoden}", r.belastbarkeit.value]
    return (
        f"Basisrate {_KLASSEN.get(r.klasse, r.klasse)}: {', '.join(teile)} "
        f"({r.zeitraum}, {_MESSUNG[r.messung]})"
    )
