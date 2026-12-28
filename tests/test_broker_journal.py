import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from finance_ai.broker import BrokerError, FakeBroker, NotSent, OrderStatus
from finance_ai.broker.journal import OrderJournal
from finance_ai.core import storage
from finance_ai.core.models import MAIN_PORTFOLIO, Order, Side

T0 = datetime(2026, 12, 23, 15, 0, tzinfo=UTC)
LATER = T0 + timedelta(hours=1)


def make_order(ticker="ABCD", side=Side.BUY, quantity=20) -> Order:
    return Order(
        portfolio=MAIN_PORTFOLIO, ticker=ticker, side=side, quantity=Decimal(quantity),
        created_at=T0, signal_ids=("s1",), rationale="Test",
    )


@pytest.fixture
def conn():
    connection = storage.connect()
    yield connection
    connection.close()


@pytest.fixture
def broker():
    return FakeBroker(cash=Decimal(1000), prices={"ABCD": Decimal(10), "XYZ": Decimal(50)})


@pytest.fixture
def journal(conn, broker):
    return OrderJournal(conn, broker, account="paper")


def test_ausgefuehrte_order_steht_im_journal(journal, broker):
    order = make_order()

    entry = journal.send(order, T0)

    assert entry.client_order_id == order.id
    assert (entry.ticker, entry.side, entry.quantity) == ("ABCD", Side.BUY, Decimal(20))
    assert entry.status is OrderStatus.FILLED
    assert entry.filled_quantity == Decimal(20)
    assert entry.avg_price == Decimal(10)
    assert entry.broker_order_id == "fake-1"
    assert (entry.created_at, entry.updated_at) == (T0, T0)
    assert journal.get(order.id) == entry
    assert broker.received == [order.id]


def test_absicht_ist_vor_dem_senden_gespeichert(conn, broker):
    """Stürzt das Programm beim Senden ab, kennt das Journal die Order schon."""
    seen = []

    class Spy(FakeBroker):
        def place_order(self, client_order_id, ticker, side, quantity):
            # Eigene Verbindung wäre strenger; hier reicht: Zeile da und abgeschlossen.
            seen.append((journal.get(client_order_id).status, conn.in_transaction))
            return super().place_order(client_order_id, ticker, side, quantity)

    journal = OrderJournal(conn, Spy(Decimal(1000), {"ABCD": Decimal(10)}), "paper")
    journal.send(make_order(), T0)

    assert seen == [(OrderStatus.PENDING, False)]


def test_ablehnung_wird_mit_grund_festgehalten(journal, broker):
    broker.reject_next("Markt geschlossen")

    entry = journal.send(make_order(), T0)

    assert (entry.status, entry.reason) == (OrderStatus.REJECTED, "Markt geschlossen")
    assert entry.filled_quantity == 0


def test_nicht_gesendete_order_bleibt_frei_und_geht_spaeter_genau_einmal_hinaus(journal, broker):
    order = make_order()
    broker.refuse_next("keine Verbindung")

    with pytest.raises(NotSent, match="keine Verbindung"):
        journal.send(order, T0)

    assert journal.entries() == [] and broker.received == []
    assert journal.send(order, LATER).status is OrderStatus.FILLED
    assert journal.send(order, LATER).status is OrderStatus.FILLED
    assert broker.received == [order.id]


def test_zeitueberschreitung_laesst_die_order_ungeklaert(journal, broker):
    broker.timeout_next()

    entry = journal.send(make_order(), T0)

    assert entry.status is OrderStatus.PENDING
    assert [e.client_order_id for e in journal.unresolved()] == [entry.client_order_id]


def test_wiederholung_nach_zeitueberschreitung_sendet_nicht_erneut(journal, broker):
    order = make_order()
    broker.timeout_next()
    journal.send(order, T0)

    entry = journal.send(order, LATER)

    assert broker.received == [order.id]
    assert broker.positions() == {"ABCD": Decimal(20)}
    assert entry.status is OrderStatus.FILLED
    assert entry.filled_quantity == Decimal(20)
    assert (entry.created_at, entry.updated_at) == (T0, LATER)


