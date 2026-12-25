"""Tests für Speicherung, Briefing-Zeile und CLI des Regime-Checks. Alle ohne Netz."""

import io
import json
import sys
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal as D
from zoneinfo import ZoneInfo

import pytest

from finance_ai.core import storage
from finance_ai.data.fred import FredError
from finance_ai.paper_trading import daily_prices
from finance_ai.paper_trading.daily_prices import DailyBar, DailyPriceStore
from finance_ai.regime import __main__ as cli
from finance_ai.regime.basisraten import ZUORDNUNG, lade_basisraten
from finance_ai.regime.check import (
    PLAN,
    bars_aus_cache,
    briefing_zeile,
    list_snapshots,
    run_check,
    save_snapshot,
)
from finance_ai.regime.indicators import Regime, RegimeSnapshot

ET = ZoneInfo("America/New_York")
AT = datetime(2026, 12, 20, 12, tzinfo=ET)


def schnappschuss(regime, gruende=(), at=AT, **werte):
    raten = {r.klasse: r for r in lade_basisraten()}
    alle = {
        "sahm": D("0.10"), "kredit_63": D("0.00"), "cpi_jahr": D("0.02"),
        "kurve_20": D("1.00"), "iwm_trend": None, "vix": None,
    } | werte
    return RegimeSnapshot(
        at=at, regime=regime, gruende=gruende, werte=alle, verstaerker_aktiv=0,
        verstaerker_messbar=2,
        basisraten=tuple(raten[k] for k in ZUORDNUNG.get(regime.value, ())),
        quellen=("FRED T10Y3M bis 2026-12-18",),
    )


snapshot_straffung = schnappschuss(
    Regime.STRAFFUNG, ("Kurve 20 Tage −0,12 pp < 0",), kurve_20=D("-0.12")
)


def test_briefing_zeile_straffung():
    assert briefing_zeile(snapshot_straffung) == (
        "Regime: Straffung (Kurve 20 Tage −0,12 pp < 0). Verstärker: 0 von 2 messbaren, "
        "Bankenkrise nicht in Echtzeit messbar. Basisrate Bären ohne Rezession: "
        "Median −26,7 %, Erholung 28 Monate, n = 7, mittel (1871–2026, real mit Dividenden, Monatswerte)."
    )


def test_briefing_zeile_unbekannt():
    zeile = briefing_zeile(schnappschuss(Regime.UNBEKANNT, sahm=None, cpi_jahr=None))
    assert zeile.startswith("Regime: Unbekannt (fehlt: Sahm, Inflation). ")
    assert "Basisrate" not in zeile
    assert zeile.endswith("Bankenkrise nicht in Echtzeit messbar.")


def test_briefing_zeile_normal_ohne_klammer():
    assert briefing_zeile(schnappschuss(Regime.NORMAL)).startswith("Regime: Normal. Verstärker: ")


def test_briefing_zeile_zwei_gruende_und_zwei_basisraten():
    s = schnappschuss(Regime.REZESSIONSRISIKO, ("Sahm 0,62 ≥ 0,50", "Grund zwei"))
    zeile = briefing_zeile(replace(s, verstaerker_aktiv=1))
    assert zeile.startswith(
        "Regime: Rezessionsrisiko (Sahm 0,62 ≥ 0,50; Grund zwei). Verstärker: 1 von 2"
    )
    assert "Basisrate Bären mit Rezession: Median −32,7 %, Erholung 49,5 Monate, n = 14, robust" in zeile
    assert (
        "Basisrate Bären mit Bankenkrise: Median −43,3 %, Erholung 51,5 Monate, n = 4, "
        "anekdotisch (1871–2020, real mit Dividenden, Monatswerte)."
    ) in zeile


