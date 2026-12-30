"""Befehle des Daytraders: `python -m finance_ai.daytrader …`."""

from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

import pytest
from daytrader_welt import T0, balken, sichtung, starten

from finance_ai.broker.alpaca import Kurs
from finance_ai.broker.api import AbfrageLimit, BrokerError
from finance_ai.broker.fake import FakeBroker
from finance_ai.daytrader import __main__ as befehle
from finance_ai.daytrader import buch
from finance_ai.daytrader.__main__ import main
from finance_ai.daytrader.bewertung import bewerten
from finance_ai.daytrader.paper import PaperHandel, papertrades
from finance_ai.daytrader.urteil import periode
from finance_ai.daytrader.urteil import startfreigabe as gemerkte_freigabe
from finance_ai.latency import sightings
from finance_ai.latency.analysis import Verdict

KURSE = [balken(1, "10.00", "10.00"), balken(30, "10", "10.30")]


def lauf_argumente(tmp_path, *weitere, bis="10:00"):
    return ["lauf", "--bis", bis, "--db", str(tmp_path / "d.sqlite"),
            "--latenz-db", str(tmp_path / "l.sqlite"), *weitere]


def abbruch(argv, now=T0) -> int:
    with pytest.raises(SystemExit) as ende:
        main(argv, clock=lambda: now)
    return ende.value.code


def test_status_zeigt_zahlen_aber_keine_ertraege(tmp_path, capsys):
    db = tmp_path / "d.sqlite"
    with closing(buch.connect(db)) as conn:
        starten(conn, date(2027, 1, 6))
        buch.entscheidung_speichern(conn, sichtung(), T0, None)
        bewerten(conn, date(2027, 1, 6), lambda *_: KURSE)
    main(["status", "--db", str(db)], clock=lambda: T0)
    text = capsys.readouterr().out
    assert "2027-02-03" in text and "bewertet: 1" in text
    assert "%" not in text and "0.02" not in text and "10.30" not in text


def test_status_nennt_modus_tage_gruende_stoerungen_und_sperren(tmp_path, capsys):
    db = tmp_path / "d.sqlite"
    with closing(buch.connect(db)) as conn:
        buch.tag_merken(conn, T0.date(), "schatten")
        buch.entscheidung_speichern(conn, sichtung(), T0, None)
        buch.entscheidung_speichern(conn, sichtung(accession="2"), T0, "kein_signal")
        buch.entscheidung_speichern(conn, sichtung(accession="3"), T0, "kein_signal")
        buch.stoerung(conn, T0.date(), "Signalquelle nicht lesbar")
        buch.sperren(conn, "halt", "Testsperre", T0)
    main(["status", "--db", str(db)], clock=lambda: T0)
    text = capsys.readouterr().out
    assert "Modus: schatten" in text
    assert "Periode: noch nicht gestartet" in text
    assert "Gelaufene Tage: 1" in text
    assert "Kauf: 1" in text and "kein_signal: 2" in text
    assert "offen: 1" in text and "bewertet: 0" in text and "ohne_kurs: 0" in text
    assert "2027-01-06 Signalquelle nicht lesbar" in text
    assert "halt: Testsperre" in text


def test_urteil_vor_dem_enddatum_bricht_ab(tmp_path, capsys):
    db = tmp_path / "d.sqlite"
    with closing(buch.connect(db)) as conn:
        starten(conn, date(2027, 1, 6))
    assert abbruch(["urteil", "--db", str(db)]) == 2
    assert "Gesperrt bis einschließlich 2027-02-03" in capsys.readouterr().err


def test_urteil_meldet_das_ende_des_kalenders_ohne_traceback(tmp_path, capsys, monkeypatch):
    def zu_kurz(*_):
        raise ValueError("Der Kalender endet am 2028-12-31")

    monkeypatch.setattr(befehle, "bericht", zu_kurz)
    buch.connect(tmp_path / "d.sqlite").close()
    assert abbruch(["urteil", "--db", str(tmp_path / "d.sqlite")]) == 2
    assert "Der Kalender endet" in capsys.readouterr().err


