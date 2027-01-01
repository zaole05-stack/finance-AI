"""Alpaca-Adapter gegen einen Schein-Transport. Kein Test außer dem Netz-Test öffnet eine Verbindung.

Die Beispielantworten in `fixtures/alpaca/` folgen docs.alpaca.markets/us/reference
(gelesen am 28.12.2026), gekürzt und ohne echte Kontonummer. Die Texte der drei
Fehlerantworten sind nachgestellt: Die Doku nennt dort nur Statuscode und Bedeutung.
"""

import http.client
import inspect
import io
import json
import re
import socket
import traceback
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from email.message import Message
from pathlib import Path
from urllib.response import addinfourl

import pytest
from daytrader_welt import T0

from finance_ai.broker import (
    BrokerError,
    KuendbarerBroker,
    NotSent,
    OrderStatus,
    OutcomeUnknown,
    alpaca,
)
from finance_ai.broker.alpaca import AlpacaBroker, Antwort, Kurs, Unerreichbar
from finance_ai.broker.api import AbfrageLimit
from finance_ai.broker.journal import OrderJournal
from finance_ai.config import AlpacaZugang, MissingSetting, alpaca_zugang
from finance_ai.core import storage
from finance_ai.core.models import Order, Side


FIXTURES = Path(__file__).parent / "fixtures" / "alpaca"


class Leitung:
    """Schein-Transport: gibt vorbereitete Antworten und merkt sich die Anfragen."""

    def __init__(self, *antworten):
        self.antworten, self.anfragen = list(antworten), []

    def __call__(self, methode, url, body=None):
        self.anfragen.append((methode, url, body))
        antwort = self.antworten.pop(0)
        if isinstance(antwort, Exception):
            raise antwort
        return antwort


ZUGANG = AlpacaZugang("test-key", "test-secret")
KONTO = Antwort(200, {"equity": "5000", "cash": "5000"})
# Alpaca liefert Nanosekunden.
KURS = Antwort(200, {"symbol": "ABC", "trade": {"p": 20.0, "t": "2027-01-06T14:59:58.100000000Z"}})


def order(status, filled="0", preis=None):
    return Antwort(200, {"id": "o-1", "client_order_id": "c1", "symbol": "ABC", "side": "buy",
                         "qty": "25", "status": status, "filled_qty": filled,
                         "filled_avg_price": preis})


def broker(*antworten):
    leitung = Leitung(*antworten)
    return AlpacaBroker(ZUGANG, transport=leitung, clock=lambda: T0), leitung


