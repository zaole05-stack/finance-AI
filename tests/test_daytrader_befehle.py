"""Befehle des Daytraders: `python -m finance_ai.daytrader …`."""

from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from daytrader_welt import T0, balken, sichtung

from finance_ai.daytrader import __main__ as befehle
from finance_ai.daytrader import buch
from finance_ai.daytrader.__main__ import main
from finance_ai.daytrader.bewertung import bewerten
from finance_ai.daytrader.urteil import periode, periode_starten
from finance_ai.latency import sightings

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
        periode_starten(conn, date(2027, 1, 6))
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
        periode_starten(conn, date(2027, 1, 6))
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
        periode_starten(conn, date(2027, 1, 6))
    main(["urteil", "--db", str(db)], clock=lambda: datetime(2027, 2, 4, 15, 0, tzinfo=UTC))
    assert "OFFEN, verlängert bis" in capsys.readouterr().out


def test_gewerteter_lauf_startet_nicht_vor_dem_6_januar(tmp_path, capsys):
    argv = ["lauf", "--db", str(tmp_path / "d.sqlite"), "--latenz-db", str(tmp_path / "l.sqlite")]
    assert abbruch(argv, datetime(2027, 1, 5, 15, 0, tzinfo=UTC)) == 2
    assert "--probe" in capsys.readouterr().err
    assert not (tmp_path / "d.sqlite").exists()


def test_erster_lauf_startet_die_periode_und_der_zweite_laesst_sie(tmp_path):
    main(lauf_argumente(tmp_path), clock=lambda: T0 + timedelta(minutes=1))
    main(lauf_argumente(tmp_path), clock=lambda: T0 + timedelta(days=1, minutes=1))
    with closing(buch.connect(tmp_path / "d.sqlite")) as conn:
        assert periode(conn).start == date(2027, 1, 6)


def test_erster_lauf_an_einem_tag_ohne_handel_startet_nichts(tmp_path, capsys):
    samstag = datetime(2027, 1, 9, 15, 1, tzinfo=UTC)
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


def test_paper_modus_gibt_es_noch_nicht(tmp_path):
    assert abbruch(lauf_argumente(tmp_path, "--modus", "paper")) == 2
    assert not (tmp_path / "d.sqlite").exists()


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


@pytest.mark.parametrize("befehl", ["status", "urteil"])
def test_lesebefehle_legen_keine_datenbank_an(tmp_path, capsys, befehl):
    db = tmp_path / "ordner" / "fehlt.sqlite"
    assert abbruch([befehl, "--db", str(db)]) == 2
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