def test_urteil_nach_dem_enddatum_gibt_den_bericht_aus(tmp_path, capsys):
    db = tmp_path / "d.sqlite"
    with closing(buch.connect(db)) as conn:
        starten(conn, date(2027, 1, 6))
    main(["urteil", "--db", str(db)], clock=lambda: datetime(2027, 2, 4, 15, 0, tzinfo=UTC))
    assert "OFFEN, verlängert bis" in capsys.readouterr().out


def test_gewerteter_lauf_startet_nicht_vor_dem_6_januar(tmp_path, capsys):
    argv = ["lauf", "--db", str(tmp_path / "d.sqlite"), "--latenz-db", str(tmp_path / "l.sqlite")]
    assert abbruch(argv, datetime(2027, 1, 5, 15, 0, tzinfo=UTC)) == 2
    assert "--probe" in capsys.readouterr().err
    assert not (tmp_path / "d.sqlite").exists()


def startfreigabe(tmp_path, *weitere):
    return ["startfreigabe", "--db", str(tmp_path / "d.sqlite"), *weitere]


def freigeben(tmp_path):
    main(startfreigabe(tmp_path, "--urteil", "WEITER", "--bestaetigen"), clock=lambda: T0)


def test_gewerteter_lauf_ohne_startfreigabe_bricht_ab(tmp_path, capsys):
    assert abbruch(lauf_argumente(tmp_path), T0 + timedelta(minutes=1)) == 2
    assert "startfreigabe" in capsys.readouterr().err
    with closing(buch.connect(tmp_path / "d.sqlite")) as conn:
        assert periode(conn) is None and buch.tage(conn) == []


def test_startfreigabe_ohne_bestaetigung_aendert_nichts(tmp_path, capsys):
    assert abbruch(startfreigabe(tmp_path, "--urteil", "WEITER")) == 2
    text = capsys.readouterr().err
    assert "WEITER" in text and "--bestaetigen" in text
    assert not (tmp_path / "d.sqlite").exists()


def test_startfreigabe_warnt_nach_verworfen(tmp_path, capsys):
    assert abbruch(startfreigabe(tmp_path, "--urteil", "VERWORFEN")) == 2
    assert "ruht der Modus" in capsys.readouterr().err


def test_startfreigabe_nach_verworfen_gibt_frei_und_warnt(tmp_path, capsys):
    argv = startfreigabe(tmp_path, "--urteil", "VERWORFEN", "--bestaetigen")
    main(argv, clock=lambda: T0)
    text = capsys.readouterr().out
    assert "Freigegeben: Messung ergab VERWORFEN" in text and "ruht der Modus" in text
    with closing(buch.connect(tmp_path / "d.sqlite")) as conn:
        assert gemerkte_freigabe(conn) is Verdict.VERWORFEN


def test_startfreigabe_nach_weiter_warnt_nicht(tmp_path, capsys):
    freigeben(tmp_path)
    assert "Achtung" not in capsys.readouterr().out


def test_startfreigabe_vor_dem_endgueltigen_urteil_bricht_ab(tmp_path, capsys):
    argv = startfreigabe(tmp_path, "--urteil", "OFFEN", "--bestaetigen")
    assert abbruch(argv) == 2
    assert "noch nicht endgültig" in capsys.readouterr().err


def test_startfreigabe_verlangt_ein_urteil(tmp_path):
    assert abbruch(startfreigabe(tmp_path, "--bestaetigen")) == 2


def test_status_nennt_die_startfreigabe(tmp_path, capsys):
    db = tmp_path / "d.sqlite"
    buch.connect(db).close()
    main(["status", "--db", str(db)], clock=lambda: T0)
    assert "Startfreigabe: fehlt" in capsys.readouterr().out
    freigeben(tmp_path)
    main(["status", "--db", str(db)], clock=lambda: T0)
    assert "Startfreigabe: Messung ergab WEITER" in capsys.readouterr().out