def beispiel(name, status=200):
    return Antwort(status, json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8")))


# --- Kaufen, Status, Storno ------------------------------------------------------------


def test_kauf_geht_als_tagesgueltige_market_order_ans_paper_konto():
    b, leitung = broker(KURS, KONTO, order("accepted"))
    assert b.place_order("c1", "ABC", Side.BUY, D("25")).status is OrderStatus.OPEN
    methode, url, body = leitung.anfragen[-1]
    assert (methode, url) == ("POST", "https://paper-api.alpaca.markets/v2/orders")
    assert body == {"symbol": "ABC", "qty": "25", "side": "buy", "type": "market",
                    "time_in_force": "day", "client_order_id": "c1"}


def begrenzt(*antworten, clock=lambda: T0):
    leitung = Leitung(*antworten)
    return AlpacaBroker(ZUGANG, transport=leitung, clock=clock, je_kauf=D("500"),
                        kurs_alter=timedelta(seconds=60)), leitung


def test_kauf_ueber_dem_hoechstbetrag_am_letzten_kurs_geht_nicht_hinaus():
    teurer = Antwort(200, {"trade": {"p": 20.01, "t": "2027-01-06T14:59:58Z"}})
    b, leitung = begrenzt(teurer, KONTO)
    stand = b.place_order("c1", "ABC", Side.BUY, D("25"))
    assert stand.status is OrderStatus.REJECTED and "500" in stand.reason
    assert all(methode == "GET" for methode, _, _ in leitung.anfragen)


def test_kauf_rechnet_mit_dem_kurs_der_gerade_gelesenen_stueckzahl():
    """Ein zweiter Kurs ließe Käufe bevorzugt dann scheitern, wenn der Preis steigt."""
    b, leitung = begrenzt(KURS, KONTO, order("accepted"))
    assert b.letzter_kurs("ABC").preis == 20
    assert b.place_order("c1", "ABC", Side.BUY, D("25")).status is OrderStatus.OPEN
    assert sum("trades/latest" in url for _, url, _ in leitung.anfragen) == 1


@pytest.mark.parametrize("ticker, warten", [("ABC", 6), ("XYZ", 0)])
def test_ein_alter_oder_fremder_kurs_wird_neu_gelesen(ticker, warten):
    zeit = [T0]
    b, leitung = begrenzt(KURS, KURS, KONTO, order("accepted"), clock=lambda: zeit[0])
    b.letzter_kurs(ticker)
    zeit[0] += timedelta(seconds=warten)
    b.place_order("c1", "ABC", Side.BUY, D("25"))
    assert sum("trades/latest" in url for _, url, _ in leitung.anfragen) == 2


def test_ein_gelesener_kurs_gilt_nur_fuer_eine_order():
    b, leitung = begrenzt(KURS, KONTO, order("accepted"), KURS, KONTO, order("accepted"))
    b.letzter_kurs("ABC")
    b.place_order("c1", "ABC", Side.BUY, D("25"))
    b.place_order("c1", "ABC", Side.BUY, D("25"))
    assert sum("trades/latest" in url for _, url, _ in leitung.anfragen) == 2


def test_kauf_genau_zum_hoechstbetrag_geht_hinaus():
    b, _ = begrenzt(KURS, KONTO, order("accepted"))
    assert b.place_order("c1", "ABC", Side.BUY, D("25")).status is OrderStatus.OPEN


def test_kauf_mit_altem_zweiten_kurs_geht_nicht_hinaus():
    """Gemessen nach der letzten Abfrage vor dem Senden: Auch das Konto braucht Zeit."""
    zeit = [T0]
    leitung = Leitung(KURS, KONTO)

    def langsam(*args):
        zeit[0] += timedelta(seconds=30)
        return leitung(*args)

    b = AlpacaBroker(ZUGANG, transport=langsam, clock=lambda: zeit[0], je_kauf=D("500"),
                     kurs_alter=timedelta(seconds=60))
    stand = b.place_order("c1", "ABC", Side.BUY, D("25"))
    assert stand.status is OrderStatus.REJECTED and "älter als 60" in stand.reason


def test_verkauf_kennt_keinen_hoechstbetrag():
    b, _ = begrenzt(beispiel("positions"), order("accepted"))
    assert b.place_order("c1", "AAPL", Side.SELL, D("5")).status is OrderStatus.OPEN


def test_429_ist_als_abfragegrenze_erkennbar():
    voll = Antwort(429, {"message": "too many requests"})
    b, _ = broker(voll, voll, KURS, KONTO, voll)
    with pytest.raises(AbfrageLimit, match="Alpaca 429"):
        b.positions()
    for _ in range(2):  # beim Kurs vor dem Senden, dann beim Senden selbst
        with pytest.raises(NotSent, match="Alpaca 429") as fehler:
            b.place_order("c1", "ABC", Side.BUY, D("25"))
        assert isinstance(fehler.value.__cause__, AbfrageLimit)


def test_verkauf_liest_erst_die_positionen():
    b, leitung = broker(beispiel("positions"), order("accepted"))
    assert b.place_order("c1", "AAPL", Side.SELL, D("5")).status is OrderStatus.OPEN
    assert [(m, url.rpartition("/")[2]) for m, url, _ in leitung.anfragen] == [
        ("GET", "positions"), ("POST", "orders")]
    assert leitung.anfragen[-1][2]["side"] == "sell"


def test_stueckzahl_geht_ohne_exponent_hinaus():
    b, leitung = broker(KURS, KONTO, order("accepted"))
    b.place_order("c1", "ABC", Side.BUY, D("1E+2"))
    assert leitung.anfragen[-1][2]["qty"] == "100"


def test_jede_handelsanfrage_geht_an_die_paper_adresse():
    b, leitung = broker(KONTO, Antwort(200, []), order("filled", "25", "20.1"), Antwort(404, {}))
    b.cash(); b.positions(); b.order_status("c1"); b.order_status("c2")
    assert all(url.startswith("https://paper-api.alpaca.markets/") for _, url, _ in leitung.anfragen)


@pytest.mark.parametrize("status, filled, erwartet", [
    ("filled", "25", OrderStatus.FILLED), ("partially_filled", "10", OrderStatus.PARTIALLY_FILLED),
    ("canceled", "10", OrderStatus.CANCELLED), ("expired", "0", OrderStatus.CANCELLED),
    ("rejected", "0", OrderStatus.REJECTED), ("new", "0", OrderStatus.OPEN),
    ("pending_cancel", "10", OrderStatus.PARTIALLY_FILLED), ("done_for_day", "0", OrderStatus.OPEN),
    ("replaced", "0", OrderStatus.CANCELLED), ("pending_review", "0", OrderStatus.OPEN),
])
def test_status(status, filled, erwartet):
    b, _ = broker(order(status, filled, "20.1"))
    stand = b.order_status("c1")
    assert (stand.status, stand.filled_quantity) == (erwartet, D(filled))


def test_unbekannter_status_ist_ein_fehler():
    b, _ = broker(order("etwas_neues"))
    with pytest.raises(BrokerError):
        b.order_status("c1")


def test_unbekannte_id_ist_none():
    assert broker(Antwort(404, {"message": "order not found"}))[0].order_status("c9") is None


@pytest.mark.parametrize("antwort", [
    Antwort(404, "<html>"),  # nicht von der API: kein Beleg, dass es die Order nicht gibt
    Antwort(200, "kein json"), Antwort(200, {"id": "o-1"}), Antwort(200, []),
    Antwort(429, {"message": "rate limit"}), Antwort(500, None),
    order("filled", "10", "20"),  # ausgeführt, aber nicht ganz
    order("partially_filled", "10", None),  # Stück ohne Kurs
    order("new", "NaN"), order("new", None),
    TimeoutError(), ConnectionResetError(), http.client.IncompleteRead(b""), Unerreichbar("weg"),
])
def test_unbrauchbare_antwort_auf_die_statusfrage_ist_ein_fehler(antwort):
    b, _ = broker(antwort)
    with pytest.raises(BrokerError):
        b.order_status("c1")


def test_antwort_zu_einer_anderen_order_ist_ein_fehler():
    b, _ = broker(order("filled", "25", "20"))
    with pytest.raises(BrokerError):
        b.order_status("c2")


# --- Vor dem Senden --------------------------------------------------------------------


@pytest.mark.parametrize("ticker, stueck, antworten, grund", [
    ("AB C", "5", [], "Ticker"), ("ABC/../x", "5", [], "Ticker"),
    ("ABC", "2.5", [], "ganze"),
    ("ABC", "300", [KURS, KONTO], "Bargeld"),
    ("ABC", "5", [Antwort(404, {})], "Kurs"),
    ("ABC?x=1", "5", [], "Ticker"), ("ABC\n", "5", [], "Ticker"), ("abc", "5", [], "Ticker"),
    ("ABC", "0", [], "ganze"), ("ABC", "-5", [], "ganze"), ("ABC", "NaN", [], "ganze"),
    ("ABC", "5", [Antwort(200, {"symbol": "ABC"})], "Kurs"),
    ("ABC", "5", [Antwort(400, {"message": "invalid symbol"})], "Kurs"),
])
def test_ablehnung_vor_dem_senden(ticker, stueck, antworten, grund):
    b, leitung = broker(*antworten)
    stand = b.place_order("c1", ticker, Side.BUY, D(stueck))
    assert stand.status is OrderStatus.REJECTED and grund in stand.reason
    assert not any(methode == "POST" for methode, _, _ in leitung.anfragen)


def test_kein_leerverkauf():
    b, leitung = broker(Antwort(200, [{"symbol": "ABC", "qty": "3", "asset_class": "us_equity"}]))
    assert b.place_order("c1", "ABC", Side.SELL, D("5")).status is OrderStatus.REJECTED
    assert len(leitung.anfragen) == 1


def test_boerse_zu_ist_not_sent():
    b = AlpacaBroker(ZUGANG, transport=Leitung(), clock=lambda: T0 - timedelta(hours=3))
    with pytest.raises(NotSent):
        b.place_order("c1", "ABC", Side.BUY, D("5"))


@pytest.mark.parametrize("seite, antworten", [
    (Side.BUY, [TimeoutError()]), (Side.BUY, [KURS, Antwort(503, None)]),
    (Side.SELL, [Antwort(200, "<html>")]),
])
def test_stoerung_vor_dem_senden_ist_not_sent(seite, antworten):
    b, leitung = broker(*antworten)
    with pytest.raises(NotSent):
        b.place_order("c1", "ABC", seite, D("5"))
    assert not any(methode == "POST" for methode, _, _ in leitung.anfragen)


# --- Beim Senden -----------------------------------------------------------------------


@pytest.mark.parametrize("antwort, fehler", [
    (Unerreichbar("kein Netz"), NotSent), (Antwort(429, {"message": "rate limit"}), NotSent),
    (TimeoutError(), OutcomeUnknown), (Antwort(503, "<html>"), OutcomeUnknown),
    (Antwort(200, "kaputt"), OutcomeUnknown), (Antwort(403, "<html>"), OutcomeUnknown),
    (Antwort(302, None), OutcomeUnknown), (order("etwas_neues"), OutcomeUnknown),
    (ConnectionResetError(), OutcomeUnknown),
    (http.client.RemoteDisconnected(), OutcomeUnknown),
])
def test_fehler_beim_senden(antwort, fehler):
    b, _ = broker(KURS, KONTO, antwort)
    with pytest.raises(fehler):
        b.place_order("c1", "ABC", Side.BUY, D("25"))


@pytest.mark.parametrize("antworten", [
    [beispiel("order_abgelehnt", 403)],
    [beispiel("order_abgelehnt", 422), beispiel("order_unbekannt", 404)],
])
def test_ablehnung_von_alpaca_ist_rejected_kein_fehler(antworten):
    b, leitung = broker(KURS, KONTO, *antworten)
    stand = b.place_order("c1", "ABC", Side.BUY, D("25"))
    assert stand.status is OrderStatus.REJECTED and "buying power" in stand.reason
    assert leitung.antworten == []


def test_422_zu_einer_vorhandenen_order_gibt_deren_stand():
    """Eine doppelte `client_order_id` ist keine Ablehnung: Die Order gibt es schon."""
    b, leitung = broker(KURS, KONTO, Antwort(422, {"message": "client_order_id must be unique"}),
                        order("filled", "25", "20.1"))
    stand = b.place_order("c1", "ABC", Side.BUY, D("25"))
    assert (stand.status, stand.filled_quantity) == (OrderStatus.FILLED, D(25))
    assert leitung.anfragen[-1][:2] == (
        "GET", "https://paper-api.alpaca.markets/v2/orders:by_client_order_id?client_order_id=c1")


@pytest.mark.parametrize("nachfrage", [
    TimeoutError(), Unerreichbar("weg"), Antwort(429, {"message": "rate limit"}),
    Antwort(404, "<html>"), order("etwas_neues"),
])
def test_422_ohne_geklaerten_stand_ist_unklar(nachfrage):
    b, _ = broker(KURS, KONTO, beispiel("order_abgelehnt", 422), nachfrage)
    with pytest.raises(OutcomeUnknown):
        b.place_order("c1", "ABC", Side.BUY, D("25"))


def test_status_rejected_hat_einen_grund():
    b, _ = broker(KURS, KONTO, order("rejected"))
    assert b.place_order("c1", "ABC", Side.BUY, D("25")).reason == "Alpaca meldet rejected"


# --- Storno ----------------------------------------------------------------------------


def test_storno_liest_danach_den_stand():
    b, leitung = broker(order("partially_filled", "10", "20"), Antwort(204, None), order("canceled", "10", "20"))
    assert b.cancel_order("c1").status is OrderStatus.CANCELLED
    assert leitung.anfragen[1][:2] == ("DELETE", "https://paper-api.alpaca.markets/v2/orders/o-1")


def test_storno_zu_spaet_gibt_die_ausfuehrung_zurueck():
    b, _ = broker(order("new"), beispiel("storno_abgelehnt", 422), order("filled", "25", "20"))
    assert b.cancel_order("c1").status is OrderStatus.FILLED


def test_storno_einer_abgeschlossenen_order_sendet_nichts():
    b, leitung = broker(order("filled", "25", "20"))
    assert b.cancel_order("c1").status is OrderStatus.FILLED
    assert len(leitung.anfragen) == 1


@pytest.mark.parametrize("antworten", [
    [beispiel("order_unbekannt", 404)], [order("new"), beispiel("order_unbekannt", 404)],
])
def test_storno_unbekannter_order_ist_none(antworten):
    assert broker(*antworten)[0].cancel_order("c1") is None


def test_storno_mit_stoerung_ist_ein_fehler():
    b, _ = broker(order("new"), Antwort(500, None))
    with pytest.raises(BrokerError):
        b.cancel_order("c1")


@pytest.mark.parametrize("kennung", ["", "..", "a/b", "o-1?x=1", None])
def test_storno_ohne_brauchbare_kennung_loescht_nichts(kennung):
    """`DELETE /v2/orders` ohne Kennung storniert alle Orders des Kontos."""
    antwort = order("new")
    antwort.body["id"] = kennung
    b, leitung = broker(antwort)
    with pytest.raises(BrokerError):
        b.cancel_order("c1")
    assert [methode for methode, _, _ in leitung.anfragen] == ["GET"]


# --- Kurs, Konto, Bestand --------------------------------------------------------------


def test_letzter_kurs_mit_zeit():
    b, leitung = broker(KURS)
    assert b.letzter_kurs("ABC") == Kurs(D("20.0"), datetime(2027, 1, 6, 14, 59, 58, 100000, tzinfo=UTC))
    assert leitung.anfragen[0][1] == "https://data.alpaca.markets/v2/stocks/ABC/trades/latest?feed=iex"


@pytest.mark.parametrize("trade", [
    {"p": 0, "t": "2027-01-06T14:59:58Z"}, {"p": "NaN", "t": "2027-01-06T14:59:58Z"},
    {"p": 20, "t": "gestern"}, {"p": 20, "t": "2027-01-06T14:59:58"}, {"p": 20}, "x",
])
def test_unbrauchbarer_kurs_ist_ein_fehler(trade):
    b, _ = broker(Antwort(200, {"symbol": "ABC", "trade": trade}))
    with pytest.raises(BrokerError):
        b.letzter_kurs("ABC")


def test_400_ohne_json_ist_kein_fehlender_kurs():
    with pytest.raises(BrokerError):
        broker(Antwort(400, "<html>"))[0].letzter_kurs("ABC")


@pytest.mark.parametrize("ticker", ["ABC/../../v2/orders", "ABC?feed=sip", "ABC#x", "..", "@x", ""])
def test_ticker_mit_sonderzeichen_kommt_in_keine_adresse(ticker):
    b, leitung = broker()
    assert b.letzter_kurs(ticker) is None
    assert leitung.anfragen == []


def test_order_id_kann_die_adresse_nicht_aendern():
    b, leitung = broker(Antwort(404, {}))
    b.order_status("c1&x=1/../?#@y")
    assert leitung.anfragen[0][1] == (
        "https://paper-api.alpaca.markets/v2/orders:by_client_order_id"
        "?client_order_id=c1%26x%3D1%2F..%2F%3F%23%40y")


def test_fremder_bestand_bekommt_das_kennzeichen():
    b, _ = broker(Antwort(200, [{"symbol": "BTCUSD", "qty": "0.5", "asset_class": "crypto"}]))
    assert b.positions() == {"FREMD:BTCUSD": D("0.5")}


def test_beispiele_aus_der_doku():
    b, _ = broker(beispiel("account"), beispiel("account"), beispiel("positions"),
                  beispiel("order"), beispiel("latest_trade"))
    assert (b.account_value(), b.cash()) == (D("123346.11"), D("122086.5"))
    assert b.positions() == {"AAPL": D(5), "FREMD:BTCUSD": D("0.5")}
    stand = b.order_status("c1")
    assert (stand.ticker, stand.side, stand.quantity, stand.status, stand.avg_price) == (
        "AAPL", Side.BUY, D(15), OrderStatus.OPEN, None)
    assert b.letzter_kurs("AAPL") == Kurs(
        D("172.6"), datetime(2022, 8, 17, 9, 53, 16, 845580, tzinfo=UTC))


@pytest.mark.parametrize("body", [{}, {"cash": None}, {"cash": "viel"}, {"cash": "NaN"}, [], None])
def test_unbrauchbares_konto_ist_ein_fehler(body):
    with pytest.raises(BrokerError):
        broker(Antwort(200, body))[0].cash()


# --- Nur Paper -------------------------------------------------------------------------


def test_keine_andere_handelsadresse_einstellbar(monkeypatch):
    assert alpaca.PAPER_URL == "https://paper-api.alpaca.markets"
    assert list(inspect.signature(AlpacaBroker).parameters) == [
        "zugang", "transport", "clock", "je_kauf", "kurs_alter"]
    for name in ("base_url", "url", "paper"):
        with pytest.raises(TypeError):
            AlpacaBroker(ZUGANG, **{name: "https://example.org"})
    for name in ("APCA_API_BASE_URL", "ALPACA_BASE_URL", "ALPACA_API_BASE_URL", "ALPACA_PAPER"):
        monkeypatch.setenv(name, "https://example.org")
    b, leitung = broker(KURS, KONTO, order("new"), order("new"), Antwort(204, None), order("canceled"))
    b.place_order("c1", "ABC", Side.BUY, D("5"))
    b.cancel_order("c1")
    kurs, *handel = [url for _, url, _ in leitung.anfragen]
    assert kurs.startswith("https://data.alpaca.markets/v2/stocks/")
    assert all(url.startswith("https://paper-api.alpaca.markets/v2/") for url in handel)


def test_quelltext_kennt_nur_die_beiden_adressen():
    quelltext = inspect.getsource(alpaca)
    assert set(re.findall(r"\w+://[^\s\"/]*", quelltext)) == {
        "https://paper-api.alpaca.markets", "https://data.alpaca.markets"}


# --- Schlüssel -------------------------------------------------------------------------


def test_schluessel_stehen_in_keiner_ausgabe(monkeypatch):
    assert "test-secret" not in repr(ZUGANG) and "test-key" not in repr(ZUGANG)
    b, _ = broker(Antwort(401, {"message": "forbidden"}))
    with pytest.raises(BrokerError) as fehler:
        b.cash()
    assert "test-secret" not in str(fehler.value)
    monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
    monkeypatch.setenv("ALPACA_API_KEY", "abc123")
    with pytest.raises(MissingSetting) as fehlt:
        alpaca_zugang()
    assert "ALPACA_SECRET_KEY" in str(fehlt.value) and "abc123" not in str(fehlt.value)


@pytest.mark.parametrize("antwort", [
    Antwort(401, {"message": "bad key test-key / test-secret"}),
    OSError("Kopfzeile test-key test-secret"),
    Unerreichbar("Kopfzeile test-key test-secret"),
])
def test_fehlertext_schwaerzt_die_schluessel(antwort):
    b, _ = broker(antwort)
    with pytest.raises(BrokerError) as fehler:
        b.cash()
    text = "".join(traceback.format_exception(fehler.value))
    assert "test-key" not in text and "test-secret" not in text


def test_ablehnungsgrund_schwaerzt_die_schluessel():
    b, _ = broker(KURS, KONTO, Antwort(403, {"message": "no test-key test-secret"}))
    grund = b.place_order("c1", "ABC", Side.BUY, D("5")).reason
    assert "test-key" not in grund and "test-secret" not in grund


def test_zugang_aus_der_umgebung(monkeypatch):
    monkeypatch.setenv("ALPACA_API_KEY", " test-key ")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "test-secret")
    assert alpaca_zugang() == ZUGANG


