"""Tests für die Regime-Klassifikation (Teil A, A.3 und A.4 des Plans).

Die Werte sind synthetisch, außer den drei CPI-Werten in `test_inflation_1990_10`.
"""

import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal as D
from zoneinfo import ZoneInfo

import pytest

from finance_ai.data.fred import MacroStore
from finance_ai.paper_trading.daily_prices import DailyBar
from finance_ai.regime.basisraten import ZUORDNUNG
from finance_ai.regime.indicators import Regime, compute_regime, format_de

ET = ZoneInfo("America/New_York")
AT = datetime(2026, 12, 20, 12, tzinfo=ET)


def monate(werte, ende=date(2026, 11, 1)):
    """Monatswerte bis `ende` als (Monatserster, Wert), ältester zuerst."""
    tage = [ende]
    for _ in werte[1:]:
        tage.append((tage[-1] - timedelta(days=1)).replace(day=1))
    return list(zip(reversed(tage), werte))


def tage(werte, ende=date(2026, 12, 18)):
    return [(ende - timedelta(days=len(werte) - 1 - i), w) for i, w in enumerate(werte)]


def cpi(jahr="0.02", vorjahr="0.02", ende=date(2026, 11, 1)):
    """CPI-Reihe mit den Punkten m-24, m-12 und m, aus denen die Jahresraten folgen."""
    alt = D("100")
    mitte = alt * (1 + D(vorjahr))
    punkte = monate(["."] * 25, ende)
    return [
        (punkte[0][0], alt), (punkte[12][0], mitte), (punkte[24][0], mitte * (1 + D(jahr)))
    ]


def speicher(tmp_path, sahm=None, inflation=None, baa=None, kurve=None):
    reihen = {}
    if sahm is not None:
        reihen["SAHMREALTIME"] = reihen["UNRATE"] = monate([sahm])
    if inflation is not None:
        reihen["CPIAUCNS"] = inflation
    if baa is not None:
        reihen["BAA10Y"] = tage(baa)
    if kurve is not None:
        reihen["T10Y3M"] = tage(kurve)

    def fetcher(serie):
        return json.dumps({"observations": [
            {
                "date": tag.isoformat(),
                # synthetisch veröffentlicht am 15. des Folgemonats
                "realtime_start": (tag.replace(day=1) + timedelta(days=45)).replace(day=15).isoformat(),
                "realtime_end": "9999-12-31",
                "value": str(wert),
            }
            for tag, wert in reihen.get(serie, [])
        ]})

    macro = MacroStore(tmp_path / "macro.sqlite", fetcher)
    for serie in reihen:
        macro.ensure(serie)
    return macro


def ruhig(**abweichungen):
    """Alle vier Größen vorhanden und unauffällig."""
    return {
        "sahm": "0.10", "inflation": cpi(), "baa": ["2.00"] * 64, "kurve": ["1.00"] * 20,
    } | abweichungen


def snapshot(tmp_path, bars=None, at=AT, **reihen):
    with speicher(tmp_path, **reihen) as macro:
        return compute_regime(at, bars, macro)


def balken(werte, ende):
    return [DailyBar(t, D(w), D(w), D(w), D("0")) for t, w in tage(werte, ende)]


def test_regime_werte_passen_zur_zuordnung():
    assert set(ZUORDNUNG) == {r.value for r in Regime} - {"unbekannt"}


@pytest.mark.parametrize(
    ("wert", "stellen", "text"),
    [("0.615", 2, "0,62"), ("-0.12", 2, "−0,12"), ("6.29", 1, "6,3"), ("-0.001", 2, "−0,00")],
)
def test_format_de(wert, stellen, text):
    assert format_de(D(wert), stellen) == text


def test_normal(tmp_path):
    result = snapshot(tmp_path, **ruhig())
    assert result.regime is Regime.NORMAL
    assert result.gruende == ()
    assert result.verstaerker_aktiv == 0
    assert result.werte["sahm"] == D("0.10")
    assert result.werte["kredit_63"] == 0
    assert result.werte["cpi_jahr"] == D("0.02")
    assert result.werte["kurve_20"] == 1
    assert result.werte["iwm_trend"] is None and result.werte["vix"] is None


def test_vorrang_rezession_vor_inflation(tmp_path):
    result = snapshot(tmp_path, **ruhig(sahm="0.62", inflation=cpi("0.063", "0.04")))
    assert result.regime is Regime.REZESSIONSRISIKO
    assert result.verstaerker_aktiv == 2
    assert result.gruende == ("Sahm 0,62 ≥ 0,50", "Inflation 6,3 % ≥ 5,0 %, steigend")