def test_briefing_zeile_inflation_hat_renditen():
    assert (
        "Basisrate Inflation ≥ 5 % und steigend: Mittel 1 Jahr danach −0,8 %, "
        "10 Jahre danach 9,3 % p. a., n = 11, robust (1914–2026, real mit Dividenden, Monatswerte)."
    ) in briefing_zeile(schnappschuss(Regime.INFLATION, ("Grund",)))


def test_briefing_zeile_nennt_fehlende_groessen_bei_vorrangklasse():
    s = schnappschuss(
        Regime.STRAFFUNG, ("Kurve 20 Tage −0,12 pp < 0",),
        kurve_20=D("-0.12"), sahm=None, kredit_63=None,
    )
    assert briefing_zeile(s) == briefing_zeile(snapshot_straffung) + " Fehlend: Sahm, Kreditsprung."


@pytest.mark.parametrize("regime", list(Regime))
def test_speichern_und_laden_gleich(regime):
    conn = storage.connect()
    gespeichert = schnappschuss(regime, ("ein Grund",), kredit_63=D("0.620"), sahm=None)
    save_snapshot(conn, gespeichert)

    (geladen,) = list_snapshots(conn)

    assert geladen == gespeichert
    assert str(geladen.werte["kredit_63"]) == "0.620"
    assert geladen.werte["sahm"] is None
    assert geladen.at.utcoffset() is not None
    assert conn.execute("SELECT plan FROM regime_snapshots").fetchone()[0] == PLAN


def test_neueste_zuerst_und_limit():
    conn = storage.connect()
    for tage in (1, 3, 2):
        save_snapshot(conn, schnappschuss(Regime.NORMAL, at=AT + timedelta(days=tage), kurve_20=D(tage)))
    assert [s.at for s in list_snapshots(conn, 2)] == [AT + timedelta(days=3), AT + timedelta(days=2)]


def test_unbekannte_klasse_beim_laden():
    conn = storage.connect()
    save_snapshot(conn, snapshot_straffung)
    with conn:
        conn.execute("UPDATE regime_snapshots SET basisraten = ?", (json.dumps(["gibt_es_nicht"]),))
    with pytest.raises(ValueError, match="gibt_es_nicht"):
        list_snapshots(conn)


def test_historische_snapshots_getrennt_vom_lauf():
    """Ein Rückblick mit `--at` darf nicht als Beobachtung des Laufs zählen."""
    conn = storage.connect()
    lauf = schnappschuss(Regime.NORMAL)
    rueckblick = schnappschuss(Regime.REZESSIONSRISIKO, at=AT + timedelta(days=30))
    save_snapshot(conn, lauf)
    save_snapshot(conn, rueckblick, historisch=True)

    assert list_snapshots(conn) == [lauf]
    assert list_snapshots(conn, historisch=True) == [rueckblick]
    assert list_snapshots(conn, historisch=None) == [rueckblick, lauf]


def test_gleicher_inhalt_im_lauf_nur_einmal():
    """Der stündliche Lauf speichert nur Änderungen, keine Wiederholungen."""
    conn = storage.connect()
    erster = schnappschuss(Regime.NORMAL)
    save_snapshot(conn, erster)
    save_snapshot(conn, schnappschuss(Regime.NORMAL, at=AT + timedelta(hours=1)))
    assert list_snapshots(conn) == [erster]


@pytest.mark.parametrize(
    "geaendert",
    [
        {"regime": Regime.STRAFFUNG},
        {"kurve_20": D("-0.12")},
        {"quellen": ("FRED T10Y3M bis 2026-12-19",)},
    ],
    ids=["regime", "wert", "datenstand"],
)
def test_aenderung_im_lauf_wird_gespeichert(geaendert):
    conn = storage.connect()
    save_snapshot(conn, schnappschuss(Regime.NORMAL))
    regime = geaendert.pop("regime", Regime.NORMAL)
    quellen = geaendert.pop("quellen", None)
    neu = schnappschuss(regime, at=AT + timedelta(hours=1), **geaendert)
    if quellen:
        neu = replace(neu, quellen=quellen)
    save_snapshot(conn, neu)
    assert list_snapshots(conn)[0] == neu and len(list_snapshots(conn)) == 2


