"""Was nach jedem stündlichen Lauf auf dem Broker-Konto passiert.

Die Simulation entscheidet, der Pilot führt aus: Er schickt die Orders des
Hauptportfolios über das Order-Journal zum Broker. Reihenfolge:

1. Kontowert lesen. Ohne brauchbaren Wert geht nichts hinaus.
2. Abschaltung und Warnstufen prüfen.
3. Bestände abgleichen. Eine Abweichung hält das Konto an, bis jemand sie klärt.
4. Orders senden, Verkäufe zuerst, nur bei offener Börse.
5. Meldungen ablegen: gescheiterte Orders, liegen gebliebene Bestände,
   wiederholte Fehler.

Nach einer Abschaltung oder einem Halt geht gar nichts mehr automatisch hinaus,
auch kein Verkauf (WEG-ZUM-ECHTEN-GELD.md, Abschnitt 5). Der Notfall-Verkauf
von Hand geht weiter (`hand.py`).

Im Zweifel handelt der Schritt nicht. Eine Order, deren Ausgang unklar ist,
wird nie erneut gesendet, und danach geht im selben Lauf nichts mehr hinaus.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from finance_ai.betrieb import list_operation_runs
from finance_ai.boersenzeiten import boerse_offen, kalender_bis, kaufschluss
from finance_ai.broker import Broker, NotSent
from finance_ai.broker.abgleich import Reconciliation, reconcile_journal
from finance_ai.broker.abschaltung import check_shutdown, shutdown_state
from finance_ai.broker.api import ZERO, OrderStatus
from finance_ai.broker.journal import JournalEntry, OrderJournal
from finance_ai.core.insider_history import NEW_YORK
from finance_ai.core.models import MAIN_PORTFOLIO, Order, Side
from finance_ai.core.storage import list_orders, to_db_time
from finance_ai.core.testrun import TestRun, portfolio_name
from finance_ai.decision.agent import holdings_from_orders
from finance_ai.meldungen import ABSCHALTUNG, ABWEICHUNG, MAIL, PUSH, geld, melden, prozent
from finance_ai.paper_trading.prices import NoPriceError, PriceSource
from finance_ai.pilot import konto as konten
from finance_ai.pilot.konto import PilotKonto

WARNSTUFEN = (20, 10)  # Prozent unter dem Höchststand, höchste zuerst
FEHLER_IN_FOLGE = 3
GESCHEITERT = frozenset({OrderStatus.REJECTED, OrderStatus.LOST, OrderStatus.CANCELLED})
# Eine Order läuft höchstens bis zum Schluss der Sitzung. Danach stimmt etwas nicht.
LAEUFT_ZU_LANGE = timedelta(days=1)


@dataclass(frozen=True, slots=True)
class PilotResult:
    account: str
    wert: Decimal | None
    gesendet: int
    fehler: tuple[str, ...]
    hinweise: tuple[str, ...]


def pilot_step(
    conn: sqlite3.Connection, run: TestRun, broker: Broker | None, konto: PilotKonto,
    prices: PriceSource, now: datetime,
) -> PilotResult:
    """Ein Durchgang. Wirft nicht: Ein Fehler in einem Teil steht im Ergebnis."""
    return _Schritt(conn, run, broker, konto, prices, now).ausfuehren()


class _Schritt:
    def __init__(self, conn, run, broker, konto, prices, now):
        self.conn, self.run, self.broker = conn, run, broker
        self.konto, self.prices, self.now = konto, prices, now
        self.journal = OrderJournal(conn, broker, konto.account)
        self.tag = now.astimezone(NEW_YORK).date()
        self.wert: Decimal | None = None
        self.cash: Decimal | None = None
        self.abgleich: str | None = None
        self.gesendet = 0
        self.fehler: list[str] = []
        self.hinweise: list[str] = []

    def ausfuehren(self) -> PilotResult:
        self._teil("Verfall", self._verfallen_lassen)
        if self.broker is None:
            self.fehler.append(f"Kein Adapter für {self.konto.adapter!r}, es wird nichts gesendet")
        elif self._teil("Kontowert", self._kontowert):
            # Alle drei müssen gelingen, bevor eine Order hinausgeht.
            bereit = self._teil("Abschaltung", self._abschaltung)
            bereit = self._teil("Warnstufen", self._warnstufen) and bereit
            bereit = self._teil("Abgleich", self._abgleichen) and bereit
            if bereit and self._darf_senden():
                self._teil("Senden", self._senden)
                self._teil("Bestand", self._liegen_geblieben)
        self._teil("Orders", self._gescheiterte_orders)
        self._teil("Protokoll", self._protokollieren)
        self._teil("Fehlerserien", self._fehlerserien)
        return PilotResult(
            self.konto.account, self.wert, self.gesendet, tuple(self.fehler), tuple(self.hinweise)
        )

    def _teil(self, name: str, func: Callable[[], bool | None]) -> bool:
        """Führt einen Teil aus. False bei einem Fehler oder wenn der Teil selbst False sagt."""
        try:
            return func() is not False
        except Exception as error:  # noqa: BLE001  ein Teil darf die anderen nicht aufhalten
            self.fehler.append(f"{name}: {type(error).__name__}: {error}")
            return False

    def _melden(self, key: str, kanaele: tuple[str, ...], betreff: str, text: str) -> None:
        melden(self.conn, self.konto.account, key, kanaele, betreff, text, self.now)

    # --- Kontowert ----------------------------------------------------------------------

    def _kontowert(self) -> bool:
        wert, cash = self.broker.account_value(), self.broker.cash()
        if not wert.is_finite() or wert <= 0 or not cash.is_finite():
            self.fehler.append(f"Kontowert: Der Broker meldet {wert}, Bargeld {cash}")
            return False
        self.wert, self.cash = wert, cash
        return True

    def _abschaltung(self) -> bool:
        k = self.konto
        # Derselbe Wert wie oben: Eine zweite Abfrage könnte etwas anderes melden.
        fest = SimpleNamespace(account_value=lambda: self.wert)
        state = check_shutdown(self.conn, fest, k.account, k.deposit, self.now, k.max_loss)
        if state is None:
            return True
        self.journal.sync(self.now)  # sonst nennte die Meldung schon ausgeführte Orders
        # Der Schlüssel verhindert Wiederholungen. So geht die Meldung auch dann
        # hinaus, wenn der Lauf beim Abschalten abgebrochen ist.
        self._melden(
            f"{ABSCHALTUNG}{to_db_time(state.triggered_at)}", (MAIL, PUSH),
            f"Konto {k.account} abgeschaltet",
            f"Kontowert {geld(state.account_value)}, Einzahlung {geld(state.deposit)}. "
            "Es gehen keine Orders mehr hinaus, auch keine Verkäufe. Offene Positionen bleiben "
            "bestehen. Wie es weitergeht, entscheidest du (docs/PILOT.md)."
            + self._noch_unterwegs(),
        )
        self.hinweise.append("Konto abgeschaltet")
        return True

    def _warnstufen(self) -> None:
        k = self.konto
        if self.wert > k.hoechststand:
            konten.warnstand_setzen(self.conn, k.account, self.wert, 0)
            return
        verlust = 1 - self.wert / k.hoechststand
        stufe = next((s for s in WARNSTUFEN if verlust * 100 >= s), 0)
        if stufe <= k.warnstufe:
            return
        self._melden(
            f"warnung:{stufe}:{to_db_time(self.now)}", (MAIL, PUSH),
            f"Konto {k.account}: {prozent(-verlust)} vom Höchststand",
            f"Kontowert {geld(self.wert)}, Höchststand {geld(k.hoechststand)}. "
            f"Abgeschaltet wird bei {geld(k.deposit * (1 - k.max_loss))}.",
        )
        konten.warnstand_setzen(self.conn, k.account, k.hoechststand, stufe)

    # --- Abgleich -----------------------------------------------------------------------

    def _abgleichen(self) -> bool:
        """True, wenn die Bestände stimmen und keine Order unklar ist.

        Eine laufende Order kann jederzeit weiter ausgeführt werden. Ein
        Unterschied bei ihrer Aktie hält das Konto deshalb nicht an.
        """
        ergebnis = reconcile_journal(self.journal, self.now)
        if ergebnis.differences:
            # Eine Order kann zwischen den beiden Abfragen ausgeführt worden sein.
            ergebnis = reconcile_journal(self.journal, self.now)
        self.abgleich = ergebnis.describe()
        self.journal.close_forgotten(self.now)
        if ergebnis.ok:
            return True
        unklar = {e.ticker for e in self.journal.running()}
        if any(d.ticker not in unklar for d in ergebnis.differences):
            konten.anhalten(self.conn, self.konto.account, self.abgleich, self.now)
        self.hinweise.append(self.abgleich)
        return False

    def _darf_senden(self) -> bool:
        if shutdown_state(self.conn, self.konto.account) or self._angehalten():
            return False
        if self.tag > kalender_bis():
            self.fehler.append(f"Handelskalender endet am {kalender_bis()} (boersenzeiten.py)")
            return False
        return True

    def _angehalten(self) -> bool:
        return konten.laden(self.conn, self.konto.account).halted_at is not None

    # --- Orders -------------------------------------------------------------------------

    def _orders(self) -> list[Order]:
        """Orders des Hauptportfolios, seit es das Konto gibt."""
        return [
            o for o in list_orders(self.conn, portfolio_name(self.run.id, MAIN_PORTFOLIO))
            if o.created_at >= self.konto.started_at
        ]

    def _offene(self) -> list[Order]:
        """Orders, die weder gesendet noch abgelegt sind."""
        erledigt = {e.client_order_id for e in self.journal.entries()} | {
            row[0] for row in self.conn.execute(
                "SELECT order_id FROM pilot_orders WHERE account = ?", (self.konto.account,)
            )
        }
        return [o for o in self._orders() if o.id not in erledigt]

    def _ablegen(self, order: Order, ergebnis: str, grund: str) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO pilot_orders VALUES (?, ?, ?, ?, ?)",
                (order.id, self.konto.account, ergebnis, grund, to_db_time(self.now)),
            )

    def _verfallen_lassen(self) -> None:
        """Alte Käufe laufen ab, auch bei Halt: Ein Insider-Kauf von letzter Woche ist alt."""
        for order in self._offene():
            if order.side is Side.BUY:
                schluss = kaufschluss(order.created_at)
                if schluss is not None and self.now >= schluss:
                    self._ablegen(order, "verfallen",
                                  "bis zum Schluss der nächsten Sitzung nicht gesendet")

    def _senden(self) -> None:
        if not boerse_offen(self.now):
            return
        offen = self._offene()
        for order in offen:
            if order.side is Side.SELL and not self._verkaufen(order):
                return
        # Alle Verkäufe, auch erledigte: Ein früherer Lauf kann den Verkauf schon
        # abgelegt haben und dann abgebrochen sein.
        verkaeufe = [o for o in self._orders() if o.side is Side.SELL]
        for order in offen:
            if order.side is not Side.BUY:
                continue
            if self.run.is_ended:
                self._ablegen(order, "entfaellt", "der Testlauf ist beendet")
            elif any(v.ticker == order.ticker and v.created_at > order.created_at
                     for v in verkaeufe):
                self._ablegen(order, "entfaellt", "der Verkauf ist schon entschieden")
            elif not self._kaufen(order):
                return

    def _verkaufen(self, order: Order) -> bool:
        """False: Danach darf in diesem Lauf nichts mehr hinausgehen."""
        if self._laufende(order.ticker):
            self.hinweise.append(f"{order.ticker}: Verkauf wartet auf eine laufende Order")
            return True
        bestand = self.journal.expected_positions().get(order.ticker, ZERO)
        if bestand <= 0:
            self._ablegen(order, "entfaellt", "kein Bestand beim Broker")
            return True
        return self._abschicken(replace(order, quantity=bestand))

    def _kaufen(self, order: Order) -> bool:
        grund = self._kaufhindernis(order)
        if grund:
            self.hinweise.append(f"{order.ticker}: Kauf wartet, {grund}")
            return True
        return self._abschicken(order)

    def _kaufhindernis(self, order: Order) -> str | None:
        bestand = self.journal.expected_positions()
        kaeufe = [e for e in self.journal.running() if e.side is Side.BUY]
        belegt = bestand.keys() | {e.ticker for e in kaeufe}
        if order.ticker in belegt:
            return "schon im Bestand"
        if len(belegt) >= self.run.settings.rules.max_positions:
            return "kein freier Platz"
        try:
            kosten = order.quantity * self._kurs(order.ticker)
            # Was laufende Käufe noch kosten, steht beim Broker womöglich noch als Bargeld.
            gebunden = sum(
                ((e.quantity - e.filled_quantity) * self._kurs(e.ticker) for e in kaeufe), ZERO
            )
        except NoPriceError as error:
            return str(error)
        if self.broker.cash() - gebunden < kosten:
            return "zu wenig Bargeld"
        return None

    def _kurs(self, ticker: str) -> Decimal:
        return self.prices.last_at_or_before(ticker, self.now)[1]

    def _laufende(self, ticker: str) -> bool:
        return any(e.ticker == ticker for e in self.journal.running())

    def _abschicken(self, order: Order) -> bool:
        try:
            entry = self.journal.send(order, self.now)
        except sqlite3.IntegrityError:
            # Ein zweiter Lauf zur selben Zeit hat sie gerade eingetragen.
            self.hinweise.append(f"{order.ticker}: Order läuft schon in einem anderen Lauf")
            return False
        except NotSent as error:
            self.fehler.append(f"{order.ticker}: nicht gesendet, {error}")
            return False
        if entry.status is OrderStatus.PENDING:
            self.hinweise.append(f"{order.ticker}: Ausgang der Order unklar")
            return False
        self.gesendet += 1
        return True

    # --- Meldungen ----------------------------------------------------------------------

    def _gescheiterte_orders(self) -> None:
        for e in self.journal.entries():
            if e.status in GESCHEITERT:
                self._melden(
                    f"order:{e.client_order_id}", (PUSH,),
                    f"{_art(e)} {e.ticker} gescheitert ({e.status.value})",
                    f"{e.quantity} Stück, ausgeführt {e.filled_quantity}. {e.reason}".strip(),
                )
            elif not e.status.is_final and self.now - e.created_at > LAEUFT_ZU_LANGE:
                self._melden(
                    f"laeuft:{e.client_order_id}:{self.tag}", (PUSH,),
                    f"{_art(e)} {e.ticker} läuft seit über einem Tag ({e.status.value})",
                    f"{e.quantity} Stück, ausgeführt {e.filled_quantity}. Beim Broker nachsehen. "
                    "Solange sie läuft, wartet jeder Verkauf dieser Aktie. Kann der Broker "
                    "sie nicht mehr belegen, den Ausgang mit `order-klaeren --id "
                    f"{e.client_order_id}` eintragen (docs/PILOT.md).",
                )
        aktuell = konten.laden(self.conn, self.konto.account)
        if aktuell.halted_at is not None:
            self._melden(
                f"{ABWEICHUNG}{to_db_time(aktuell.halted_at)}", (PUSH,),
                f"Konto {aktuell.account} angehalten: Bestand weicht ab",
                f"{aktuell.halt_reason}. Bis zum Befehl `fortsetzen` geht keine Order hinaus."
                + self._noch_unterwegs(),
            )

    def _noch_unterwegs(self) -> str:
        """Halt und Abschaltung stoppen nur neue Orders, nicht die beim Broker."""
        laufend = [f"{_art(e)} {e.ticker}, {e.quantity - e.filled_quantity} Stück"
                   for e in self.journal.running()]
        if not laufend:
            return ""
        return f" Noch beim Broker, bei Bedarf dort stornieren: {'; '.join(laufend)}."

    def _liegen_geblieben(self) -> None:
        """Bestand beim Broker, für den kein Verkauf mehr kommt."""
        simuliert = holdings_from_orders(self._orders())
        wartend = {o.ticker for o in self._offene()}
        if self.run.is_ended:
            simuliert, grund = {}, "der Testlauf ist beendet"
        else:
            grund = "die Simulation hält die Aktie nicht mehr"
        for ticker, stueck in self.journal.expected_positions().items():
            if stueck > 0 and not (
                ticker in simuliert or ticker in wartend or self._laufende(ticker)
            ):
                self._melden(
                    f"rest:{ticker}:{self.tag}", (PUSH,), f"Notverkauf nötig: {ticker}",
                    f"{stueck} Stück liegen noch beim Broker, {grund}. "
                    "Von allein verkauft das System sie nicht.",
                )

    def _protokollieren(self) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO pilot_laeufe"
                " (account, at, wert, cash, abgleich, gesendet, hinweise, fehler)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (self.konto.account, to_db_time(self.now),
                 None if self.wert is None else str(self.wert),
                 None if self.cash is None else str(self.cash),
                 self.abgleich, self.gesendet,
                 " | ".join(self.hinweise) or None, " | ".join(self.fehler) or None),
            )

    def _fehlerserien(self) -> None:
        for name in ("Scan", "Kurse"):
            self._serie(
                name, "SELECT started_at AS at, error AS text,"
                " ' | ' || COALESCE(error, '') LIKE ? AS kaputt FROM operation_runs"
                " WHERE test_run = ?", (f"% | {name}:%", self.run.id),
            )
        self._serie(
            "Broker", "SELECT at, fehler AS text, fehler IS NOT NULL AS kaputt FROM pilot_laeufe"
            " WHERE account = ?", (self.konto.account,),
        )
        if not self._angehalten():
            # Ohne Halt blockiert ein Unterschied bei einer laufenden Order alles andere.
            self._serie(
                "Abgleich", "SELECT at, abgleich AS text,"
                " abgleich IS NOT NULL AND abgleich <> ? AS kaputt"
                " FROM pilot_laeufe WHERE account = ?",
                (Reconciliation().describe(), self.konto.account),
            )
        for letzter in list_operation_runs(self.conn, self.run.id, 1):
            if "Regeln im Code geändert" in (letzter.error or ""):
                self._melden(f"regeln:{self.tag}", (PUSH,), "Regeln im Code geändert",
                             f"Der Testlauf {self.run.id} entscheidet nichts mehr. {letzter.error}")

    def _serie(self, name: str, laeufe: str, werte: tuple[str, ...]) -> None:
        """Meldet einmal, was seit dem letzten guten Lauf durchgehend scheitert.

        `laeufe` ist eine Abfrage mit den Spalten at, text und kaputt.
        """
        row = self.conn.execute(
            f"WITH l AS ({laeufe}) SELECT COUNT(*) AS anzahl, MIN(at) AS erster,"
            " (SELECT text FROM l ORDER BY at DESC LIMIT 1) AS text"
            " FROM l WHERE at > COALESCE((SELECT MAX(at) FROM l WHERE NOT kaputt), '')", werte,
        ).fetchone()
        if row["anzahl"] >= FEHLER_IN_FOLGE:
            self._melden(f"folge:{name}:{row['erster']}", (PUSH,),
                         f"{name}: {row['anzahl']} Läufe in Folge gescheitert", row["text"])


def _art(entry: JournalEntry) -> str:
    return "Kauf" if entry.side is Side.BUY else "Verkauf"
