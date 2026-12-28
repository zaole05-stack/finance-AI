from datetime import date, timedelta

import pytest

from daytrader_welt import T0, sichtung
from finance_ai.boersenzeiten import ist_handelstag
from finance_ai.daytrader import buch
from finance_ai.daytrader.urteil import (
    Gesperrt,
    Periode,
    Urteil,
    bericht,
    handelstag_nach,
    periode,
    periode_starten,
    urteilen,
)

START = date(2027, 1, 6)
ENDE = date(2027, 2, 3)
DANACH = date(2027, 2, 4)
HANDELSTAGE = [
    t for t in (START + timedelta(days=i) for i in range((ENDE - START).days + 1))
    if ist_handelstag(t)
]


@pytest.fixture
def conn():
    conn = buch.connect()
    yield conn
    conn.close()


def tage(n_tage: int, je_tag: int, wert: float) -> dict[date, list[float]]:
    return {date(2027, 1, 6) + timedelta(days=i): [wert] * je_tag for i in range(n_tage)}


def trades_anlegen(conn, je_tag=5, ertrag="0.02", etf="0.005", tage_liste=HANDELSTAGE):
    """Bewertete Schattentrades an jedem Tag der Liste."""
    for tag in tage_liste:
        now = T0 + (tag - START)
        for i in range(je_tag):
            accession = f"{tag}-{i}"
            buch.entscheidung_speichern(conn, sichtung(accession=accession), now, None)
            with conn:
                conn.execute(
                    "UPDATE dt_schatten SET ertrag = ?, etf_ertrag = ?, stand = 'bewertet'"
                    " WHERE accession = ?",
                    (ertrag, etf, accession),
                )


def laeufe_anlegen(conn, modus, tage_liste=HANDELSTAGE):
    for tag in tage_liste:
        buch.tag_merken(conn, tag, modus)


def paper_anlegen(
    conn, erloes, tage_liste=HANDELSTAGE, *, name="p", gekauft=True, verkauft=True, ohne_order=None
):
    """Papertrades über 500 USD in `dt_paper`, Spalten wie im Plan."""
    with conn:
        for tag in tage_liste:
            zeit = (T0 + (tag - START)).isoformat()
            conn.execute(
                "INSERT INTO dt_paper (accession, ticker, tag, kosten, gekauft_at, erloes,"
                " verkauft_at, ohne_order) VALUES (?, 'ABC', ?, ?, ?, ?, ?, ?)",
                (
                    f"{name}-{tag}",
                    tag.isoformat(),
                    "500" if gekauft else "0",
                    zeit if gekauft else None,
                    erloes,
                    zeit if verkauft else None,
                    ohne_order,
                ),
            )


def test_enddatum_ueberspringt_wochenenden_und_feiertag():
    assert handelstag_nach(date(2027, 1, 6), 20) == date(2027, 2, 3)  # 18.01. ist Feiertag


def test_kalenderende_bricht_ab():
    with pytest.raises(ValueError):
        handelstag_nach(date(2028, 12, 18), 20)  # Montag, der Kalender endet am 31.12.2028


def test_kein_start_vor_dem_6_januar_und_nur_eine_periode(conn):
    with pytest.raises(ValueError):
        periode_starten(conn, date(2027, 1, 5))
    assert periode_starten(conn, date(2027, 1, 6)).ende == date(2027, 2, 3)
    with pytest.raises(ValueError):
        periode_starten(conn, date(2027, 1, 7))


def test_gemerkter_samstag_zaehlt_nicht_und_startet_nichts(conn):
    samstag = date(2027, 1, 9)
    buch.tag_merken(conn, samstag, "schatten")
    with pytest.raises(ValueError):
        periode_starten(conn, samstag)
    assert periode(conn) is None
    assert periode_starten(conn, START).ende == ENDE
    trades_anlegen(conn)
    laeufe_anlegen(conn, "paper")
    paper_anlegen(conn, "510")
    text = bericht(conn, DANACH)
    assert "Gelaufen an 20 von 20 Handelstagen" in text
    assert "Paper-Ertrag (zählt für das Urteil)" in text


