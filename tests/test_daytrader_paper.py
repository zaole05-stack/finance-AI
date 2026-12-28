"""Paper-Käufe und Verlustgrenzen gegen `FakeBroker`."""

from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from daytrader_welt import T0, sichtung

from finance_ai.broker.alpaca import Kurs
from finance_ai.broker.api import BrokerError, OrderStatus
from finance_ai.broker.fake import FakeBroker
from finance_ai.core.storage import to_db_time
from finance_ai.daytrader import buch, regeln
from finance_ai.daytrader.paper import PaperHandel, papertrades, stueckzahl, verlust


class Kurse:
    def __init__(self, broker): self.broker = broker
    def letzter_kurs(self, ticker):
        preis = self.broker.prices.get(ticker)
        return None if preis is None else Kurs(preis, T0)


def welt(preise=None, cash="5000"):
    conn = buch.connect()
    broker = FakeBroker(D(cash), preise or {"ABC": D("20")})
    return conn, broker, PaperHandel(conn, broker, Kurse(broker))


def weitere(nummer, ticker="ABC"):
    return sichtung(accession=f"0001-27-{nummer:06d}", ticker=ticker)


@pytest.mark.parametrize("preis, stueck", [("20", 25), ("33.33", 15), ("500", 1), ("500.01", 0), ("0", 0)])
def test_stueckzahl(preis, stueck):
    assert stueckzahl(D(preis)) == stueck


def test_kauf_fuer_hoechstens_500_dollar():
    conn, broker, handel = welt()
    assert handel.kaufen(sichtung(), T0) is None
    handel.schritt(T0 + timedelta(seconds=1))
    trade = papertrades(conn)[0]
    assert (trade.stueck, trade.kosten, trade.gekauft_at) == (D("25"), D("500"), T0 + timedelta(seconds=1))


@pytest.mark.parametrize("preise, grund", [({}, "kein_kurs"), ({"ABC": D("501")}, "kurs_ueber_grenze")])
def test_kein_kauf_ohne_brauchbaren_kurs(preise, grund):
    conn, broker, handel = welt(preise or {"XYZ": D("1")})
    assert handel.kaufen(sichtung(), T0) == grund
    assert broker.received == [] and papertrades(conn)[0].ohne_order == grund


def test_abgelehnter_kauf_ergibt_keinen_trade():
    conn, broker, handel = welt()
    broker.reject_next("gesperrt")
    assert handel.kaufen(sichtung(), T0).startswith("abgelehnt")
    handel.schritt(T0 + timedelta(seconds=30))
    trade = papertrades(conn)[0]
    assert trade.gekauft_at is None and trade.ohne_order == "abgelehnt: gesperrt"


def test_teilausfuehrung_wird_nach_20_sekunden_storniert():
    conn, broker, handel = welt()
    broker.fill_next_partially(D("10"))
    handel.kaufen(sichtung(), T0)
    handel.schritt(T0 + timedelta(seconds=19))
    assert papertrades(conn)[0].gekauft_at is None
    handel.schritt(T0 + timedelta(seconds=20))
    trade = papertrades(conn)[0]
    assert (trade.stueck, trade.kosten) == (D("10"), D("200"))
    assert broker.positions() == {"ABC": D("10")}


def test_kauf_ohne_ausfuehrung_ergibt_keinen_trade():
    conn, broker, handel = welt()
    broker.hold_next()
    handel.kaufen(sichtung(), T0)
    handel.schritt(T0 + timedelta(seconds=20))
    assert papertrades(conn)[0].ohne_order == "nicht ausgeführt" and broker.positions() == {}


def test_broker_nicht_erreichbar_ist_eine_stoerung():
    conn, broker, handel = welt()
    buch.tag_merken(conn, date(2027, 1, 6), "paper")
    broker.refuse_next("keine Verbindung")
    assert handel.kaufen(sichtung(), T0) == "broker_nicht_erreichbar"
    assert buch.tage(conn)[0].stoerungen == ("Alpaca nicht erreichbar",)
    assert papertrades(conn)[0].ohne_order == "broker_nicht_erreichbar"


