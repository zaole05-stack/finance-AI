"""Interactive Brokers über IB Gateway oder TWS, nur für das Paper-Konto.

Echter Handel fehlt mit Absicht: Das Konto muss mit `DU` beginnen, das einzige
am Gateway sein und in der `.env` stehen. Die Ports für echtes Geld sind gesperrt.

`ib_async` ist ein eigenes Extra (`pip install -e ".[ibkr]"`) und wird erst beim
Verbinden geladen. Am echten Gateway ist noch nichts davon gelaufen, was dort zu
messen ist, steht in docs/BROKER.md.

Regeln, die Geld schützen:
- Ohne Beleg vom Server gilt der Ausgang einer Order als unklar.
- „Kennt der Broker nicht“ gilt nur, wenn alle Abfragen geantwortet haben und
  seit dem Senden keine Mitternacht lag. Danach zeigt das Gateway frühere
  Ausführungen womöglich nicht mehr.
- Ausgeführt ist, was in den Ausführungen steht, nicht was der Status sagt.
- Kein Leerverkauf, kein Kauf auf Kredit, keine Order bei geschlossener Börse.
  Das alles ließe IBKR je nach Konto zu.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, tzinfo
from decimal import Decimal

from finance_ai.boersenzeiten import boerse_offen
from finance_ai.broker.api import (
    FREMD,
    ZERO,
    BrokerError,
    BrokerOrder,
    NotProvable,
    NotSent,
    OrderStatus,
    OutcomeUnknown,
)
from finance_ai.config import IbkrZugang
from finance_ai.core.insider_history import NEW_YORK
from finance_ai.core.models import Side

HOST = "127.0.0.1"  # Die Verbindung ist unverschlüsselt und bleibt auf diesem Rechner.
# Fest und nicht 0: Mit 0 übernähme die Verbindung Orders, die von Hand in TWS
# entstehen. Eine zweite Verbindung mit derselben Nummer lehnt das Gateway ab.
CLIENT_ID = 27
ECHTGELD_PORTS = frozenset({4001, 7496})
TIMEOUT = 15  # Sekunden je Abfrage
WARTEN = 20  # Sekunden auf die Ausführung
CODE_STORNIERT = 202  # „Order cancelled“, keine Ablehnung
CODE_UNBEKANNT = 200  # „No security definition has been found“
# So lange kann das gemeldete Bargeld einen Kauf noch nicht kennen. Geschätzt und
# reichlich: Zu lang lässt einen Kauf nur warten, zu kurz kauft auf Kredit.
BARGELD_VERZUG = timedelta(minutes=15)


class _Abgelehnt(BrokerError):
    """Die Order kann so nie hinausgehen, auch nicht beim nächsten Versuch."""


class IbkrBroker:
    def __init__(
        self, zugang: Callable[[], IbkrZugang], neues_ib: Callable[[], object] | None = None,
        ortszeit: tzinfo | None = None,
    ):
        """`zugang` wird erst beim Verbinden gelesen. `ortszeit`: None heißt die dieses Rechners."""
        self._zugang = zugang
        self._neues_ib = neues_ib or _neues_ib
        self._ortszeit = ortszeit
        self._ib = None
        self._konto = ""
        # Bargeld zu Beginn und eigene Ausführungen seither. IBKR meldet das neue
        # Bargeld erst nach Minuten, der nächste Kauf darf aber nicht auf Kredit
        # gehen. Beides gilt für den ganzen Lauf, auch nach einem Verbindungsabbruch.
        self._bar_start: Decimal | None = None
        self._bar_bewegung = ZERO

    def close(self) -> None:
        ib, self._ib = self._ib, None
        if ib is not None:
            ib.disconnect()

    # --- Schnittstelle `Broker` ---------------------------------------------------------

    def account_value(self) -> Decimal:
        with _broker_fehler():
            return self._dollar("NetLiquidation")

    def cash(self) -> Decimal:
        with _broker_fehler():
            if self._bar_start is None:
                # Käufe danach lesen: Was dazwischen ausgeführt wird, zählt so mit.
                gemeldet = self._dollar("TotalCashBalance")
                self._bar_start = gemeldet - self._frisch_gekauft()
            return self._bar_start + self._bar_bewegung

    def positions(self) -> dict[str, Decimal]:
        """Alles außer US-Aktien steht unter `FREMD:…`: Es hält das Konto an, statt zu fehlen."""
        with _broker_fehler():
            result: dict[str, Decimal] = {}
            for p in self._verbindung().reqPositions():
                if p.account != self._konto or not p.position:
                    continue
                c = p.contract
                if c.secType == "STK" and c.currency == "USD":
                    name = _ticker(c.symbol)
                else:
                    name = f"{FREMD}{c.secType}:{c.localSymbol or c.symbol}"
                result[name] = result.get(name, ZERO) + p.position
            return result

    def place_order(
        self, client_order_id: str, ticker: str, side: Side, quantity: Decimal
    ) -> BrokerOrder:
        side = Side(side)
        try:
            with _broker_fehler():
                ib = self._verbindung()
                bekannt = self._stand(client_order_id, quantity)
                if bekannt is not None:
                    return bekannt
                contract = self._pruefen(ticker, side, quantity)
                order = _market_order(client_order_id, side, quantity, self._konto)
                self.cash()  # Stand vor der Order merken
        except _Abgelehnt as error:
            return BrokerOrder(client_order_id, ticker, side, quantity, OrderStatus.REJECTED,
                               reason=f"nicht gesendet: {error}")
        except BrokerError as error:
            raise NotSent(str(error)) from error
        try:
            with _broker_fehler():
                trade = ib.placeOrder(contract, order)
                gewartet = 0.0
                while not trade.isDone() and gewartet < WARTEN:
                    ib.sleep(0.5)
                    gewartet += 0.5
                stand = self._stand(client_order_id, quantity)
        except BrokerError as error:
            raise OutcomeUnknown(str(error)) from error
        if stand is None:
            grund = _ablehnung(trade)
            if grund is None:
                raise OutcomeUnknown("IBKR hat die Order nicht bestätigt")
            return BrokerOrder(client_order_id, ticker, side, quantity, OrderStatus.REJECTED,
                               reason=grund)
        if stand.filled_quantity:
            betrag = stand.filled_quantity * stand.avg_price
            self._bar_bewegung += -betrag if side is Side.BUY else betrag
        return stand

    def order_status(
        self, client_order_id: str, *, seit: datetime | None = None,
        stueck: Decimal | None = None,
    ) -> BrokerOrder | None:
        with _broker_fehler():
            stand = self._stand(client_order_id, stueck)
            voll = stand is not None and stand.status is OrderStatus.FILLED
            if not voll and not self._belegbar(seit):
                # Auch „storniert, 0 Stück“ wäre falsch, wenn nur die Ausführungen fehlen.
                raise NotProvable("Das Gateway kann nicht belegen, was aus der Order wurde: Sie "
                                  "stammt nicht von heute")
            return stand

    # --- Verbindung ---------------------------------------------------------------------

    def _verbindung(self):
        if self._ib is not None and self._ib.isConnected():
            return self._ib
        zugang = self._zugang()
        if not zugang.konto.startswith("DU") or zugang.port in ECHTGELD_PORTS:
            raise BrokerError("Nur Paper-Konten (DU…) am Paper-Port sind erlaubt")
        ib = self._neues_ib()
        try:
            _verbinden(ib, zugang)
            if list(ib.managedAccounts()) != [zugang.konto]:
                raise BrokerError("Am Gateway ist nicht genau das Konto aus "
                                  "FINANCE_AI_IBKR_ACCOUNT angemeldet")
        except BaseException:
            ib.disconnect()
            raise
        self._ib, self._konto = ib, zugang.konto
        return ib

    def _dollar(self, tag: str) -> Decimal:
        betraege = {
            w.currency: Decimal(w.value)
            for w in self._verbindung().accountValues(self._konto) if w.tag == tag
        }
        fremd = sorted(w for w, betrag in betraege.items() if w not in ("USD", "BASE") and betrag)
        if fremd or "USD" not in betraege:
            raise BrokerError(f"{tag} liegt nicht nur in USD vor ({', '.join(fremd) or 'kein USD'}"
                              "). Das Konto braucht USD als Basiswährung und nur Dollar")
        return betraege["USD"]

    def _frisch_gekauft(self) -> Decimal:
        """Preis der Käufe, die im gemeldeten Bargeld noch fehlen können.

        Verkäufe bleiben außen vor: Ihr Geld kommt dann eben einen Lauf später an.
        """
        ab = self._verbindung().reqCurrentTime() - BARGELD_VERZUG
        return sum((
            f.execution.shares * f.execution.price for f in self._ausfuehrungen()
            if f.execution.side == "BOT" and f.execution.time >= ab
        ), ZERO)

    # --- Vor dem Senden -----------------------------------------------------------------

    def _pruefen(self, ticker: str, side: Side, quantity: Decimal):
        """Der Vertrag zur Order. `_Abgelehnt`, wenn sie so nie hinausgehen darf."""
        from ib_async import RequestError, Stock

        if quantity <= 0 or quantity != quantity.to_integral_value():
            raise _Abgelehnt("Es gehen nur ganze Stück")
        symbol = _symbol(ticker)
        if _ticker(symbol) != ticker:
            # Der Bestand käme unter einem anderen Namen zurück und hielte das Konto an.
            raise _Abgelehnt(f"Schreibweise von {ticker}, erwartet {_ticker(symbol)}")
        ib = self._verbindung()
        try:
            contract = ib.qualifyContracts(Stock(symbol, "SMART", "USD"))[0]
        except RequestError as error:
            if error.code != CODE_UNBEKANNT:
                raise
            contract = None
        if contract is None:
            raise _Abgelehnt(f"{ticker} ist bei IBKR unbekannt oder nicht eindeutig")
        if side is Side.SELL:
            # Erst die offenen Verkäufe: Füllt sich einer zwischen den Abfragen, zählt
            # er doppelt. Umgekehrt fehlte er ganz, und das wäre ein Leerverkauf.
            offen = self._offene_verkaeufe(symbol)
            frei = self.positions().get(ticker, ZERO) - offen
            if quantity > frei:
                raise _Abgelehnt(f"Nur {frei} Stück {ticker} sind frei, kein Leerverkauf")
        # Zuletzt, mit der Uhr von IBKR: Die Abfragen davor können gedauert haben.
        if not boerse_offen(ib.reqCurrentTime()):
            raise BrokerError("Die Börse ist geschlossen oder schließt gleich")
        return contract

    def _offene_verkaeufe(self, symbol: str) -> Decimal:
        ausgefuehrt: dict[int, Decimal] = {}
        offen = self._verbindung().reqAllOpenOrders()
        for fill in self._ausfuehrungen():
            ex = fill.execution
            ausgefuehrt[ex.permId] = ausgefuehrt.get(ex.permId, ZERO) + ex.shares
        return sum((
            max(ZERO, (t.order.totalQuantity or ZERO) - ausgefuehrt.get(t.order.permId, ZERO))
            for t in offen
            if t.order.action == "SELL" and t.contract.secType == "STK"
            and t.contract.symbol == symbol
        ), ZERO)

    # --- Status -------------------------------------------------------------------------

    def _belegbar(self, seit: datetime | None) -> bool:
        if seit is None:
            return False
        jetzt = self._verbindung().reqCurrentTime()
        return all(seit.astimezone(zone).date() == jetzt.astimezone(zone).date()
                   for zone in (NEW_YORK, self._ortszeit))

    def _ausfuehrungen(self) -> list:
        """Ausführungen des Kontos. Eine Korrektur ersetzt das Original.

        Beide haben dieselbe ID bis auf die Ziffern nach dem letzten Punkt.
        """
        from ib_async import ExecutionFilter

        neueste: dict[str, tuple[int, object]] = {}
        # Sieben Tage liefert das Gateway vielleicht nicht. Kommt mehr, hilft es,
        # verlassen darf sich darauf niemand (`_belegbar`).
        for fill in self._verbindung().reqExecutions(
            ExecutionFilter(acctCode=self._konto, lastNDays=7)
        ):
            ex = fill.execution
            if ex.acctNumber != self._konto or fill.contract.secType == "BAG":
                continue
            if not ex.shares or ex.price is None:
                raise BrokerError("IBKR meldet eine Ausführung ohne Stückzahl oder Kurs")
            stamm, _, nummer = ex.execId.rpartition(".")
            fassung = int(nummer) if nummer.isdigit() else 0
            if stamm not in neueste or fassung > neueste[stamm][0]:
                neueste[stamm] = (fassung, fill)
        return [fill for _, fill in neueste.values()]

    def _stand(self, client_order_id: str, stueck: Decimal | None) -> BrokerOrder | None:
        """Stand aus offenen Orders, beendeten Orders und Ausführungen. None: nirgends."""
        ib = self._verbindung()
        # Ausführungen zuletzt: Was während der Abfragen ausgeführt wird, zählt mit.
        offen = [t for t in ib.reqAllOpenOrders() if t.order.orderRef == client_order_id]
        fertig = [t for t in ib.reqCompletedOrders(True) if t.order.orderRef == client_order_id]
        fills = [f for f in self._ausfuehrungen() if f.execution.orderRef == client_order_id]
        ausgefuehrt = [f.execution for f in fills]
        orders = offen + fertig
        if not orders and not ausgefuehrt:
            return None
        nummern = {t.order.permId for t in orders} | {ex.permId for ex in ausgefuehrt}
        nummern.discard(0)
        if len(nummern) > 1:
            raise BrokerError(f"IBKR führt die Order {client_order_id} mehrfach")

        summe = sum((ex.shares for ex in ausgefuehrt), ZERO)
        if stueck is None and orders:
            stueck = orders[0].order.totalQuantity or None
        if stueck is not None and summe > stueck:
            raise BrokerError(f"IBKR hat mehr ausgeführt als bestellt: {summe} statt {stueck}")
        if orders:
            symbol, kauf = orders[0].contract.symbol, orders[0].order.action == "BUY"
        else:
            # Eine Market-Order kann ohne jede Statusmeldung ausgeführt sein.
            symbol, kauf = fills[0].contract.symbol, ausgefuehrt[0].side == "BOT"
        status, grund = _status(offen, fertig, summe, stueck)
        betrag = sum((ex.shares * ex.price for ex in ausgefuehrt), ZERO)
        return BrokerOrder(
            client_order_id, _ticker(symbol), Side.BUY if kauf else Side.SELL,
            summe if stueck is None else stueck, status,
            filled_quantity=summe, avg_price=betrag / summe if summe else None,
            reason=grund, broker_order_id=str(nummern.pop()) if nummern else None,
        )


def _status(offen, fertig, summe: Decimal, stueck: Decimal | None) -> tuple[OrderStatus, str]:
    """Endgültig nur, wenn alles zusammenpasst. Sonst klärt es die nächste Abfrage."""
    if stueck is not None and summe == stueck:
        return OrderStatus.FILLED, ""
    vorlaeufig = OrderStatus.PARTIALLY_FILLED if summe else OrderStatus.OPEN
    if offen or not fertig:
        return vorlaeufig, ""
    trade = fertig[0]
    if trade.orderStatus.status == "Filled" or (trade.order.filledQuantity or ZERO) > summe:
        return vorlaeufig, "IBKR meldet mehr Stück, als Ausführungen vorliegen"
    grund = " ".join(e.message for e in trade.log if e.message)
    if trade.orderStatus.status == "Inactive" and not summe:
        return OrderStatus.REJECTED, grund or "von IBKR nicht angenommen"
    return OrderStatus.CANCELLED, grund


def _ablehnung(trade) -> str | None:
    """Text der Ablehnung. None, wenn IBKR keinen Fehler zur Order gemeldet hat."""
    if trade.orderStatus.status not in ("Cancelled", "Inactive"):
        return None
    for eintrag in reversed(trade.log):
        if eintrag.errorCode and eintrag.errorCode != CODE_STORNIERT:
            return f"IBKR {eintrag.errorCode}: {eintrag.message}"
    return None


def _symbol(ticker: str) -> str:
    """IBKR trennt Aktiengattungen mit Leerzeichen: BRK-B heißt dort BRK B."""
    return ticker.replace(".", " ").replace("-", " ").replace("/", " ")


def _ticker(symbol: str) -> str:
    """Schreibweise von Yahoo. Nur unter ihr gibt es Kurse und damit Orders."""
    return symbol.replace(" ", "-")


def _neues_ib():
    try:
        from ib_async import IB
    except ImportError as error:
        raise BrokerError('ib_async fehlt: pip install -e ".[ibkr]"') from error
    ib = IB()
    ib.RequestTimeout = TIMEOUT
    # Sonst kommt eine abgelehnte Abfrage als leere Liste zurück.
    ib.RaiseRequestErrors = True
    return ib


def _verbinden(ib, zugang: IbkrZugang) -> None:
    from ib_async import StartupFetch

    ib.connect(
        HOST, zugang.port, clientId=CLIENT_ID, timeout=TIMEOUT, account=zugang.konto,
        # Sonst wird eine gescheiterte Abfrage nur geloggt und der Bestand ist leer.
        raiseSyncErrors=True,
        fetchFields=StartupFetch.POSITIONS | StartupFetch.ACCOUNT_UPDATES,
    )


def _market_order(client_order_id: str, side: Side, quantity: Decimal, konto: str):
    from ib_async import MarketOrder

    return MarketOrder(
        "BUY" if side is Side.BUY else "SELL", quantity,
        orderRef=client_order_id, account=konto, tif="DAY", outsideRth=False,
    )


@contextmanager
def _broker_fehler() -> Iterator[None]:
    try:
        yield
    except BrokerError:
        raise
    # CancelledError ist keine Exception: Sie bräche sonst den ganzen Lauf ab.
    except (Exception, asyncio.CancelledError) as error:
        raise BrokerError(f"{type(error).__name__}: {error}") from error