@pytest.mark.parametrize("schatten, paper, erwartet", [
    (tage(20, 5, 0.02), None, Urteil.WEITER),
    (tage(20, 5, -0.02), None, Urteil.VERWORFEN),
    (tage(11, 9, 0.02), None, Urteil.OFFEN),           # 99 Trades
    (tage(20, 5, 0.02), tage(20, 5, -0.01), Urteil.OFFEN),
    (tage(20, 5, 0.02), tage(20, 5, 0.01), Urteil.WEITER),
    (tage(20, 5, -0.02), tage(20, 5, 0.01), Urteil.VERWORFEN),
    ({}, None, Urteil.OFFEN),
    (tage(20, 5, 0.02), {}, Urteil.OFFEN),             # Paper-Modus ohne Verkauf
])
def test_urteil(schatten, paper, erwartet):
    assert urteilen(schatten, paper) is erwartet


def test_gemischte_tage_bleiben_offen():
    gemischt = tage(10, 5, 0.05) | {d + timedelta(days=30): [-0.05] * 5 for d in tage(10, 5, 0)}
    assert urteilen(gemischt) is Urteil.OFFEN


def test_bericht_ist_bis_zum_enddatum_gesperrt(conn):
    periode_starten(conn, date(2027, 1, 6))
    with pytest.raises(Gesperrt):
        bericht(conn, date(2027, 2, 3))


def test_ohne_periode_gibt_es_keinen_bericht(conn):
    with pytest.raises(Gesperrt):
        bericht(conn, DANACH)


def test_offener_trade_sperrt_den_bericht(conn):
    periode_starten(conn, date(2027, 1, 6))
    buch.entscheidung_speichern(conn, sichtung(), T0, None)
    with pytest.raises(Gesperrt):
        bericht(conn, date(2027, 2, 4))


def test_erstes_offen_verlaengert_einmal_und_zeigt_keine_ertraege(conn):
    periode_starten(conn, date(2027, 1, 6))
    text = bericht(conn, date(2027, 2, 4))
    assert "OFFEN" in text and "%" not in text
    assert periode(conn) == Periode(date(2027, 1, 6), handelstag_nach(date(2027, 2, 4), 20), True)
    with pytest.raises(Gesperrt):
        bericht(conn, date(2027, 2, 5))


def test_nach_der_verlaengerung_ist_offen_endgueltig(conn):
    periode_starten(conn, START)
    bericht(conn, DANACH)
    verlaengert = periode(conn)
    text = bericht(conn, verlaengert.ende + timedelta(days=1))
    assert text.startswith("Urteil: OFFEN")
    assert "keine bewerteten Trades" in text
    assert periode(conn) == verlaengert


def test_bericht_nennt_urteil_und_etf_vergleich(conn):
    periode_starten(conn, START)
    trades_anlegen(conn)
    with conn:  # ein Trade ohne ETF-Wert zählt nur im Schatten-Mittel
        conn.execute(
            "UPDATE dt_schatten SET etf_ertrag = NULL WHERE accession = ?", (f"{START}-0",)
        )
    text = bericht(conn, DANACH)
    assert text.startswith("Urteil: WEITER")
    assert "Schatten +2.00 %, ETF +0.50 % je Trade (ETF-Wert für 99 von 100 Trades" in text


def test_etf_vergleich_ohne_jeden_etf_wert(conn):
    periode_starten(conn, START)
    trades_anlegen(conn, etf=None)
    text = bericht(conn, DANACH)
    assert "kein Trade hat einen ETF-Wert" in text
    assert text.startswith("Urteil: WEITER")


def test_etf_aendert_das_urteil_nicht(conn):
    periode_starten(conn, START)
    trades_anlegen(conn, etf="0.5")
    assert bericht(conn, DANACH).startswith("Urteil: WEITER")


def test_paper_verlust_verhindert_weiter_wenn_alles_im_paper_modus_lief(conn):
    periode_starten(conn, START)
    trades_anlegen(conn)
    laeufe_anlegen(conn, "paper")
    paper_anlegen(conn, "490")
    assert "OFFEN, verlängert bis" in bericht(conn, DANACH)


def test_paper_ertrag_ist_nebenzahl_nach_einem_schattentag(conn):
    periode_starten(conn, START)
    trades_anlegen(conn)
    buch.tag_merken(conn, START, "schatten")
    laeufe_anlegen(conn, "paper")
    paper_anlegen(conn, "490")
    text = bericht(conn, DANACH)
    assert text.startswith("Urteil: WEITER")
    assert "Paper-Ertrag (Nebenzahl): -2.00 %" in text