def test_wiederholung_nach_absturz_beim_senden_sendet_nicht_erneut(conn, broker):
    """Absturz nach dem Senden: Ein neuer Prozess sieht nur Datenbank und Broker."""
    order = make_order()

    class Crash(Exception):
        pass

    class Crashing:
        def __getattr__(self, name):
            return getattr(broker, name)

        def place_order(self, *args):
            broker.place_order(*args)
            raise Crash

    with pytest.raises(Crash):
        OrderJournal(conn, Crashing(), "paper").send(order, T0)

    restarted = OrderJournal(conn, broker, "paper")
    assert restarted.get(order.id).status is OrderStatus.PENDING
    entry = restarted.send(order, LATER)

    assert broker.received == [order.id]
    assert entry.status is OrderStatus.FILLED


def test_abgeschlossene_order_wird_nie_erneut_gesendet(journal, broker):
    order = make_order()
    first = journal.send(order, T0)

    assert journal.send(order, LATER) == first
    assert broker.received == [order.id]


def test_sync_klaert_zeitueberschreitung_ueber_die_id(journal, broker):
    order = make_order()
    broker.timeout_next()
    journal.send(order, T0)

    changed = journal.sync(LATER)

    assert [(e.client_order_id, e.status) for e in changed] == [(order.id, OrderStatus.FILLED)]
    assert journal.unresolved() == []
    assert broker.received == [order.id]


def test_order_die_nie_ankam_gilt_als_verloren_und_wird_nicht_nachgesendet(journal, broker):
    order = make_order()
    broker.drop_next()
    journal.send(order, T0)

    journal.sync(LATER)

    assert journal.get(order.id).status is OrderStatus.LOST
    assert journal.send(order, LATER).status is OrderStatus.LOST
    assert broker.received == []


def test_unbekannte_order_bleibt_in_der_karenzzeit_offen(journal, broker):
    """Ein Broker listet eine eben angenommene Order manchmal noch nicht."""
    order = make_order()
    broker.drop_next()
    journal.send(order, T0)

    assert journal.sync(T0 + timedelta(minutes=1)) == []
    assert journal.get(order.id).status is OrderStatus.PENDING

    journal.sync(T0 + OrderJournal.LOST_AFTER)
    assert journal.get(order.id).status is OrderStatus.LOST


def test_spaet_gemeldete_order_wird_noch_erkannt(conn):
    """Kennt der Broker die Order erst beim zweiten Abfragen, zählt ihre Ausführung."""

    class Slow(FakeBroker):
        hidden = True

        def order_status(self, client_order_id, **kw):
            if self.hidden:
                self.hidden = False
                return None
            return super().order_status(client_order_id)

    broker = Slow(cash=Decimal(1000), prices={"ABCD": Decimal(10)})
    journal = OrderJournal(conn, broker, account="paper")
    order = make_order()
    broker.timeout_next()
    journal.send(order, T0)

    journal.sync(T0 + timedelta(minutes=1))
    journal.sync(LATER)

    assert journal.get(order.id).status is OrderStatus.FILLED
    assert journal.expected_positions() == {"ABCD": Decimal(20)}


def test_sync_holt_den_rest_einer_teilausfuehrung(journal, broker):
    order = make_order()
    broker.fill_next_partially(Decimal(5))
    entry = journal.send(order, T0)
    assert (entry.status, entry.filled_quantity) == (OrderStatus.PARTIALLY_FILLED, Decimal(5))
    assert journal.sync(LATER) == []  # nichts Neues beim Broker

    broker.fill_rest(order.id)
    journal.sync(LATER)

    entry = journal.get(order.id)
    assert (entry.status, entry.filled_quantity) == (OrderStatus.FILLED, Decimal(20))