def test_inflation_braucht_steigend(tmp_path):
    result = snapshot(tmp_path, **ruhig(inflation=cpi("0.06", "0.07")))
    assert result.regime is Regime.NORMAL
    assert result.werte["cpi_jahr"] == D("0.06")
    assert result.gruende == ()


def test_inflation_1990_10(tmp_path):
    # Echte Erstveröffentlichungen laut ALFRED (Tag, Wert). Mehr Monate braucht
    # die Rechnung nicht: m, m-12 und m-24.
    echt = [
        ("1988-10-01", "120.2", "1988-11-22"),
        ("1989-10-01", "125.6", "1989-11-21"),
        ("1990-10-01", "133.5", "1990-11-16"),
    ]
    antwort = json.dumps({"observations": [
        {"date": t, "value": v, "realtime_start": s, "realtime_end": "9999-12-31"}
        for t, v, s in echt]})
    with MacroStore(tmp_path / "macro.sqlite", lambda _: antwort) as macro:
        macro.ensure("CPIAUCNS")
        result = compute_regime(datetime(1990, 11, 17, tzinfo=ET), None, macro)
        davor = compute_regime(datetime(1990, 11, 16, 23, tzinfo=ET), None, macro)
    assert result.regime is Regime.INFLATION
    assert result.gruende == ("Inflation 6,3 % ≥ 5,0 %, steigend",)
    # Am Veröffentlichungstag selbst gilt der Oktober noch nicht als bekannt.
    assert davor.regime is Regime.UNBEKANNT


def test_kurve_allein_ist_straffung(tmp_path):
    result = snapshot(tmp_path, **ruhig(kurve=["-0.12"] * 20))
    assert result.regime is Regime.STRAFFUNG
    assert result.gruende == ("Kurve 20 Tage −0,12 pp < 0",)
    assert result.verstaerker_aktiv == 0


def test_kurve_braucht_20_werte(tmp_path):
    result = snapshot(tmp_path, **ruhig(kurve=["-0.12"] * 19))
    assert result.werte["kurve_20"] is None
    assert result.regime is Regime.UNBEKANNT


@pytest.mark.parametrize(
    ("ende", "regime"), [("2.50", Regime.REZESSIONSRISIKO), ("2.49", Regime.NORMAL)]
)
def test_kreditsprung_synthetisch(tmp_path, ende, regime):
    result = snapshot(tmp_path, **ruhig(baa=["2.00"] * 63 + [ende]))
    assert result.regime is regime
    assert result.werte["kredit_63"] == D(ende) - D("2.00")
    if regime is Regime.REZESSIONSRISIKO:
        assert result.gruende == ("Baa-Spread +0,50 pp in 63 Tagen ≥ 0,50",)


def test_kredit_braucht_64_werte(tmp_path):
    result = snapshot(tmp_path, **ruhig(baa=["2.00"] * 62 + ["3.00"]))
    assert result.werte["kredit_63"] is None
    assert result.regime is Regime.UNBEKANNT


def test_fehlender_wert_unbekannt():
    result = compute_regime(AT, None, None)
    assert result.regime is Regime.UNBEKANNT
    assert result.basisraten == ()
    assert result.quellen == ()
    assert set(result.werte) == {"sahm", "kredit_63", "cpi_jahr", "kurve_20", "iwm_trend", "vix"}
    assert all(v is None for v in result.werte.values())


def test_fehlender_wert_aber_vorrang(tmp_path):
    result = snapshot(tmp_path, sahm="0.70")
    assert result.regime is Regime.REZESSIONSRISIKO
    assert result.verstaerker_aktiv == 1
    assert result.quellen == ("FRED SAHMREALTIME bis 2026-11-01",)


@pytest.mark.parametrize(("alter", "bekannt"), [(100, True), (101, False)])
def test_veraltet_gilt_als_fehlend(tmp_path, alter, bekannt):
    monat = date(2026, 9, 1)
    at = datetime.combine(monat + timedelta(days=alter), time(12), tzinfo=ET)
    result = snapshot(tmp_path, at=at, inflation=cpi("0.063", "0.04", ende=monat))
    assert (result.werte["cpi_jahr"] is not None) is bekannt
    assert (result.regime is Regime.INFLATION) is bekannt


@pytest.mark.parametrize(("alter", "bekannt"), [(10, True), (11, False)])
def test_veraltete_tagesreihe(tmp_path, alter, bekannt):
    at = datetime.combine(date(2026, 12, 18) + timedelta(days=alter), time(12), tzinfo=ET)
    result = snapshot(tmp_path, at=at, **ruhig())
    assert (result.werte["kurve_20"] is not None) is bekannt
    assert (result.werte["kredit_63"] is not None) is bekannt