def test_gestoerte_tage_zaehlen_mit_und_stehen_daneben_ohne(conn):
    periode_starten(conn, START)
    trades_anlegen(conn)
    laeufe_anlegen(conn, "schatten")
    buch.stoerung(conn, START, "Signalquelle nicht lesbar")
    text = bericht(conn, DANACH)
    assert text.startswith("Urteil: WEITER")  # 100 Trades mit dem gestörten Tag
    assert "Ohne gestörte Tage (Nebenzahl): OFFEN" in text  # 95 Trades ohne ihn


def test_trades_nach_dem_ende_und_ohne_kurs_zaehlen_nicht(conn):
    periode_starten(conn, START)
    trades_anlegen(conn)
    trades_anlegen(conn, ertrag="-0.9", tage_liste=[DANACH])
    buch.entscheidung_speichern(conn, sichtung(accession="leer"), T0, None)
    with conn:
        conn.execute("UPDATE dt_schatten SET stand = 'ohne_kurs' WHERE accession = 'leer'")
    text = bericht(conn, date(2027, 2, 5))
    assert "Trades: 100 bewertet, 1 ohne Kurs" in text
    assert "+2.00 %" in text


def test_offene_paperposition_sperrt_wenn_paper_zaehlt(conn):
    periode_starten(conn, START)
    trades_anlegen(conn)
    laeufe_anlegen(conn, "paper")
    paper_anlegen(conn, "510")
    paper_anlegen(conn, None, [START], name="offen", verkauft=False)
    with pytest.raises(Gesperrt, match="1 Paper-Positionen"):
        bericht(conn, DANACH)
    assert periode(conn) == Periode(START, ENDE, False)


def test_offene_paperposition_steht_im_gemischten_modus_im_text(conn):
    periode_starten(conn, START)
    trades_anlegen(conn)
    buch.tag_merken(conn, START, "schatten")
    laeufe_anlegen(conn, "paper")
    paper_anlegen(conn, "510")
    # Teilerlös ohne verkauft_at: offen, kein Ertrag
    paper_anlegen(conn, "10", [START], name="offen", verkauft=False)
    text = bericht(conn, DANACH)
    assert text.startswith("Urteil: WEITER")
    assert "(20 Trades), 1 Paper-Positionen noch offen" in text
    assert "Paper-Ertrag (Nebenzahl): +2.00 %" in text


def test_nie_ausgefuehrter_kauf_sperrt_nicht_und_zaehlt_nicht(conn):
    periode_starten(conn, START)
    trades_anlegen(conn)
    laeufe_anlegen(conn, "paper")
    paper_anlegen(conn, "510")
    paper_anlegen(
        conn, None, [START], name="leer",
        gekauft=False, verkauft=False, ohne_order="nicht ausgeführt",
    )
    text = bericht(conn, DANACH)
    assert text.startswith("Urteil: WEITER")
    assert "(20 Trades)" in text
    assert "noch offen" not in text


def test_tag_ohne_lauf_hebt_das_paper_veto_nicht_auf(conn):
    periode_starten(conn, START)
    trades_anlegen(conn)
    laeufe_anlegen(conn, "paper", HANDELSTAGE[1:])
    paper_anlegen(conn, "490")
    assert "OFFEN, verlängert bis" in bericht(conn, DANACH)


def ausbuchen(conn, name):
    with conn:
        conn.execute(
            "UPDATE dt_paper SET ausgebucht_at = gekauft_at WHERE accession = ?",
            (f"{name}-{START}",),
        )


@pytest.mark.parametrize("modus", ["schatten", "paper"])
def test_ausgebuchter_papertrade_sperrt_nicht_und_steht_im_bericht(conn, modus):
    periode_starten(conn, START)
    trades_anlegen(conn)
    laeufe_anlegen(conn, modus)
    paper_anlegen(conn, "510")
    paper_anlegen(conn, None, [START], name="weg", verkauft=False)
    ausbuchen(conn, "weg")
    text = bericht(conn, DANACH)
    assert text.startswith("Urteil: WEITER")
    assert "(20 Trades), 1 Paper-Trades ausgebucht" in text  # ohne erfundenen Ertrag
    assert "noch offen" not in text


def test_nur_ausgebuchte_papertrades_erlauben_kein_weiter(conn):
    periode_starten(conn, START)
    trades_anlegen(conn)
    laeufe_anlegen(conn, "paper")
    paper_anlegen(conn, None, [START], name="weg", verkauft=False)
    ausbuchen(conn, "weg")
    assert "OFFEN, verlängert bis" in bericht(conn, DANACH)
