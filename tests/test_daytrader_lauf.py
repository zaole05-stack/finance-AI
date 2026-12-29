"""Signalquelle, eine Runde und die Schleife im Schattenmodus."""

import itertools
import sqlite3
from datetime import time, timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest
from daytrader_welt import T0, sichtung

from finance_ai.broker.alpaca import Kurs
from finance_ai.broker.api import AbfrageLimit, BrokerError
from finance_ai.broker.fake import FakeBroker
from finance_ai.core.models import Side
from finance_ai.daytrader import buch
from finance_ai.daytrader.lauf import lauf, runde
from finance_ai.daytrader.paper import PaperHandel, papertrades
from finance_ai.latency import sightings


def latenz(tmp_path, *sichtungen) -> Path:
    pfad = tmp_path / "latency.sqlite"
    conn = sightings.connect(pfad)
    for s in sichtungen:
        sightings.save_sighting(conn, s)
    conn.close()
    return pfad


class Merker:
    """Handel, der nur festhält, was die Runde von ihm will."""

    def __init__(self):
        self.gekauft = []
        self.abgesagt = []
        self.schritte = []

    def vorbereiten(self, now):
        return False

    def kaufen(self, s, now):
        self.gekauft.append(s.ticker)

    def absagen(self, s, now, grund):
        self.abgesagt.append((s.ticker, grund))

    def schritt(self, now):
        self.schritte.append(now)


def laufen(conn, latenz_db, bis):
    sekunden = itertools.count()
    lauf(conn, latenz_db, modus="schatten", handel=None,
         clock=lambda: T0 + timedelta(seconds=next(sekunden)),
         sleep=lambda _: None, bis=bis, probe=True)


def test_runde_entscheidet_jede_sichtung_einmal(tmp_path):
    pfad = latenz(tmp_path, sichtung(),
                  sichtung(accession="0001-27-000002", ticker="XYZ", passes_rules=False))
    conn = buch.connect()
    assert runde(conn, pfad, T0 + timedelta(seconds=5)) is True
    assert runde(conn, pfad, T0 + timedelta(seconds=6)) is True
    assert [t.ticker for t in buch.schattentrades(conn)] == ["ABC"]
    assert len(buch.bekannt(conn)) == 2


def test_elfter_kauf_faellt_unter_das_tageslimit(tmp_path):
    pfad = latenz(tmp_path, *[sichtung(accession=f"0001-27-{i:06d}", ticker=f"T{'ABCDEFGHIJK'[i]}")
                              for i in range(11)])
    conn = buch.connect()
    runde(conn, pfad, T0 + timedelta(seconds=5))
    assert len(buch.schattentrades(conn)) == 10


def test_neustart_entscheidet_nichts_doppelt(tmp_path):
    pfad = latenz(tmp_path, sichtung())
    db = tmp_path / "daytrader.sqlite"
    runde(buch.connect(db), pfad, T0 + timedelta(seconds=5))
    conn = buch.connect(db)
    runde(conn, pfad, T0 + timedelta(seconds=9))
    assert len(buch.schattentrades(conn)) == 1


def test_sichtungen_vor_mitternacht_new_york_bleiben_aussen_vor(tmp_path):
    mitternacht = T0 - timedelta(hours=10)  # 00:00 in New York
    pfad = latenz(tmp_path,
                  sichtung(seen_at=mitternacht - timedelta(seconds=1)),
                  sichtung(accession="0001-27-000002", seen_at=mitternacht))
    conn = buch.connect()
    runde(conn, pfad, T0)
    assert buch.bekannt(conn) == {"0001-27-000002"}


def test_handel_bekommt_nur_kaeufe_und_jede_runde_einen_schritt(tmp_path):
    pfad = latenz(tmp_path, sichtung(),
                  sichtung(accession="0001-27-000002", ticker="XYZ", passes_rules=False))
    conn = buch.connect()
    handel = Merker()
    runde(conn, pfad, T0 + timedelta(seconds=5), handel)
    runde(conn, pfad, T0 + timedelta(seconds=6), handel)
    assert handel.gekauft == ["ABC"]
    assert handel.schritte == [T0 + timedelta(seconds=5), T0 + timedelta(seconds=6)]