def test_kursabfrage_gescheitert_ist_eine_stoerung(monkeypatch):
    conn, broker, handel = welt()
    buch.tag_merken(conn, date(2027, 1, 6), "paper")

    def kaputt(ticker):
        raise BrokerError("503")

    monkeypatch.setattr(handel.kurse, "letzter_kurs", kaputt)
    assert handel.kaufen(sichtung(), T0) == "broker_nicht_erreichbar"
    assert broker.received == []
    assert buch.tage(conn)[0].stoerungen == ("Alpaca nicht erreichbar",)


def test_gleiche_sichtung_wird_nie_zweimal_gesendet():
    conn, broker, handel = welt()
    broker.timeout_next()
    assert handel.kaufen(sichtung(), T0) is None
    assert handel.kaufen(sichtung(), T0 + timedelta(seconds=5)) is None
    assert len(broker.received) == 1
    handel.schritt(T0 + timedelta(seconds=6))
    assert papertrades(conn)[0].stueck == D("25")


def test_gespeicherter_grund_kommt_wieder():
    conn, broker, handel = welt()
    broker.refuse_next("keine Verbindung")
    handel.kaufen(sichtung(), T0)
    assert handel.kaufen(sichtung(), T0) == "broker_nicht_erreichbar"
    assert broker.received == []


def test_unklarer_fehler_beim_senden_bleibt_offen(monkeypatch):
    conn, broker, handel = welt()

    def kaputt(*args):
        raise BrokerError("503")

    monkeypatch.setattr(broker, "place_order", kaputt)
    assert handel.kaufen(sichtung(), T0) == "broker_nicht_erreichbar"
    trade = papertrades(conn)[0]
    assert trade.kauf_id is not None and trade.ohne_order is None
    assert handel.journal.get(trade.kauf_id).status is OrderStatus.PENDING


def test_verlorene_order_ergibt_keinen_trade_und_keine_zweite():
    conn, broker, handel = welt()
    broker.drop_next()
    handel.kaufen(sichtung(), T0)
    handel.schritt(T0 + timedelta(minutes=29))
    assert papertrades(conn)[0].ohne_order is None
    handel.schritt(T0 + timedelta(minutes=30))
    handel.kaufen(sichtung(), T0 + timedelta(minutes=30))
    assert papertrades(conn)[0].ohne_order == "nicht ausgeführt" and broker.received == []


def test_absturz_vor_dem_senden_wird_nicht_nachgeholt(monkeypatch):
    conn, broker, handel = welt()

    def absturz(*args):
        raise RuntimeError("Absturz")

    with monkeypatch.context() as m:
        m.setattr(handel.journal, "send", absturz)
        with pytest.raises(RuntimeError):
            handel.kaufen(sichtung(), T0)
    handel.kaufen(sichtung(), T0)
    handel.schritt(T0 + timedelta(seconds=1))
    assert broker.received == [] and papertrades(conn)[0].ohne_order == "nicht ausgeführt"


def test_storno_gescheitert_bleibt_offen(monkeypatch):
    conn, broker, handel = welt()
    buch.tag_merken(conn, date(2027, 1, 6), "paper")
    broker.hold_next()
    handel.kaufen(sichtung(), T0)

    def kaputt(client_order_id):
        raise BrokerError("503")

    monkeypatch.setattr(broker, "cancel_order", kaputt)
    handel.schritt(T0 + timedelta(seconds=20))
    assert papertrades(conn)[0].ohne_order is None
    assert buch.tage(conn)[0].stoerungen == ("Alpaca nicht erreichbar",)


def test_offene_kaeufe_zaehlen_gegen_das_budget():
    # Zehn Käufe, deren Ausgang offen ist, binden das ganze Budget.
    conn, broker, handel = welt(cash="100000")
    for nummer in range(10):
        broker.hold_next()
        assert handel.kaufen(weitere(nummer), T0) is None
    assert handel.kaufen(weitere(10), T0) == "budget_erschoepft"
    assert len(broker.received) == 10


