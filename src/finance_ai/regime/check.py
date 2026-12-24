"""Regime-Check berechnen, speichern und als Briefing-Zeile ausgeben.

Die Snapshots stehen in der Tabelle `regime_snapshots` (Migration 11). Sie
beobachten nur: Keine Order und kein Fingerabdruck hängt daran.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from decimal import Decimal
from types import MappingProxyType

from finance_ai.core.storage import from_db_time, to_db_time
from finance_ai.data.fred import MacroStore
from finance_ai.data.sec_edgar import EASTERN
from finance_ai.paper_trading.daily_prices import CLOSE_TIME, DailyBar, DailyPriceStore, yahoo_symbol
from finance_ai.regime.basisraten import Basisrate, Messung, lade_basisraten
from finance_ai.regime.indicators import (
    BarLookup,
    Regime,
    RegimeSnapshot,
    compute_regime,
    format_de,
)

PLAN = "2026-12-24-regime-check"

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
            if geladen >= datetime.combine(b.day, CLOSE_TIME, tzinfo=EASTERN)
        ]

    return lookup


def run_check(
    conn: sqlite3.Connection,
    at: datetime,
    bars: BarLookup | None,
    macro: MacroStore | None,
) -> RegimeSnapshot:
    """Berechnet die Einordnung zum Zeitpunkt `at` und speichert sie."""
    snapshot = compute_regime(at, bars, macro, raten=lade_basisraten())
    save_snapshot(conn, snapshot)
    return snapshot


def save_snapshot(conn: sqlite3.Connection, s: RegimeSnapshot) -> None:
    with conn:
        conn.execute(
            "INSERT INTO regime_snapshots (at, regime, gruende, werte, verstaerker_aktiv, "
            "verstaerker_messbar, basisraten, quellen, plan) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                to_db_time(s.at),
                s.regime.value,
                json.dumps(list(s.gruende), ensure_ascii=False),
                json.dumps({k: None if v is None else str(v) for k, v in s.werte.items()}),
                s.verstaerker_aktiv,
                s.verstaerker_messbar,
                json.dumps([r.klasse for r in s.basisraten]),
                json.dumps(list(s.quellen), ensure_ascii=False),
                PLAN,
            ),
        )


def list_snapshots(conn: sqlite3.Connection, limit: int = 30) -> list[RegimeSnapshot]:
    """Die letzten Einordnungen nach `at`, neueste zuerst.

    Die Basisraten kommen aus der Fixture. `ValueError`, wenn eine gespeicherte
    Klasse dort fehlt.
    """
    rows = conn.execute(
        "SELECT * FROM regime_snapshots ORDER BY at DESC, id DESC LIMIT ?", (limit,)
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