def test_ein_langsamer_kauf_nimmt_nur_dem_paper_konto_den_naechsten_trade(tmp_path):
    """Das Schattenbuch ist in beiden Betriebsarten gleich, eine alte Order geht nicht hinaus."""
    pfad = latenz(tmp_path, sichtung(), sichtung(accession="0001-27-000002", ticker="XYZ"))
    conn = buch.connect()
    zeit = [T0 + timedelta(seconds=5)]

    class Langsam(Merker):
        def kaufen(self, s, now):
            super().kaufen(s, now)
            zeit[0] += timedelta(seconds=40)

    handel = Langsam()
    runde(conn, pfad, zeit[0], handel, clock=lambda: zeit[0])
    assert [t.ticker for t in buch.schattentrades(conn)] == ["ABC", "XYZ"]
    assert {t.entschieden_at for t in buch.schattentrades(conn)} == {T0 + timedelta(seconds=5)}
    assert handel.gekauft == ["ABC"]
    assert handel.abgesagt == [("XYZ", "nicht_frisch")]
    assert handel.schritte == [T0 + timedelta(seconds=45)]


def test_eine_sichtung_waehrend_der_kaeufe_wird_zwischen_ihnen_entschieden(tmp_path):
    """Zwei Käufe zu je 20 s: Nach der Runde wäre die neue Sichtung schon zu alt."""
    pfad = latenz(tmp_path, sichtung(), sichtung(accession="0001-27-000002", ticker="XYZ"))
    conn = buch.connect()
    zeit = [T0 + timedelta(seconds=1)]

    class Langsam(Merker):
        def kaufen(self, s, now):
            super().kaufen(s, now)
            if s.ticker == "ABC":
                quelle = sightings.connect(pfad)
                sightings.save_sighting(quelle, sichtung(
                    accession="0001-27-000003", ticker="NEU", seen_at=zeit[0]))
                quelle.close()
            zeit[0] += timedelta(seconds=20)

    handel = Langsam()
    runde(conn, pfad, zeit[0], handel, clock=lambda: zeit[0])
    assert [t.ticker for t in buch.schattentrades(conn)] == ["ABC", "XYZ", "NEU"]


def test_neue_meldungen_schieben_den_schritt_nicht_auf(tmp_path):
    """Während jedes Kaufs trifft eine weitere Meldung ein. Fällige Verkäufe gehen vor."""
    pfad = latenz(tmp_path, sichtung(ticker="TA"))
    zeit = [T0 + timedelta(seconds=1)]
    ablauf = []

    class Langsam(Merker):
        def kaufen(self, s, now):
            ablauf.append(s.ticker)
            if s.ticker != "TC":
                quelle = sightings.connect(pfad)
                sightings.save_sighting(quelle, sichtung(
                    accession=f"0001-27-00001{len(ablauf)}", seen_at=zeit[0],
                    ticker={"TA": "TB", "TB": "TC"}[s.ticker]))
                quelle.close()
            zeit[0] += timedelta(seconds=15)

        def schritt(self, now):
            ablauf.append("schritt")

    runde(buch.connect(), pfad, zeit[0], Langsam(), clock=lambda: zeit[0])
    assert ablauf == ["TA", "schritt", "TB", "schritt", "TC", "schritt"]


def melden(pfad, nummer, ticker, seen_at):
    quelle = sightings.connect(pfad)
    sightings.save_sighting(quelle, sichtung(
        accession=f"0001-27-{nummer:06d}", ticker=ticker, seen_at=seen_at,
        accepted_at=seen_at - timedelta(seconds=60)))
    quelle.close()


@pytest.mark.parametrize("vorab", [False, True])
def test_eine_sichtung_waehrend_des_schritts_wird_vor_dem_naechsten_kauf_entschieden(
        tmp_path, vorab):
    """Schritt 20 s, Kauf 15 s: Nach dem Kauf wäre die Sichtung schon zu alt.

    `vorab`: Es ist der Schritt, den der Handel vor einem Kauf verlangt.
    """
    pfad = latenz(tmp_path, sichtung(ticker="TA"))
    conn = buch.connect()
    zeit = [T0 + timedelta(seconds=1)]

    class Langsam(Merker):
        def vorbereiten(self, now):
            if not vorab or self.gekauft:
                return False
            self.schritt(now)
            return True

        def kaufen(self, s, now):
            super().kaufen(s, now)
            if s.ticker == "TA" and not vorab:
                melden(pfad, 2, "TB", zeit[0])
            zeit[0] += timedelta(seconds=1 if s.ticker == "TA" and not vorab else 15)

        def schritt(self, now):
            if not self.schritte:
                melden(pfad, 3, "TC", zeit[0])
                zeit[0] += timedelta(seconds=20)
            super().schritt(now)

    runde(conn, pfad, zeit[0], Langsam(), clock=lambda: zeit[0])
    assert [t.ticker for t in buch.schattentrades(conn)] == (
        ["TA", "TC"] if vorab else ["TA", "TB", "TC"])