def test_ausgefuehrte_kaeufe_zaehlen_mit_den_wirklichen_kosten():
    conn, broker, handel = welt({"ABC": D("20"), "TEU": D("500")}, cash="100000")
    for nummer in range(9):
        handel.kaufen(weitere(nummer), T0)
    broker.prices["ABC"] = D("19")  # 26 Stück, 494 USD
    handel.kaufen(weitere(9), T0)
    handel.schritt(T0)
    assert handel.kaufen(weitere(10, "TEU"), T0) == "budget_erschoepft"
    morgen = T0 + timedelta(days=1)
    # Unverkauft über Nacht: Das Geld bleibt gebunden.
    assert handel.kaufen(weitere(11), morgen) == "budget_erschoepft"


def verlusttrade(conn, nummer, tag_zeit, kosten, erloes):
    """Legt einen abgeschlossenen Papertrade direkt in dt_paper an."""
    zeit = to_db_time(tag_zeit)
    with conn:
        conn.execute(
            "INSERT INTO dt_paper (accession, ticker, tag, stueck, kosten, gekauft_at, erloes,"
            " verkauft_at) VALUES (?, 'ABC', ?, '25', ?, ?, ?, ?)",
            (f"V-{nummer}", regeln.tag(tag_zeit).isoformat(), kosten, zeit, erloes, zeit),
        )


def test_tagesverlust_sperrt_kaeufe_nur_an_dem_tag():
    conn, broker, handel = welt()
    verlusttrade(conn, 1, T0, "500", "400")
    assert handel.kaufen(sichtung(), T0 + timedelta(minutes=1)) == "tagesverlust"
    morgen = T0 + timedelta(days=1)
    assert handel.kaufen(sichtung(accession="0001-27-000009", seen_at=morgen), morgen) is None


def test_99_dollar_verlust_sperrt_noch_nicht():
    conn, broker, handel = welt()
    verlusttrade(conn, 1, T0, "500", "401")
    assert handel.kaufen(sichtung(), T0 + timedelta(minutes=1)) is None


def test_abschaltung_bei_500_dollar_bis_zur_freigabe():
    conn, broker, handel = welt()
    for i in range(5):
        verlusttrade(conn, i, T0 - timedelta(days=i + 1), "500", "400")
    assert handel.kaufen(sichtung(), T0) == "abgeschaltet"
    assert buch.sperre(conn, "abschaltung") is not None
    buch.freigeben(conn, T0 + timedelta(minutes=1))
    assert handel.kaufen(sichtung(accession="0001-27-000009"), T0 + timedelta(minutes=2)) is None


def test_abschaltung_auch_wenn_zugleich_der_tagesverlust_greift():
    conn, _, handel = welt()
    verlusttrade(conn, 1, T0, "500", "0")
    assert handel.kaufen(sichtung(), T0 + timedelta(minutes=1)) == "abgeschaltet"


def test_halt_sperrt_kaeufe():
    conn, broker, handel = welt()
    buch.sperren(conn, "halt", "Prüfen", T0)
    assert handel.kaufen(sichtung(), T0) == "angehalten"
    assert broker.received == []


def test_gewinne_gleichen_verluste_aus():
    conn, _, _ = welt()
    verlusttrade(conn, 1, T0, "500", "400"); verlusttrade(conn, 2, T0, "500", "560")
    assert verlust(conn, tag=date(2027, 1, 6)) == D("40")


def test_nur_gewinne_sind_kein_verlust():
    conn, _, _ = welt()
    verlusttrade(conn, 1, T0, "500", "560")
    assert verlust(conn) == D("0")


def test_preis_alter_und_dauer_werden_gespeichert():
    conn, _, handel = welt()
    handel.kaufen(sichtung(), T0 + timedelta(minutes=10))  # Kurs von T0: alt, blockiert nicht
    trade = papertrades(conn, date(2027, 1, 6))[0]
    assert trade.preis_alter_s == 600.0 and trade.preis_dauer_s >= 0
    assert papertrades(conn, date(2027, 1, 7)) == []
