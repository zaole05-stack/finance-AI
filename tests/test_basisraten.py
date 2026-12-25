from decimal import Decimal
from pathlib import Path

import pytest

from finance_ai.regime.basisraten import (
    BASISRATEN_PFAD,
    ZUORDNUNG,
    Belastbarkeit,
    Messung,
    lade_basisraten,
)

FIXTURE = Path(__file__).parent / "fixtures" / "regime" / "basisraten.csv"
KOPF = (
    "klasse,n_episoden,tiefe_median,erholung_median_monate,rendite_1j,rendite_10j,"
    "messung,belastbarkeit,zeitraum,quelle\n"
)


def _csv(tmp_path, n_episoden, belastbarkeit):
    pfad = tmp_path / "basisraten.csv"
    zeile = f"test_klasse,{n_episoden},–,,,,monat_rtr,{belastbarkeit},1871–2026,q\n"
    pfad.write_text(KOPF + zeile, encoding="utf-8")
    return pfad


def test_werte_wie_praeregistriert():
    r = {b.klasse: b for b in lade_basisraten(FIXTURE)}
    assert (r["baer_mit_rezession"].n_episoden, r["baer_ohne_rezession"].n_episoden) == (14, 7)
    assert r["baer_mit_rezession"].tiefe_median == Decimal("-0.327")
    assert r["baer_ohne_rezession"].tiefe_median == Decimal("-0.267")
    assert r["baer_mit_rezession"].erholung_median_monate == Decimal("49.5")
    assert r["baer_ohne_rezession"].erholung_median_monate == Decimal("28")
    bank = r["baer_mit_bankenkrise"]
    assert (bank.n_episoden, bank.tiefe_median, bank.erholung_median_monate) == (
        4,
        Decimal("-0.433"),
        Decimal("51.5"),
    )
    assert bank.belastbarkeit is Belastbarkeit.ANEKDOTISCH
    assert bank.rendite_1j is None and bank.rendite_10j is None
    inflation = r["inflation_5_steigend"]
    assert inflation.n_episoden == 11
    assert inflation.tiefe_median is None and inflation.erholung_median_monate is None
    assert inflation.rendite_1j == Decimal("-0.008")
    assert inflation.rendite_10j == Decimal("0.093")
    assert {b.messung for b in r.values()} == {Messung.MONAT_RTR}


def test_belastbarkeitsregel(tmp_path):
    for n, stufe in [(4, "robust"), (4, "mittel"), (5, "robust"), (7, "robust"), (9, "robust")]:
        with pytest.raises(ValueError, match="test_klasse"):
            lade_basisraten(_csv(tmp_path, n, stufe))
    for n, stufe in [(4, "anekdotisch"), (5, "mittel"), (9, "anekdotisch"), (10, "robust")]:
        (rate,) = lade_basisraten(_csv(tmp_path, n, stufe))
        assert rate.belastbarkeit == stufe
        assert rate.tiefe_median is None


def test_jede_zeile_hat_quelle_und_zeitraum():
    raten = lade_basisraten()
    assert len(raten) == 4
    for b in raten:
        assert b.quelle.strip() and b.zeitraum.strip(), b.klasse


def test_paketkopie_gleich_fixture():
    assert BASISRATEN_PFAD.read_bytes() == FIXTURE.read_bytes()


def test_zuordnung_deckt_alle_regime_ausser_unbekannt():
    assert dict(ZUORDNUNG) == {
        "rezessionsrisiko": ("baer_mit_rezession", "baer_mit_bankenkrise"),
        "inflation": ("inflation_5_steigend",),
        "straffung": ("baer_ohne_rezession",),
        "normal": ("baer_ohne_rezession",),
    }
    bekannt = {b.klasse for b in lade_basisraten(FIXTURE)}
    for klassen in ZUORDNUNG.values():
        assert set(klassen) <= bekannt