class Verlustwelt:
    """TA ist gekauft und zum Verkauf gesendet, die Ausführung steht noch aus."""

    def __init__(self, tmp_path):
        self.pfad = latenz(tmp_path)
        self.conn = buch.connect()
        self.broker = FakeBroker(D("5000"), {"TA": D("20"), "TB": D("20")})
        self.broker.letzter_kurs = lambda ticker: Kurs(self.broker.prices[ticker], self.zeit)
        self.zeit = T0
        self.handel = self.neuer_handel()
        self.handel.kaufen(sichtung(ticker="TA"), T0)
        self.handel.schritt(T0)
        self.zeit = T0 + timedelta(minutes=30)
        self.broker.hold_next()
        self.handel.schritt(self.zeit)
        assert len(self.handel.journal.running()) == 1

    def neuer_handel(self):
        return PaperHandel(self.conn, self.broker, self.broker)

    def verkauf_mit_verlust(self):
        self.broker.prices["TA"] = D("15")  # 25 Stück, 125 USD Verlust
        self.broker.fill_rest(self.handel.journal.running()[0].client_order_id)

    def kauf_in_tb(self, handel):
        """Der Grund gegen den Kauf, None nach einer Order."""
        melden(self.pfad, 2, "TB", self.zeit)
        runde(self.conn, self.pfad, self.zeit, handel, clock=lambda: self.zeit)
        assert Side.BUY not in [e.side for e in handel.journal.running()]
        return {t.ticker: t.ohne_order for t in papertrades(self.conn)}["TB"]


def test_nach_einem_neustart_zaehlt_der_verlust_vor_dem_ersten_kauf(tmp_path):
    welt = Verlustwelt(tmp_path)
    welt.verkauf_mit_verlust()
    welt.zeit += timedelta(seconds=10)
    assert welt.kauf_in_tb(welt.neuer_handel()) == "tagesverlust"


def nach_429_und_pause(welt, monkeypatch, guthaben):
    """Ein Schritt endet mit 429, die Pause ist vorbei, der Verkauf inzwischen ausgeführt."""

    def begrenzt(*_, **__):
        raise AbfrageLimit("Alpaca 429: too many requests")

    welt.handel._bremse._guthaben = guthaben + 1
    welt.zeit += timedelta(seconds=1)
    with monkeypatch.context() as m:
        m.setattr(welt.handel._bremse, "frei", lambda now: True)
        m.setattr(welt.broker, "order_status", begrenzt)
        welt.handel.schritt(welt.zeit)
    welt.handel._bremse.weiter(welt.zeit)  # die Pause beginnt
    welt.verkauf_mit_verlust()
    welt.zeit += timedelta(seconds=21)


def test_nach_einem_429_zaehlt_der_verlust_vor_dem_ersten_kauf(tmp_path, monkeypatch):
    welt = Verlustwelt(tmp_path)
    nach_429_und_pause(welt, monkeypatch, guthaben=0)
    assert welt.kauf_in_tb(welt.handel) == "tagesverlust"


def test_bei_verbrauchtem_guthaben_entfaellt_der_kauf_ohne_abfrage(tmp_path, monkeypatch):
    """Ein Schritt mit vielen Orders löste sonst gleich das nächste 429 aus."""
    welt = Verlustwelt(tmp_path)
    nach_429_und_pause(welt, monkeypatch, guthaben=-60)
    abfragen = []
    rufen = welt.handel._bremse.rufen
    monkeypatch.setattr(
        welt.handel._bremse, "rufen", lambda n, *a, **k: (abfragen.append(n), rufen(n, *a, **k))[1])
    assert welt.kauf_in_tb(welt.handel) == "broker_nicht_erreichbar"
    assert abfragen == []


