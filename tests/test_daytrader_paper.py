"""Paper-Käufe, Paper-Verkäufe und Verlustgrenzen gegen `FakeBroker`."""

import logging
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from daytrader_welt import T0, sichtung

from finance_ai.broker.alpaca import Kurs
from finance_ai.broker.api import AbfrageLimit, BrokerError, OrderStatus
from finance_ai.broker.fake import FakeBroker
from finance_ai.core.models import Side
from finance_ai.core.storage import to_db_time
from finance_ai.daytrader import buch, paper, regeln
from finance_ai.daytrader.bremse import Bremse
from finance_ai.daytrader.paper import (
    NichtAusgebucht,
    NichtVerkauft,
    PaperHandel,
    papertrades,
    stueckzahl,
    verlust,
)


@pytest.fixture(autouse=True)
def stoppuhr(monkeypatch):
    """Die Uhr für die Dauer einer Abfrage. Sie steht, solange ein Test sie nicht stellt."""
    uhr = SimpleNamespace(stand=0.0)
    monkeypatch.setattr(paper, "time", SimpleNamespace(monotonic=lambda: uhr.stand))
    return uhr


class Kurse:
    def __init__(self, broker): self.broker = broker
    def letzter_kurs(self, ticker):
        preis = self.broker.prices.get(ticker)
        return None if preis is None else Kurs(preis, self.zeit or self.jetzt)
    zeit = None  # ganz frisch, solange ein Test nichts anderes setzt


class Handel(PaperHandel):
    def kaufen(self, s, now):
        self.kurse.jetzt = now
        return super().kaufen(s, now)


def welt(preise=None, cash="5000"):
    conn = buch.connect()
    broker = FakeBroker(D(cash), preise or {"ABC": D("20")})
    return conn, broker, Handel(conn, broker, Kurse(broker))


def trades_in_abc(monkeypatch, handel, *nummern):
    """Mehrere Trades in ABC, wie sie vor der Regel `bestand_offen` entstehen konnten."""
    with monkeypatch.context() as m:
        m.setattr(handel, "_offene_kaeufe", list)
        for nummer in nummern:
            assert handel.kaufen(weitere(nummer), T0) is None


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


def test_kein_kauf_wenn_der_kurs_aelter_als_60_sekunden_ist():
    """Die 500 USD je Kauf gelten am letzten Kurs. Ein alter Kurs sagt nichts über den Preis."""
    conn, broker, handel = welt()
    handel.kurse.zeit = T0
    assert handel.kaufen(sichtung(), T0 + timedelta(seconds=61)) == "kurs_zu_alt"
    trade = papertrades(conn)[0]
    assert broker.received == [] and trade.ohne_order == "kurs_zu_alt"
    alter = conn.execute("SELECT preis_alter_s FROM dt_paper").fetchone()[0]
    assert alter == 61


def test_kauf_wenn_der_kurs_genau_60_sekunden_alt_ist():
    conn, broker, handel = welt()
    handel.kurse.zeit = T0
    assert handel.kaufen(sichtung(), T0 + timedelta(seconds=60)) is None
    assert len(broker.received) == 1


def test_kursalter_zaehlt_ab_dem_eintreffen_des_kurses(stoppuhr, monkeypatch):
    conn, broker, handel = welt()

    def langsam(ticker):
        stoppuhr.stand += 5
        return Kurs(D("20"), T0)

    monkeypatch.setattr(handel.kurse, "letzter_kurs", langsam)
    assert handel.kaufen(sichtung(), T0 + timedelta(seconds=56)) == "kurs_zu_alt"
    trade = papertrades(conn)[0]
    assert (trade.preis_alter_s, trade.preis_dauer_s) == (61, 5)
    assert broker.received == []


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
    assert buch.tage(conn)[0].stoerungen == ("keine Verbindung",)
    assert papertrades(conn)[0].ohne_order == "broker_nicht_erreichbar"


def test_kursabfrage_gescheitert_ist_eine_stoerung(monkeypatch):
    conn, broker, handel = welt()
    buch.tag_merken(conn, date(2027, 1, 6), "paper")

    def kaputt(ticker):
        raise BrokerError("503")

    monkeypatch.setattr(handel.kurse, "letzter_kurs", kaputt)
    assert handel.kaufen(sichtung(), T0) == "broker_nicht_erreichbar"
    assert broker.received == []
    assert buch.tage(conn)[0].stoerungen == ("503",)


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
    assert buch.tage(conn)[0].stoerungen == ("503",)


def test_offene_kaeufe_zaehlen_gegen_das_budget():
    # Zehn Käufe, deren Ausgang offen ist, binden das ganze Budget.
    ticker = [f"T{b}" for b in "ABCDEFGHIJK"]
    conn, broker, handel = welt(dict.fromkeys(ticker, D("20")), cash="100000")
    for nummer in range(10):
        broker.hold_next()
        assert handel.kaufen(weitere(nummer, ticker[nummer]), T0) is None
    assert handel.kaufen(weitere(10, ticker[10]), T0) == "budget_erschoepft"
    assert len(broker.received) == 10


def test_ausgefuehrte_kaeufe_zaehlen_mit_den_wirklichen_kosten():
    ticker = [f"T{b}" for b in "ABCDEFGHI"]
    preise = dict.fromkeys(ticker, D("20")) | {"ABC": D("19"), "TEU": D("500")}
    conn, broker, handel = welt(preise, cash="100000")
    for nummer, name in enumerate(ticker):
        assert handel.kaufen(weitere(nummer, name), T0) is None
    assert handel.kaufen(weitere(9), T0) is None  # 26 Stück, 494 USD
    handel.schritt(T0)
    assert handel.kaufen(weitere(10, "TEU"), T0) == "budget_erschoepft"
    morgen = T0 + timedelta(days=1)
    # Unverkauft über Nacht: Das Geld bleibt gebunden.
    assert handel.kaufen(weitere(11, "TEU"), morgen) == "budget_erschoepft"