def test_erster_lauf_startet_die_periode_und_der_zweite_laesst_sie(tmp_path):
    freigeben(tmp_path)
    main(lauf_argumente(tmp_path), clock=lambda: T0 + timedelta(minutes=1))
    main(lauf_argumente(tmp_path), clock=lambda: T0 + timedelta(days=1, minutes=1))
    with closing(buch.connect(tmp_path / "d.sqlite")) as conn:
        assert periode(conn).start == date(2027, 1, 6)


def test_start_im_schattenmodus_warnt_dass_weiter_paper_trades_braucht(tmp_path, capsys):
    freigeben(tmp_path)
    main(lauf_argumente(tmp_path), clock=lambda: T0 + timedelta(minutes=1))
    text = capsys.readouterr().err
    assert "Schattenmodus" in text and "50" in text and "--modus paper" in text


def test_start_im_paper_modus_warnt_nicht(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(befehle, "_broker", lambda: FakeBroker(D("5000"), {}))
    freigeben(tmp_path)
    main(lauf_argumente(tmp_path, "--modus", "paper"), clock=lambda: T0 + timedelta(minutes=1))
    assert "Schattenmodus" not in capsys.readouterr().err


def test_probelauf_im_schattenmodus_warnt_nicht(tmp_path, capsys):
    main(lauf_argumente(tmp_path, "--probe"), clock=lambda: T0 + timedelta(minutes=1))
    assert "Schattenmodus" not in capsys.readouterr().err


def test_status_zaehlt_die_verkauften_paper_trades_der_periode(tmp_path, capsys):
    """Verkauft am ersten Tag der Periode, daneben ein Trade von davor und ein offener."""
    db = tmp_path / "d.sqlite"
    with closing(buch.connect(db)) as conn:
        starten(conn, date(2027, 1, 6))
        with conn:
            conn.executemany(
                "INSERT INTO dt_paper (accession, ticker, tag, stueck, kosten, gekauft_at, erloes,"
                " verkauft_at) VALUES (?, 'ABC', ?, '25', '500', ?, ?, ?)",
                [("1", "2027-01-06", T0.isoformat(), "510", T0.isoformat()),
                 ("2", "2027-01-05", T0.isoformat(), "510", T0.isoformat()),
                 ("3", "2027-01-06", T0.isoformat(), None, None)],
            )
    main(["status", "--db", str(db)], clock=lambda: T0)
    text = capsys.readouterr().out
    assert "Verkaufte Paper-Trades der Periode: 1 (WEITER braucht mindestens 50)" in text


def test_erster_lauf_an_einem_tag_ohne_handel_startet_nichts(tmp_path, capsys):
    samstag = datetime(2027, 1, 9, 15, 1, tzinfo=UTC)
    freigeben(tmp_path)
    assert abbruch(lauf_argumente(tmp_path), samstag) == 2
    assert "kein Handelstag" in capsys.readouterr().err
    with closing(buch.connect(tmp_path / "d.sqlite")) as conn:
        assert periode(conn) is None


def test_lauf_entscheidet_im_schattenmodus(tmp_path):
    with closing(sightings.connect(tmp_path / "l.sqlite")) as conn:
        sightings.save_sighting(conn, sichtung())
    sekunden = iter(range(3))
    main(lauf_argumente(tmp_path, "--probe", bis="10:00:02"),
         clock=lambda: T0 + timedelta(seconds=next(sekunden, 3)))
    with closing(buch.connect(tmp_path / "d.sqlite")) as conn:
        assert buch.gekauft(conn, T0.date()) == ["ABC"]
        assert buch.tage(conn)[0].modus == "schatten"


def paperwelt(db):
    """Ein ausgeführter Kauf über 25 Stück ABC in der Datenbank `db`."""
    broker = FakeBroker(D("5000"), {"ABC": D("20")})
    broker.letzter_kurs = lambda ticker: Kurs(broker.prices[ticker], T0)
    with closing(buch.connect(db)) as conn:
        buch.tag_merken(conn, T0.date(), "paper")
        handel = PaperHandel(conn, broker, broker)
        handel.kaufen(sichtung(), T0)
        handel.schritt(T0)
    return broker


def test_paper_lauf_kauft_ueber_den_broker(tmp_path, monkeypatch):
    broker = FakeBroker(D("5000"), {"ABC": D("20")})
    broker.letzter_kurs = lambda ticker: Kurs(broker.prices[ticker], T0)
    monkeypatch.setattr(befehle, "_broker", lambda: broker)
    with closing(sightings.connect(tmp_path / "l.sqlite")) as conn:
        sightings.save_sighting(conn, sichtung())
    sekunden = iter(range(3))
    main(lauf_argumente(tmp_path, "--probe", "--modus", "paper", bis="10:00:02"),
         clock=lambda: T0 + timedelta(seconds=next(sekunden, 3)))
    assert broker.positions() == {"ABC": D("25")}
    with closing(buch.connect(tmp_path / "d.sqlite")) as conn:
        assert buch.tage(conn)[0].modus == "paper"
        assert papertrades(conn)[0].stueck == D("25")


def test_schattenlauf_baut_keinen_broker(tmp_path, monkeypatch):
    monkeypatch.setattr(befehle, "_broker", lambda: pytest.fail("Broker gebaut"))
    freigeben(tmp_path)
    main(lauf_argumente(tmp_path), clock=lambda: T0 + timedelta(minutes=1))


def test_der_echte_broker_kennt_die_kaufgrenzen(monkeypatch):
    for name in ("ALPACA_API_KEY", "ALPACA_SECRET_KEY"):
        monkeypatch.setenv(name, "testwert")
    grenzen = {}
    monkeypatch.setattr(befehle, "AlpacaBroker", lambda *_, **werte: grenzen.update(werte))
    befehle._broker()
    assert grenzen == {"je_kauf": D("500"), "kurs_alter": timedelta(seconds=60)}


@pytest.mark.parametrize("fehlt", ["ALPACA_API_KEY", "ALPACA_SECRET_KEY"])
def test_paper_lauf_ohne_schluessel_nennt_nur_die_variable(tmp_path, capsys, monkeypatch, fehlt):
    for name in ("ALPACA_API_KEY", "ALPACA_SECRET_KEY"):
        monkeypatch.setenv(name, "" if name == fehlt else "testwert")
    monkeypatch.setattr(befehle, "AlpacaBroker", lambda *_, **__: pytest.fail("Broker gebaut"))
    assert abbruch(lauf_argumente(tmp_path, "--modus", "paper")) == 2
    text = capsys.readouterr().err
    assert fehlt in text and "testwert" not in text
    assert not (tmp_path / "d.sqlite").exists()


def test_notverkauf_ohne_bestaetigung_aendert_nichts(tmp_path, capsys, monkeypatch):
    db = tmp_path / "d.sqlite"
    broker = paperwelt(db)
    monkeypatch.setattr(befehle, "_broker", lambda: pytest.fail("Broker gebaut"))
    assert abbruch(["notverkauf", "--ticker", "ABC", "--db", str(db)]) == 2
    assert "--bestaetigen" in capsys.readouterr().err
    assert broker.positions() == {"ABC": D("25")} and len(broker.received) == 1


def test_notverkauf_mit_bestaetigung_verkauft(tmp_path, capsys, monkeypatch):
    db = tmp_path / "d.sqlite"
    broker = paperwelt(db)
    monkeypatch.setattr(befehle, "_broker", lambda: broker)
    main(["notverkauf", "--ticker", "abc", "--bestaetigen", "--db", str(db)],
         clock=lambda: T0 + timedelta(minutes=5))
    assert broker.positions() == {}
    assert "ABC: 25 von 25 Stück verkauft" in capsys.readouterr().out


def fremde_order_mit_429(db, broker, monkeypatch):
    """Neben ABC ist ein Kauf in XYZ offen, dessen Statusabfrage das Limit trifft."""
    broker.prices["XYZ"] = D("20")
    broker.hold_next()
    with closing(buch.connect(db)) as conn:
        kauf = sichtung(accession="0001-27-000002", ticker="XYZ")
        assert PaperHandel(conn, broker, broker).kaufen(kauf, T0) is None

    def begrenzt(*_, **__):
        raise AbfrageLimit("Alpaca 429: too many requests")

    monkeypatch.setattr(broker, "order_status", begrenzt)
    monkeypatch.setattr(befehle, "_broker", lambda: broker)


def test_notverkauf_verkauft_trotz_429_zu_einem_anderen_ticker(tmp_path, capsys, monkeypatch):
    db = tmp_path / "d.sqlite"
    broker = paperwelt(db)
    fremde_order_mit_429(db, broker, monkeypatch)
    main(["notverkauf", "--ticker", "ABC", "--bestaetigen", "--db", str(db)],
         clock=lambda: T0 + timedelta(minutes=5))
    assert broker.positions() == {}
    assert "ABC: 25 von 25 Stück verkauft" in capsys.readouterr().out


def test_ausbuchen_geht_trotz_429_zu_einem_anderen_ticker(tmp_path, capsys, monkeypatch):
    db = tmp_path / "d.sqlite"
    broker = paperwelt(db)
    broker._positions.clear()
    fremde_order_mit_429(db, broker, monkeypatch)
    main(["ausbuchen", "--ticker", "ABC", "--bestaetigen", "--db", str(db)],
         clock=lambda: T0 + timedelta(minutes=5))
    with closing(buch.connect(db)) as conn:
        assert papertrades(conn)[0].ausgebucht_at is not None


def test_notverkauf_ohne_bestand_endet_mit_0(tmp_path, capsys, monkeypatch):
    db = tmp_path / "d.sqlite"
    broker = paperwelt(db)
    monkeypatch.setattr(befehle, "_broker", lambda: broker)
    main(["notverkauf", "--ticker", "XYZ", "--bestaetigen", "--db", str(db)], clock=lambda: T0)
    assert "Kein Bestand in XYZ" in capsys.readouterr().out


def test_abgelehnter_notverkauf_endet_mit_2_und_zeigt_die_sperre(tmp_path, capsys, monkeypatch):
    db = tmp_path / "d.sqlite"
    broker = paperwelt(db)
    with closing(buch.connect(db)) as conn:
        buch.sperren(conn, "halt", "Testsperre", T0)
    broker.reject_next("gestört")
    monkeypatch.setattr(befehle, "_broker", lambda: broker)
    argumente = ["notverkauf", "--ticker", "ABC", "--bestaetigen", "--db", str(db)]
    assert abbruch(argumente, T0 + timedelta(minutes=5)) == 2
    ausgabe = capsys.readouterr()
    assert "rejected: gestört" in ausgabe.err and "halt: Testsperre" in ausgabe.out
    # Zu früh wiederholt: Es geht nichts hinaus.
    assert abbruch(argumente, T0 + timedelta(minutes=5, seconds=1)) == 2
    assert "Nichts gesendet" in capsys.readouterr().err


def test_notverkauf_meldet_brokerfehler_ohne_traceback(tmp_path, capsys, monkeypatch):
    db = tmp_path / "d.sqlite"
    broker = paperwelt(db)
    broker.refuse_next("keine Verbindung")
    monkeypatch.setattr(befehle, "_broker", lambda: broker)
    assert abbruch(["notverkauf", "--ticker", "ABC", "--bestaetigen", "--db", str(db)],
                   T0 + timedelta(minutes=5)) == 2
    assert "keine Verbindung" in capsys.readouterr().err


def test_freigeben_ohne_bestaetigung_aendert_nichts(tmp_path, capsys):
    db = tmp_path / "d.sqlite"
    with closing(buch.connect(db)) as conn:
        buch.sperren(conn, "halt", "Testsperre", T0)
    assert abbruch(["freigeben", "--db", str(db)]) == 2
    text = capsys.readouterr().err
    assert "Testsperre" in text and "--bestaetigen" in text and "zählt weiter" in text
    with closing(buch.connect(db)) as conn:
        assert buch.sperre(conn, "halt") == "Testsperre" and buch.freigegeben_seit(conn) is None


def test_freigeben_kuendigt_nach_einer_abschaltung_die_neue_zaehlung_an(tmp_path, capsys):
    db = tmp_path / "d.sqlite"
    with closing(buch.connect(db)) as conn:
        buch.sperren(conn, "abschaltung", "Verlustgrenze erreicht", T0)
    assert abbruch(["freigeben", "--db", str(db)]) == 2
    assert "zählt ab dann neu" in capsys.readouterr().err


def test_freigeben_mit_bestaetigung_hebt_die_sperren_auf(tmp_path):
    db = tmp_path / "d.sqlite"
    with closing(buch.connect(db)) as conn:
        buch.sperren(conn, "halt", "Testsperre", T0)
        buch.sperren(conn, "abschaltung", "Verlustgrenze erreicht", T0)
    main(["freigeben", "--bestaetigen", "--db", str(db)], clock=lambda: T0)
    with closing(buch.connect(db)) as conn:
        assert buch.sperre(conn, "halt") is None and buch.sperre(conn, "abschaltung") is None
        assert buch.freigegeben_seit(conn) == T0


def test_freigeben_ohne_sperre_setzt_den_verlust_nicht_zurueck(tmp_path, capsys):
    db = tmp_path / "d.sqlite"
    buch.connect(db).close()
    assert abbruch(["freigeben", "--db", str(db)]) == 2
    main(["freigeben", "--bestaetigen", "--db", str(db)], clock=lambda: T0)
    assert "Keine Sperre" in capsys.readouterr().out
    with closing(buch.connect(db)) as conn:
        assert buch.freigegeben_seit(conn) is None


def test_status_im_paper_modus_zeigt_orders_aber_keine_betraege(tmp_path, capsys):
    db = tmp_path / "d.sqlite"
    broker = paperwelt(db)
    broker.prices["ABC"] = D("3")  # Erlös 75, Verlust 425
    with closing(buch.connect(db)) as conn:
        handel = PaperHandel(conn, broker, broker)
        handel.schritt(T0 + timedelta(minutes=30))
        handel.schritt(T0 + timedelta(minutes=30, seconds=1))
        for nummer in ("2", "3"):
            handel.kaufen(sichtung(accession=nummer), T0 + timedelta(minutes=31))
        buch.sperren(conn, "halt", "Testsperre", T0)
    main(["status", "--db", str(db)], clock=lambda: T0)
    text = capsys.readouterr().out
    assert "Käufe: 1" in text and "Verkäufe: 1" in text and "Offene Positionen: 0" in text
    assert "tagesverlust: 2" in text and "halt: Testsperre" in text
    assert "75" not in text and "425" not in text


def test_status_ohne_paper_zeigt_keine_orders(tmp_path, capsys):
    db = tmp_path / "d.sqlite"
    buch.connect(db).close()
    main(["status", "--db", str(db)], clock=lambda: T0)
    assert "Paper-Orders" not in capsys.readouterr().out


def test_probelauf_braucht_beide_pfade(tmp_path):
    assert abbruch(["lauf", "--probe"]) == 2
    assert abbruch(["lauf", "--probe", "--bis", "00:00", "--db", str(tmp_path / "d.sqlite")]) == 2
    assert abbruch(
        ["lauf", "--probe", "--bis", "00:00", "--latenz-db", str(tmp_path / "l.sqlite")]
    ) == 2


def test_probelauf_legt_keine_periode_an(tmp_path):
    main(lauf_argumente(tmp_path, "--probe"), clock=lambda: T0 + timedelta(minutes=1))
    with closing(buch.connect(tmp_path / "d.sqlite")) as conn:
        assert periode(conn) is None


@pytest.mark.parametrize("minuten, stand", [(10, "offen"), (36, "bewertet")])
def test_bewerten_nimmt_die_uhr_des_befehls(tmp_path, capsys, monkeypatch, minuten, stand):
    """Ohne `now` würde ein Trade bewertet, dessen Haltezeit noch läuft."""
    db = tmp_path / "d.sqlite"
    with closing(buch.connect(db)) as conn:
        buch.entscheidung_speichern(conn, sichtung(), T0, None)
    monkeypatch.setattr(
        befehle, "fetch_yahoo_minutes",
        lambda ticker, *_: [replace(b, ticker=ticker) for b in KURSE],
    )
    main(["bewerten", "--db", str(db)], clock=lambda: T0 + timedelta(minutes=minuten))
    with closing(buch.connect(db)) as conn:
        assert buch.schattentrades(conn)[0].stand == stand
    text = capsys.readouterr().out
    assert f"{stand}: 1" in text and "10.30" not in text


def test_bewerten_nimmt_den_genannten_tag(tmp_path, capsys):
    main(["bewerten", "--tag", "2027-01-05", "--db", str(tmp_path / "d.sqlite")], clock=lambda: T0)
    assert "2027-01-05" in capsys.readouterr().out


def offene_trades(db, *tage_spaeter):
    with closing(buch.connect(db)) as conn:
        for n in tage_spaeter:
            buch.entscheidung_speichern(conn, sichtung(accession=str(n)), T0 + timedelta(days=n), None)


def kurse_je_tag(abrufe):
    """Ersatz-Fetcher: Balken ab 10:00 ET (30 Minuten nach Eröffnung) des abgefragten Tages."""

    def fetcher(ticker, start, end):
        abrufe.append((ticker, start.date()))
        versatz = start + timedelta(minutes=30) - T0
        return [replace(b, ticker=ticker, start=b.start + versatz, end=b.end + versatz)
                for b in KURSE]

    return fetcher


def staende(db):
    with closing(buch.connect(db)) as conn:
        return [t.stand for t in buch.schattentrades(conn)]


def test_bewerten_holt_offene_tage_nach_aelteste_zuerst(tmp_path, capsys, monkeypatch):
    db = tmp_path / "d.sqlite"
    offene_trades(db, 2, 0, 1)
    abrufe = []
    monkeypatch.setattr(befehle, "fetch_yahoo_minutes", kurse_je_tag(abrufe))
    main(["bewerten", "--db", str(db)], clock=lambda: T0 + timedelta(days=2, minutes=36))
    assert staende(db) == ["bewertet"] * 3
    tage = [date(2027, 1, 6), date(2027, 1, 7), date(2027, 1, 8)]
    assert [t for ticker, t in abrufe if ticker == "ABC"] == tage
    text = capsys.readouterr().out
    assert [zeile[:10] for zeile in text.splitlines()] == [str(t) for t in tage]


def test_bewerten_mit_tag_bewertet_nur_diesen(tmp_path, monkeypatch):
    db = tmp_path / "d.sqlite"
    offene_trades(db, 0, 1)
    monkeypatch.setattr(befehle, "fetch_yahoo_minutes", kurse_je_tag([]))
    main(["bewerten", "--tag", "2027-01-07", "--db", str(db)],
         clock=lambda: T0 + timedelta(days=2))
    assert staende(db) == ["offen", "bewertet"]


def test_status_zaehlt_nur_handelstage(tmp_path, capsys):
    db = tmp_path / "d.sqlite"
    with closing(buch.connect(db)) as conn:
        for tag in (date(2027, 1, 6), date(2027, 1, 9), date(2027, 1, 18)):  # Sa, Feiertag
            buch.tag_merken(conn, tag, "schatten")
    main(["status", "--db", str(db)], clock=lambda: T0)
    assert "Gelaufene Tage: 1\n" in capsys.readouterr().out


@pytest.mark.parametrize("befehl", ["status", "urteil", "freigeben", "ausbuchen --ticker ABC"])
def test_lesebefehle_legen_keine_datenbank_an(tmp_path, capsys, befehl):
    db = tmp_path / "ordner" / "fehlt.sqlite"
    assert abbruch([*befehl.split(), "--db", str(db)]) == 2
    assert f"Datenbank nicht gefunden: {db}" in capsys.readouterr().err
    assert not db.parent.exists()


@pytest.mark.parametrize("probe", [[], ["--probe"]])
def test_lauf_lehnt_dieselbe_datei_fuer_beide_datenbanken_ab(tmp_path, capsys, probe):
    db = tmp_path / "d.sqlite"
    argv = ["lauf", "--bis", "00:00", "--db", str(db),
            "--latenz-db", str(tmp_path / "x" / ".." / "d.sqlite"), *probe]
    assert abbruch(argv) == 2
    assert "dieselbe Datei" in capsys.readouterr().err
    assert not db.exists()


def test_probelauf_nimmt_nicht_die_gewertete_datenbank(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db = tmp_path / "data" / "daytrader.sqlite"  # absolut angegeben, Standard ist relativ
    argv = ["lauf", "--probe", "--bis", "00:00", "--db", str(db), "--latenz-db", "l.sqlite"]
    assert abbruch(argv) == 2
    assert "Probelauf" in capsys.readouterr().err
    assert not db.exists()


def test_ausbuchen_ohne_bestaetigung_aendert_nichts(tmp_path, capsys, monkeypatch):
    db = tmp_path / "d.sqlite"
    paperwelt(db)
    monkeypatch.setattr(befehle, "_broker", lambda: pytest.fail("Broker gebaut"))
    assert abbruch(["ausbuchen", "--ticker", "abc", "--db", str(db)]) == 2
    text = capsys.readouterr().err
    assert "Würde 1 offene Papertrades in ABC" in text and "--bestaetigen" in text
    with closing(buch.connect(db)) as conn:
        assert papertrades(conn)[0].ausgebucht_at is None


def test_ausbuchen_mit_bestaetigung_steht_im_status(tmp_path, capsys, monkeypatch):
    db = tmp_path / "d.sqlite"
    broker = paperwelt(db)
    broker._positions.clear()
    monkeypatch.setattr(befehle, "_broker", lambda: broker)
    argumente = ["ausbuchen", "--ticker", "abc", "--bestaetigen", "--db", str(db)]
    main(argumente, clock=lambda: T0 + timedelta(minutes=5))
    main(argumente, clock=lambda: T0 + timedelta(minutes=6))
    assert "Kein offener Papertrade in ABC" in capsys.readouterr().out
    main(["status", "--db", str(db)], clock=lambda: T0)
    text = capsys.readouterr().out
    assert "Offene Positionen: 0" in text and "Ausgebucht: 1 (ABC)" in text
    assert "2027-01-06 Ausgebucht: ABC" in text and "500" not in text


def test_ausbuchen_mit_bestand_endet_mit_2_und_verweist_auf_notverkauf(tmp_path, capsys, monkeypatch):
    db = tmp_path / "d.sqlite"
    broker = paperwelt(db)
    monkeypatch.setattr(befehle, "_broker", lambda: broker)
    argumente = ["ausbuchen", "--ticker", "ABC", "--bestaetigen", "--db", str(db)]
    assert abbruch(argumente, T0 + timedelta(minutes=5)) == 2
    assert "notverkauf" in capsys.readouterr().err


def test_ausbuchen_meldet_brokerfehler_ohne_traceback(tmp_path, capsys, monkeypatch):
    db = tmp_path / "d.sqlite"
    broker = paperwelt(db)

    def kaputt():
        raise BrokerError("503")

    monkeypatch.setattr(broker, "positions", kaputt)
    monkeypatch.setattr(befehle, "_broker", lambda: broker)
    argumente = ["ausbuchen", "--ticker", "ABC", "--bestaetigen", "--db", str(db)]
    assert abbruch(argumente, T0 + timedelta(minutes=5)) == 2
    assert "503" in capsys.readouterr().err