@pytest.mark.parametrize("name", ["ALPACA_API_KEY", "ALPACA_SECRET_KEY"])
@pytest.mark.parametrize("wert", ["", "falsch wert", "falsch\nwert", "falsch€wert"])
def test_unbrauchbarer_schluessel_nennt_nur_die_variable(monkeypatch, name, wert):
    """Mit Zeilenumbruch im Schlüssel schriebe `http.client` ihn sonst in seine Fehlermeldung."""
    monkeypatch.setenv("ALPACA_API_KEY", "test-key")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "test-secret")
    monkeypatch.setenv(name, wert)
    with pytest.raises(MissingSetting) as fehler:
        alpaca_zugang()
    text = str(fehler.value)
    assert name in text and "falsch" not in text and "test-" not in text


@pytest.mark.parametrize("werte, name", [
    (("falsch\nwert", "test-secret"), "ALPACA_API_KEY"),
    (("test-key", "falsch\x00wert"), "ALPACA_SECRET_KEY"),
    (("", "test-secret"), "ALPACA_API_KEY"),
])
def test_auch_direkt_gebauter_zugang_wird_geprueft(werte, name):
    with pytest.raises(MissingSetting) as fehler:
        AlpacaZugang(*werte)
    text = str(fehler.value)
    assert name in text and "falsch" not in text and "test-" not in text


