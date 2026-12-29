"""Schatten-Ertrag aus Minutenkursen."""

from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from daytrader_welt import T0, balken, sichtung

from finance_ai.core.settings import DEFAULT_BENCHMARK
from finance_ai.data.sec_edgar import EASTERN
from finance_ai.daytrader import buch
from finance_ai.daytrader.bewertung import bewerten, schatten_ertrag
from finance_ai.paper_trading.market_data import Bar

ENTSCHIEDEN = T0 + timedelta(seconds=20)
TAG = date(2027, 1, 6)


@pytest.fixture
def conn():
    verbindung = buch.connect()
    yield verbindung
    verbindung.close()


class Kurse:
    """Fetcher, der die Abrufe festhält. `je_ticker`: Balken oder Ausnahme."""

    def __init__(self, **je_ticker):
        self.je_ticker = je_ticker
        self.abrufe = []

    def __call__(self, ticker, start, end):
        self.abrufe.append(ticker)
        bars = self.je_ticker.get(ticker, [])
        if isinstance(bars, Exception):
            raise bars
        return [replace(b, ticker=ticker) for b in bars]


AKTIE = [balken(1, "10.00", "10.00"), balken(30, "10.25", "10.30")]
ETF = [balken(1, "200.00", "200.00"), balken(30, "200.50", "201.00")]


def test_ertrag_nach_30_minuten_abzueglich_kosten():
    bars = [balken(1, "10.00", "10.05"), balken(15, "10.10", "10.20"),
            balken(30, "10.25", "10.30"), balken(31, "11.00", "11.00")]
    assert schatten_ertrag(ENTSCHIEDEN, bars) == (Decimal("10.00"), Decimal("10.30"), Decimal("0.02"))


def test_ohne_balken_kein_kurs():
    assert schatten_ertrag(ENTSCHIEDEN, []) is None


def test_einstieg_hoechstens_fuenf_minuten_spaeter():
    spaet = [balken(6, "10", "10"), balken(35, "10", "10")]
    assert schatten_ertrag(ENTSCHIEDEN, spaet) is None
    knapp = [balken(5, "10", "10"), balken(34, "10", "11")]
    assert schatten_ertrag(ENTSCHIEDEN, knapp) is not None


def test_ausstieg_hoechstens_fuenf_minuten_vor_dem_ziel():
    # Einstieg 10:01, Ziel 10:31
    assert schatten_ertrag(ENTSCHIEDEN, [balken(1, "10", "10"), balken(24, "10", "10")]) is None
    assert schatten_ertrag(ENTSCHIEDEN, [balken(1, "10", "10"), balken(25, "10", "10")]) is not None


def test_bewerten_traegt_ein_und_laedt_bewertete_nicht_neu(conn):
    buch.entscheidung_speichern(conn, sichtung(), ENTSCHIEDEN, None)
    abrufe = []

    def fetcher(ticker, start, end):
        abrufe.append(ticker)
        return [replace(b, ticker=ticker) for b in AKTIE]

    assert bewerten(conn, TAG, fetcher) == {"bewertet": 1, "ohne_kurs": 0, "offen": 0}
    bewerten(conn, TAG, fetcher)
    assert abrufe == ["ABC", "IWM"]
    assert buch.schattentrades(conn)[0].ertrag == Decimal("0.02")


def test_abruffehler_laesst_den_trade_offen(conn):
    buch.entscheidung_speichern(conn, sichtung(), ENTSCHIEDEN, None)

    def kaputt(*_):
        raise RuntimeError("Yahoo antwortet nicht")

    assert bewerten(conn, TAG, kaputt) == {"bewertet": 0, "ohne_kurs": 0, "offen": 1}


def test_etf_ertrag_ohne_kosten(conn):
    buch.entscheidung_speichern(conn, sichtung(), ENTSCHIEDEN, None)
    bewerten(conn, TAG, Kurse(ABC=AKTIE, **{DEFAULT_BENCHMARK: ETF}))
    trade = buch.schattentrades(conn)[0]
    assert (trade.einstieg, trade.ausstieg) == (Decimal("10.00"), Decimal("10.30"))
    assert trade.etf_ertrag == Decimal("0.005")


@pytest.mark.parametrize("etf", [[], RuntimeError("Yahoo antwortet nicht")])
def test_ohne_etf_kurs_bleibt_der_trade_bewertet(conn, etf):
    buch.entscheidung_speichern(conn, sichtung(), ENTSCHIEDEN, None)
    ergebnis = bewerten(conn, TAG, Kurse(ABC=AKTIE, **{DEFAULT_BENCHMARK: etf}))
    assert ergebnis == {"bewertet": 1, "ohne_kurs": 0, "offen": 0}
    trade = buch.schattentrades(conn)[0]
    assert trade.ertrag == Decimal("0.02")
    assert trade.etf_ertrag is None