def test_ohne_beantwortete_orderabfrage_geht_kein_kauf_hinaus(tmp_path, monkeypatch):
    """Das Journal fängt den Fehler ab, der Schritt endet trotzdem ohne Ausnahme."""
    welt = Verlustwelt(tmp_path)
    welt.verkauf_mit_verlust()
    welt.zeit += timedelta(seconds=10)
    handel = welt.neuer_handel()

    def zeitueberschreitung(*_, **__):
        raise BrokerError("Alpaca nicht erreichbar: timed out")

    with monkeypatch.context() as m:
        m.setattr(welt.broker, "order_status", zeitueberschreitung)
        assert welt.kauf_in_tb(handel) == "broker_nicht_erreichbar"
    # Der nächste Kauf holt den Schritt nach und kennt den Verlust.
    assert handel.vorbereiten(welt.zeit) is True
    spaeter = sichtung(accession="0001-27-000009", ticker="TB")
    assert handel.kaufen(spaeter, welt.zeit) == "tagesverlust"


def test_eine_offene_aber_beantwortete_order_haelt_den_kauf_nicht_auf(tmp_path):
    welt = Verlustwelt(tmp_path)
    handel = welt.neuer_handel()
    assert handel.vorbereiten(welt.zeit) is True
    assert len(handel.journal.running()) == 1
    kauf = sichtung(accession="0001-27-000009", ticker="TB")
    assert handel.kaufen(kauf, welt.zeit) is None


def test_vor_einem_kauf_im_laufenden_betrieb_kommt_kein_eigener_schritt(tmp_path):
    welt = Verlustwelt(tmp_path)
    assert welt.handel.vorbereiten(welt.zeit) is False


def test_ein_gescheiterter_erster_schritt_wird_vor_dem_naechsten_kauf_wiederholt(
        tmp_path, monkeypatch):
    welt = Verlustwelt(tmp_path)
    handel = welt.neuer_handel()

    def gestoert():
        raise BrokerError("Alpaca 503: gestört")

    with monkeypatch.context() as m:
        m.setattr(welt.broker, "positions", gestoert)
        assert handel.vorbereiten(welt.zeit) is True
    assert handel.vorbereiten(welt.zeit) is True
    assert handel.vorbereiten(welt.zeit) is False


class Absturzwelt:
    """Drei Käufe in einer Runde. Beim ersten endet der Prozess vor der Zeile in `dt_paper`."""

    TICKER = ["TA", "TB", "TC"]

    def __init__(self, tmp_path, modus="paper"):
        self.pfad = latenz(tmp_path, *[
            sichtung(accession=f"0001-27-{i:06d}", ticker=t) for i, t in enumerate(self.TICKER)])
        self.db = tmp_path / "daytrader.sqlite"
        self.broker = FakeBroker(D("5000"), dict.fromkeys(self.TICKER, D("20")))
        self.zeit = T0 + timedelta(seconds=1)
        if modus == "schatten":
            self.starten(modus)
        else:
            self.broker.letzter_kurs = self._abbruch
            with pytest.raises(KeyboardInterrupt):
                self.starten(modus)
        self.broker.letzter_kurs = lambda ticker: Kurs(self.broker.prices[ticker], self.zeit)

    def _abbruch(self, ticker):
        raise KeyboardInterrupt

    def starten(self, modus="paper", *, schlafen=None, quelle=None):
        """Läuft bis zum ersten Schlafen, mit `schlafen` bis dieses False liefert."""
        class Ende(Exception):
            pass

        def sleep(_):
            if schlafen is None or not schlafen():
                raise Ende

        conn = buch.connect(self.db)
        try:
            lauf(conn, quelle or self.pfad, modus=modus, clock=lambda: self.zeit, sleep=sleep,
                 handel=PaperHandel(conn, self.broker, self.broker) if modus == "paper" else None,
                 bis=None, probe=True)
        except Ende:
            pass
        finally:
            conn.close()

    def trades(self):
        conn = buch.connect(self.db)
        try:
            return {t.ticker: t.ohne_order for t in papertrades(conn)}
        finally:
            conn.close()


def test_ein_neustart_holt_die_wartenden_kaeufe_nach(tmp_path):
    welt = Absturzwelt(tmp_path)
    assert welt.trades() == {}
    welt.zeit += timedelta(seconds=5)
    welt.starten()
    assert sorted(welt.broker.positions()) == welt.TICKER
    welt.starten()
    assert len(welt.broker.received) == 3