# --- Standard-Transport, ohne Netz -----------------------------------------------------


@pytest.fixture
def https(monkeypatch):
    """Ersetzt den Verbindungsaufbau von urllib. Alles darüber läuft echt."""
    gesendet = []

    def einrichten(ergebnis, status=200, **kopf):
        def https_open(self, request):
            gesendet.append(request)
            if isinstance(ergebnis, Exception):
                raise ergebnis
            headers = Message()
            for name, wert in kopf.items():
                headers[name] = wert
            antwort = addinfourl(io.BytesIO(ergebnis), headers, request.full_url, status)
            antwort.msg = "Text"
            return antwort

        monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", https_open)
        return AlpacaBroker(ZUGANG, clock=lambda: T0), gesendet

    return einrichten


def test_transport_sendet_kopfzeilen_und_zeitlimit(https):
    b, gesendet = https(b'{"cash": "5000.10"}')
    assert b.cash() == D("5000.10")
    [anfrage] = gesendet
    kopf = {name.lower(): wert for name, wert in anfrage.header_items()}
    assert (kopf["apca-api-key-id"], kopf["apca-api-secret-key"]) == ("test-key", "test-secret")
    assert (anfrage.get_method(), anfrage.timeout, anfrage.data) == ("GET", 5, None)


def test_transport_sendet_json(https):
    https(b'{"ok": 1.10}')
    antwort = alpaca._http(ZUGANG)("POST", alpaca.PAPER_URL + "/v2/orders", {"qty": "5"})
    assert antwort == Antwort(200, {"ok": D("1.10")})