def test_rueckkehr_zum_alten_stand_wird_gespeichert():
    conn = storage.connect()
    save_snapshot(conn, schnappschuss(Regime.NORMAL))
    save_snapshot(conn, schnappschuss(Regime.STRAFFUNG, at=AT + timedelta(hours=1)))
    save_snapshot(conn, schnappschuss(Regime.NORMAL, at=AT + timedelta(hours=2)))
    assert len(list_snapshots(conn)) == 3


def test_rueckblick_speichert_immer_und_zaehlt_nicht_als_vorgaenger():
    conn = storage.connect()
    save_snapshot(conn, schnappschuss(Regime.NORMAL), historisch=True)
    save_snapshot(conn, schnappschuss(Regime.NORMAL), historisch=True)
    save_snapshot(conn, schnappschuss(Regime.NORMAL))
    assert len(list_snapshots(conn, historisch=True)) == 2
    assert len(list_snapshots(conn)) == 1


def test_aelterer_zeitpunkt_wird_gespeichert():
    conn = storage.connect()
    save_snapshot(conn, schnappschuss(Regime.NORMAL, at=AT + timedelta(hours=1)))
    save_snapshot(conn, schnappschuss(Regime.NORMAL))
    assert len(list_snapshots(conn)) == 2


def test_run_check_gibt_auch_ungespeicherten_snapshot_zurueck():
    conn = storage.connect()
    run_check(conn, AT, None, None)
    zweiter = run_check(conn, AT + timedelta(hours=1), None, None)
    assert zweiter.at == AT + timedelta(hours=1)
    assert [s.at for s in list_snapshots(conn)] == [AT]


def test_run_check_speichert_historisch_auf_wunsch():
    conn = storage.connect()
    ergebnis = run_check(conn, AT, None, None, historisch=True)
    assert list_snapshots(conn) == []
    assert list_snapshots(conn, historisch=True) == [ergebnis]


def test_run_check_berechnet_und_speichert():
    conn = storage.connect()
    ergebnis = run_check(conn, AT, None, None)
    assert ergebnis.regime is Regime.UNBEKANNT
    assert list_snapshots(conn) == [ergebnis]


def balken(tag):
    return DailyBar(tag, D("1"), D("1"), D("1"), D("0"))


@pytest.mark.parametrize(
    ("abruf", "erwartet"),
    [(time(11), [date(2026, 12, 17)]),
     (time(16), [date(2026, 12, 17), date(2026, 12, 18)]),
     (time(16, 30), [date(2026, 12, 17), date(2026, 12, 18)])],
)
def test_bars_aus_cache_ohne_teilbalken(tmp_path, monkeypatch, abruf, erwartet):
    zeitpunkt = datetime.combine(date(2026, 12, 18), abruf, tzinfo=ET)

    class Uhr(datetime):
        @classmethod
        def now(cls, tz=None):
            return zeitpunkt.astimezone(tz)

    monkeypatch.setattr(daily_prices, "datetime", Uhr)
    liste = [balken(date(2026, 12, 17)), balken(date(2026, 12, 18))]
    with DailyPriceStore(tmp_path / "kurse.sqlite", lambda _: liste) as store:
        store.ensure("IWM")
        assert [b.day for b in bars_aus_cache(store)("iwm")] == erwartet
        assert bars_aus_cache(store)("^VIX") == []