def verlusttrade(conn, nummer, tag_zeit, kosten, erloes, verkauft=None):
    """Legt einen abgeschlossenen Papertrade direkt in dt_paper an."""
    zeit = to_db_time(tag_zeit)
    with conn:
        conn.execute(
            "INSERT INTO dt_paper (accession, ticker, tag, stueck, kosten, gekauft_at, erloes,"
            " verkauft_at) VALUES (?, 'ABC', ?, '25', ?, ?, ?, ?)",
            (f"V-{nummer}", regeln.tag(tag_zeit).isoformat(), kosten, zeit, erloes,
             to_db_time(verkauft or tag_zeit)),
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
    handel.kurse.zeit = T0
    assert handel.kaufen(sichtung(), T0 + timedelta(seconds=45)) is None
    trade = papertrades(conn, date(2027, 1, 6))[0]
    assert trade.preis_alter_s == 45.0 and trade.preis_dauer_s >= 0
    assert papertrades(conn, date(2027, 1, 7)) == []


def test_verlust_ueber_nacht_zaehlt_am_verkaufstag():
    conn, _, handel = welt()
    morgen = T0 + timedelta(days=1)
    verlusttrade(conn, 1, T0, "500", "400", verkauft=morgen)
    assert verlust(conn, tag=date(2027, 1, 6)) == D("0")
    assert verlust(conn, tag=date(2027, 1, 7)) == D("100")
    assert handel.kaufen(sichtung(), morgen + timedelta(minutes=1)) == "tagesverlust"


def test_halt_verdeckt_die_abschaltung_nicht():
    conn, _, handel = welt()
    buch.sperren(conn, "halt", "Prüfen", T0)
    verlusttrade(conn, 1, T0, "500", "0")
    assert handel.kaufen(sichtung(), T0 + timedelta(minutes=1)) == "abgeschaltet"
    assert buch.sperre(conn, "abschaltung") is not None


def test_freigabe_eines_halts_laesst_den_verlust_weiterzaehlen():
    conn, _, handel = welt()
    verlusttrade(conn, 1, T0, "500", "100")
    buch.sperren(conn, "halt", "Prüfen", T0)
    buch.freigeben(conn, T0 + timedelta(minutes=1))
    assert verlust(conn, seit=buch.freigegeben_seit(conn)) == D("400")
    verlusttrade(conn, 2, T0 + timedelta(minutes=2), "500", "400")
    assert handel.kaufen(sichtung(), T0 + timedelta(minutes=3)) == "abgeschaltet"


def zaehle_stornos(monkeypatch, broker, ersatz=None):
    """Zählt die Aufrufe von `cancel_order`, auf Wunsch mit anderer Antwort."""
    stornos, echt = [], broker.cancel_order

    def cancel_order(client_order_id):
        stornos.append(client_order_id)
        return (ersatz or echt)(client_order_id)

    monkeypatch.setattr(broker, "cancel_order", cancel_order)
    return stornos


def test_ungeklaerter_kauf_wird_hoechstens_alle_5_sekunden_storniert(monkeypatch):
    conn, broker, handel = welt()
    broker.drop_next()
    handel.kaufen(sichtung(), T0)
    stornos = zaehle_stornos(monkeypatch, broker)
    for sekunde in range(20, 31):
        handel.schritt(T0 + timedelta(seconds=sekunde))
    assert len(stornos) == 3  # bei 20, 25 und 30 s


def test_kein_zweiter_abgleich_der_orders_wenn_der_broker_die_id_nicht_kennt(monkeypatch):
    conn, broker, handel = welt()
    broker.drop_next()
    handel.kaufen(sichtung(), T0)
    abfragen, echt = [], handel.journal.sync

    def sync(now):
        abfragen.append(now)
        return echt(now)

    monkeypatch.setattr(handel.journal, "sync", sync)
    handel.schritt(T0 + timedelta(seconds=19))
    ohne_storno = len(abfragen)
    handel.schritt(T0 + timedelta(seconds=20))
    assert len(abfragen) == 2 * ohne_storno


def test_kauf_der_beim_stornieren_ausgefuehrt_wird_ist_ein_trade(monkeypatch):
    conn, broker, handel = welt()
    broker.hold_next()
    handel.kaufen(sichtung(), T0)

    def zu_spaet(client_order_id):
        broker.fill_rest(client_order_id)
        return broker.order_status(client_order_id)

    zaehle_stornos(monkeypatch, broker, zu_spaet)
    handel.schritt(T0 + timedelta(seconds=20))
    trade = papertrades(conn)[0]
    assert (trade.stueck, trade.kosten) == (D("25"), D("500"))


def test_spaeter_gemeldete_ablehnung_ergibt_keinen_trade():
    conn, broker, handel = welt()
    broker.hold_next()
    handel.kaufen(sichtung(), T0)
    kauf = broker.received[0]
    broker._orders[kauf] = replace(broker._orders[kauf], status=OrderStatus.REJECTED)
    handel.schritt(T0 + timedelta(seconds=1))
    trade = papertrades(conn)[0]
    assert trade.gekauft_at is None and trade.ohne_order == "nicht ausgeführt"


# --- Verkäufe ---------------------------------------------------------------------------


def gekauft(preise=None):
    conn, broker, handel = welt(preise)
    buch.tag_merken(conn, date(2027, 1, 6), "paper")
    handel.kaufen(sichtung(), T0)
    handel.schritt(T0)
    return conn, broker, handel


def test_verkauf_nach_30_minuten():
    conn, broker, handel = gekauft()
    handel.schritt(T0 + timedelta(minutes=29, seconds=59))
    assert broker.positions() == {"ABC": D("25")}
    broker.prices["ABC"] = D("21")
    handel.schritt(T0 + timedelta(minutes=30))
    handel.schritt(T0 + timedelta(minutes=30, seconds=1))
    trade = papertrades(conn)[0]
    assert broker.positions() == {} and trade.erloes == D("525")


def test_abgelehnter_verkauf_geht_nach_einer_minute_mit_neuer_id_hinaus():
    conn, broker, handel = gekauft()
    broker.reject_next("gestört")
    handel.schritt(T0 + timedelta(minutes=30))
    handel.schritt(T0 + timedelta(minutes=30, seconds=59))
    assert broker.positions() == {"ABC": D("25")}
    handel.schritt(T0 + timedelta(minutes=31))
    assert broker.positions() == {}
    assert len(set(broker.received)) == 3  # Kauf und zwei Verkäufe


def test_haengender_verkauf_wird_storniert_und_der_rest_neu_gesendet():
    conn, broker, handel = gekauft()
    broker.fill_next_partially(D("10"))
    handel.schritt(T0 + timedelta(minutes=30))
    handel.schritt(T0 + timedelta(minutes=31))        # 60 s offen: Storno
    handel.schritt(T0 + timedelta(minutes=32))        # Rest neu
    handel.schritt(T0 + timedelta(minutes=32, seconds=1))
    assert broker.positions() == {} and papertrades(conn)[0].erloes == D("500")


def test_unbekannter_ausgang_haelt_an_und_sendet_nichts_mehr():
    conn, broker, handel = gekauft()
    broker.drop_next()
    handel.schritt(T0 + timedelta(minutes=30))
    handel.schritt(T0 + timedelta(minutes=32))
    assert "Notverkauf prüfen" in buch.sperre(conn, "halt")
    assert len(broker.received) == 1
    assert handel.kaufen(sichtung(accession="0001-27-000009", ticker="XYZ"), T0) == "angehalten"


def test_raeumen_zehn_minuten_vor_schluss():
    conn, broker, handel = gekauft()
    broker.reject_next("gestört")
    handel.schritt(T0 + timedelta(hours=5, minutes=49, seconds=30))   # 15:49:30 ET
    handel.schritt(T0 + timedelta(hours=5, minutes=50))               # 15:50 ET, keine Minute Wartezeit
    assert broker.positions() == {}


def test_neustart_verkauft_ueberfaellige_position_sofort():
    conn, broker, _ = gekauft()
    neu = Handel(conn, broker, Kurse(broker))
    neu.schritt(T0 + timedelta(minutes=40))
    assert broker.positions() == {}


def test_neustart_kauft_nicht_noch_einmal():
    conn, broker, _ = gekauft()
    neu = Handel(conn, broker, Kurse(broker))
    neu.kaufen(sichtung(), T0 + timedelta(seconds=5))
    assert broker.positions() == {"ABC": D("25")}


def test_bestand_ueber_nacht_wird_zur_eroeffnung_verkauft_und_gemeldet():
    conn, broker, handel = gekauft()
    morgen_offen = T0 + timedelta(days=1) - timedelta(minutes=25)     # 09:35 ET
    buch.tag_merken(conn, date(2027, 1, 7), "paper")
    handel.schritt(morgen_offen)
    assert broker.positions() == {}
    assert "Bestand über Nacht" in buch.tage(conn)[-1].stoerungen


def test_kein_nachkauf_solange_bestand_vom_vortag_da_ist():
    conn, broker, handel = gekauft()
    morgen_offen = T0 + timedelta(days=1) - timedelta(minutes=25)
    assert handel.kaufen(weitere(2), morgen_offen) == "bestand_offen"
    assert broker.positions() == {"ABC": D("25")} and len(broker.received) == 1
    handel.schritt(morgen_offen)  # verkauft den alten Bestand
    handel.schritt(morgen_offen + timedelta(seconds=1))
    assert handel.kaufen(weitere(3), morgen_offen + timedelta(seconds=2)) is None


def test_kein_nachkauf_solange_ein_alter_kauf_ungeklaert_ist():
    """Absturz nach dem Senden: Alpaca hat den Kauf ausgeführt, das Buch weiß es noch nicht."""
    conn, broker, handel = welt()
    broker.timeout_next()
    handel.kaufen(sichtung(), T0)
    neu = Handel(conn, broker, Kurse(broker))
    morgen_offen = T0 + timedelta(days=1) - timedelta(minutes=25)
    assert neu.kaufen(weitere(2), morgen_offen) == "bestand_offen"
    assert broker.positions() == {"ABC": D("25")} and len(broker.received) == 1


def test_absage_steht_mit_grund_im_buch():
    conn, broker, handel = welt()
    handel.absagen(sichtung(), T0, "nicht_frisch")
    assert papertrades(conn)[0].ohne_order == "nicht_frisch" and broker.received == []


def test_verkauf_laeuft_trotz_abschaltung():
    conn, broker, handel = gekauft()
    buch.sperren(conn, "abschaltung", "Verlust", T0)
    handel.schritt(T0 + timedelta(minutes=30))
    assert broker.positions() == {}


def test_fremder_bestand_haelt_an():
    conn, broker, handel = welt({"ABC": D("20"), "XYZ": D("5")})
    broker.place_order("fremd", "XYZ", Side.BUY, D("1"))
    handel.schritt(T0)
    handel.schritt(T0 + timedelta(seconds=9))
    assert buch.sperre(conn, "halt") is None
    handel.schritt(T0 + timedelta(seconds=10))
    assert buch.sperre(conn, "halt") == "Bestand weicht ab: XYZ"


def test_abweichung_die_zwischendurch_verschwindet_zaehlt_von_vorn(monkeypatch):
    conn, broker, handel = gekauft()
    echt = broker.positions
    monkeypatch.setattr(broker, "positions", dict)  # Bestand hinkt der Ausführung nach
    handel.schritt(T0 + timedelta(seconds=5))
    monkeypatch.setattr(broker, "positions", echt)
    handel.schritt(T0 + timedelta(seconds=10))
    monkeypatch.setattr(broker, "positions", dict)
    handel.schritt(T0 + timedelta(seconds=15))
    handel.schritt(T0 + timedelta(seconds=24))
    assert buch.sperre(conn, "halt") is None
    handel.schritt(T0 + timedelta(seconds=25))
    assert buch.sperre(conn, "halt") == "Bestand weicht ab: ABC"


def test_brokerfehler_im_schritt_ist_eine_stoerung_kein_absturz(monkeypatch):
    conn, broker, handel = gekauft()
    monkeypatch.setattr(broker, "positions", lambda: (_ for _ in ()).throw(BrokerError("503")))
    handel.schritt(T0 + timedelta(minutes=1))
    assert "503" in buch.tage(conn)[0].stoerungen


def test_notverkauf_verkauft_trotz_halt_und_laesst_ihn_stehen():
    conn, broker, handel = gekauft()
    buch.sperren(conn, "halt", "Notverkauf prüfen: ABC", T0)
    handel.notverkauf("ABC", T0 + timedelta(minutes=5))
    assert broker.positions() == {} and buch.sperre(conn, "halt") is not None


def test_ueberfaelliger_verkauf_wartet_auf_die_offene_boerse():
    conn, broker, handel = gekauft()
    buch.tag_merken(conn, date(2027, 1, 7), "paper")
    handel.schritt(T0 + timedelta(days=1) - timedelta(minutes=26))  # 09:34 ET
    assert broker.positions() == {"ABC": D("25")}
    assert "Bestand über Nacht" in buch.tage(conn)[-1].stoerungen


def test_kauf_von_gestern_der_erst_heute_geklaert_wird_gilt_als_ueber_nacht():
    conn, broker, handel = welt()
    broker.timeout_next()
    handel.kaufen(sichtung(), T0)
    buch.tag_merken(conn, date(2027, 1, 7), "paper")
    handel.schritt(T0 + timedelta(days=1) - timedelta(minutes=25))
    assert broker.positions() == {}
    assert "Bestand über Nacht" in buch.tage(conn)[-1].stoerungen


def test_teilverkauf_setzt_erloes_und_zeit_erst_zum_schluss():
    conn, broker, handel = gekauft()
    broker.fill_next_partially(D("10"))
    handel.schritt(T0 + timedelta(minutes=30))
    handel.schritt(T0 + timedelta(minutes=30, seconds=30))
    trade = papertrades(conn)[0]
    assert trade.erloes is None and trade.verkauft_at is None
    broker.prices["ABC"] = D("30")
    handel.schritt(T0 + timedelta(minutes=31))
    handel.schritt(T0 + timedelta(minutes=31, seconds=1))
    trade = papertrades(conn)[0]
    assert trade.erloes == D("650") and trade.verkauft_at == T0 + timedelta(minutes=31, seconds=1)


def test_verkauf_der_beim_stornieren_ausgefuehrt_wird_geht_nicht_noch_einmal(monkeypatch):
    conn, broker, handel = gekauft()
    broker.hold_next()
    handel.schritt(T0 + timedelta(minutes=30))

    def zu_spaet(client_order_id):
        broker.fill_rest(client_order_id)
        return broker.order_status(client_order_id)

    zaehle_stornos(monkeypatch, broker, zu_spaet)
    handel.schritt(T0 + timedelta(minutes=31))
    handel.schritt(T0 + timedelta(minutes=31, seconds=1))
    assert len(broker.received) == 2 and papertrades(conn)[0].erloes == D("500")


def test_ohne_bestaetigtes_storno_geht_kein_zweiter_verkauf_hinaus(monkeypatch):
    conn, broker, handel = gekauft()
    broker.hold_next()
    handel.schritt(T0 + timedelta(minutes=30))
    stornos = zaehle_stornos(monkeypatch, broker, broker.order_status)  # nur angenommen
    for sekunde in range(11):
        handel.schritt(T0 + timedelta(minutes=31, seconds=sekunde))
    assert len(broker.received) == 2
    assert len(stornos) == 3  # bei 0, 5 und 10 s


def test_nicht_gesendeter_verkauf_wartet_eine_minute():
    conn, broker, handel = gekauft()
    broker.refuse_next("keine Verbindung")
    handel.schritt(T0 + timedelta(minutes=30))
    assert "keine Verbindung" in buch.tage(conn)[0].stoerungen
    handel.schritt(T0 + timedelta(minutes=30, seconds=59))
    assert broker.positions() == {"ABC": D("25")}
    handel.schritt(T0 + timedelta(minutes=31))
    assert broker.positions() == {}


def test_gescheiterter_verkauf_haelt_die_anderen_nur_einen_schritt_auf():
    conn, broker, handel = welt({"ABC": D("20"), "XYZ": D("10")})
    handel.kaufen(sichtung(), T0)
    handel.kaufen(weitere(2, "XYZ"), T0)
    handel.schritt(T0)
    broker.refuse_next("keine Verbindung")
    handel.schritt(T0 + timedelta(minutes=30))
    handel.schritt(T0 + timedelta(minutes=30, seconds=1))
    assert broker.positions() == {"ABC": D("25")}


def test_verlorene_antwort_beim_verkauf_haelt_nicht_an():
    conn, broker, handel = gekauft()
    broker.timeout_next()
    handel.schritt(T0 + timedelta(minutes=30))
    handel.schritt(T0 + timedelta(minutes=30, seconds=1))
    assert papertrades(conn)[0].erloes == D("500") and buch.sperre(conn, "halt") is None


def test_ungeklaerter_verkauf_haelt_erst_nach_15_sekunden_an(monkeypatch):
    conn, broker, handel = welt()
    trades_in_abc(monkeypatch, handel, 1, 2)
    handel.schritt(T0)
    broker.drop_next()
    for sekunde in (0, 1, 15):
        handel.schritt(T0 + timedelta(minutes=30, seconds=sekunde))
    assert buch.sperre(conn, "halt") is None
    assert len(broker.received) == 2  # auch der zweite Trade in ABC wartet
    handel.schritt(T0 + timedelta(minutes=30, seconds=16))
    assert buch.sperre(conn, "halt") == "Notverkauf prüfen: ABC"
    assert len(broker.received) == 2


@pytest.mark.parametrize("spaeter", [timedelta(minutes=61), timedelta(hours=5, minutes=50)])
def test_verlorener_verkauf_geht_erst_nach_der_freigabe_neu_hinaus(spaeter):
    conn, broker, handel = gekauft()
    broker.drop_next()
    handel.schritt(T0 + timedelta(minutes=30))
    handel.schritt(T0 + timedelta(minutes=30, seconds=16))
    handel.schritt(T0 + spaeter)  # im Journal längst LOST
    handel.schritt(T0 + spaeter + timedelta(seconds=1))
    assert broker.positions() == {"ABC": D("25")}
    buch.freigeben(conn, T0 + spaeter + timedelta(seconds=2))
    handel.schritt(T0 + spaeter + timedelta(seconds=2))
    assert broker.positions() == {}


def test_unklarer_verkauf_sperrt_seinen_ticker_auch_neben_einem_anderen_halt():
    conn, broker, handel = welt({"ABC": D("20"), "XYZ": D("10")})
    handel.kaufen(sichtung(), T0)
    handel.kaufen(weitere(2, "XYZ"), T0)
    handel.schritt(T0)
    buch.sperren(conn, "halt", "Bestand weicht ab: TEU", T0)
    broker.drop_next()
    handel.schritt(T0 + timedelta(minutes=30))  # ABC verloren, XYZ verkauft
    handel.schritt(T0 + timedelta(minutes=30, seconds=1))
    handel.schritt(T0 + timedelta(minutes=30, seconds=16))
    assert buch.sperre(conn, "halt") == "Bestand weicht ab: TEU; Notverkauf prüfen: ABC"
    handel.schritt(T0 + timedelta(minutes=61))
    assert broker.positions() == {"ABC": D("25")}


def test_raeumen_storniert_offenen_verkauf_sofort_und_verkauft_neu():
    conn, broker, handel = gekauft()
    broker.hold_next()
    handel.schritt(T0 + timedelta(hours=5, minutes=49, seconds=50))
    handel.schritt(T0 + timedelta(hours=5, minutes=50))
    assert broker.positions() == {} and len(broker.received) == 3


def test_raeumen_verkauft_auch_vor_ablauf_der_haltezeit():
    conn, broker, handel = welt()
    spaet = T0 + timedelta(hours=5, minutes=40)
    handel.kaufen(sichtung(), spaet)
    handel.schritt(spaet)
    handel.schritt(spaet + timedelta(minutes=9, seconds=59))
    assert broker.positions() == {"ABC": D("25")}
    handel.schritt(spaet + timedelta(minutes=10))
    assert broker.positions() == {}


def test_raeumen_am_verkuerzten_tag():
    conn, broker, handel = welt()
    mittag = T0.replace(month=11, day=26, hour=17, minute=45)  # 12:45 ET, Schluss 13:00
    handel.kaufen(sichtung(), mittag)
    handel.schritt(mittag)
    handel.schritt(mittag + timedelta(minutes=5))
    assert broker.positions() == {}


def test_abgelehnter_verkauf_beim_raeumen_wird_nicht_jede_sekunde_wiederholt():
    conn, broker, handel = gekauft()
    schluss = T0 + timedelta(hours=5, minutes=50)
    broker.reject_next("gestört")
    handel.schritt(schluss)
    handel.schritt(schluss + timedelta(seconds=4))
    assert broker.positions() == {"ABC": D("25")}
    handel.schritt(schluss + timedelta(seconds=5))
    assert broker.positions() == {}


def test_abschaltung_steht_gleich_nach_dem_verkauf_auch_bei_halt():
    conn, broker, handel = gekauft()
    buch.sperren(conn, "halt", "Prüfen", T0)
    broker.prices["ABC"] = D("0")
    handel.schritt(T0 + timedelta(minutes=30))
    handel.schritt(T0 + timedelta(minutes=30, seconds=1))
    assert buch.sperre(conn, "abschaltung") == "Verlustgrenze erreicht"


def test_laufende_order_gilt_nicht_als_abweichung(monkeypatch):
    conn, broker, handel = welt()
    broker.drop_next()
    handel.kaufen(sichtung(), T0)
    # Die Ausführung steht schon im Bestand, die Order lässt sich noch nicht abfragen.
    monkeypatch.setattr(broker, "positions", lambda: {"ABC": D("25")})
    handel.schritt(T0 + timedelta(seconds=1))
    assert buch.sperre(conn, "halt") is None


def test_absturz_vor_dem_senden_des_verkaufs_wird_nach_einer_minute_nachgeholt(monkeypatch):
    conn, broker, handel = gekauft()

    def absturz(*args):
        raise RuntimeError("Absturz")

    with monkeypatch.context() as m:
        m.setattr(handel.journal, "send", absturz)
        with pytest.raises(RuntimeError):
            handel.schritt(T0 + timedelta(minutes=30))
    neu = Handel(conn, broker, Kurse(broker))
    neu.schritt(T0 + timedelta(minutes=31))
    assert broker.positions() == {} and len(broker.received) == 2


def test_notverkauf_traegt_erloes_und_zeit_ein():
    conn, broker, handel = gekauft()
    text = handel.notverkauf("ABC", T0 + timedelta(minutes=5))
    trade = papertrades(conn)[0]
    assert trade.erloes == D("500") and trade.verkauft_at == T0 + timedelta(minutes=5)
    assert text == "ABC: 25 von 25 Stück verkauft"


def test_notverkauf_storniert_erst_die_offene_order_und_verkauft_den_rest():
    conn, broker, handel = gekauft()
    broker.fill_next_partially(D("10"))
    handel.schritt(T0 + timedelta(minutes=30))
    handel.notverkauf("ABC", T0 + timedelta(minutes=30, seconds=10))
    assert broker.positions() == {} and papertrades(conn)[0].erloes == D("500")


def test_notverkauf_verkauft_den_schon_ausgefuehrten_teil_eines_laufenden_kaufs():
    conn, broker, handel = welt()
    broker.fill_next_partially(D("10"))
    handel.kaufen(sichtung(), T0)
    handel.notverkauf("ABC", T0 + timedelta(seconds=5))
    trade = papertrades(conn)[0]
    assert broker.positions() == {}
    assert (trade.stueck, trade.kosten, trade.erloes) == (D("10"), D("200"), D("200"))


def test_notverkauf_sendet_nichts_solange_ein_ausgang_unbekannt_ist():
    conn, broker, handel = gekauft()
    broker.drop_next()
    handel.schritt(T0 + timedelta(minutes=30))
    with pytest.raises(NichtVerkauft, match="Nichts gesendet"):
        handel.notverkauf("ABC", T0 + timedelta(minutes=31))
    assert len(broker.received) == 1
    handel.notverkauf("ABC", T0 + timedelta(minutes=60))  # jetzt LOST, der Ausgang steht fest
    assert broker.positions() == {}


def test_notverkauf_und_lauf_verkaufen_dieselbe_position_nicht_doppelt(monkeypatch):
    conn, broker, handel = gekauft()
    zweiter = Handel(conn, broker, Kurse(broker))
    echt = broker.positions

    def positions():
        bestand = echt()
        monkeypatch.setattr(broker, "positions", echt)
        broker.hold_next()
        zweiter.schritt(T0 + timedelta(minutes=30))  # der Lauf ist schneller
        return bestand

    monkeypatch.setattr(broker, "positions", positions)
    with pytest.raises(NichtVerkauft, match="Nichts gesendet: Ein anderer Verkauf läuft schon"):
        handel.notverkauf("ABC", T0 + timedelta(minutes=30))
    assert len(broker.received) == 2


def test_notverkauf_verkauft_auch_fremden_bestand():
    conn, broker, handel = welt()
    broker.place_order("fremd", "ABC", Side.BUY, D("3"))
    assert handel.notverkauf("ABC", T0) == "ABC: 3 von 3 Stück verkauft"
    assert broker.positions() == {}


@pytest.mark.parametrize("vorher", [welt, lambda: gekauft()])
def test_nach_notverkauf_fremder_stuecke_stimmt_der_abgleich_wieder(vorher):
    conn, broker, handel = vorher()
    broker.place_order("fremd", "ABC", Side.BUY, D("5"))
    for sekunde in range(5, 21, 5):
        handel.schritt(T0 + timedelta(seconds=sekunde))
    assert buch.sperre(conn, "halt") == "Bestand weicht ab: ABC"
    handel.notverkauf("ABC", T0 + timedelta(seconds=30))
    assert broker.positions() == {}
    buch.freigeben(conn, T0 + timedelta(seconds=31))
    for sekunde in range(35, 66, 5):
        handel.schritt(T0 + timedelta(seconds=sekunde))
    assert buch.sperre(conn, "halt") is None


def test_teilweiser_notverkauf_fremder_stuecke_haelt_weiter_an():
    conn, broker, handel = welt()
    broker.place_order("fremd", "ABC", Side.BUY, D("5"))
    broker.fill_next_partially(D("3"))
    handel.notverkauf("ABC", T0)
    for sekunde in range(60, 91, 5):  # nach 60 s wird der Rest storniert
        handel.schritt(T0 + timedelta(seconds=sekunde))
    assert broker.positions() == {"ABC": D("2")}
    assert buch.sperre(conn, "halt") == "Bestand weicht ab: ABC"


def test_notverkauf_ohne_bestand():
    _, broker, handel = welt()
    assert handel.notverkauf("ABC", T0) == "Kein Bestand in ABC"
    assert broker.received == []


def test_notverkauf_nennt_die_ablehnung():
    conn, broker, handel = gekauft()
    broker.reject_next("gestört")
    with pytest.raises(NichtVerkauft) as fehler:
        handel.notverkauf("ABC", T0 + timedelta(minutes=5))
    assert str(fehler.value) == "ABC: 0 von 25 Stück verkauft (rejected: gestört)"
    assert papertrades(conn)[0].verkauft_at is None


def test_notverkauf_kurz_nach_einem_gescheiterten_verkauf_sagt_warum_nichts_ging():
    conn, broker, handel = gekauft()
    broker.reject_next("gestört")
    handel.schritt(T0 + timedelta(minutes=30))
    with pytest.raises(NichtVerkauft) as fehler:
        handel.notverkauf("ABC", T0 + timedelta(minutes=30, seconds=4))
    text = str(fehler.value)
    assert text.startswith("Nichts gesendet: Der letzte Verkaufsversuch (rejected) ist weniger als 5")
    assert broker.positions() == {"ABC": D("25")}
    handel.notverkauf("ABC", T0 + timedelta(minutes=30, seconds=5))
    assert broker.positions() == {}


def test_notverkauf_mit_unbekanntem_ausgang_gilt_nicht_als_verkauft():
    _, broker, handel = gekauft()
    broker.drop_next()
    with pytest.raises(NichtVerkauft, match="pending"):
        handel.notverkauf("ABC", T0 + timedelta(minutes=5))


@pytest.mark.parametrize("geklaert", [False, True])
def test_notverkauf_laesst_stuecke_eines_neuen_kaufs_liegen(monkeypatch, geklaert):
    conn, broker, handel = welt()
    lauf = Handel(conn, broker, Kurse(broker))
    echt = broker.positions

    def positions():
        monkeypatch.setattr(broker, "positions", echt)
        lauf.kaufen(sichtung(), T0)  # der Lauf kauft, während der Befehl arbeitet
        if geklaert:
            lauf.schritt(T0)
        return echt()

    monkeypatch.setattr(broker, "positions", positions)
    with pytest.raises(NichtVerkauft, match="Nichts gesendet: .*neuer Kauf"):
        handel.notverkauf("ABC", T0)
    assert broker.positions() == {"ABC": D("25")}


def test_notverkauf_verkauft_den_eigenen_trade_und_laesst_den_neuen_kauf_liegen(monkeypatch):
    conn, broker, handel = gekauft()
    lauf = Handel(conn, broker, Kurse(broker))
    echt = broker.positions

    def positions():
        monkeypatch.setattr(broker, "positions", echt)
        with monkeypatch.context() as m:  # Kaufregel 4 verhindert das sonst schon vorher
            m.setattr(lauf, "_positionen", list)
            assert lauf.kaufen(weitere(2), T0 + timedelta(minutes=5)) is None
        return echt()

    monkeypatch.setattr(broker, "positions", positions)
    with pytest.raises(NichtVerkauft, match="ABC: 25 von 50 Stück verkauft .*neuer Kauf"):
        handel.notverkauf("ABC", T0 + timedelta(minutes=5))
    assert broker.positions() == {"ABC": D("25")}


# --- Fehlender Bestand ------------------------------------------------------------------


FAELLIG = T0 + timedelta(minutes=30)


def test_fehlender_bestand_haelt_an_statt_jede_minute_zu_verkaufen():
    conn, broker, handel = gekauft()
    broker._positions.clear()  # außerhalb des Programms verkauft
    for minute in range(10):
        handel.schritt(FAELLIG + timedelta(minutes=minute))
    assert len(broker.received) == 1  # nur der Kauf
    assert len(handel.journal.entries()) == 1
    assert buch.sperrgruende(conn, "halt") == ["Bestand weicht ab: ABC", "Bestand fehlt: ABC"]
    assert buch.tage(conn)[0].stoerungen == ("Bestand fehlt: ABC",)


def test_fehlender_bestand_haelt_erst_nach_10_sekunden_an_sendet_aber_gleich_nichts():
    conn, broker, handel = gekauft()
    broker._positions.clear()
    for sekunde in range(10):
        handel.schritt(FAELLIG + timedelta(seconds=sekunde))
    assert buch.sperre(conn, "halt") is None and len(handel.journal.entries()) == 1
    handel.schritt(FAELLIG + timedelta(seconds=10))
    assert "Bestand fehlt: ABC" in buch.sperrgruende(conn, "halt")


def test_bestand_der_wieder_da_ist_wird_verkauft():
    conn, broker, handel = gekauft()
    bestand = broker.positions()
    broker._positions.clear()
    handel.schritt(FAELLIG)
    handel.schritt(FAELLIG + timedelta(seconds=10))
    broker._positions.update(bestand)
    handel.schritt(FAELLIG + timedelta(seconds=15))
    assert broker.positions() == {} and len(broker.received) == 2


def test_bestand_fuer_nur_einen_von_zwei_trades_reicht_nicht(monkeypatch):
    conn, broker, handel = welt({"ABC": D("20"), "XYZ": D("10")})
    trades_in_abc(monkeypatch, handel, 1, 2)
    handel.kaufen(weitere(3, "XYZ"), T0)
    handel.schritt(T0)
    broker._positions["ABC"] = D("25")
    handel.schritt(FAELLIG)
    handel.schritt(FAELLIG + timedelta(seconds=10))
    assert broker.positions() == {"ABC": D("25")}  # XYZ geht trotzdem hinaus
    assert "Bestand fehlt: ABC" in buch.sperrgruende(conn, "halt")


def test_bestand_der_zwischen_zwei_abgleichen_verschwindet_wird_nicht_verkauft():
    conn, broker, handel = gekauft()
    handel.schritt(FAELLIG - timedelta(seconds=1))  # Abgleich, Bestand noch da
    broker._positions.clear()
    handel.schritt(FAELLIG)
    assert len(handel.journal.entries()) == 1


# --- Ausbuchen --------------------------------------------------------------------------


def ohne_bestand():
    conn, broker, handel = gekauft()
    broker._positions.clear()
    handel.schritt(FAELLIG)
    handel.schritt(FAELLIG + timedelta(seconds=10))
    return conn, broker, handel, FAELLIG + timedelta(minutes=1)


def test_ausbuchen_schliesst_den_trade_ohne_erloes():
    conn, broker, handel, now = ohne_bestand()
    assert "1 Papertrade" in handel.ausbuchen("ABC", now)
    trade = papertrades(conn)[0]
    assert (trade.ausgebucht_at, trade.erloes, trade.verkauft_at) == (now, None, None)
    assert verlust(conn) == D("0") and len(broker.received) == 1
    assert "Ausgebucht: ABC" in buch.tage(conn)[0].stoerungen
    assert handel.ausbuchen("ABC", now) == "Kein offener Papertrade in ABC"


def test_nach_ausbuchen_und_freigabe_haelt_nichts_mehr_an():
    conn, broker, handel, now = ohne_bestand()
    handel.ausbuchen("ABC", now)
    assert buch.sperre(conn, "halt") is not None  # die Sperre bleibt bis zur Freigabe
    buch.freigeben(conn, now)
    for sekunde in range(30):
        handel.schritt(now + timedelta(seconds=sekunde))
    assert buch.sperre(conn, "halt") is None and len(broker.received) == 1


def test_ausgebuchter_trade_bindet_am_naechsten_tag_kein_budget():
    conn, broker, handel, now = ohne_bestand()
    handel.ausbuchen("ABC", now)
    assert handel._gebunden(now) == D("500")
    assert handel._gebunden(now + timedelta(days=1)) == D("0")


def test_ausbuchen_weigert_sich_solange_der_bestand_da_ist():
    conn, broker, handel = gekauft()
    with pytest.raises(NichtAusgebucht, match="notverkauf"):
        handel.ausbuchen("ABC", T0 + timedelta(minutes=5))
    assert papertrades(conn)[0].ausgebucht_at is None


@pytest.mark.parametrize("stoerung", ["drop_next", "hold_next"])
def test_ausbuchen_weigert_sich_solange_eine_order_laeuft(stoerung):
    conn, broker, handel = gekauft()
    getattr(broker, stoerung)()
    handel.schritt(FAELLIG)
    broker._positions.clear()
    with pytest.raises(NichtAusgebucht, match="Order"):
        handel.ausbuchen("ABC", FAELLIG + timedelta(seconds=1))
    assert papertrades(conn)[0].ausgebucht_at is None


def test_rest_nach_einem_split_erst_notverkaufen_dann_ausbuchen():
    conn, broker, handel = gekauft()
    broker._positions["ABC"] = D("2")
    handel.notverkauf("ABC", FAELLIG)
    handel.ausbuchen("ABC", FAELLIG + timedelta(seconds=1))
    trade = papertrades(conn)[0]
    assert trade.ausgebucht_at is not None and trade.erloes is None
    for sekunde in range(2, 30):
        handel.schritt(FAELLIG + timedelta(seconds=sekunde))
    assert buch.sperre(conn, "halt") is None


def test_ausbuchen_nennt_einen_rest_beim_broker():
    conn, broker, handel = gekauft()
    broker._positions["ABC"] = D("2")
    assert "noch 2 Stück" in handel.ausbuchen("ABC", FAELLIG)


def test_ausbuchen_kommt_einem_verkauf_des_laufs_nicht_in_die_quere(monkeypatch):
    conn, broker, handel = gekauft()
    lauf = Handel(conn, broker, Kurse(broker))
    echt = broker.positions

    def positions():
        monkeypatch.setattr(broker, "positions", echt)
        broker.hold_next()
        lauf.schritt(FAELLIG)  # der Lauf verkauft, während der Befehl arbeitet
        return {}

    monkeypatch.setattr(broker, "positions", positions)
    with pytest.raises(NichtAusgebucht):
        handel.ausbuchen("ABC", FAELLIG)
    assert papertrades(conn)[0].ausgebucht_at is None


def test_ausbuchen_schluckt_keinen_verkauf_der_gerade_ausgefuehrt_wurde(monkeypatch):
    """Der Lauf sendet nach der Prüfung auf laufende Orders, Alpaca führt sofort aus."""
    conn, broker, handel = gekauft()
    lauf = Handel(conn, broker, Kurse(broker))
    echt = handel._ticker_abschliessen

    def abschliessen(ticker, now):
        monkeypatch.setattr(handel, "_ticker_abschliessen", echt)
        echt(ticker, now)
        broker.hold_next()
        lauf.schritt(FAELLIG)
        (verkauf,) = [e for e in lauf.journal.entries() if e.side is Side.SELL]
        broker.fill_rest(verkauf.client_order_id)  # das Journal weiß davon noch nichts

    monkeypatch.setattr(handel, "_ticker_abschliessen", abschliessen)
    with pytest.raises(NichtAusgebucht):
        handel.ausbuchen("ABC", FAELLIG)
    trade = papertrades(conn)[0]
    assert trade.ausgebucht_at is None
    assert (trade.erloes, trade.verkauft_at) == (D("500"), FAELLIG)


def verkauf_ohne_journal(conn, gesendet_at):
    with conn:
        conn.execute(
            "INSERT INTO dt_verkaeufe (order_id, accession, gesendet_at) VALUES (?, ?, ?)",
            ("unterwegs", papertrades(conn)[0].accession, to_db_time(gesendet_at)),
        )


def test_ausbuchen_wartet_auf_einen_verkauf_der_gerade_angelegt_wird():
    """Zwischen dem Anlegen und dem Senden steht der Verkauf noch nicht im Journal."""
    conn, broker, handel, now = ohne_bestand()
    verkauf_ohne_journal(conn, now - timedelta(seconds=14))
    with pytest.raises(NichtAusgebucht, match="Verkauf"):
        handel.ausbuchen("ABC", now)
    assert papertrades(conn)[0].ausgebucht_at is None


def test_ausbuchen_geht_nach_einem_verkauf_der_nie_hinausging():
    conn, broker, handel, now = ohne_bestand()
    verkauf_ohne_journal(conn, now - timedelta(seconds=15))
    handel.ausbuchen("ABC", now)
    assert papertrades(conn)[0].ausgebucht_at == now


def test_ausbuchen_traut_dem_bestand_kurz_nach_dem_kauf_nicht():
    """Die Bestandsliste kann einer Ausführung nachhinken."""
    conn, broker, handel = gekauft()
    broker._positions.clear()
    with pytest.raises(NichtAusgebucht, match="gekauft"):
        handel.ausbuchen("ABC", T0 + timedelta(seconds=9))
    assert papertrades(conn)[0].ausgebucht_at is None
    handel.ausbuchen("ABC", T0 + timedelta(seconds=10))
    assert papertrades(conn)[0].ausgebucht_at is not None


# --- Zahl der Abfragen ------------------------------------------------------------------


def zaehle_abfragen(monkeypatch, broker):
    aufrufe = []

    def zaehlend(name):
        echt = getattr(broker, name)

        def aufruf(*args, **kwargs):
            aufrufe.append(name)
            return echt(*args, **kwargs)

        monkeypatch.setattr(broker, name, aufruf)

    for name in ("positions", "order_status", "cancel_order", "place_order"):
        zaehlend(name)
    return aufrufe


def test_im_leerlauf_nur_alle_5_sekunden_eine_abfrage(monkeypatch):
    conn, broker, handel = gekauft()
    aufrufe = zaehle_abfragen(monkeypatch, broker)
    je_schritt = []
    for sekunde in range(1, 11):
        vorher = len(aufrufe)
        handel.schritt(T0 + timedelta(seconds=sekunde))
        je_schritt.append(len(aufrufe) - vorher)
    assert je_schritt == [0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    assert set(aufrufe) == {"positions"}


def test_mit_offener_order_je_schritt_eine_statusabfrage_und_ein_abgleich(monkeypatch):
    conn, broker, handel = welt()
    broker.hold_next()
    handel.kaufen(sichtung(), T0)
    aufrufe = zaehle_abfragen(monkeypatch, broker)
    for sekunde in range(1, 6):
        aufrufe.clear()
        handel.schritt(T0 + timedelta(seconds=sekunde))
        assert sorted(aufrufe) == ["order_status", "positions"]
    aufrufe.clear()
    handel.schritt(T0 + timedelta(seconds=20))
    # Die Antwort auf das Storno reicht, die Order wird nicht noch einmal abgefragt.
    assert sorted(aufrufe) == ["cancel_order", "order_status", "positions"]
    assert papertrades(conn)[0].ohne_order == "nicht ausgeführt"


def test_neue_abweichung_wird_jede_sekunde_geprueft_eine_alte_alle_5(monkeypatch):
    conn, broker, handel = welt({"ABC": D("20"), "XYZ": D("5")})
    broker.place_order("fremd", "XYZ", Side.BUY, D("1"))
    aufrufe = zaehle_abfragen(monkeypatch, broker)
    for sekunde in range(11):
        handel.schritt(T0 + timedelta(seconds=sekunde))
    assert len(aufrufe) == 11 and buch.sperre(conn, "halt") == "Bestand weicht ab: XYZ"
    for sekunde in range(11, 21):
        handel.schritt(T0 + timedelta(seconds=sekunde))
    assert len(aufrufe) == 13


# So viele Anfragen stellt der Alpaca-Adapter höchstens je Aufruf.
ANFRAGEN = {"positions": 1, "order_status": 1, "cancel_order": 3, "place_order": 2}


def test_raeumen_mit_zehn_haengenden_orders_bleibt_unter_200_abfragen_je_minute(monkeypatch):
    ticker = [f"T{b}" for b in "ABCDEFGHIJ"]
    conn, broker, handel = welt(dict.fromkeys(ticker, D("20")))
    for nummer, name in enumerate(ticker):
        assert handel.kaufen(weitere(nummer, name), T0) is None
    handel.schritt(T0)
    assert len(broker.positions()) == 10

    haengt = True
    echt = broker.place_order

    def senden(*args):
        if haengt:
            broker.hold_next()
        return echt(*args)

    monkeypatch.setattr(broker, "place_order", senden)
    aufrufe = zaehle_abfragen(monkeypatch, broker)
    je_sekunde = []
    beginn = T0 + timedelta(hours=5, minutes=50)
    for sekunde in range(590):
        haengt = sekunde < 200  # neue Orders gehen nur bis 5 Minuten vor Schluss hinaus
        aufrufe.clear()
        handel.schritt(beginn + timedelta(seconds=sekunde))
        je_sekunde.append(sum(ANFRAGEN[name] for name in aufrufe))
    assert max(sum(je_sekunde[i:i + 60]) for i in range(530)) <= 200
    assert broker.positions() == {}


@pytest.mark.parametrize("stelle", ["positions", "order_status"])
def test_nach_429_fragt_der_lauf_20_sekunden_nicht(monkeypatch, stelle):
    conn, broker, handel = welt()
    broker.hold_next()
    handel.kaufen(sichtung(), T0)

    def begrenzt(*_, **__):
        raise AbfrageLimit("Alpaca 429: too many requests")

    with monkeypatch.context() as m:
        m.setattr(broker, stelle, begrenzt)
        handel.schritt(T0 + timedelta(seconds=1))
    aufrufe = zaehle_abfragen(monkeypatch, broker)
    for sekunde in range(2, 21):
        handel.schritt(T0 + timedelta(seconds=sekunde))
    assert aufrufe == []
    handel.schritt(T0 + timedelta(seconds=22))
    assert aufrufe != []


def limit(aufrufe):
    def begrenzt(*_, **__):
        aufrufe.append(1)
        raise AbfrageLimit("Alpaca 429: too many requests")
    return begrenzt


def test_ein_429_beendet_den_schritt_ohne_weitere_abfrage_und_ohne_halt(monkeypatch):
    ticker = ["TA", "TB", "TC"]
    conn, broker, handel = welt(dict.fromkeys(ticker, D("20")))
    for nummer, name in enumerate(ticker):
        handel.kaufen(weitere(nummer, name), T0)
    handel.schritt(T0)
    verkauf = T0 + timedelta(minutes=30)
    broker.drop_next()  # der erste Verkauf bleibt ungeklärt
    handel.schritt(verkauf)
    handel.schritt(verkauf + timedelta(seconds=1))
    buch.tag_merken(conn, T0.date(), "paper")
    aufrufe = []
    abfragen = zaehle_abfragen(monkeypatch, broker)
    monkeypatch.setattr(broker, "order_status", limit(aufrufe))
    handel.schritt(verkauf + timedelta(seconds=16))
    assert len(aufrufe) == 1 and abfragen == []
    assert buch.sperre(conn, "halt") is None


def zwei_offene_orders(monkeypatch, side):
    """TA und TB mit je einer offenen Order in Richtung `side`, TC nur mit Kurs."""
    conn, broker, handel = welt(dict.fromkeys(["TA", "TB", "TC"], D("20")))
    buch.tag_merken(conn, T0.date(), "paper")
    echt = broker.place_order

    def senden(order_id, ticker, richtung, stueck):
        if richtung is side:
            broker.hold_next()
        return echt(order_id, ticker, richtung, stueck)

    monkeypatch.setattr(broker, "place_order", senden)
    for nummer, name in enumerate(["TA", "TB"]):
        assert handel.kaufen(weitere(nummer, name), T0) is None
    if side is Side.SELL:
        handel.schritt(T0)
        handel.schritt(FAELLIG)
    assert len(handel.journal.running()) == 2
    return conn, broker, handel


def gestoert_nach_der_ersten_abfrage(monkeypatch, broker, stelle):
    """Die erste Order ist ausgeführt und gemeldet, danach scheitert `stelle`."""
    if stelle == "positions":
        def ohne_bestandsliste():
            raise BrokerError("Alpaca 503: gestört")
        monkeypatch.setattr(broker, "positions", ohne_bestandsliste)
        return
    echt, abgefragt = broker.order_status, []

    def status(order_id, **kwargs):
        abgefragt.append(order_id)
        if len(abgefragt) > 1:
            raise AbfrageLimit("Alpaca 429: too many requests")
        return echt(order_id, **kwargs)

    monkeypatch.setattr(broker, "order_status", status)


@pytest.mark.parametrize("stelle", ["order_status", "positions"])
def test_ein_gemeldeter_verlust_zaehlt_auch_wenn_der_schritt_danach_abbricht(monkeypatch, stelle):
    conn, broker, handel = zwei_offene_orders(monkeypatch, Side.SELL)
    broker.prices["TA"] = D("15")  # 25 Stück, 125 USD Verlust
    broker.fill_rest(handel.journal.running()[0].client_order_id)
    now = FAELLIG + timedelta(seconds=1)
    with monkeypatch.context() as m:
        gestoert_nach_der_ersten_abfrage(m, broker, stelle)
        handel.schritt(now)
    assert papertrades(conn)[0].verkauft_at == now
    assert handel.kaufen(weitere(9, "TC"), now + timedelta(seconds=21)) == "tagesverlust"


def test_die_haltezeit_beginnt_auch_wenn_der_schritt_nach_der_meldung_abbricht(monkeypatch):
    conn, broker, handel = zwei_offene_orders(monkeypatch, Side.BUY)
    broker.fill_rest(handel.journal.running()[0].client_order_id)
    stornos = zaehle_stornos(monkeypatch, broker)
    now = T0 + timedelta(seconds=25)  # der zweite Kauf wäre für ein Storno alt genug
    with monkeypatch.context() as m:
        gestoert_nach_der_ersten_abfrage(m, broker, "order_status")
        handel.schritt(now)
    assert [t.gekauft_at for t in papertrades(conn)] == [now, None]
    assert stornos == []


def test_die_pause_zaehlt_erst_nach_dem_langsamen_schritt():
    """Der Schritt beginnt bei T0 und läuft 30 s in Zeitüberschreitungen, dann kommt das 429."""
    bremse = Bremse()
    assert bremse.frei(T0)
    with pytest.raises(AbfrageLimit):
        bremse.rufen(1, limit([]))
    assert not bremse.frei(T0 + timedelta(seconds=30))
    assert not bremse.frei(T0 + timedelta(seconds=49))
    assert bremse.frei(T0 + timedelta(seconds=50))


def test_waehrend_der_pause_geht_kein_kauf_hinaus(monkeypatch):
    conn, broker, handel = welt({"ABC": D("20"), "XYZ": D("20")})
    with monkeypatch.context() as m:
        m.setattr(broker, "positions", limit([]))
        handel.schritt(T0)
    abfragen = zaehle_abfragen(monkeypatch, broker)
    kurse = []
    echt = handel.kurse.letzter_kurs
    monkeypatch.setattr(handel.kurse, "letzter_kurs", lambda t: kurse.append(t) or echt(t))
    assert handel.kaufen(sichtung(), T0 + timedelta(seconds=1)) == "broker_nicht_erreichbar"
    assert abfragen == [] and kurse == []
    assert handel.kaufen(weitere(2, "XYZ"), T0 + timedelta(seconds=21)) is None


def test_ein_429_beim_kurs_laesst_keine_ungeklaerte_order_zurueck(monkeypatch):
    """Eine Order, die die Bremse zurückhält, ging nachweislich nicht hinaus."""
    conn, broker, handel = welt()

    def kurs(ticker):
        with pytest.raises(AbfrageLimit):  # ein 429, das jemand anderes abfängt
            handel.broker.positions()
        return Kurs(D("20"), T0)

    monkeypatch.setattr(broker, "positions", limit([]))
    monkeypatch.setattr(handel.kurse, "letzter_kurs", kurs)
    assert handel.kaufen(sichtung(), T0) == "broker_nicht_erreichbar"
    assert broker.received == [] and handel.journal.entries() == []


def test_auch_ein_im_journal_verschluckter_fehler_steht_im_protokoll(monkeypatch, caplog):
    conn, broker, handel = welt()
    broker.hold_next()
    handel.kaufen(sichtung(), T0)

    def kaputt(*_, **__):
        raise BrokerError("Alpaca 500: gestört")

    monkeypatch.setattr(broker, "order_status", kaputt)
    with caplog.at_level(logging.WARNING):
        for sekunde in range(1, 6):
            handel.schritt(T0 + timedelta(seconds=sekunde))
    assert "Alpaca 500: gestört" in caplog.text


def test_ein_anhaltender_fehler_steht_nur_einmal_im_protokoll(monkeypatch, caplog):
    conn, broker, handel = gekauft()
    monkeypatch.setattr(broker, "positions", lambda: (_ for _ in ()).throw(BrokerError("503")))
    with caplog.at_level(logging.WARNING):
        for sekunde in range(5, 60):
            handel.schritt(T0 + timedelta(seconds=sekunde))
    assert [r.getMessage() for r in caplog.records] == ["Broker: 503"]


# --- Kauf neben einem ungeklärten Verkauf -----------------------------------------------


def test_kein_kauf_solange_ein_verkauf_im_ticker_ungeklaert_ist():
    conn, broker, handel = welt({"ABC": D("20"), "XYZ": D("10")})
    handel.kaufen(sichtung(), T0)
    handel.schritt(T0)
    broker.drop_next()
    handel.schritt(FAELLIG)
    assert buch.sperre(conn, "halt") is None  # erst nach 15 s
    assert handel.kaufen(weitere(2), FAELLIG) == "verkauf_ungeklaert"
    assert papertrades(conn)[1].kauf_id is None and len(broker.received) == 1
    assert handel.kaufen(weitere(3, "XYZ"), FAELLIG) is None


def test_nach_dem_ausbuchen_beginnt_die_wartezeit_fuer_einen_neuen_trade_von_vorn():
    """`ausbuchen` läuft in einem anderen Prozess, der Lauf hat den Ticker noch gemerkt."""
    conn, broker, lauf, now = ohne_bestand()
    Handel(conn, broker, Kurse(broker)).ausbuchen("ABC", now)
    lauf.schritt(now)
    buch.freigeben(conn, now)
    assert lauf.kaufen(weitere(2), now) is None
    lauf.schritt(now)  # Kauf abgeschlossen
    broker._positions.clear()
    lauf.schritt(now + timedelta(minutes=30))
    assert "Bestand fehlt: ABC" not in buch.sperrgruende(conn, "halt")


def test_teilverkauf_mit_verlust_zaehlt_sofort_und_nur_einmal():
    """Sonst greift der Tagesverlust erst, wenn auch das letzte Stück verkauft ist."""
    conn, broker, handel = gekauft()  # 25 Stück zu 20 USD
    broker.prices["ABC"] = D("5")
    broker.fill_next_partially(D("10"))
    handel.schritt(T0 + timedelta(minutes=30))
    handel.schritt(T0 + timedelta(minutes=30, seconds=1))
    assert papertrades(conn)[0].verkauft_at is None
    assert verlust(conn) == verlust(conn, tag=date(2027, 1, 6)) == D("150")
    assert verlust(conn, tag=date(2027, 1, 7)) == D("0")
    assert verlust(conn, seit=T0 + timedelta(hours=1)) == D("0")
    for s in (30, 60, 61):
        handel.schritt(T0 + timedelta(minutes=30, seconds=s))
    trade = papertrades(conn)[0]
    assert trade.verkauft_at is not None and verlust(conn) == trade.kosten - trade.erloes == D("375")


@pytest.mark.parametrize("voraus, grund", [(5, None), (6, "kurs_aus_zukunft")])
def test_kurs_aus_der_zukunft_gilt_nicht_als_frisch(voraus, grund):
    conn, broker, handel = welt()
    handel.kurse.zeit = T0 + timedelta(seconds=voraus)
    assert handel.kaufen(sichtung(), T0) == grund
    assert len(broker.received) == (grund is None)
