"""IBKR-Adapter gegen ein Schein-Gateway. Es nutzt die echten Datentypen von ib_async."""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

ib_async = pytest.importorskip("ib_async")

from ib_async import (  # noqa: E402
    AccountValue,
    CommissionReport,
    Contract,
    Execution,
    Fill,
    Order,
    OrderStatus as IbStatus,
    Position,
    Stock,
    Trade,
    TradeLogEntry,
)

from finance_ai.broker import (  # noqa: E402
    BrokerError,
    NotProvable,
    NotSent,
    OrderStatus,
    OutcomeUnknown,
)
from finance_ai.broker.ibkr import IbkrBroker  # noqa: E402
from finance_ai.broker.journal import OrderJournal  # noqa: E402
from finance_ai.config import IbkrZugang  # noqa: E402
from finance_ai.core import storage  # noqa: E402
from finance_ai.core.models import Side  # noqa: E402
from finance_ai.core.models import Order as EigeneOrder  # noqa: E402

KONTO = "DU0000001"
T0 = datetime(2026, 11, 24, 15, 0, tzinfo=UTC)  # Dienstag, 10 Uhr in New York


def werte(netto="10000", bar="10000", waehrung="USD", **weitere):
    zeilen = [("NetLiquidation", netto, waehrung), ("TotalCashBalance", bar, "BASE"),
              ("TotalCashBalance", bar, waehrung)]
    zeilen += [("TotalCashBalance", betrag, w) for w, betrag in weitere.items()]
    return [AccountValue(KONTO, tag, wert, w, "") for tag, wert, w in zeilen]


class Gateway:
    """Verhält sich wie `ib_async.IB`, soweit der Adapter es nutzt."""

    def __init__(self):
        self.konten = [KONTO]
        self.werte = werte()
        self.bestand: list[Position] = []
        self.offen: list[Trade] = []
        self.fertig: list[Trade] = []
        self.fills: list[Fill] = []
        self.jetzt = T0
        self.antwort = "ausfuehren"
        self.kurs = D(10)
        self.gesendet: list[tuple[Contract, Order]] = []
        self.verbindungen = 0
        self.abfragen: list[str] = []
        self.kaputt: set[str] = set()
        self.verbunden = False

    def _abfrage(self, name):
        self.abfragen.append(name)
        if name in self.kaputt:
            raise TimeoutError(name)

    def connect(self, host, port, clientId, **kw):
        assert host == "127.0.0.1" and clientId != 0 and kw["raiseSyncErrors"]
        self.verbindungen += 1
        if "connect" in self.kaputt:
            raise ConnectionRefusedError("kein Gateway")
        self.verbunden = True

    def isConnected(self):
        return self.verbunden

    def disconnect(self):
        self.verbunden = False

    def managedAccounts(self):
        return self.konten

    def accountValues(self, account=""):
        self._abfrage("werte")
        return [w for w in self.werte if w.account == account]

    def reqPositions(self):
        self._abfrage("bestand")
        return self.bestand

    def reqAllOpenOrders(self):
        self._abfrage("offen")
        return self.offen

    def reqCompletedOrders(self, apiOnly):
        self._abfrage("fertig")
        return self.fertig

    def reqExecutions(self, execFilter):
        self._abfrage("fills")
        assert execFilter.acctCode == KONTO
        return self.fills

    def reqCurrentTime(self):
        self._abfrage("uhr")
        return self.jetzt

    def qualifyContracts(self, contract):
        self._abfrage("vertrag")
        if contract.symbol == "MEHRDEUTIG":
            return [None]
        if contract.symbol == "GIBTSNICHT":  # mit `RaiseRequestErrors`
            raise ib_async.RequestError(7, 200, "No security definition has been found")
        if "vertrag-code" in self.kaputt:
            raise ib_async.RequestError(7, 504, "Not connected")
        contract.conId = 1
        return [contract]

    def sleep(self, sekunden):
        self.jetzt += timedelta(seconds=sekunden)

    def placeOrder(self, contract, order):
        self.gesendet.append((contract, order))
        order.orderId = order.permId = len(self.gesendet)
        t = trade(order.orderRef, order.action, order.totalQuantity, "PendingSubmit",
                  symbol=contract.symbol, perm=order.permId)
        t.serverOrder = None
        if self.antwort == "ausfuehren":
            t.orderStatus.status, t.serverOrder = "Filled", order
            self.fertig.append(t)
            self.fills.append(fill(order.orderRef, order.totalQuantity, self.kurs,
                                   seite="BOT" if order.action == "BUY" else "SLD",
                                   symbol=contract.symbol, perm=order.permId, zeit=self.jetzt))
        elif self.antwort == "offen":
            t.orderStatus.status, t.serverOrder = "Submitted", order
            self.offen.append(t)
        elif self.antwort == "ablehnen":
            t.orderStatus.status = "Cancelled"
            t.log.append(TradeLogEntry(T0, "Cancelled", "Order rejected", 201))
        elif self.antwort == "abbruch":
            raise ConnectionError("Verbindung weg")
        return t  # "stumm": nur der lokale Stand PendingSubmit


