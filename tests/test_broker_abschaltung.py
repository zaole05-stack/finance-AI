from decimal import Decimal

import pytest

from finance_ai.broker import FakeBroker, OrderStatus
from finance_ai.broker.abschaltung import (
    Shutdown,
    TradingHalted,
    check_shutdown,
    release_shutdown,
    shutdown_state,
)
from finance_ai.broker.journal import OrderJournal
from finance_ai.core.models import Side
from test_broker_journal import LATER, T0, conn, make_order  # noqa: F401

DEPOSIT = Decimal(1000)


def broker_worth(value) -> FakeBroker:
    return FakeBroker(cash=Decimal(value), prices={"ABCD": Decimal(10)})


def test_ueber_der_grenze_bleibt_das_system_an(conn):
    assert check_shutdown(conn, broker_worth("750.01"), "paper", DEPOSIT, T0) is None
    assert shutdown_state(conn, "paper") is None


@pytest.mark.parametrize("value", ["750", "749.99", "10"])
def test_ab_minus_25_prozent_wird_abgeschaltet(conn, value):
    result = check_shutdown(conn, broker_worth(value), "paper", DEPOSIT, T0)

    assert result == Shutdown("paper", T0, Decimal(value), DEPOSIT)
    assert shutdown_state(conn, "paper") == result


def test_gemessen_wird_der_kontowert_des_brokers_nicht_das_bargeld(conn):
    broker = broker_worth(1000)
    broker.place_order("c1", "ABCD", Side.BUY, Decimal(100))  # Bargeld 0, Wert 1000
    assert check_shutdown(conn, broker, "paper", DEPOSIT, T0) is None

    broker.prices["ABCD"] = Decimal("7.5")

    assert check_shutdown(conn, broker, "paper", DEPOSIT, LATER).account_value == Decimal(750)


def test_abschaltung_bleibt_auch_wenn_sich_das_konto_erholt(conn):
    first = check_shutdown(conn, broker_worth(700), "paper", DEPOSIT, T0)

    assert check_shutdown(conn, broker_worth(990), "paper", DEPOSIT, LATER) == first


def test_engere_grenze_fuer_den_test_auf_dem_paper_konto(conn):
    result = check_shutdown(
        conn, broker_worth(995), "paper", DEPOSIT, T0, max_loss=Decimal("0.005")
    )
    assert result is not None


@pytest.mark.parametrize("deposit, max_loss", [(0, "0.25"), (-1, "0.25"), (1000, "0"), (1000, "1")])
def test_unsinnige_grenzen_sind_ein_fehler(conn, deposit, max_loss):
    with pytest.raises(ValueError):
        check_shutdown(
            conn, broker_worth(1000), "paper", Decimal(deposit), T0, max_loss=Decimal(max_loss)
        )


def test_nach_der_abschaltung_geht_kein_kauf_mehr_hinaus(conn):
    broker = broker_worth(700)
    journal = OrderJournal(conn, broker, "paper")
    check_shutdown(conn, broker, "paper", DEPOSIT, T0)
    order = make_order()

    with pytest.raises(TradingHalted):
        journal.send(order, LATER)

    assert broker.received == []
    assert journal.get(order.id) is None


def test_verkauf_bleibt_nach_der_abschaltung_moeglich(conn):
    broker = broker_worth(1000)
    journal = OrderJournal(conn, broker, "paper")
    journal.send(make_order("ABCD", Side.BUY, 100), T0)
    broker.prices["ABCD"] = Decimal(7)
    check_shutdown(conn, broker, "paper", DEPOSIT, LATER)

    entry = journal.send(make_order("ABCD", Side.SELL, 100), LATER)

    assert entry.status is OrderStatus.FILLED


def test_abschaltung_gilt_nur_fuer_ihr_konto(conn):
    check_shutdown(conn, broker_worth(700), "paper", DEPOSIT, T0)
    live = broker_worth(1000)

    assert OrderJournal(conn, live, "live").send(make_order(), LATER).status is OrderStatus.FILLED


def test_schon_gesendeter_kauf_wird_nach_der_abschaltung_noch_geklaert(conn):
    broker = broker_worth(1000)
    journal = OrderJournal(conn, broker, "paper")
    order = make_order("ABCD", Side.BUY, 100)
    broker.timeout_next()
    journal.send(order, T0)
    broker.prices["ABCD"] = Decimal(7)
    check_shutdown(conn, broker, "paper", DEPOSIT, LATER)

    assert journal.send(order, LATER).status is OrderStatus.FILLED
    assert broker.received == [order.id]


def test_aufheben_von_hand_erlaubt_wieder_kaeufe(conn):
    broker = broker_worth(700)
    journal = OrderJournal(conn, broker, "paper")
    check_shutdown(conn, broker, "paper", DEPOSIT, T0)

    release_shutdown(conn, "paper")

    assert shutdown_state(conn, "paper") is None
    assert journal.send(make_order(), LATER).status is OrderStatus.FILLED
