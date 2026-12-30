"""Periode, Sperre und Urteil. Die Regeln stehen vor dem ersten gewerteten Trade fest."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from finance_ai.boersenzeiten import ist_handelstag, kalender_bis
from finance_ai.core.storage import to_db_time
from finance_ai.daytrader import buch, regeln
from finance_ai.latency.analysis import EXTENDED_END, MEASURE_END, Verdict, bootstrap_mean_ci

FRUEHESTER_START = date(2027, 1, 6)  # davor läuft die Latenz-Messung
PERIODE = 20  # Handelstage
MIN_TRADES = 100
MIN_PAPER = 50  # verkaufte Paper-Trades, ohne die es kein WEITER gibt

Ertraege = Mapping[date, Sequence[float]]  # je Handelstag


class Urteil(StrEnum):
    WEITER = "WEITER"
    VERWORFEN = "VERWORFEN"
    OFFEN = "OFFEN"


@dataclass(frozen=True, slots=True)
class Periode:
    start: date
    ende: date
    verlaengert: bool

    def zaehlt(self, tag: date) -> bool:
        return self.start <= tag <= self.ende and ist_handelstag(tag)


@dataclass(frozen=True, slots=True)
class Paperverkauf:
    accession: str
    tag: date
    stueck: Decimal
    kosten: Decimal
    erloes: Decimal

    @property
    def ertrag(self) -> Decimal:
        return self.erloes / self.kosten - 1


class Gesperrt(Exception):
    """Vor dem Ende der Periode gibt es keine Erträge zu sehen."""


def handelstag_nach(start: date, n: int) -> date:
    """Der `n`-te Handelstag, `start` mitgezählt."""
    if not ist_handelstag(start):
        raise ValueError(f"{start} ist kein Handelstag")
    tag, gezaehlt = start, 1
    while gezaehlt < n:
        tag += timedelta(days=1)
        if tag > kalender_bis():
            raise ValueError(
                f"Der Kalender endet am {kalender_bis()}, zu früh für {n} Handelstage ab {start}"
            )
        gezaehlt += ist_handelstag(tag)
    return tag


def freigabe_pruefen(messurteil: Verdict, heute: date) -> None:
    """ValueError, solange `messurteil` nicht endgültig sein kann.

    Nach einem OFFEN läuft die Messung weiter, endgültig ist es erst nach der Verlängerung.
    """
    ende = EXTENDED_END if messurteil is Verdict.OFFEN else MEASURE_END
    if heute <= ende:
        raise ValueError(
            f"{messurteil.value} ist bis einschließlich {ende} noch nicht endgültig"
        )


def start_freigeben(conn: sqlite3.Connection, messurteil: Verdict, now: datetime) -> None:
    """Merkt das endgültige Urteil der Latenz-Messung. Erst danach startet eine Periode."""
    freigabe_pruefen(messurteil, regeln.tag(now))
    if periode(conn) is not None:
        raise ValueError("Die Periode läuft schon, die Freigabe steht fest")
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO dt_startfreigabe VALUES (1, ?, ?)",
            (messurteil.value, to_db_time(now)),
        )


def startfreigabe(conn: sqlite3.Connection) -> Verdict | None:
    """Das freigegebene Messurteil, None ohne Freigabe."""
    row = conn.execute("SELECT messurteil FROM dt_startfreigabe").fetchone()
    return None if row is None else Verdict(row["messurteil"])


def periode_starten(conn: sqlite3.Connection, start: date) -> Periode:
    if start < FRUEHESTER_START:
        raise ValueError(f"Kein gewerteter Start vor dem {FRUEHESTER_START}")
    if periode(conn) is not None:
        raise ValueError("Es läuft schon eine Periode")
    if startfreigabe(conn) is None:
        raise ValueError("Die Freigabe fehlt, siehe Befehl startfreigabe")
    neu = Periode(start, handelstag_nach(start, PERIODE), False)
    with conn:
        conn.execute(
            "INSERT INTO dt_periode VALUES (1, ?, ?, 0)",
            (neu.start.isoformat(), neu.ende.isoformat()),
        )
    return neu


def periode(conn: sqlite3.Connection) -> Periode | None:
    row = conn.execute("SELECT start, ende, verlaengert FROM dt_periode").fetchone()
    if row is None:
        return None
    return Periode(
        date.fromisoformat(row["start"]),
        date.fromisoformat(row["ende"]),
        bool(row["verlaengert"]),
    )


def urteilen(schatten: Ertraege, paper: Ertraege) -> Urteil:
    """`paper` kann ein WEITER nur verhindern, nie herbeiführen.

    Es zählt auch nach Tagen im Schattenmodus: Ohne `MIN_PAPER` Trades bleibt es OFFEN.
    """
    if len(_alle(schatten)) < MIN_TRADES:
        return Urteil.OFFEN
    unten, oben = bootstrap_mean_ci(schatten)
    if oben < 0:
        return Urteil.VERWORFEN
    if unten > 0 and len(_alle(paper)) >= MIN_PAPER and bootstrap_mean_ci(paper)[0] > 0:
        return Urteil.WEITER
    return Urteil.OFFEN


def bericht(conn: sqlite3.Connection, heute: date) -> str:
    """Urteil der Periode mit Nebenzahlen. Beim ersten OFFEN verlängert er sie."""
    p = periode(conn)
    if p is None:
        raise Gesperrt("Noch keine Periode gestartet")
    if heute <= p.ende:
        raise Gesperrt(f"Gesperrt bis einschließlich {p.ende}")

    zaehlt = p.zaehlt
    trades = [t for t in buch.schattentrades(conn) if zaehlt(t.tag)]
    offen = sum(t.stand == "offen" for t in trades)
    if offen:
        raise Gesperrt(f"{offen} Trades der Periode sind noch nicht bewertet")

    bewertet = [t for t in trades if t.stand == "bewertet"]
    schatten = _je_tag((t.tag, t.ertrag) for t in bewertet)
    verkauft = {v.accession: v for v in _paper_verkaeufe(conn) if zaehlt(v.tag)}
    paper = _je_tag((v.tag, v.ertrag) for v in verkauft.values())
    laeufe = [t for t in buch.tage(conn) if zaehlt(t.tag)]
    paper_offen = sum(zaehlt(tag) for tag in _offene_papertage(conn))
    ausgebucht = sum(zaehlt(tag) for tag in _ausgebuchte_papertage(conn))
    if paper_offen:
        raise Gesperrt(f"{paper_offen} Paper-Positionen der Periode sind noch nicht verkauft")
    urteil = urteilen(schatten, paper)

    if urteil is Urteil.OFFEN and not p.verlaengert:
        # ende ist selbst ein Handelstag, daher einer mehr
        ende = handelstag_nach(p.ende, PERIODE + 1)
        with conn:
            conn.execute(
                "UPDATE dt_periode SET ende = ?, verlaengert = 1", (ende.isoformat(),)
            )
        return f"OFFEN, verlängert bis {ende}\n{paper_stand(conn, p)}"

    gestoert = {t.tag for t in laeufe if t.stoerungen}
    ohne_gestoerte = urteilen(_ohne(schatten, gestoert), _ohne(paper, gestoert))
    soll = sum(
        ist_handelstag(p.start + timedelta(days=i)) for i in range((p.ende - p.start).days + 1)
    )
    return "\n".join([
        f"Urteil: {urteil}",
        f"Zeitraum: {p.start} bis {p.ende}" + (" (verlängert)" if p.verlaengert else ""),
        f"Gelaufen an {len(laeufe)} von {soll} Handelstagen, {len(gestoert)} davon gestört",
        f"Trades: {len(bewertet)} bewertet, {len(trades) - len(bewertet)} ohne Kurs",
        f"Schatten-Ertrag: {_kennzahl(schatten)}",
        f"Paper-Ertrag (WEITER braucht mindestens {MIN_PAPER} Trades): {_kennzahl(paper)}"
        + (f", {ausgebucht} Paper-Trades ausgebucht und nicht im Ertrag" if ausgebucht else ""),
        f"Ohne gestörte Tage (Nebenzahl): {ohne_gestoerte}",
        *_paper_vergleich(bewertet, verkauft),
        _etf_vergleich(bewertet),
    ])


def paper_stand(conn: sqlite3.Connection, p: Periode) -> str:
    """Zahl der verkauften Paper-Trades gegen `MIN_PAPER`, ohne Erträge."""
    anzahl = sum(p.zaehlt(v.tag) for v in _paper_verkaeufe(conn))
    return (
        f"Verkaufte Paper-Trades der Periode: {anzahl}"
        f" (WEITER braucht mindestens {MIN_PAPER})"
    )


def _alle(ertraege: Ertraege) -> list[float]:
    return [wert for werte in ertraege.values() for wert in werte]


def _je_tag(paare: Iterable[tuple[date, Decimal]]) -> dict[date, list[float]]:
    je_tag: dict[date, list[float]] = {}
    for tag, ertrag in paare:
        je_tag.setdefault(tag, []).append(float(ertrag))
    return je_tag


def _ohne(ertraege: Ertraege, gestrichen: set[date]) -> Ertraege:
    return {tag: werte for tag, werte in ertraege.items() if tag not in gestrichen}


def _paper_verkaeufe(conn: sqlite3.Connection) -> list[Paperverkauf]:
    return [
        Paperverkauf(
            r["accession"],
            date.fromisoformat(r["tag"]),
            Decimal(r["stueck"]),
            Decimal(r["kosten"]),
            Decimal(r["erloes"]),
        )
        for r in _paper_zeilen(conn, "verkauft_at IS NOT NULL")
    ]


def _offene_papertage(conn: sqlite3.Connection) -> list[date]:
    """Tag jeder gekauften, noch nicht verkauften oder ausgebuchten Paper-Position."""
    zeilen = _paper_zeilen(
        conn, "gekauft_at IS NOT NULL AND verkauft_at IS NULL AND ausgebucht_at IS NULL"
    )
    return [date.fromisoformat(r["tag"]) for r in zeilen]


def _ausgebuchte_papertage(conn: sqlite3.Connection) -> list[date]:
    zeilen = _paper_zeilen(conn, "ausgebucht_at IS NOT NULL")
    return [date.fromisoformat(r["tag"]) for r in zeilen]


def _paper_zeilen(conn: sqlite3.Connection, bedingung: str) -> list[sqlite3.Row]:
    # `bedingung` ist nur fester Text aus diesem Modul.
    query = f"SELECT * FROM dt_paper WHERE {bedingung} ORDER BY tag"
    return conn.execute(query).fetchall()


def _prozent(anteil: float | Decimal) -> str:
    return f"{anteil * 100:+.2f} %"


def _kennzahl(ertraege: Ertraege) -> str:
    werte = _alle(ertraege)
    if not werte:
        return "keine bewerteten Trades"
    unten, oben = bootstrap_mean_ci(ertraege)
    return (
        f"{_prozent(sum(werte) / len(werte))} je Trade,"
        f" 90-%-Intervall {_prozent(unten)} bis {_prozent(oben)}"
        f" ({len(werte)} Trades)"
    )


def _paper_vergleich(
    bewertet: Sequence[buch.Schattentrade], verkauft: Mapping[str, Paperverkauf]
) -> list[str]:
    """Paper gegen Schatten am selben Trade, vor der Kostenpauschale des Schattenbuchs."""
    kopf = "Paper minus Schatten am selben Trade (Nebenzahl):"
    paare = [(t, verkauft[t.accession]) for t in bewertet if t.accession in verkauft]
    if not paare:
        return [f"{kopf} kein gemeinsamer Trade"]
    abstand = _je_tag((t.tag, v.ertrag - (t.ertrag + regeln.KOSTEN)) for t, v in paare)
    zeilen = [
        f"{kopf} {_kennzahl(abstand)}."
        f" Das Schattenbuch rechnet mit {_prozent(-regeln.KOSTEN)}"
    ]
    kurse = [(t, v) for t, v in paare if t.einstieg and t.ausstieg]
    if kurse:
        kauf = _mittel([v.kosten / v.stueck / t.einstieg - 1 for t, v in kurse])
        verkauf = _mittel([v.erloes / v.stueck / t.ausstieg - 1 for t, v in kurse])
        zeilen.append(
            f"Paper-Kurs gegen Schatten-Kurs: Kauf {_prozent(kauf)}, Verkauf {_prozent(verkauf)}"
        )
    mit = [t.ertrag for t, _ in paare]
    ohne = [t.ertrag for t in bewertet if t.accession not in verkauft]
    zeilen.append(
        f"Schatten-Ertrag mit Paper-Verkauf {_prozent(_mittel(mit))} ({len(mit)} Trades), ohne "
        + (f"{_prozent(_mittel(ohne))} ({len(ohne)} Trades)" if ohne else "keine Trades")
    )
    return zeilen


def _mittel(werte: Sequence[Decimal]) -> Decimal:
    return sum(werte) / len(werte)


def _etf_vergleich(bewertet: Sequence[buch.Schattentrade]) -> str:
    kopf = "ETF-Vergleich (Nebenzahl):"
    etf = [t.etf_ertrag for t in bewertet if t.etf_ertrag is not None]
    if not etf:
        return f"{kopf} kein Trade hat einen ETF-Wert"
    schatten = _mittel([t.ertrag for t in bewertet])
    return (
        f"{kopf} Schatten {_prozent(schatten)}, ETF {_prozent(_mittel(etf))} je Trade"
        f" (ETF-Wert für {len(etf)} von {len(bewertet)} Trades, ETF ohne Kosten)"
    )
