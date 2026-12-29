"""Signalquelle, eine Runde und die Schleife im Schattenmodus."""

import itertools
import sqlite3
from datetime import time, timedelta
from pathlib import Path

from daytrader_welt import T0, sichtung

from finance_ai.daytrader import buch
from finance_ai.daytrader.lauf import lauf, runde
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