def trade(ref, seite="BUY", stueck=100, status="Submitted", symbol="AAA", perm=1, gefuellt=None):
    order = Order(orderRef=ref, action=seite, totalQuantity=D(stueck), permId=perm,
                  filledQuantity=None if gefuellt is None else D(gefuellt))
    return Trade(Stock(symbol, "SMART", "USD"), order, IbStatus(status=status), [], [], order)


def fill(ref, stueck, kurs=10, exec_id=None, seite="BOT", symbol="AAA", perm=1, zeit=T0):
    fill.n += 1
    ex = Execution(execId=exec_id or f"0000.{fill.n}.01", acctNumber=KONTO, side=seite,
                   shares=D(stueck), price=D(kurs), permId=perm, orderRef=ref, time=zeit)
    return Fill(Stock(symbol, "SMART", "USD"), ex, CommissionReport(), zeit)


fill.n = 0


def position(symbol="AAA", stueck=100, contract=None):
    return Position(KONTO, contract or Stock(symbol, "SMART", "USD"), D(stueck), D(10))


@pytest.fixture
def gw():
    return Gateway()


@pytest.fixture
def broker(gw):
    return IbkrBroker(lambda: IbkrZugang(KONTO, 4002), lambda: gw, ortszeit=UTC)


# --- Verbindung und Sicherung ----------------------------------------------------------


def test_verbindet_erst_bei_der_ersten_abfrage_und_nur_einmal(gw, broker):
    assert gw.verbindungen == 0
    broker.account_value()
    broker.cash()
    assert gw.verbindungen == 1
    broker.close()
    assert not gw.verbunden


def test_close_ohne_verbindung_verbindet_nicht(gw, broker):
    broker.close()
    assert gw.verbindungen == 0


@pytest.mark.parametrize("konto, port", [("U1234567", 4002), (KONTO, 4001), (KONTO, 7496)])
def test_echtes_konto_oder_echter_port_wird_vor_dem_verbinden_abgelehnt(gw, konto, port):
    with pytest.raises(BrokerError, match="Paper"):
        IbkrBroker(lambda: IbkrZugang(konto, port), lambda: gw).account_value()
    assert gw.verbindungen == 0


@pytest.mark.parametrize("konten", [["U1234567"], [KONTO, "DU0000002"], []])
def test_anderes_konto_am_gateway_trennt_vor_jeder_abfrage(gw, broker, konten):
    gw.konten = konten
    with pytest.raises(BrokerError, match="Konto"):
        broker.account_value()
    assert gw.abfragen == [] and not gw.verbunden


def test_fehler_nennen_die_kontonummer_nicht(gw, broker):
    gw.konten = ["U1234567"]
    with pytest.raises(BrokerError) as fehler:
        broker.account_value()
    assert KONTO not in str(fehler.value) and "U1234567" not in str(fehler.value)


def test_fehler_der_bibliothek_werden_broker_fehler(gw, broker):
    gw.kaputt = {"connect"}
    with pytest.raises(BrokerError, match="ConnectionRefusedError"):
        broker.positions()
    gw.kaputt = {"bestand"}
    with pytest.raises(BrokerError, match="TimeoutError"):
        broker.positions()


# --- Kontowert, Bargeld, Bestand -------------------------------------------------------