def test_etf_wird_je_tag_einmal_nach_den_tickern_geladen(conn):
    buch.entscheidung_speichern(conn, sichtung(), ENTSCHIEDEN, None)
    buch.entscheidung_speichern(
        conn, sichtung(accession="0001-27-000002", ticker="XYZ"), ENTSCHIEDEN, None
    )
    kurse = Kurse(ABC=AKTIE, XYZ=AKTIE, **{DEFAULT_BENCHMARK: ETF})
    assert bewerten(conn, TAG, kurse) == {"bewertet": 2, "ohne_kurs": 0, "offen": 0}
    assert kurse.abrufe == ["ABC", "XYZ", DEFAULT_BENCHMARK]
    assert [t.etf_ertrag for t in buch.schattentrades(conn)] == [Decimal("0.005")] * 2


# Der TAG endet in New York am 07.01. um 00:00; fünf Kalendertage später ist der 12.01.
FRIST_ENDE = datetime(2027, 1, 12, tzinfo=EASTERN)


@pytest.mark.parametrize(
    "now", [None, ENTSCHIEDEN + timedelta(hours=1), FRIST_ENDE - timedelta(seconds=1)]
)
def test_leere_antwort_laesst_den_trade_offen(conn, now):
    buch.entscheidung_speichern(conn, sichtung(), ENTSCHIEDEN, None)
    assert bewerten(conn, TAG, Kurse(), now=now) == {"bewertet": 0, "ohne_kurs": 0, "offen": 1}
    assert buch.schattentrades(conn)[0].stand == "offen"
    spaeter = bewerten(conn, TAG, Kurse(ABC=AKTIE), now=now)
    assert spaeter == {"bewertet": 1, "ohne_kurs": 0, "offen": 0}


def test_leere_antwort_nach_der_frist_ist_ohne_kurs(conn):
    buch.entscheidung_speichern(conn, sichtung(), ENTSCHIEDEN, None)
    ergebnis = bewerten(conn, TAG, Kurse(), now=FRIST_ENDE)
    assert ergebnis == {"bewertet": 0, "ohne_kurs": 1, "offen": 0}
    assert buch.schattentrades(conn)[0].stand == "ohne_kurs"


def test_balken_ohne_brauchbares_fenster_sind_sofort_ohne_kurs(conn):
    buch.entscheidung_speichern(conn, sichtung(), ENTSCHIEDEN, None)
    kurse = Kurse(ABC=[balken(20, "10", "10")])
    assert bewerten(conn, TAG, kurse) == {"bewertet": 0, "ohne_kurs": 1, "offen": 0}


def test_ohne_kurs_wird_beim_naechsten_lauf_erneut_versucht(conn):
    buch.entscheidung_speichern(conn, sichtung(), ENTSCHIEDEN, None)
    leer = Kurse()
    assert bewerten(conn, TAG, leer, now=FRIST_ENDE) == {"bewertet": 0, "ohne_kurs": 1, "offen": 0}
    assert leer.abrufe == ["ABC"]  # ohne bewerteten Trade braucht es den ETF nicht
    assert bewerten(conn, TAG, Kurse(ABC=AKTIE)) == {"bewertet": 1, "ohne_kurs": 0, "offen": 0}


def test_etf_fenster_beginnt_mit_dem_einstiegsbalken_der_aktie(conn):
    buch.entscheidung_speichern(conn, sichtung(), ENTSCHIEDEN, None)
    aktie = [balken(4, "10.00", "10.00"), balken(33, "10.25", "10.30")]
    etf = [balken(1, "100.00", "100.00"), balken(4, "200.00", "200.00"),
           balken(33, "200.50", "201.00")]
    bewerten(conn, TAG, Kurse(ABC=aktie, **{DEFAULT_BENCHMARK: etf}))
    assert buch.schattentrades(conn)[0].etf_ertrag == Decimal("0.005")


def test_vor_fensterende_bleibt_der_trade_offen(conn):
    buch.entscheidung_speichern(conn, sichtung(), ENTSCHIEDEN, None)
    kurse = Kurse(ABC=[balken(1, "10.00", "10.00"), balken(26, "10.25", "10.30")])
    ergebnis = bewerten(conn, TAG, kurse, now=ENTSCHIEDEN + timedelta(minutes=20))
    assert ergebnis == {"bewertet": 0, "ohne_kurs": 0, "offen": 1}
    trade = buch.schattentrades(conn)[0]
    assert (trade.stand, trade.ertrag) == ("offen", None)


def test_nach_fensterende_wird_bewertet(conn):
    buch.entscheidung_speichern(conn, sichtung(), ENTSCHIEDEN, None)
    ergebnis = bewerten(conn, TAG, Kurse(ABC=AKTIE), now=ENTSCHIEDEN + timedelta(minutes=36))
    assert ergebnis == {"bewertet": 1, "ohne_kurs": 0, "offen": 0}


def test_je_ticker_nur_ein_abruf_am_tag(conn):
    buch.entscheidung_speichern(conn, sichtung(), ENTSCHIEDEN, None)
    buch.entscheidung_speichern(conn, sichtung(accession="0001-27-000002"), ENTSCHIEDEN, None)
    kurse = Kurse(ABC=AKTIE)
    assert bewerten(conn, TAG, kurse) == {"bewertet": 2, "ohne_kurs": 0, "offen": 0}
    assert kurse.abrufe == ["ABC", DEFAULT_BENCHMARK]