@pytest.mark.parametrize("pause", [timedelta(minutes=5), timedelta(days=1)])
def test_nach_einem_spaeten_neustart_steht_der_grund_im_buch(tmp_path, pause):
    welt = Absturzwelt(tmp_path)
    welt.zeit += pause
    welt.starten()
    assert welt.trades() == dict.fromkeys(welt.TICKER, "nicht_frisch")
    assert welt.broker.received == []


def test_ein_tag_im_schattenmodus_wird_nicht_nachgekauft(tmp_path):
    welt = Absturzwelt(tmp_path, "schatten")
    welt.zeit += timedelta(seconds=5)
    welt.starten()
    assert welt.trades() == {} and welt.broker.received == []


def test_das_nachholen_wartet_auf_eine_lesbare_quelle(tmp_path):
    welt = Absturzwelt(tmp_path)
    weg = welt.pfad.with_suffix(".weg")
    welt.pfad.rename(weg)

    def schlafen():
        if weg.exists():
            weg.rename(welt.pfad)
            return True
        return False

    welt.starten(schlafen=schlafen)
    assert sorted(welt.broker.positions()) == welt.TICKER


def test_die_schleife_gibt_ihre_uhr_weiter(tmp_path):
    pfad = latenz(tmp_path, sichtung(), sichtung(accession="0001-27-000002", ticker="XYZ"))
    zeit = [T0 + timedelta(seconds=5)]

    class Langsam(Merker):
        def kaufen(self, s, now):
            super().kaufen(s, now)
            zeit[0] += timedelta(seconds=40)

    def schlafen(_):
        zeit[0] += timedelta(hours=8)

    handel = Langsam()
    lauf(buch.connect(), pfad, modus="paper", handel=handel, clock=lambda: zeit[0],
         sleep=schlafen, bis=time(16, 5), probe=True)
    assert handel.gekauft == ["ABC"]


def test_handel_bekommt_seinen_schritt_auch_ohne_quelle(tmp_path):
    handel = Merker()
    assert runde(buch.connect(), tmp_path / "fehlt.sqlite", T0, handel) is False
    assert handel.schritte == [T0]


def test_fehlende_quelle_bricht_nicht_ab_und_legt_nichts_an(tmp_path):
    pfad = tmp_path / "gibt-es-nicht.sqlite"
    assert runde(buch.connect(), pfad, T0) is False
    assert not pfad.exists()


def test_gesperrte_quelle_bricht_nicht_ab(tmp_path):
    pfad = latenz(tmp_path, sichtung())
    schreiber = sqlite3.connect(pfad)
    schreiber.execute("BEGIN EXCLUSIVE")
    try:
        assert runde(buch.connect(), pfad, T0) is False
    finally:
        schreiber.close()


def test_quelle_bleibt_unveraendert(tmp_path):
    pfad = latenz(tmp_path, sichtung())
    vorher = pfad.read_bytes()
    runde(buch.connect(), pfad, T0 + timedelta(seconds=5))
    assert pfad.read_bytes() == vorher


def test_sonderzeichen_im_pfad_hebeln_nur_lesen_nicht_aus(tmp_path):
    ordner = tmp_path / "a#b"  # unmaskiert beginnt am # der Fragmentteil der URI
    ordner.mkdir()
    pfad = latenz(ordner, sichtung())
    vorher = pfad.read_bytes()
    conn = buch.connect()
    assert runde(conn, pfad, T0 + timedelta(seconds=5)) is True
    assert buch.bekannt(conn) == {sichtung().accession}
    assert pfad.read_bytes() == vorher
    assert runde(conn, ordner / "fehlt.sqlite", T0) is False
    assert sorted(tmp_path.rglob("*")) == [ordner, pfad]


def test_lauf_meldet_lange_unlesbare_quelle(tmp_path):
    conn = buch.connect()
    laufen(conn, tmp_path / "fehlt.sqlite", time(10, 2))
    assert "Signalquelle nicht lesbar" in buch.tage(conn)[0].stoerungen


def test_lauf_merkt_den_tag_und_schweigt_bei_kurzem_ausfall(tmp_path):
    conn = buch.connect()
    laufen(conn, tmp_path / "fehlt.sqlite", time(10, 1))  # höchstens 59 s ohne Quelle
    assert buch.tage(conn) == [buch.Tag(T0.date(), "schatten", ())]