def test_kontowert_und_bargeld_in_dollar(gw, broker):
    gw.werte = werte("12345.67", "5000.5", EUR="0")
    assert (broker.account_value(), broker.cash()) == (D("12345.67"), D("5000.5"))


def test_andere_basiswaehrung_ist_ein_fehler(gw, broker):
    gw.werte = werte(waehrung="EUR")
    with pytest.raises(BrokerError, match="USD"):
        broker.account_value()


def test_bargeld_in_fremder_waehrung_ist_ein_fehler(gw, broker):
    gw.werte = werte(EUR="3.5")
    with pytest.raises(BrokerError, match="EUR"):
        broker.cash()


def test_eigene_ausfuehrungen_aendern_das_bargeld_sofort(gw, broker):
    """IBKR schickt neue Kontowerte erst nach Minuten. Der nächste Kauf darf nicht darauf bauen."""
    gw.bestand = [position("BBB", 10)]
    assert broker.cash() == 10000
    broker.place_order("k", "AAA", Side.BUY, D(100))
    assert broker.cash() == 9000
    broker.place_order("v", "BBB", Side.SELL, D(10))
    assert broker.cash() == 9100


def test_eigener_kauf_bleibt_nach_verbindungsabbruch_abgezogen(gw, broker):
    broker.place_order("k", "AAA", Side.BUY, D(900))
    gw.verbunden = False
    assert broker.positions() == {} and gw.verbindungen == 2
    assert broker.cash() == 1000


def neuer_lauf(gw):
    """Jeder Lauf hat seinen eigenen Adapter."""
    return IbkrBroker(lambda: IbkrZugang(KONTO, 4002), lambda: gw, ortszeit=UTC)


def test_naechster_lauf_gibt_geld_nicht_noch_einmal_aus(gw, broker):
    """IBKR meldet nach dem Kauf noch das alte Bargeld."""
    broker.place_order("k", "AAA", Side.BUY, D(900))
    gw.jetzt += timedelta(minutes=2)
    assert neuer_lauf(gw).cash() == 1000


def test_aeltere_kaeufe_und_verkaeufe_aendern_das_gemeldete_bargeld_nicht(gw):
    gw.fills = [fill("alt", 900, zeit=T0 - timedelta(hours=1)), fill("v", 50, seite="SLD")]
    assert neuer_lauf(gw).cash() == 10000


def test_bestand_je_ticker_ohne_nullen(gw, broker):
    gw.bestand = [position("AAA", 5), position("BBB", 0), position("BRK B", 2)]
    assert broker.positions() == {"AAA": D(5), "BRK-B": D(2)}


def test_fremde_positionen_werden_gemeldet_und_nicht_verschwiegen(gw, broker):
    option = Contract(secType="OPT", localSymbol="AAA  270115C00010000", symbol="AAA",
                      currency="USD")
    euro = Stock("SAP", "IBIS", "EUR", localSymbol="SAP")
    gw.bestand = [position("AAA", 5), position(contract=option, stueck=1),
                  position(contract=euro, stueck=3)]
    assert broker.positions() == {
        "AAA": D(5), "FREMD:OPT:AAA  270115C00010000": D(1), "FREMD:STK:SAP": D(3),
    }


# --- Senden ----------------------------------------------------------------------------


def test_kauf_geht_als_market_order_fuer_den_tag_hinaus(gw, broker):
    """BRK-B ist die Schreibweise von Yahoo: Nur dafür gibt es Kurse und damit Orders."""
    ergebnis = broker.place_order("c1", "BRK-B", Side.BUY, D(3))
    (contract, order), = gw.gesendet
    assert (contract.symbol, contract.secType, contract.exchange, contract.currency) == (
        "BRK B", "STK", "SMART", "USD")
    assert (order.orderType, order.action, order.totalQuantity) == ("MKT", "BUY", D(3))
    assert (order.tif, order.outsideRth, order.account, order.orderRef) == ("DAY", False, KONTO, "c1")
    assert (ergebnis.status, ergebnis.filled_quantity, ergebnis.avg_price) == (
        OrderStatus.FILLED, D(3), D(10))
    assert ergebnis.broker_order_id == "1" and ergebnis.ticker == "BRK-B"