@pytest.mark.parametrize(
    ("abruf", "erwartet"),
    [(time(16, 5), [date(2026, 12, 17)]),
     (time(16, 15), [date(2026, 12, 17), date(2026, 12, 18)])],
)
def test_bars_aus_cache_vix_erst_ab_1615(tmp_path, monkeypatch, abruf, erwartet):
    """Der VIX steht erst um 16:15 ET fest; ein Abruf davor ist ein Zwischenstand."""
    zeitpunkt = datetime.combine(date(2026, 12, 18), abruf, tzinfo=ET)

    class Uhr(datetime):
        @classmethod
        def now(cls, tz=None):
            return zeitpunkt.astimezone(tz)

    monkeypatch.setattr(daily_prices, "datetime", Uhr)
    liste = [balken(date(2026, 12, 17)), balken(date(2026, 12, 18))]
    with DailyPriceStore(tmp_path / "kurse.sqlite", lambda _: liste) as store:
        store.ensure("^VIX")
        assert [b.day for b in bars_aus_cache(store)("^vix")] == erwartet


@pytest.fixture
def ohne_netz(tmp_path, monkeypatch):
    """CLI in einem leeren Ordner, Yahoo und FRED ersetzt."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("FINANCE_AI_DB", raising=False)
    monkeypatch.delenv("FINANCE_AI_BACKUP_DIR", raising=False)
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    abrufe = []

    def yahoo(ticker):
        abrufe.append(ticker)
        return [balken(date(2026, 12, 17))]

    def fred(serie):
        abrufe.append(serie)
        return json.dumps({"observations": [
            {"date": "2026-11-01", "realtime_start": "2026-12-05",
             "realtime_end": "9999-12-31", "value": "1.0"}]})

    monkeypatch.setattr(cli, "fetch_yahoo_daily", yahoo)
    monkeypatch.setattr(cli, "fetch_alfred", fred)
    return abrufe


def gespeichert(tmp_path, historisch=None):
    conn = storage.connect(tmp_path / "data" / "finance_ai.sqlite")
    try:
        return list_snapshots(conn, historisch=historisch)
    finally:
        conn.close()


def test_cli_ohne_schluessel(tmp_path, ohne_netz, capsys):
    assert cli.main(["check", "--at", "2026-12-20T12:00:00-05:00"]) == 0

    aus = capsys.readouterr().out
    assert len([z for z in aus.splitlines() if "ohne FRED_API_KEY" in z]) == 1
    assert "Regime: Unbekannt" in aus
    assert ohne_netz == ["IWM", "^VIX"]
    assert "Basisraten:" not in aus
    (s,) = gespeichert(tmp_path)
    assert s.at == AT and s.werte["vix"] == 1
    assert (tmp_path / "data" / "regime_prices.sqlite").exists()


def test_cli_mit_schluessel_laedt_makrodaten(tmp_path, ohne_netz, monkeypatch, capsys):
    monkeypatch.setenv("FRED_API_KEY", "testwert")
    assert cli.main(["check", "--at", "2026-12-20T12:00:00-05:00"]) == 0

    assert {"T10Y3M", "BAA10Y", "CPIAUCNS", "SAHMREALTIME", "UNRATE"} <= set(ohne_netz)
    (s,) = gespeichert(tmp_path)
    assert s.werte["sahm"] == D("1.0")
    aus = capsys.readouterr().out
    assert "Quellen: FRED SAHMREALTIME bis 2026-11-01" in aus
    assert "testwert" not in aus
    assert s.regime is Regime.REZESSIONSRISIKO
    assert (
        "Basisraten: baserates_bears_by_split.csv, True/NBER; "
        "baserates_bears_by_split.csv, True/JSTcrisis"
    ) in aus.splitlines()


def test_cli_ohne_teilbalken(tmp_path, ohne_netz, monkeypatch, capsys):
    """Ein um 11:00 ET geladener Balken des Tages zählt auch nach 16:00 nicht."""

    class Uhr(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 18, 11, tzinfo=ET).astimezone(tz)

    monkeypatch.setattr(daily_prices, "datetime", Uhr)
    liste = [balken(date(2026, 12, 17)), balken(date(2026, 12, 18))]
    monkeypatch.setattr(cli, "fetch_yahoo_daily", lambda _: liste)

    assert cli.main(["check", "--at", "2026-12-18T17:00:00-05:00"]) == 0

    aus = capsys.readouterr().out
    assert "Yahoo ^VIX bis 2026-12-17" in aus
    assert "2026-12-18" not in aus


def test_cli_fred_fehler(tmp_path, ohne_netz, monkeypatch, capsys):
    monkeypatch.setenv("FRED_API_KEY", "testwert")

    def kaputt(serie):
        raise FredError(f"FRED {serie}: HTTP 500")

    monkeypatch.setattr(cli, "fetch_alfred", kaputt)
    assert cli.main(["check"]) == 0

    aus = capsys.readouterr().out
    assert len([z for z in aus.splitlines() if "HTTP 500" in z]) == 1
    assert "testwert" not in aus
    assert gespeichert(tmp_path)[0].regime is Regime.UNBEKANNT


def test_cli_yahoo_fehler(tmp_path, ohne_netz, monkeypatch, capsys):
    def kaputt(ticker):
        raise OSError("keine Verbindung")

    monkeypatch.setattr(cli, "fetch_yahoo_daily", kaputt)
    assert cli.main(["check"]) == 0
    assert "Kurse IWM: keine Verbindung" in capsys.readouterr().out
    assert len(gespeichert(tmp_path)) == 1


def test_cli_mit_at_speichert_historisch(tmp_path, ohne_netz):
    assert cli.main(["check", "--at", "2026-12-20T12:00:00-05:00"]) == 0
    assert gespeichert(tmp_path, historisch=False) == []
    assert len(gespeichert(tmp_path, historisch=True)) == 1


def test_cli_ohne_at_speichert_wie_der_lauf(tmp_path, ohne_netz):
    assert cli.main(["check"]) == 0
    assert len(gespeichert(tmp_path, historisch=False)) == 1
    assert gespeichert(tmp_path, historisch=True) == []


def test_cli_at_ohne_zeitzone(ohne_netz, capsys):
    with pytest.raises(SystemExit) as ende:
        cli.main(["check", "--at", "2026-12-20T12:00:00"])
    assert ende.value.code == 2
    assert "Zeitzone" in capsys.readouterr().err


def test_cli_ausgabe_auf_cp1252(ohne_netz, monkeypatch):
    """Umgeleitete Ausgabe unter Windows kennt das Minuszeichen U+2212 nicht."""
    puffer = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(puffer, encoding="cp1252"))
    monkeypatch.setattr(cli, "briefing_zeile", lambda s: "Kurve −0,12")
    assert cli.main(["check"]) == 0
    sys.stdout.flush()
    assert "Kurve −0,12" in puffer.getvalue().decode("utf-8")


def test_cli_zitiert_die_datenquellen(tmp_path, ohne_netz, monkeypatch, capsys):
    """A.8: abgeleitete Basisraten erscheinen nur mit Zitat, ein Dateiname reicht nicht."""
    monkeypatch.setenv("FRED_API_KEY", "testwert")
    assert cli.main(["check", "--at", "2026-12-20T12:00:00-05:00"]) == 0

    zeilen = capsys.readouterr().out.splitlines()
    nach = zeilen[next(i for i, z in enumerate(zeilen) if z.startswith("Basisraten: ")) + 1]
    assert nach.startswith("Zitat: ")
    for teil in ("Shiller", "Irrational Exuberance", "Jordà", "Schularick", "Taylor", "2017",
                 "Macrofinancial History and the New Business Cycle Facts",
                 "NBER Macroeconomics Annual 31", "NBER Business Cycle"):
        assert teil in nach


def test_cli_ein_fred_fehler_laesst_die_anderen_reihen(tmp_path, ohne_netz, monkeypatch, capsys):
    monkeypatch.setenv("FRED_API_KEY", "testwert")
    heil = cli.fetch_alfred

    def nur_baa_kaputt(serie):
        if serie == "BAA10Y":
            raise FredError(f"FRED {serie}: HTTP 500")
        return heil(serie)

    monkeypatch.setattr(cli, "fetch_alfred", nur_baa_kaputt)
    assert cli.main(["check", "--at", "2026-12-20T12:00:00-05:00"]) == 0

    aus = capsys.readouterr().out
    assert "FRED BAA10Y: HTTP 500" in aus
    assert gespeichert(tmp_path)[0].werte["sahm"] == D("1.0")


def test_cli_zwischenspeicher_neben_der_datenbank(tmp_path, ohne_netz, monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "testwert")
    db = tmp_path / "anderswo" / "test.sqlite"
    assert cli.main(["--db", str(db), "check"]) == 0

    assert (db.parent / "regime_prices.sqlite").exists()
    assert (db.parent / "macro.sqlite").exists()
    assert not (tmp_path / "data").exists()


def test_jede_zugeordnete_klasse_hat_eine_basisrate():
    """Ein Tippfehler in `ZUORDNUNG` ließe die Basisrate still wegfallen."""
    zugeordnet = {k for klassen in ZUORDNUNG.values() for k in klassen}
    assert zugeordnet <= {r.klasse for r in lade_basisraten()}


def test_bars_aus_cache_nach_leerer_antwort(tmp_path, monkeypatch):
    """Eine leere Antwort lässt Balken und Abrufzeit stehen: Der Teilbalken bleibt draußen."""
    jetzt = [datetime(2026, 12, 18, 11, tzinfo=ET)]

    class Uhr(datetime):
        @classmethod
        def now(cls, tz=None):
            return jetzt[0].astimezone(tz)

    monkeypatch.setattr(daily_prices, "datetime", Uhr)
    antworten = [[balken(date(2026, 12, 17)), balken(date(2026, 12, 18))], []]
    with DailyPriceStore(tmp_path / "kurse.sqlite", lambda _: antworten.pop(0)) as store:
        store.ensure("IWM")
        jetzt[0] = datetime(2026, 12, 18, 17, tzinfo=ET)
        assert store.ensure("IWM", refresh_after=timedelta(hours=1))
        assert antworten == []  # zweimal abgerufen
        assert [b.day for b in store.bars("IWM")] == [date(2026, 12, 17), date(2026, 12, 18)]
        assert [b.day for b in bars_aus_cache(store)("IWM")] == [date(2026, 12, 17)]


def test_gekuerzte_yahoo_antwort_wird_gemeldet_und_rechnet_mit_dem_speicher(tmp_path, monkeypatch):
    """Ein gekürzter Verlauf darf den IWM-Trend nicht still auf None setzen."""
    from finance_ai.regime.check import AbrufError, check_im_lauf

    jetzt = [datetime(2026, 12, 18, 18, tzinfo=ET)]

    class Uhr(datetime):
        @classmethod
        def now(cls, tz=None):
            return jetzt[0].astimezone(tz)

    monkeypatch.setattr(daily_prices, "datetime", Uhr)
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    tage = [date(2026, 12, 18) - timedelta(days=i) for i in range(300, -1, -1)]
    antworten = {"IWM": [[balken(t) for t in tage], [balken(tage[-1])]],
                 "^VIX": [[balken(tage[-1])], [balken(tage[-1])]]}
    check = check_im_lauf(tmp_path, lambda t: antworten[t].pop(0), None,
                          preise_neu_nach=timedelta(hours=1))
    conn = storage.connect()
    at = datetime(2026, 12, 18, 18, tzinfo=ET)
    vorher = check(conn, at)
    jetzt[0] += timedelta(hours=2)

    with pytest.raises(AbrufError, match="Kurse IWM") as fehler:
        check(conn, at)

    assert vorher.werte["iwm_trend"] is not None
    assert fehler.value.snapshot.werte["iwm_trend"] == vorher.werte["iwm_trend"]
