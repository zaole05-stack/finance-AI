"""Tägliche Mail zum Pilot-Konto (WEG-ZUM-ECHTEN-GELD.md, Abschnitt 6).

Fällig um 16:30 Uhr New Yorker Zeit, auch an Tagen ohne Handel: Bleibt sie aus,
stimmt etwas nicht. War der Laptop aus oder der Versand gestört, umfasst die
nächste alles seit der letzten zugestellten Mail und ersetzt die liegen gebliebenen.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from finance_ai.boersenzeiten import ist_handelstag
from finance_ai.broker.abschaltung import shutdown_state
from finance_ai.broker.api import ZERO
from finance_ai.broker.journal import JournalEntry, OrderJournal
from finance_ai.core.insider_history import NEW_YORK
from finance_ai.core.models import Side
from finance_ai.core.storage import from_db_time, get_order, get_signal, to_db_time
from finance_ai.core.testrun import TestRun
from finance_ai.meldungen import MAIL, geld, melden, offene, prozent
from finance_ai.paper_trading.prices import NoPriceError, PriceSource
from finance_ai.pilot.hand import KORREKTUR
from finance_ai.pilot.konto import PilotKonto

FAELLIG = time(16, 30)
PRAEFIX = "tagesmail:"
ART = {Side.BUY: "Kauf", Side.SELL: "Verkauf"}


def ablegen(
    conn: sqlite3.Connection, run: TestRun, konto: PilotKonto, prices: PriceSource, now: datetime
) -> bool:
    """Schreibt die Mail in den Postausgang, wenn eine fällig ist."""
    lokal = now.astimezone(NEW_YORK)
    tag = lokal.date() if lokal.time() >= FAELLIG else lokal.date() - timedelta(days=1)
    bis = _faellig_am(tag)
    row = conn.execute(
        "SELECT MAX(key), MAX(CASE WHEN sent_at IS NOT NULL THEN key END)"
        " FROM meldungen WHERE account = ? AND key LIKE ?", (konto.account, PRAEFIX + "%"),
    ).fetchone()
    letzte, zugestellt = (k and date.fromisoformat(k.removeprefix(PRAEFIX)) for k in row)
    if bis <= konto.started_at or (letzte and letzte >= tag):
        return False
    seit = _faellig_am(zugestellt) if zugestellt else konto.started_at
    betreff, text = _Mail(conn, run, konto, prices, tag, seit, bis).schreiben()
    neu = f"{PRAEFIX}{tag}"
    abgelegt = melden(conn, konto.account, neu, (MAIL,), betreff, text, now)
    with conn:
        conn.execute(
            "DELETE FROM meldungen WHERE account = ? AND key LIKE ? AND key < ?"
            " AND sent_at IS NULL", (konto.account, PRAEFIX + "%", neu),
        )
    return abgelegt


def _faellig_am(tag: date) -> datetime:
    return datetime.combine(tag, FAELLIG, NEW_YORK)


class _Mail:
    def __init__(self, conn, run, konto, prices, tag, seit, bis):
        self.conn, self.run, self.konto, self.prices = conn, run, konto, prices
        self.tag, self.seit, self.bis = tag, seit, bis
        self.fenster = (to_db_time(seit), to_db_time(bis))
        # Nur lesen, deshalb ohne Broker.
        self.journal = OrderJournal(conn, None, konto.account)

    def schreiben(self) -> tuple[str, str]:
        wert = self._letzter_wert("at > ? AND at <= ?", self.fenster)
        stand = f"Kontowert {geld(wert)}" if wert is not None else "Kontowert unbekannt"
        handel = "" if ist_handelstag(self.tag) else ", kein Handel"
        teile = [
            self._zustand(), self._wert(wert), self._etf(),
            _abschnitt("Trades", self._trades()),
            _abschnitt("Offene Positionen", self._positionen()),
            _abschnitt("Fehler und Hinweise", self._ereignisse()),
        ]
        return (
            f"Konto {self.konto.account}, {self.tag:%d.%m.%Y}: {stand}{handel}",
            "\n\n".join(t for t in teile if t),
        )

    def _zustand(self) -> str:
        zeilen = []
        aus = shutdown_state(self.conn, self.konto.account)
        if aus:
            zeilen.append(f"ABGESCHALTET seit {_zeit(aus.triggered_at)}. Es gehen keine Orders "
                          "mehr hinaus, auch keine Verkäufe.")
        if self.konto.halted_at:
            zeilen.append(f"ANGEHALTEN seit {_zeit(self.konto.halted_at)}: "
                          f"{self.konto.halt_reason}")
        tage = (self.tag - self.seit.astimezone(NEW_YORK).date()).days
        if tage > 1:
            zeilen.append(f"Diese Mail umfasst {tage} Tage, seit {_zeit(self.seit)}.")
        return "\n".join(zeilen)

    # --- Zahlen -------------------------------------------------------------------------

    def _letzter_wert(self, bedingung: str, werte: tuple[str, ...]) -> Decimal | None:
        row = self.conn.execute(
            "SELECT wert FROM pilot_laeufe WHERE account = ? AND wert IS NOT NULL"
            f" AND {bedingung} ORDER BY at DESC LIMIT 1", (self.konto.account, *werte),
        ).fetchone()
        return Decimal(row[0]) if row else None

    def _wert(self, wert: Decimal | None) -> str:
        k = self.konto
        vorher = self._letzter_wert("at <= ?", (self.fenster[0],))
        if wert is None:
            zuletzt = f" Zuletzt bekannt: {geld(vorher)}." if vorher is not None else ""
            return f"Kontowert: kein Lauf konnte ihn lesen.{zuletzt}"
        grenze = k.deposit * (1 - k.max_loss)
        zeilen = [f"Kontowert: {geld(wert)}"]
        if vorher is not None:
            zeilen.append(f"seit der letzten Mail: {prozent(wert / vorher - 1)}")
        zeilen += [
            f"seit der Einzahlung: {prozent(wert / k.deposit - 1)}",
            f"unter dem Höchststand {geld(k.hoechststand)}: {prozent(wert / k.hoechststand - 1)}",
            f"Abschaltung bei {geld(grenze)}, das sind {prozent(grenze / wert - 1)} von hier",
        ]
        return "\n".join(zeilen)

    def _etf(self) -> str:
        etf = self.run.settings.benchmark_ticker
        try:
            erster, start = self.prices.first_at_or_after(etf, self.konto.started_at)
            jetzt = self.prices.last_at_or_before(etf, self.bis)[1]
        except NoPriceError:
            erster = None
        if erster is None or erster > self.bis:
            return f"{etf} seit dem Start: Kurs fehlt"
        return f"{etf} seit dem Start: {prozent(jetzt / start - 1)}"

    # --- Listen -------------------------------------------------------------------------

    def _trades(self) -> list[str]:
        return [
            self._trade(e) for e in self.journal.entries() if self.seit < e.updated_at <= self.bis
        ]

    def _trade(self, e: JournalEntry) -> str:
        if e.client_order_id.startswith(KORREKTUR):
            vorzeichen = "+" if e.side is Side.BUY else "-"
            return f"Bestand vom Broker übernommen, {e.ticker}: {vorzeichen}{e.quantity} Stück"
        preis = f" zu {geld(e.avg_price)}" if e.avg_price is not None else ""
        zeile = (f"{ART[e.side]} {e.ticker}: {e.filled_quantity} von {e.quantity} Stück{preis} "
                 f"({e.status.value})")
        if e.reason:
            zeile += f", {e.reason}"
        order = get_order(self.conn, e.client_order_id)
        if order is None:
            return f"{zeile}\n  von Hand (Notverkauf)"
        for signal_id in order.signal_ids:
            signal = get_signal(self.conn, signal_id)
            if signal is not None:
                zeile += f"\n  {signal.summary}\n  {signal.source_url}"
        return zeile

    def _positionen(self) -> list[str]:
        kaeufe = {e.ticker: e for e in self.journal.entries()
                  if e.side is Side.BUY and e.filled_quantity > 0}  # der jüngste gewinnt
        return [
            self._position(ticker, stueck, kaeufe.get(ticker))
            for ticker, stueck in sorted(self.journal.expected_positions().items())
            if stueck != ZERO
        ]

    def _position(self, ticker: str, stueck: Decimal, kauf: JournalEntry | None) -> str:
        einstieg = kauf.avg_price if kauf else None
        try:
            kurs = self.prices.last_at_or_before(ticker, self.bis)[1]
            jetzt = f"jetzt {geld(kurs)}"
            if einstieg:
                jetzt += f" ({prozent(kurs / einstieg - 1)})"
        except NoPriceError:
            jetzt = "jetzt: Kurs fehlt"
        zeile = (f"{ticker}: {stueck} Stück, "
                 f"Einstieg {geld(einstieg) if einstieg else 'unbekannt'}, {jetzt}")
        if kauf and not kauf.client_order_id.startswith(KORREKTUR):
            ende = kauf.created_at + self.run.settings.rules.holding_period
            zeile += f", Haltedauer bis {ende.astimezone(NEW_YORK):%d.%m.%Y}"
        return zeile

    def _ereignisse(self) -> list[str]:
        texte = [r[0] for r in self.conn.execute(
            "SELECT error FROM operation_runs WHERE test_run = ? AND error IS NOT NULL"
            " AND started_at > ? AND started_at <= ? ORDER BY id", (self.run.id, *self.fenster),
        )]
        for row in self.conn.execute(
            "SELECT fehler, hinweise FROM pilot_laeufe WHERE account = ? AND at > ? AND at <= ?"
            " ORDER BY at", (self.konto.account, *self.fenster),
        ):
            texte += [t for t in row if t]
        anzahl = Counter(teil for text in texte for teil in text.split(" | "))
        zeilen = [f"{n} × {teil}" for teil, n in anzahl.most_common()]
        zeilen += [
            f"Nicht zugestellt ({m.kanal}): {m.betreff}"
            for m in offene(self.conn, self.konto.account)
            if self.seit < m.created_at < self.bis and not m.key.startswith(PRAEFIX)
        ]
        for row in self.conn.execute(
            "SELECT o.side, o.ticker, p.ergebnis, p.grund FROM pilot_orders p"
            " JOIN orders o ON o.id = p.order_id"
            " WHERE p.account = ? AND p.at > ? AND p.at <= ? ORDER BY p.at",
            (self.konto.account, *self.fenster),
        ):
            ergebnis = "verfallen" if row["ergebnis"] == "verfallen" else "entfallen"
            zeilen.append(f"{ART[Side(row['side'])]} {row['ticker']} {ergebnis}: {row['grund']}")
        return zeilen


def _abschnitt(titel: str, zeilen: list[str]) -> str:
    return "\n".join([f"{titel}:", *(f"- {z}" for z in zeilen)]) if zeilen else f"{titel}: keine"


def _zeit(when: datetime) -> str:
    return f"{when.astimezone(NEW_YORK):%d.%m.%Y %H:%M} (New York)"
