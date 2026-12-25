from decimal import Decimal

from finance_ai.broker import BrokerError, FakeBroker
from finance_ai.broker.abgleich import Difference, reconcile, reconcile_journal
from finance_ai.broker.journal import OrderJournal
from finance_ai.core.models import Side
from test_broker_journal import LATER, T0, broker, conn, journal, make_order  # noqa: F401


def test_gleiche_bestaende_sind_in_ordnung():
    result = reconcile({"ABCD": Decimal("20.0")}, {"ABCD": Decimal(20)})

    assert result.ok
    assert result.differences == ()


def test_jede_abweichung_wird_einzeln_genannt():
    expected = {"ABCD": Decimal(20), "NUR_WIR": Decimal(3), "GLEICH": Decimal(1)}
    actual = {"ABCD": Decimal(15), "NUR_BROKER": Decimal(7), "GLEICH": Decimal(1)}

    result = reconcile(expected, actual)

    assert not result.ok
    assert result.differences == (
        Difference("ABCD", expected=Decimal(20), actual=Decimal(15)),
        Difference("NUR_BROKER", expected=Decimal(0), actual=Decimal(7)),
        Difference("NUR_WIR", expected=Decimal(3), actual=Decimal(0)),
    )


def test_ungeklaerte_order_ist_nicht_in_ordnung():
    result = reconcile({}, {}, unresolved=("c1",))

    assert not result.ok
    assert result.unresolved == ("c1",)


def test_beschreibung_nennt_ticker_und_beide_zahlen():
    text = reconcile({"ABCD": Decimal(20)}, {"ABCD": Decimal(15)}, unresolved=("c1",)).describe()

    assert "ABCD" in text and "20" in text and "15" in text and "c1" in text
    assert reconcile({}, {}).describe() == "Bestände stimmen überein"


def test_journal_und_broker_stimmen_nach_handel_ueberein(journal, broker):
    journal.send(make_order("ABCD", Side.BUY, 20), T0)
    journal.send(make_order("ABCD", Side.SELL, 5), T0)

    assert reconcile_journal(journal, LATER).ok


def test_abgleich_klaert_vorher_offene_orders(journal, broker):
    """Zeitüberschreitung nach Annahme: Erst der Status, dann der Vergleich."""
    broker.timeout_next()
    journal.send(make_order(), T0)

    assert reconcile_journal(journal, LATER).ok


def test_fremder_bestand_beim_broker_faellt_auf(journal, broker):
    journal.send(make_order("ABCD", Side.BUY, 20), T0)
    broker.place_order("von-hand", "XYZ", Side.BUY, Decimal(1))  # am Journal vorbei

    result = reconcile_journal(journal, LATER)

    assert not result.ok
    assert result.differences == (Difference("XYZ", Decimal(0), Decimal(1)),)


def test_doppelt_ausgefuehrte_order_faellt_auf(journal, broker):
    order = make_order()
    journal.send(order, T0)
    broker.place_order(order.id, order.ticker, order.side, order.quantity)

    result = reconcile_journal(journal, LATER)

    assert result.differences == (Difference("ABCD", Decimal(20), Decimal(40)),)


def test_nicht_klaerbare_order_haelt_den_abgleich_auf(conn, broker):
    order = make_order()
    broker.timeout_next()
    OrderJournal(conn, broker, "paper").send(order, T0)

    class StatusOffline:
        def __getattr__(self, name):
            return getattr(broker, name)

        def order_status(self, client_order_id, **kw):
            raise BrokerError("nicht erreichbar")

    result = reconcile_journal(OrderJournal(conn, StatusOffline(), "paper"), LATER)

    assert not result.ok
    assert result.unresolved == (order.id,)
