import sqlite3
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal

import pytest
from daytrader_welt import T0, sichtung

from finance_ai.daytrader import buch
from finance_ai.latency.minute_prices import MINUTE, load_bars, save_bars
from finance_ai.paper_trading.market_data import Bar


def test_entscheidung_nur_einmal():
    conn = buch.connect()
    assert buch.entscheidung_speichern(conn, sichtung(), T0, None) is True
    assert buch.entscheidung_speichern(conn, sichtung(), T0, None) is False
    assert len(buch.schattentrades(conn)) == 1
    assert buch.bekannt(conn) == {"0001-27-000001"}


def test_neuer_schattentrade_ist_offen_und_ohne_kurse():
    conn = buch.connect()
    buch.entscheidung_speichern(conn, sichtung(), T0, None)
    assert buch.schattentrades(conn, date(2027, 1, 6)) == [buch.Schattentrade(
        accession="0001-27-000001", ticker="ABC", tag=date(2027, 1, 6), entschieden_at=T0,
        einstieg=None, ausstieg=None, ertrag=None, etf_ertrag=None, stand="offen",
    )]
    assert buch.schattentrades(conn, date(2027, 1, 7)) == []


def test_bewerteter_schattentrade_kommt_als_decimal_zurueck():
    conn = buch.connect()
    buch.entscheidung_speichern(conn, sichtung(), T0, None)
    conn.execute(
        "UPDATE dt_schatten SET einstieg = '10.10', ausstieg = '10.40', ertrag = '0.0197',"
        " etf_ertrag = '0.001', stand = 'bewertet'"
    )
    (trade,) = buch.schattentrades(conn)
    assert (trade.einstieg, trade.ausstieg, trade.ertrag, trade.etf_ertrag) == (
        Decimal("10.10"), Decimal("10.40"), Decimal("0.0197"), Decimal("0.001"))


def test_grund_ergibt_keinen_schattentrade():
    conn = buch.connect()
    buch.entscheidung_speichern(conn, sichtung(), T0, "tageslimit")
    assert buch.schattentrades(conn) == []
    assert buch.bekannt(conn) == {"0001-27-000001"}


def test_gekauft_zaehlt_nur_den_tag():
    conn = buch.connect()
    buch.entscheidung_speichern(conn, sichtung(), T0, None)
    assert buch.gekauft(conn, date(2027, 1, 6)) == ["ABC"]
    assert buch.gekauft(conn, date(2027, 1, 7)) == []


def test_buch_ueberlebt_neustart(tmp_path):
    pfad = tmp_path / "daytrader.sqlite"
    conn = buch.connect(pfad)
    buch.entscheidung_speichern(conn, sichtung(), T0, None)
    conn.close()
    conn = buch.connect(pfad)
    assert buch.entscheidung_speichern(conn, sichtung(), T0, None) is False
    assert buch.gekauft(conn, date(2027, 1, 6)) == ["ABC"]
    conn.close()


def test_minutenkurse_laufen_auf_dem_buch():
    conn = buch.connect()
    balken = Bar("ABC", T0, T0 + MINUTE, Decimal("10"), Decimal("11"))
    save_bars(conn, [balken])
    assert load_bars(conn, "ABC", date(2027, 1, 6)) == [balken]


def test_stoerung_je_tag_und_grund_einmal():
    conn = buch.connect()
    buch.tag_merken(conn, date(2027, 1, 6), "paper")
    buch.stoerung(conn, date(2027, 1, 6), "Alpaca nicht erreichbar")
    buch.stoerung(conn, date(2027, 1, 6), "Alpaca nicht erreichbar")
    assert buch.tage(conn)[0].stoerungen == ("Alpaca nicht erreichbar",)


def test_tag_behaelt_den_ersten_modus():
    conn = buch.connect()
    buch.tag_merken(conn, date(2027, 1, 6), "paper")
    buch.tag_merken(conn, date(2027, 1, 6), "schatten")
    assert buch.tage(conn) == [buch.Tag(date(2027, 1, 6), "paper", ())]


def test_sperre_und_freigabe():
    conn = buch.connect()
    buch.sperren(conn, "halt", "Notverkauf prüfen", T0)
    assert buch.sperre(conn, "halt") == "Notverkauf prüfen"
    buch.freigeben(conn, T0 + timedelta(hours=1))
    assert buch.sperre(conn, "halt") is None
    assert buch.freigegeben_seit(conn) is None  # nur ein Halt: Der Verlust zählt weiter
    buch.sperren(conn, "halt", "Notverkauf prüfen", T0)
    buch.sperren(conn, "abschaltung", "Verlustgrenze erreicht", T0)
    buch.freigeben(conn, T0 + timedelta(hours=2))
    assert buch.sperre(conn, "halt") is None and buch.sperre(conn, "abschaltung") is None
    assert buch.freigegeben_seit(conn) == T0 + timedelta(hours=2)


def test_ohne_freigabe_kein_zeitpunkt():
    assert buch.freigegeben_seit(buch.connect()) is None


def test_unbekannte_sperrart_scheitert():
    with pytest.raises(sqlite3.IntegrityError):
        buch.sperren(buch.connect(), "Halt", "Tippfehler", T0)


def test_tage_mit_offenen_trades_bis_heute():
    conn = buch.connect()
    for n in (2, 0, 1, 0, 5):
        buch.entscheidung_speichern(
            conn, sichtung(accession=f"{n}-{len(buch.bekannt(conn))}"), T0 + timedelta(days=n), None
        )
    with conn:
        conn.execute("UPDATE dt_schatten SET stand = 'ohne_kurs' WHERE tag = '2027-01-07'")
    assert buch.tage_mit_offenen(conn, date(2027, 1, 8)) == [date(2027, 1, 6), date(2027, 1, 8)]
    conn.close()


def test_datenbank_ohne_ausgebucht_at_bekommt_die_spalte(tmp_path):
    db = tmp_path / "alt.sqlite"
    with closing(buch.connect(db)) as conn, conn:
        conn.execute("ALTER TABLE dt_paper DROP COLUMN ausgebucht_at")
        conn.execute("INSERT INTO dt_paper (accession, ticker, tag) VALUES ('1', 'ABC', '2027-01-06')")
    for _ in range(2):
        with closing(buch.connect(db)) as conn:
            assert conn.execute("SELECT ausgebucht_at FROM dt_paper").fetchone()[0] is None
