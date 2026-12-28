from decimal import Decimal
from decimal import Decimal as D

import pytest

from finance_ai.broker import (
    Broker,
    BrokerOrder,
    FakeBroker,
    KuendbarerBroker,
    OrderStatus,
    OutcomeUnknown,
)
from finance_ai.core.models import Side


@pytest.fixture
def broker():
    return FakeBroker(cash=Decimal(1000), prices={"ABCD": Decimal(10), "XYZ": Decimal(50)})


def test_fake_broker_erfuellt_die_schnittstelle(broker):
    assert isinstance(broker, Broker)


def test_kauf_wird_ausgefuehrt_und_aendert_konto(broker):
    result = broker.place_order("c1", "abcd", Side.BUY, Decimal(20))

    assert result == BrokerOrder(
        client_order_id="c1", ticker="ABCD", side=Side.BUY, quantity=Decimal(20),
        status=OrderStatus.FILLED, filled_quantity=Decimal(20), avg_price=Decimal(10),
        broker_order_id="fake-1",
    )
    assert broker.cash() == Decimal(800)
    assert broker.positions() == {"ABCD": Decimal(20)}
    assert broker.account_value() == Decimal(1000)
    assert broker.order_status("c1") == result


def test_kontowert_folgt_dem_kurs(broker):
    broker.place_order("c1", "ABCD", Side.BUY, Decimal(20))
    broker.prices["ABCD"] = Decimal(5)
    assert broker.account_value() == Decimal(900)


def test_verkauf_des_ganzen_bestands_entfernt_die_position(broker):
    broker.place_order("c1", "ABCD", Side.BUY, Decimal(20))
    broker.prices["ABCD"] = Decimal(12)
    result = broker.place_order("c2", "ABCD", Side.SELL, Decimal(20))

    assert result.status is OrderStatus.FILLED
    assert broker.positions() == {}
    assert broker.cash() == Decimal(1040)


@pytest.mark.parametrize(
    "ticker, side, quantity",
    [
        ("ABCD", Side.BUY, Decimal(101)),  # zu wenig Bargeld: kein Kredit
        ("ABCD", Side.SELL, Decimal(1)),  # kein Bestand: kein Leerverkauf
        ("NIX", Side.BUY, Decimal(1)),  # unbekannter Ticker
    ],
)
def test_unmoegliche_order_wird_abgelehnt(broker, ticker, side, quantity):
    result = broker.place_order("c1", ticker, side, quantity)

    assert result.status is OrderStatus.REJECTED
    assert result.reason
    assert result.filled_quantity == 0
    assert broker.cash() == Decimal(1000)
    assert broker.positions() == {}


def test_unbekannte_id_hat_keinen_status(broker):
    assert broker.order_status("nie-gesendet") is None


def test_nachgestellte_ablehnung_gilt_nur_fuer_die_naechste_order(broker):
    broker.reject_next("Markt geschlossen")

    first = broker.place_order("c1", "ABCD", Side.BUY, Decimal(1))
    second = broker.place_order("c2", "ABCD", Side.BUY, Decimal(1))

    assert (first.status, first.reason) == (OrderStatus.REJECTED, "Markt geschlossen")
    assert second.status is OrderStatus.FILLED


def test_zeitueberschreitung_nach_annahme_fuehrt_die_order_trotzdem_aus(broker):
    broker.timeout_next()

    with pytest.raises(OutcomeUnknown):
        broker.place_order("c1", "ABCD", Side.BUY, Decimal(20))

    assert broker.positions() == {"ABCD": Decimal(20)}
    assert broker.order_status("c1").status is OrderStatus.FILLED


def test_verlorene_order_kommt_nie_an(broker):
    broker.drop_next()

    with pytest.raises(OutcomeUnknown):
        broker.place_order("c1", "ABCD", Side.BUY, Decimal(20))

    assert broker.positions() == {}
    assert broker.order_status("c1") is None