def test_angenommene_order_ohne_ausfuehrung_ist_offen(gw, broker):
    gw.antwort = "offen"
    assert broker.place_order("c1", "AAA", Side.BUY, D(3)).status is OrderStatus.OPEN


def test_ablehnung_mit_fehlercode(gw, broker):
    gw.antwort = "ablehnen"
    ergebnis = broker.place_order("c1", "AAA", Side.BUY, D(3))
    assert ergebnis.status is OrderStatus.REJECTED
    assert "201" in ergebnis.reason and "Order rejected" in ergebnis.reason


@pytest.mark.parametrize("antwort", ["stumm", "abbruch"])
def test_ohne_bestaetigung_bleibt_der_ausgang_unklar(gw, broker, antwort):
    gw.antwort = antwort
    with pytest.raises(OutcomeUnknown):
        broker.place_order("c1", "AAA", Side.BUY, D(3))
    assert len(gw.gesendet) == 1


def test_ablehnung_ohne_pruefbare_gegenprobe_bleibt_unklar(gw, broker):
    """Der Fehler allein beweist nichts, wenn die Abfrage danach scheitert."""
    gw.antwort = "ablehnen"
    senden = gw.placeOrder

    def dann_kaputt(contract, order):
        gw.kaputt = {"offen"}
        return senden(contract, order)

    gw.placeOrder = dann_kaputt
    with pytest.raises(OutcomeUnknown):
        broker.place_order("c1", "AAA", Side.BUY, D(3))


def test_schon_bekannte_order_geht_nicht_noch_einmal_hinaus(gw, broker):
    gw.offen = [trade("c1", stueck=3)]
    assert broker.place_order("c1", "AAA", Side.BUY, D(3)).status is OrderStatus.OPEN
    assert gw.gesendet == []


@pytest.mark.parametrize("ticker, stueck, grund", [
    ("GIBTSNICHT", D(1), "GIBTSNICHT"), ("MEHRDEUTIG", D(1), "MEHRDEUTIG"),
    ("AAA", D("1.5"), "ganze"), ("BRK.B", D(1), "Schreibweise"),
])
def test_nicht_sendbare_order_wird_lokal_abgelehnt(gw, broker, ticker, stueck, grund):
    ergebnis = broker.place_order("c1", ticker, Side.BUY, stueck)
    assert ergebnis.status is OrderStatus.REJECTED and grund in ergebnis.reason
    assert "nicht gesendet" in ergebnis.reason and gw.gesendet == []


def test_nach_schluss_geht_nichts_mehr_hinaus(gw, broker):
    """Eine Market-Order nach Schluss würde erst zur nächsten Eröffnung ausgeführt."""
    gw.jetzt = datetime(2026, 11, 24, 20, 57, tzinfo=UTC)
    with pytest.raises(NotSent, match="Börse"):
        broker.place_order("c1", "AAA", Side.BUY, D(1))
    assert gw.gesendet == []


def test_kein_leerverkauf(gw, broker):
    gw.bestand = [position("AAA", 100)]
    gw.offen = [trade("anderer", "SELL", 60)]
    gw.fills = [fill("anderer", 20, seite="SLD")]
    # 100 im Bestand, 20 der 60 sind schon verkauft und dort abgezogen: 60 sind frei.
    assert broker.place_order("c1", "AAA", Side.SELL, D(61)).status is OrderStatus.REJECTED
    assert gw.gesendet == []
    assert broker.place_order("c2", "AAA", Side.SELL, D(60)).status is OrderStatus.FILLED


def test_kein_leerverkauf_wenn_sich_ein_verkauf_waehrend_der_pruefung_fuellt(gw, broker):
    """Zwischen zwei Abfragen kann der offene Verkauf fertig werden. Er muss einmal zählen."""
    gw.bestand, gw.offen = [position("AAA", 100)], [trade("tws", "SELL", 100, perm=9)]
    bestand, offen, gelesen = gw.reqPositions, gw.reqAllOpenOrders, []

    def erst_danach_gefuellt(name, abfrage):
        antwort = abfrage()
        gelesen.append(name)
        # Die erste Abfrage im Bestandscheck sieht den alten Stand, die nächste den neuen.
        if "vertrag" in gw.abfragen and gw.offen:
            gw.bestand, gw.offen = [], []
            gw.fills = [fill("tws", 100, seite="SLD", perm=9)]
        return antwort

    gw.reqPositions = lambda: erst_danach_gefuellt("bestand", bestand)
    gw.reqAllOpenOrders = lambda: erst_danach_gefuellt("offen", offen)
    assert broker.place_order("c1", "AAA", Side.SELL, D(100)).status is OrderStatus.REJECTED
    assert gelesen and gw.gesendet == []