@pytest.mark.parametrize("fehlt", [0, 1])
def test_cpi_ohne_vorjahresmonat_fehlt(tmp_path, fehlt):
    reihe = cpi("0.063", "0.04")
    del reihe[fehlt]  # m-24 bzw. m-12
    result = snapshot(tmp_path, **ruhig(inflation=reihe))
    assert result.werte["cpi_jahr"] is None
    assert result.regime is Regime.UNBEKANNT


def test_schluss_erst_ab_1600(tmp_path):
    heute = AT.date()
    reihen = {
        "IWM": balken(["100"] * 200 + ["110"], heute),
        "^VIX": balken(["15"] * 200 + ["40"], heute),
    }
    vorher = compute_regime(datetime.combine(heute, time(9, 30), tzinfo=ET), reihen.get, None)
    nachher = compute_regime(datetime.combine(heute, time(16), tzinfo=ET), reihen.get, None)
    assert vorher.werte["iwm_trend"] == 0 and vorher.werte["vix"] == 15
    assert nachher.werte["iwm_trend"] == D("110") / D("100.05") - 1
    # ^VIX schließt erst um 16:15 ET (Nachtrag A.11).
    assert nachher.werte["vix"] == 15
    assert nachher.quellen == ("Yahoo IWM bis 2026-12-20", "Yahoo ^VIX bis 2026-12-19")


def test_spaetere_dividende_aendert_iwm_trend_nicht():
    """Rückblick mit heute geladenen Kursen: kein Look-ahead über `adj_close`.

    Yahoo bereinigt `adj_close` multiplikativ (CRSP). Eine Dividende nach `at`
    multipliziert alle Balken bis `at` mit demselben Faktor. Der kürzt sich aus
    Schluss / Mittel heraus.
    """
    heute = AT.date()
    werte = [str(100 + i) for i in range(201)]
    damals = balken(werte, heute)
    faktor = D("0.9873")  # z. B. Ausschüttung von 1,27 % nach `at`
    spaeter = [DailyBar(b.day, b.open, b.close, b.adj_close * faktor, b.split) for b in damals]
    spaeter += [DailyBar(heute + timedelta(days=i), D("400"), D("400"), D("400"), D("0")) for i in (3, 4)]

    vorher = compute_regime(AT, {"IWM": damals, "^VIX": []}.get, None).werte["iwm_trend"]
    nachher = compute_regime(AT, {"IWM": spaeter, "^VIX": []}.get, None).werte["iwm_trend"]
    assert vorher is not None
    assert abs(nachher - vorher) < D("1e-20")


def test_vix_schluss_erst_ab_1615(tmp_path):
    heute = AT.date()
    reihen = {"IWM": balken(["100"], heute), "^VIX": balken(["15", "40"], heute)}
    kurz_davor = compute_regime(datetime.combine(heute, time(16, 14), tzinfo=ET), reihen.get, None)
    danach = compute_regime(datetime.combine(heute, time(16, 15), tzinfo=ET), reihen.get, None)
    assert kurz_davor.werte["vix"] == 15
    assert danach.werte["vix"] == 40


def test_kontext_braucht_200_frische_tage():
    reihen = {
        "IWM": balken(["100"] * 199, AT.date() - timedelta(days=1)),
        "^VIX": balken(["15"], AT.date() - timedelta(days=11)),
    }
    result = compute_regime(AT, reihen.get, None)
    assert result.werte["iwm_trend"] is None and result.werte["vix"] is None


def test_kontext_klassifiziert_nicht(tmp_path):
    gestern = AT.date() - timedelta(days=1)
    reihen = {
        "IWM": balken(["100"] * 199 + ["60"], gestern),
        "^VIX": balken(["80"], gestern),
    }
    result = snapshot(tmp_path, bars=reihen.get, **ruhig())
    assert result.werte["iwm_trend"] < D("-0.39")
    assert result.werte["vix"] == 80
    assert result.regime is Regime.NORMAL


@pytest.mark.parametrize(
    ("abweichung", "klassen"),
    [
        ({"sahm": "0.60"}, ("baer_mit_rezession", "baer_mit_bankenkrise")),
        ({"inflation": cpi("0.063", "0.04")}, ("inflation_5_steigend",)),
        ({"kurve": ["-0.10"] * 20}, ("baer_ohne_rezession",)),
        ({}, ("baer_ohne_rezession",)),
    ],
)
def test_basisraten_nach_zuordnung(tmp_path, abweichung, klassen):
    result = snapshot(tmp_path, **ruhig(**abweichung))
    assert tuple(r.klasse for r in result.basisraten) == klassen


def test_bankenkrise_nicht_messbar(tmp_path):
    assert snapshot(tmp_path, **ruhig(sahm="0.60")).verstaerker_messbar == 2


def test_at_braucht_zeitzone():
    with pytest.raises(ValueError):
        compute_regime(datetime(2026, 12, 20), None, None)