def test_teilausfuehrung_und_spaeterer_rest(broker):
    broker.fill_next_partially(Decimal(5))

    result = broker.place_order("c1", "ABCD", Side.BUY, Decimal(20))

    assert result.status is OrderStatus.PARTIALLY_FILLED
    assert result.filled_quantity == Decimal(5)
    assert broker.positions() == {"ABCD": Decimal(5)}
    assert broker.cash() == Decimal(950)

    broker.fill_rest("c1")

    assert broker.order_status("c1").status is OrderStatus.FILLED
    assert broker.order_status("c1").filled_quantity == Decimal(20)
    assert broker.positions() == {"ABCD": Decimal(20)}


def test_dieselbe_id_zweimal_wird_zweimal_ausgefuehrt(broker):
    """Wie Trading 212: Der Broker erkennt Wiederholungen nicht."""
    broker.place_order("c1", "ABCD", Side.BUY, Decimal(20))
    broker.place_order("c1", "ABCD", Side.BUY, Decimal(20))

    assert broker.positions() == {"ABCD": Decimal(40)}
    assert broker.received == ["c1", "c1"]


def test_storno_beendet_teilausfuehrung_und_behaelt_die_stuecke():
    broker = FakeBroker(D("1000"), {"ABC": D("10")})
    broker.fill_next_partially(D("4"))
    broker.place_order("a", "ABC", Side.BUY, D("10"))
    stand = broker.cancel_order("a")
    assert (stand.status, stand.filled_quantity) == (OrderStatus.CANCELLED, D("4"))
    assert broker.positions() == {"ABC": D("4")}


def test_storno_einer_offenen_order_ohne_ausfuehrung():
    broker = FakeBroker(D("1000"), {"ABC": D("10")})
    broker.hold_next()
    assert broker.place_order("a", "ABC", Side.BUY, D("10")).status is OrderStatus.OPEN
    assert broker.cancel_order("a").status is OrderStatus.CANCELLED
    assert broker.positions() == {} and broker.cash() == D("1000")


def test_storno_aendert_abgeschlossene_order_nicht():
    broker = FakeBroker(D("1000"), {"ABC": D("10")})
    broker.place_order("a", "ABC", Side.BUY, D("10"))
    assert broker.cancel_order("a").status is OrderStatus.FILLED


def test_storno_unbekannter_id():
    assert FakeBroker(D("1"), {}).cancel_order("x") is None


def test_fake_erfuellt_das_neue_protokoll():
    assert isinstance(FakeBroker(D("1"), {}), KuendbarerBroker)


def test_zurueckgehaltene_order_wird_mit_dem_rest_ausgefuehrt():
    broker = FakeBroker(D("1000"), {"ABC": D("10")})
    broker.hold_next()
    broker.place_order("a", "ABC", Side.BUY, D("10"))
    broker.fill_rest("a")
    stand = broker.order_status("a")
    assert (stand.status, stand.filled_quantity, stand.avg_price) == (
        OrderStatus.FILLED, D("10"), D("10")
    )
    assert broker.positions() == {"ABC": D("10")} and broker.cash() == D("900")


def test_nach_dem_storno_wird_nichts_mehr_ausgefuehrt():
    broker = FakeBroker(D("1000"), {"ABC": D("10")})
    broker.hold_next()
    broker.place_order("a", "ABC", Side.BUY, D("10"))
    broker.cancel_order("a")
    broker.fill_rest("a")
    assert broker.order_status("a").status is OrderStatus.CANCELLED
    assert broker.positions() == {} and broker.cash() == D("1000")


def test_zurueckgehaltene_order_ohne_deckung_wird_abgelehnt():
    broker = FakeBroker(D("50"), {"ABC": D("10")})
    broker.hold_next()
    assert broker.place_order("a", "ABC", Side.BUY, D("10")).status is OrderStatus.REJECTED
    # Die Störung galt nur für diese Order.
    assert broker.place_order("b", "ABC", Side.BUY, D("1")).status is OrderStatus.FILLED