def test_sync_bei_gestoertem_broker_laesst_die_order_ungeklaert(conn, broker):
    order = make_order()
    broker.timeout_next()
    OrderJournal(conn, broker, "paper").send(order, T0)

    class Offline(FakeBroker):
        def order_status(self, client_order_id, **kw):
            raise BrokerError("nicht erreichbar")

    journal = OrderJournal(conn, Offline(Decimal(1), {}), "paper")

    assert journal.sync(LATER) == []
    assert [e.client_order_id for e in journal.unresolved()] == [order.id]


def test_erwartete_bestaende_aus_den_ausfuehrungen(journal, broker):
    journal.send(make_order("ABCD", Side.BUY, 20), T0)
    journal.send(make_order("ABCD", Side.SELL, 5), T0)
    journal.send(make_order("XYZ", Side.BUY, 2), T0)
    journal.send(make_order("XYZ", Side.SELL, 2), T0)
    broker.reject_next("nein")
    journal.send(make_order("ABCD", Side.BUY, 1), T0)
    broker.fill_next_partially(Decimal(3))
    journal.send(make_order("ABCD", Side.BUY, 10), T0)

    assert journal.expected_positions() == {"ABCD": Decimal(18)}
    assert journal.expected_positions() == broker.positions()


def test_konten_sind_getrennt(conn, broker):
    paper = OrderJournal(conn, broker, "paper")
    live = OrderJournal(conn, FakeBroker(Decimal(1000), {"ABCD": Decimal(10)}), "live")
    order = make_order()
    paper.send(order, T0)

    assert live.get(order.id) is None
    assert live.expected_positions() == {}
    assert [e.client_order_id for e in paper.entries()] == [order.id]


def test_dieselbe_id_in_einem_zweiten_konto_ist_ein_fehler(conn, broker):
    """Eine Order gehört zu genau einem Konto, sonst ginge sie doppelt hinaus."""
    order = make_order()
    OrderJournal(conn, broker, "paper").send(order, T0)
    other = FakeBroker(Decimal(1000), {"ABCD": Decimal(10)})

    with pytest.raises(sqlite3.IntegrityError):
        OrderJournal(conn, other, "live").send(order, T0)
    assert other.received == []


def test_geaenderte_order_unter_alter_id_ist_ein_fehler(journal, broker):
    order = make_order()
    journal.send(order, T0)
    changed = Order(
        portfolio=order.portfolio, ticker=order.ticker, side=order.side, quantity=Decimal(99),
        created_at=order.created_at, signal_ids=order.signal_ids, rationale="x", id=order.id,
    )

    with pytest.raises(ValueError, match="andere Order"):
        journal.send(changed, LATER)
    assert broker.received == [order.id]


def test_journal_ueberlebt_das_schliessen_der_datenbank(tmp_path, broker):
    path = tmp_path / "j.sqlite"
    order = make_order()
    conn = storage.connect(path)
    broker.timeout_next()
    OrderJournal(conn, broker, "paper").send(order, T0)
    conn.close()

    conn = storage.connect(path)
    journal = OrderJournal(conn, broker, "paper")
    journal.sync(LATER)

    assert journal.get(order.id).status is OrderStatus.FILLED
    assert broker.received == [order.id]
    conn.close()


def test_record_uebernimmt_eine_antwort_ohne_neue_abfrage(journal, broker):
    order = make_order()
    broker.hold_next()
    journal.send(order, T0)
    antwort = broker.cancel_order(order.id)
    broker.order_status = lambda *_, **__: pytest.fail("abgefragt")

    assert journal.record(antwort, LATER).status is OrderStatus.CANCELLED
    assert journal.get(order.id).updated_at == LATER


def test_record_laesst_eine_abgeschlossene_order_wie_sie_ist(journal, broker):
    order = make_order()
    journal.send(order, T0)
    offen = replace(broker.order_status(order.id), status=OrderStatus.OPEN, filled_quantity=Decimal(0))

    assert journal.record(offen, LATER) is None
    assert journal.get(order.id).status is OrderStatus.FILLED