def test_transport_gibt_fehlerantworten_mit_text_zurueck(https):
    b, _ = https(b'{"message": "order not found"}', 404)
    assert b.order_status("c1") is None
    b, _ = https(b"<html>", 503)
    with pytest.raises(BrokerError, match="503"):
        b.cash()


def test_transport_leere_antwort_ist_none(https):
    https(b"", 204)
    assert alpaca._http(ZUGANG)("DELETE", alpaca.PAPER_URL + "/v2/orders/o-1", None) == Antwort(204, None)


@pytest.mark.parametrize("status", [301, 302, 307, 308])
def test_transport_folgt_keiner_umleitung(https, status):
    """urllib nähme die Schlüssel sonst zum neuen Ziel mit."""
    b, gesendet = https(b"", status, Location="https://example.org/v2/account")
    with pytest.raises(BrokerError):
        b.cash()
    assert len(gesendet) == 1


@pytest.mark.parametrize("fehler, erwartet", [
    (urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed")), Unerreichbar),
    (urllib.error.URLError(ConnectionRefusedError()), Unerreichbar),
    (urllib.error.URLError(TimeoutError()), urllib.error.URLError),
    (TimeoutError(), TimeoutError),
])
def test_transport_trennt_nicht_gesendet_von_unklar(https, fehler, erwartet):
    https(fehler)
    with pytest.raises(erwartet):
        alpaca._http(ZUGANG)("POST", alpaca.PAPER_URL + "/v2/orders", {})


# --- Zusammenspiel ---------------------------------------------------------------------


def test_erfuellt_die_schnittstelle():
    assert isinstance(AlpacaBroker(ZUGANG), KuendbarerBroker)


def test_journal_sendet_ueber_alpaca_nur_einmal():
    b, leitung = broker(KURS, KONTO, TimeoutError(), order("filled", "25", "20.1"))
    journal = OrderJournal(storage.connect(), b, "daytrader-paper")
    auftrag = Order("daytrader", "ABC", Side.BUY, D("25"), T0, ("0001-27-000001",), "Daytrader", id="c1")
    assert journal.send(auftrag, T0).status is OrderStatus.PENDING
    assert journal.send(auftrag, T0).status is OrderStatus.FILLED
    assert sum(1 for methode, _, _ in leitung.anfragen if methode == "POST") == 1


@pytest.mark.network
def test_echtes_paper_konto_antwortet():
    b = AlpacaBroker(alpaca_zugang())
    assert b.account_value() > 0 and isinstance(b.positions(), dict)


def test_kurs_aus_der_zukunft_wird_abgelehnt():
    """Die Uhr des Rechners geht nach: Das Alter des Kurses stimmt dann nicht."""
    b, leitung = begrenzt(KURS, KONTO, clock=lambda: T0 - timedelta(minutes=1))
    stand = b.place_order("c1", "ABC", Side.BUY, D("25"))
    assert stand.status is OrderStatus.REJECTED and "Zukunft" in stand.reason