@pytest.mark.parametrize("kaputt", [
    "connect", "offen", "fertig", "fills", "vertrag", "vertrag-code", "bestand", "werte", "uhr",
])
def test_stoerung_vor_dem_senden_ist_keine_ablehnung(gw, broker, kaputt):
    """Eine Ablehnung wäre endgültig, die Order ginge nie wieder hinaus."""
    gw.bestand = [position("AAA", 5)]
    gw.kaputt = {kaputt}
    with pytest.raises(NotSent):
        broker.place_order("c1", "AAA", Side.SELL, D(5))
    assert gw.gesendet == []
    gw.kaputt = set()
    assert broker.place_order("c1", "AAA", Side.SELL, D(5)).status is OrderStatus.FILLED


# --- Status ----------------------------------------------------------------------------


def stand(broker, stueck=100, seit=T0):
    return broker.order_status("c1", seit=seit, stueck=D(stueck))


def test_teilausfuehrung_einer_offenen_order(gw, broker):
    gw.offen = [trade("c1")]
    gw.fills = [fill("c1", 30, 10), fill("c1", 10, 14), fill("fremd", 5, perm=9)]
    ergebnis = stand(broker)
    assert (ergebnis.status, ergebnis.filled_quantity, ergebnis.avg_price) == (
        OrderStatus.PARTIALLY_FILLED, D(40), D(11))


def test_korrektur_ersetzt_die_urspruengliche_ausfuehrung(gw, broker):
    gw.fertig = [trade("c1", status="Filled")]
    gw.fills = [fill("c1", 100, 10, "0001.7.02"), fill("c1", 100, 11, "0001.7.01")]
    ergebnis = stand(broker)
    assert (ergebnis.status, ergebnis.filled_quantity, ergebnis.avg_price) == (
        OrderStatus.FILLED, D(100), D(10))


def test_ausfuehrung_ohne_jede_statusmeldung_zaehlt(gw, broker):
    gw.fills = [fill("c1", 100)]
    assert stand(broker).status is OrderStatus.FILLED


def test_teil_ohne_order_bleibt_vorlaeufig(gw, broker):
    gw.fills = [fill("c1", 40)]
    assert stand(broker).status is OrderStatus.PARTIALLY_FILLED


@pytest.mark.parametrize("status, stueck, erwartet", [
    ("Cancelled", 0, OrderStatus.CANCELLED), ("Cancelled", 40, OrderStatus.CANCELLED),
    ("Inactive", 0, OrderStatus.REJECTED), ("Inactive", 40, OrderStatus.CANCELLED),
])
def test_beendete_order(gw, broker, status, stueck, erwartet):
    gw.fertig = [trade("c1", status=status)]
    gw.fills = [fill("c1", stueck)] if stueck else []
    ergebnis = stand(broker)
    assert (ergebnis.status, ergebnis.filled_quantity) == (erwartet, D(stueck))


def test_ausgefuehrt_ohne_passende_ausfuehrungen_ist_nicht_endgueltig(gw, broker):
    gw.fertig = [trade("c1", status="Filled")]
    gw.fills = [fill("c1", 40)]
    assert stand(broker).status is OrderStatus.PARTIALLY_FILLED
    gw.fertig = [trade("c1", status="Cancelled", gefuellt=60)]
    assert stand(broker).status is OrderStatus.PARTIALLY_FILLED


def test_offen_schlaegt_beendet(gw, broker):
    gw.offen, gw.fertig = [trade("c1", status="Inactive")], [trade("c1", status="Cancelled")]
    assert stand(broker).status is OrderStatus.OPEN


def test_zwei_orders_unter_einer_id_sind_ein_fehler(gw, broker):
    gw.fertig = [trade("c1", perm=1, status="Filled")]
    gw.offen = [trade("c1", perm=2)]
    with pytest.raises(BrokerError, match="mehrfach"):
        stand(broker)


def test_mehr_ausgefuehrt_als_bestellt_ist_ein_fehler(gw, broker):
    gw.fills = [fill("c1", 101)]
    with pytest.raises(BrokerError, match="mehr"):
        stand(broker)


@pytest.mark.parametrize("kaputt", ["offen", "fertig", "fills"])
def test_gescheiterte_abfrage_heisst_nicht_unbekannt(gw, broker, kaputt):
    gw.kaputt = {kaputt}
    with pytest.raises(BrokerError):
        stand(broker)


def test_unbekannt_nur_am_selben_tag(gw, broker):
    """Ab Mitternacht zeigt das Gateway frühere Ausführungen womöglich nicht mehr."""
    gw.jetzt = T0 + timedelta(hours=2)
    assert stand(broker) is None
    gw.jetzt = T0 + timedelta(days=1)
    with pytest.raises(NotProvable, match="belegen"):
        stand(broker)
    with pytest.raises(NotProvable, match="belegen"):
        stand(broker, seit=None)


def test_am_folgetag_zaehlt_nur_die_volle_ausfuehrung(gw, broker):
    """Fehlen die Ausführungen von gestern, sähe ein Teilkauf wie 0 Stück aus, und das endgültig."""
    gw.fertig = [trade("c1", status="Cancelled")]
    gw.jetzt = T0 + timedelta(days=1)
    with pytest.raises(NotProvable, match="belegen"):
        stand(broker)
    gw.fertig, gw.fills = [], [fill("c1", 100)]
    assert stand(broker).status is OrderStatus.FILLED


def test_stand_nennt_den_ticker_auch_ohne_order(gw, broker):
    gw.fills = [fill("c1", 100, symbol="BRK B")]
    assert stand(broker).ticker == "BRK-B"


def test_mitternacht_gilt_auch_am_ort_des_gateways(gw):
    broker = IbkrBroker(lambda: IbkrZugang(KONTO, 4002), lambda: gw,
                        ortszeit=timezone(timedelta(hours=1)))
    gw.jetzt = T0 + timedelta(hours=8, minutes=30)  # 00:30 in Berlin, 18:30 in New York
    with pytest.raises(NotProvable, match="belegen"):
        stand(broker)


# --- Mit dem Journal -------------------------------------------------------------------


@pytest.fixture
def journal(broker):
    conn = storage.connect()
    yield OrderJournal(conn, broker, "paper")
    conn.close()


def eigene_order():
    return EigeneOrder("p/main", "AAA", Side.BUY, D(100), T0, ("s",), "Test")


def test_unklare_order_wird_ueber_nacht_nicht_verloren_gegeben(gw, journal):
    gw.antwort = "stumm"
    order = eigene_order()
    assert journal.send(order, T0).status is OrderStatus.PENDING
    gw.jetzt = T0 + timedelta(days=8)
    journal.sync(gw.jetzt)
    journal.close_forgotten(gw.jetzt)
    assert journal.send(order, gw.jetzt).status is OrderStatus.PENDING
    assert len(gw.gesendet) == 1


def test_unklare_order_klaert_sich_ueber_die_ausfuehrungen(gw, journal):
    gw.antwort = "stumm"
    order = eigene_order()
    journal.send(order, T0)
    gw.fills = [fill(order.id, 100)]
    gw.jetzt = T0 + timedelta(hours=1)
    journal.sync(gw.jetzt)
    assert journal.get(order.id).status is OrderStatus.FILLED


def test_echte_bibliothek_hat_alle_genutzten_methoden():
    genutzt = [n for n in vars(Gateway) if not n.startswith("_")]
    assert [n for n in genutzt if not hasattr(ib_async.IB, n)] == []


def test_vorgabe_verbindung_wirft_bei_gescheiterten_abfragen():
    from finance_ai.broker.ibkr import _neues_ib

    ib = _neues_ib()
    assert ib.RaiseRequestErrors and ib.RequestTimeout > 0
    assert isinstance(ib, ib_async.IB)
