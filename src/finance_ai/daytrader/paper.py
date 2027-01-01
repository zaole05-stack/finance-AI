"""Paper-Käufe, Paper-Verkäufe und Verlustgrenzen.

Jede Sichtung bekommt höchstens eine Zeile in `dt_paper`, und die entsteht vor dem
Senden: Auch nach einem Absturz geht für sie keine zweite Order hinaus. Orders
laufen nur über das `OrderJournal`. Ein Verkauf geht erst neu hinaus, wenn der
Ausgang des vorigen feststeht, und nur über die Stück, die noch da sind. Verluste
zählen nur aus den eigenen Ausführungen, nie aus dem Kontowert. Ein ausgebuchter Trade
hat keinen Erlös und zählt darum weder als Verkauf noch als Verlust.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Protocol

from finance_ai.boersenzeiten import boerse_offen, sitzung
from finance_ai.broker.abgleich import Difference, reconcile
from finance_ai.broker.alpaca import KURS_VORAUS, Kurs
from finance_ai.broker.api import ZERO, BrokerError, KuendbarerBroker, NotSent, OrderStatus
from finance_ai.broker.journal import JournalEntry, OrderJournal
from finance_ai.core.models import Order, Side
from finance_ai.core.storage import from_db_time, to_db_time
from finance_ai.daytrader import buch, regeln
from finance_ai.daytrader.bremse import Bremse, GebremsterBroker
from finance_ai.latency.sightings import Sighting

KONTO = "daytrader-paper"
KAUF_WARTEN = timedelta(seconds=20)
VERKAUF_WARTEN = timedelta(seconds=60)  # so lange darf ein Verkauf offen sein
VERKAUF_NEU = timedelta(minutes=1)  # nach einem gescheiterten Verkauf, ab dessen Senden
# Für Wiederholungen, die sonst jede Sekunde liefen: Storno je Order, Verkauf beim Räumen.
MINDESTABSTAND = timedelta(seconds=5)
# Ein `notverkauf` im anderen Prozess steht während seiner Abfragen kurz als PENDING da.
UNGEKLAERT_WARTEN = timedelta(seconds=15)
# Die Bestandsliste des Brokers kann einer Ausführung nachhinken.
ABWEICHUNG_WARTEN = timedelta(seconds=10)
# Ohne laufende Order und ohne neue Abweichung. Schont die Abfragegrenze des Brokers.
ABGLEICH_ABSTAND = timedelta(seconds=5)

_NICHT_ERREICHBAR = "broker_nicht_erreichbar"
_NIE = datetime.min.replace(tzinfo=UTC)
_KEIN_STORNO = timedelta.max


class NichtVerkauft(Exception):
    """`notverkauf` hat nichts oder nicht alles verkauft. Der Text sagt, warum."""


class NichtAusgebucht(Exception):
    """`ausbuchen` hat nichts oder nicht alles ausgebucht. Der Text sagt, warum."""


class Kursquelle(Protocol):
    def letzter_kurs(self, ticker: str) -> Kurs | None: ...


@dataclass(frozen=True, slots=True)
class Papertrade:
    accession: str
    ticker: str
    tag: date  # Tag der Kaufentscheidung in New York
    kauf_id: str | None  # None: Es ging nachweislich keine Order hinaus
    stueck: Decimal  # ausgeführte Stück, 0 ohne Ausführung
    kosten: Decimal
    gekauft_at: datetime | None  # None ohne `ohne_order`: Ausgang noch offen
    erloes: Decimal | None
    verkauft_at: datetime | None
    ohne_order: str | None
    preis_alter_s: float | None  # Alter des Kurses, mit dem die Stückzahl gerechnet wurde
    preis_dauer_s: float | None
    ausgebucht_at: datetime | None  # Bestand fehlt beim Broker, `erloes` bleibt leer

    @property
    def offen(self) -> bool:
        """Gekauft und weder ganz verkauft noch ausgebucht."""
        return (
            self.gekauft_at is not None
            and self.verkauft_at is None
            and self.ausgebucht_at is None
        )


def stueckzahl(preis: Decimal) -> int:
    """Ganze Stück für höchstens `JE_KAUF`."""
    return int(regeln.JE_KAUF // preis) if 0 < preis <= regeln.JE_KAUF else 0


def papertrades(conn: sqlite3.Connection, tag: date | None = None) -> list[Papertrade]:
    """Alle Papertrades, auf Wunsch eines Kauftages, in der Reihenfolge der Käufe."""
    query = "SELECT * FROM dt_paper"
    params: tuple = ()
    if tag is not None:
        query += " WHERE tag = ?"
        params = (tag.isoformat(),)
    return [
        Papertrade(
            accession=r["accession"],
            ticker=r["ticker"],
            tag=date.fromisoformat(r["tag"]),
            kauf_id=r["kauf_id"],
            stueck=Decimal(r["stueck"]),
            kosten=Decimal(r["kosten"]),
            gekauft_at=_zeit(r["gekauft_at"]),
            erloes=None if r["erloes"] is None else Decimal(r["erloes"]),
            verkauft_at=_zeit(r["verkauft_at"]),
            ohne_order=r["ohne_order"],
            preis_alter_s=r["preis_alter_s"],
            preis_dauer_s=r["preis_dauer_s"],
            ausgebucht_at=_zeit(r["ausgebucht_at"]),
        )
        for r in conn.execute(query + " ORDER BY rowid", params)
    ]


def verlust(
    conn: sqlite3.Connection, *, tag: date | None = None, seit: datetime | None = None
) -> Decimal:
    """Kosten minus Erlös, Gewinne gegengerechnet, mindestens 0.

    Aus einem laufenden Trade zählen die schon verkauften Stück mit ihrem Anteil an den
    Kosten. Ist er abgeschlossen, zählt er ganz am Tag des letzten Verkaufs.

    `tag` ist der Tag des Verkaufs in New York: Was über Nacht liegen blieb, zählt
    an dem Tag, an dem der Verlust entsteht.
    """
    summe = sum(
        (
            t.kosten - t.erloes
            for t in papertrades(conn)
            if t.verkauft_at is not None
            and (tag is None or regeln.tag(t.verkauft_at) == tag)
            and (seit is None or t.verkauft_at >= seit)
        ),
        Decimal(0),
    )
    for r in conn.execute(
        "SELECT p.stueck, p.kosten, v.gesendet_at, o.filled_quantity, o.avg_price"
        " FROM dt_paper p JOIN dt_verkaeufe v ON v.accession = p.accession"
        " JOIN broker_orders o ON o.client_order_id = v.order_id AND o.account = ?"
        " WHERE p.verkauft_at IS NULL AND o.avg_price IS NOT NULL",
        (KONTO,),
    ):
        gesendet, verkauft = from_db_time(r["gesendet_at"]), Decimal(r["filled_quantity"])
        if (tag is None or regeln.tag(gesendet) == tag) and (seit is None or gesendet >= seit):
            anteil = Decimal(r["kosten"]) / Decimal(r["stueck"])
            summe += verkauft * (anteil - Decimal(r["avg_price"]))
    return max(summe, Decimal(0))


class PaperHandel:
    """Die Orders neben dem Schattenbuch (`lauf.Handel`)."""

    def __init__(
        self, conn: sqlite3.Connection, broker: KuendbarerBroker, kurse: Kursquelle,
        *, pause: bool = True,
    ):
        """`pause=False` für einen einzelnen Befehl: Ein 429 zu einer fremden Order soll
        `notverkauf` und `ausbuchen` nicht aufhalten."""
        self.conn = conn
        self._bremse = Bremse(pause=pause)
        self.broker = GebremsterBroker(broker, self._bremse)
        self.kurse = kurse
        self.journal = OrderJournal(conn, self.broker, KONTO)
        self._stornoversuche: dict[str, datetime] = {}  # je Order der letzte
        self._abweichungen: dict[Difference, datetime] = {}  # seit wann sie besteht
        self._fehlt: dict[str, datetime] = {}  # je Ticker, seit wann Bestand zum Verkauf fehlt
        self._bestand: dict[str, Decimal] = {}  # beim Broker, Stand von `_bestand_at`
        self._bestand_at: datetime | None = None

    def vorbereiten(self, now: datetime) -> bool:
        """Holt vor einem Kauf den Schritt nach, der seit dem Start oder einem 429 fehlt.

        Sonst kennt der Kauf die Verluste aus dieser Zeit nicht. Ohne Guthaben läuft der
        Schritt nicht: Mit vielen offenen Orders löste er gleich das nächste 429 aus. Gibt
        zurück, ob er lief. Ob gekauft werden darf, prüft `kaufen`.
        """
        if not self._bremse.schritt_vor_kauf or not self._bremse.frei(now):
            return False
        self._schritt_versuchen(now)
        return True

    def kaufen(self, s: Sighting, now: datetime) -> str | None:
        """None: Eine Order ging hinaus. Sonst der Grund dagegen."""
        row = self.conn.execute(
            "SELECT ohne_order FROM dt_paper WHERE accession = ?", (s.accession,)
        ).fetchone()
        if row is not None:
            return row["ohne_order"]

        self._bremse.weiter(now)
        grund = self._sperrgrund(now)
        if grund is not None:
            return self._ohne_order(s, now, grund)
        if self._verkauf_ungeklaert(s.ticker):
            return self._ohne_order(s, now, "verkauf_ungeklaert")
        # Etwa vom Vortag, auch ein Kauf, dessen Ausführung noch nicht verbucht ist.
        if any(t.ticker == s.ticker for t in self._offene_kaeufe() + self._positionen()):
            return self._ohne_order(s, now, "bestand_offen")
        # Der Schritt vor dem Kauf fehlt noch: Ein laufender Verkauf kann Verlust gebracht haben.
        if self._bremse.schritt_vor_kauf and any(
            e.side is Side.SELL for e in self.journal.running()
        ):
            return self._ohne_order(s, now, _NICHT_ERREICHBAR)

        begonnen = time.monotonic()
        try:
            kurs = self._bremse.rufen(1, self.kurse.letzter_kurs, s.ticker)
        except BrokerError as error:
            self._brokerfehler(error, now)
            return self._ohne_order(s, now, _NICHT_ERREICHBAR)
        dauer = time.monotonic() - begonnen
        if kurs is None:
            return self._ohne_order(s, now, "kein_kurs", dauer=dauer)
        alter = now + timedelta(seconds=dauer) - kurs.zeit  # beim Eintreffen des Kurses
        messung = {"alter": alter.total_seconds(), "dauer": dauer}
        if alter > regeln.KURS_ALTER:
            return self._ohne_order(s, now, "kurs_zu_alt", **messung)
        if alter < -KURS_VORAUS:  # die eigene Uhr geht nach, das Alter stimmt nicht
            return self._ohne_order(s, now, "kurs_aus_zukunft", **messung)
        stueck = stueckzahl(kurs.preis)
        if not stueck:
            return self._ohne_order(s, now, "kurs_ueber_grenze", **messung)
        if self._gebunden(now) + stueck * kurs.preis > regeln.BUDGET:
            return self._ohne_order(s, now, "budget_erschoepft", **messung)

        order = Order(
            portfolio="daytrader", ticker=s.ticker, side=Side.BUY, quantity=stueck,
            created_at=now, signal_ids=(s.accession,), rationale=f"Daytrader {s.accession}",
        )
        self._anlegen(s, now, kauf_id=order.id, **messung)
        try:
            eintrag = self.journal.send(order, now)
        except NotSent as error:
            self._brokerfehler(error, now)
            self._aendern(s.accession, kauf_id=None, ohne_order=_NICHT_ERREICHBAR)
            return _NICHT_ERREICHBAR
        except BrokerError as error:
            # Die Absicht steht im Journal, der Ausgang ist offen: `schritt` klärt ihn.
            self._brokerfehler(error, now)
            return _NICHT_ERREICHBAR
        if eintrag.status is OrderStatus.REJECTED:
            grund = f"abgelehnt: {eintrag.reason}"
            self._aendern(s.accession, ohne_order=grund)
            return grund
        return None

    def absagen(self, s: Sighting, now: datetime, grund: str) -> None:
        """Hält fest, warum zu einem Schattentrade keine Order hinausgeht."""
        self._ohne_order(s, now, grund)

    def schritt(self, now: datetime) -> None:
        """Klärt offene Orders, gleicht den Bestand ab und verkauft, was fällig ist.

        Ein `BrokerError` beendet nur diesen Schritt, der nächste fängt von vorn an. Ist die
        Abfragegrenze nah, fällt der Schritt aus. Was das Journal bis zum Fehler erfahren hat,
        wird noch verbucht: Der nächste Kauf kommt vor dem nächsten Schritt und muss die
        Verluste kennen.
        """
        if self._bremse.frei(now):
            self._schritt_versuchen(now)

    def _schritt_versuchen(self, now: datetime) -> None:
        try:
            beantwortet = self._schritt(now)
            if beantwortet and not self._bremse.pausiert:
                self._bremse.schritt_vor_kauf = False
        except BrokerError as error:
            self._brokerfehler(error, now)
            # Beides ohne Abfrage.
            for trade in self._offene_kaeufe():
                self._kauf_abschliessen(trade, now, _KEIN_STORNO)
            self._verkaeufe_abschliessen(now)

    def _schritt(self, now: datetime) -> bool:
        """Gibt zurück, ob der Broker zu jeder laufenden Order geantwortet hat."""
        raeumen = _wird_geraeumt(now)
        lief = bool(self.journal.running())
        fehler = self._bremse.fehler
        self.journal.sync(now)  # fängt jeden `BrokerError` ab
        beantwortet = self._bremse.fehler == fehler
        self._bremse.pruefen()
        for trade in self._offene_kaeufe():
            self._kauf_abschliessen(trade, now, timedelta(0) if raeumen else KAUF_WARTEN)
        if lief or self._abgleich_faellig(now):
            self._abgleichen(now)
            self._bremse.pruefen()
        self._haengende_verkaeufe(now, raeumen)
        self._verkaeufe_abschliessen(now)
        self._faellige_verkaufen(now, raeumen)
        return beantwortet

    def notverkauf(self, ticker: str, now: datetime) -> str:
        """Verkauft den ganzen Bestand in `ticker` sofort, auch bei Halt. Sperren bleiben.

        Gibt zurück, was geschah. Wirft `NichtVerkauft`, wenn eine Order nicht hinausging,
        abgelehnt wurde oder ungeklärt ist, und `BrokerError`, wenn der Broker nicht
        erreichbar ist.
        """
        for eintrag in self._laufende(ticker):
            self.broker.cancel_order(eintrag.client_order_id)
        self.journal.sync(now)
        if self._laufende(ticker):
            raise NichtVerkauft(
                f"Nichts gesendet: Der Ausgang einer Order in {ticker} ist noch offen."
                " Gleich noch einmal versuchen. Kennt Alpaca die Order nicht, geht es"
                f" {OrderJournal.LOST_AFTER.seconds // 60} Minuten nach ihrem Senden."
            )
        self._ticker_abschliessen(ticker, now)

        # Vor dem Bestand lesen: Was der Lauf inzwischen verkauft, fehlt dann dort.
        trades = [t for t in self._positionen() if t.ticker == ticker]
        bestand = rest = self.broker.positions().get(ticker, ZERO)
        if bestand <= 0:
            return f"Kein Bestand in {ticker}"
        gesendet, hindernisse = [], []
        for trade in trades:
            if rest <= 0:
                break
            eintrag = self._verkaufen(trade, now, MINDESTABSTAND, hoechstens=rest)
            if eintrag is None:
                hindernisse.append(self._warum_nicht(trade))
                continue
            gesendet.append(eintrag)
            rest -= eintrag.quantity
        if rest > 0 and not hindernisse:  # gehört zu keinem Papertrade
            if self._neuer_kauf(ticker, trades):
                hindernisse.append(
                    "Ein neuer Kauf kam dazwischen, die übrigen Stück können dazugehören"
                )
            else:
                gesendet.append(self._verkauf_senden(ticker, rest, "notverkauf", now))
        self._verkaeufe_abschliessen(now)

        if not gesendet:
            raise NichtVerkauft(
                f"Nichts gesendet: {'; '.join(hindernisse)}. Gleich noch einmal versuchen."
            )
        verkauft = sum((e.filled_quantity for e in gesendet), ZERO)
        offen = [
            f"{e.status.value}: {e.reason}" if e.reason else e.status.value
            for e in gesendet if e.status is not OrderStatus.FILLED
        ] + hindernisse
        text = f"{ticker}: {verkauft} von {bestand} Stück verkauft" + (
            f" ({'; '.join(offen)})" if offen else ""
        )
        if hindernisse or any(
            e.status is OrderStatus.PENDING
            or (e.status.is_final and e.status is not OrderStatus.FILLED)
            for e in gesendet
        ):
            raise NichtVerkauft(text)
        return text

    def ausbuchen(self, ticker: str, now: datetime) -> str:
        """Schließt die offenen Papertrades in `ticker`, deren Bestand beim Broker fehlt.

        Sendet und storniert nichts, Sperren bleiben. Wirft `NichtAusgebucht`, solange eine
        Order läuft, ein Kauf zu frisch ist oder der Bestand noch für einen der Trades reicht,
        und `BrokerError`, wenn der Broker nicht erreichbar ist.
        """
        self.journal.sync(now)
        if self._laufende(ticker):
            raise NichtAusgebucht(
                f"Nichts ausgebucht: Der Ausgang einer Order in {ticker} ist noch offen."
                " Später noch einmal versuchen."
            )
        self._ticker_abschliessen(ticker, now)
        # Die Zahl der Verkäufe vor dem Bestand lesen: Sendet der Lauf danach einen, stimmt
        # sie nicht mehr, und der Trade bleibt offen.
        trades = [(t, len(self._verkaeufe(t))) for t in self._positionen() if t.ticker == ticker]
        if not trades:
            return f"Kein offener Papertrade in {ticker}"
        if any(now - t.gekauft_at < ABWEICHUNG_WARTEN for t, _ in trades):
            raise NichtAusgebucht(
                f"Nichts ausgebucht: {ticker} wurde erst vor wenigen Sekunden gekauft, die"
                " Bestandsliste kann noch nachhinken. Später noch einmal versuchen."
            )
        bestand = self.broker.positions().get(ticker, ZERO)
        # Der Lauf kann seit der ersten Prüfung verkauft haben, und der Bestand zeigt das schon.
        self.journal.sync(now)
        if self._laufende(ticker) or any(
            eintrag is None and abs(now - zeit) < UNGEKLAERT_WARTEN
            for t, _ in trades for zeit, eintrag in self._verkaeufe(t)
        ):
            raise NichtAusgebucht(
                f"Nichts ausgebucht: Ein Verkauf in {ticker} ist gerade unterwegs."
                " Später noch einmal versuchen."
            )
        self._verkaeufe_abschliessen(now)
        if bestand >= min(self._rest(t) for t, _ in trades):
            raise NichtAusgebucht(
                f"Nichts ausgebucht: Alpaca hält noch {bestand} Stück {ticker}."
                f" Dafür ist notverkauf --ticker {ticker} da."
            )
        with self.conn:
            ausgebucht = sum(
                self.conn.execute(
                    "UPDATE dt_paper SET ausgebucht_at = ? WHERE accession = ?"
                    " AND verkauft_at IS NULL AND ausgebucht_at IS NULL"
                    " AND (SELECT COUNT(*) FROM dt_verkaeufe WHERE accession = ?) = ?",
                    (to_db_time(now), t.accession, t.accession, bisher),
                ).rowcount
                for t, bisher in trades
            )
        if ausgebucht:
            buch.stoerung(self.conn, regeln.tag(now), f"Ausgebucht: {ticker}")
        if ausgebucht < len(trades):
            raise NichtAusgebucht(
                f"{ausgebucht} von {len(trades)} Papertrades in {ticker} ausgebucht: Ein Verkauf"
                " kam dazwischen. Später noch einmal versuchen."
            )
        text = f"{ticker}: {ausgebucht} Papertrade(s) ohne Erlös ausgebucht"
        if bestand > 0:
            text += (
                f". Alpaca hält noch {bestand} Stück: im Dashboard von Alpaca verkaufen, sonst"
                " hält der Abgleich wieder an"
            )
        return text

    def _ticker_abschliessen(self, ticker: str, now: datetime) -> None:
        """Trägt für die Befehle ein, was beim Broker schon feststeht."""
        for trade in self._offene_kaeufe():
            # Ohne Eintrag im Journal kann der Lauf den Kauf gerade erst anlegen.
            if trade.ticker == ticker and self.journal.get(trade.kauf_id) is not None:
                self._kauf_abschliessen(trade, now, KAUF_WARTEN)
        self._verkaeufe_abschliessen(now)

    def _warum_nicht(self, trade: Papertrade) -> str:
        """Grund, aus dem `_verkaufen` gerade nichts gesendet hat."""
        verkaeufe = self._verkaeufe(trade)
        if not verkaeufe:
            return "Der Trade wurde gerade ausgebucht"
        letzter = verkaeufe[-1][1]
        if letzter is not None and not letzter.status.is_final:
            return "Ein anderer Verkauf läuft schon"
        stand = "ohne Order" if letzter is None else letzter.status.value
        return (
            f"Der letzte Verkaufsversuch ({stand}) ist weniger als"
            f" {MINDESTABSTAND.seconds} Sekunden her"
        )

    def _neuer_kauf(self, ticker: str, bekannt: list[Papertrade]) -> bool:
        """Ob der Lauf in `ticker` gekauft hat, seit `bekannt` gelesen wurde."""
        accessions = {t.accession for t in bekannt}
        return any(
            t.ticker == ticker and t.accession not in accessions
            for t in self._offene_kaeufe() + self._positionen()
        )

    # --- Käufe klären -------------------------------------------------------------------

    def _offene_kaeufe(self) -> list[Papertrade]:
        return [
            t for t in papertrades(self.conn)
            if t.kauf_id is not None and t.gekauft_at is None and t.ohne_order is None
        ]

    def _kauf_abschliessen(self, trade: Papertrade, now: datetime, warten: timedelta) -> None:
        eintrag = self.journal.get(trade.kauf_id)
        if (
            eintrag is not None
            and not eintrag.status.is_final
            and now - eintrag.created_at >= warten
        ):
            self._stornieren(trade.kauf_id, now)
            eintrag = self.journal.get(trade.kauf_id)
        if eintrag is None:  # Absturz zwischen Zeile und Journal: Es ging nichts hinaus.
            self._aendern(trade.accession, ohne_order="nicht ausgeführt")
        elif not eintrag.status.is_final:
            return
        elif eintrag.filled_quantity:
            self._aendern(
                trade.accession,
                stueck=str(eintrag.filled_quantity),
                kosten=str(eintrag.filled_quantity * eintrag.avg_price),
                gekauft_at=to_db_time(now),
            )
        else:
            self._aendern(trade.accession, ohne_order="nicht ausgeführt")

    def _stornieren(self, order_id: str, now: datetime) -> None:
        """Storniert und holt den neuen Stand, je Order höchstens alle `MINDESTABSTAND`."""
        letzter = self._stornoversuche.get(order_id)
        if letzter is not None and now - letzter < MINDESTABSTAND:
            return
        self._stornoversuche[order_id] = now
        # None: Der Broker kennt die Order nicht.
        stand = self.broker.cancel_order(order_id)
        if stand is not None:
            self.journal.record(stand, now)

    # --- Abgleich -----------------------------------------------------------------------

    def _abgleich_faellig(self, now: datetime) -> bool:
        """Ohne laufende Order: alle `ABGLEICH_ABSTAND`, bei neuer Abweichung jeden Schritt."""
        if self._bestand_at is None or now - self._bestand_at >= ABGLEICH_ABSTAND:
            return True
        # Neu heißt: Beim letzten Abgleich reichte die Zeit noch nicht zum Anhalten.
        return any(
            self._bestand_at - seit < ABWEICHUNG_WARTEN
            for seit in (*self._abweichungen.values(), *self._fehlt.values())
        )

    def _bestand_holen(self, now: datetime) -> None:
        self._bestand = self.broker.positions()
        self._bestand_at = now

    def _abgleichen(self, now: datetime) -> None:
        """Hält an, wenn ein Bestand `ABWEICHUNG_WARTEN` lang gleich abweicht.

        Abweichungen, die eine laufende Order erklären kann, zählen nicht. Die Orders hat
        `_schritt` schon abgefragt.
        """
        erwartet = self.journal.expected_positions()
        for trade in papertrades(self.conn):
            if trade.ausgebucht_at is not None:
                erwartet[trade.ticker] = erwartet.get(trade.ticker, ZERO) - self._rest(trade)
        for verkauf in self._fremde_verkaeufe():
            erwartet[verkauf.ticker] = erwartet.get(verkauf.ticker, ZERO) + verkauf.filled_quantity
        self._bestand_holen(now)
        ergebnis = reconcile(erwartet, self._bestand)
        self.journal.close_forgotten(now)
        laufend = {e.ticker for e in self.journal.running()}
        self._abweichungen = {
            d: self._abweichungen.get(d, now)
            for d in ergebnis.differences if d.ticker not in laufend
        }
        for d, seit in self._abweichungen.items():
            if now - seit >= ABWEICHUNG_WARTEN:
                self._anhalten(f"Bestand weicht ab: {d.ticker}", now)

    def _fremde_verkaeufe(self) -> list[JournalEntry]:
        """Verkäufe von `notverkauf` ohne Papertrade: Ihren Kauf kennt das Journal nicht."""
        eigene = {r["order_id"] for r in self.conn.execute("SELECT order_id FROM dt_verkaeufe")}
        return [
            e for e in self.journal.entries()
            if e.side is Side.SELL and e.client_order_id not in eigene
        ]

    def _anhalten(self, grund: str, now: datetime) -> None:
        buch.sperrgrund_ergaenzen(self.conn, "halt", grund, now)

    # --- Verkäufe -----------------------------------------------------------------------

    def _laufende(self, ticker: str) -> list[JournalEntry]:
        return [e for e in self.journal.running() if e.ticker == ticker]

    def _positionen(self) -> list[Papertrade]:
        return [t for t in papertrades(self.conn) if t.offen]

    def _rest(self, trade: Papertrade) -> Decimal:
        """Gekaufte Stück, die nicht verkauft sind."""
        return trade.stueck - sum(
            (e.filled_quantity for _, e in self._verkaeufe(trade) if e is not None), ZERO
        )

    def _verkauf_ungeklaert(self, ticker: str) -> bool:
        return any(
            e.side is Side.SELL and e.ticker == ticker for e in self.journal.unresolved()
        )

    def _verkaeufe(self, trade: Papertrade) -> list[tuple[datetime, JournalEntry | None]]:
        """Sendezeit und Journaleintrag je Verkauf. Ohne Eintrag ging nichts hinaus."""
        return [
            (from_db_time(r["gesendet_at"]), self.journal.get(r["order_id"]))
            for r in self.conn.execute(
                "SELECT order_id, gesendet_at FROM dt_verkaeufe WHERE accession = ?"
                " ORDER BY gesendet_at, rowid", (trade.accession,),
            )
        ]

    def _haengende_verkaeufe(self, now: datetime, raeumen: bool) -> None:
        """Hält bei unklarem Ausgang an und storniert, was zu lange offen ist."""
        for eintrag in self.journal.running():
            if eintrag.side is not Side.SELL:
                continue
            if eintrag.status is OrderStatus.PENDING:
                if now - eintrag.created_at > UNGEKLAERT_WARTEN:
                    self._anhalten(_notverkauf_pruefen(eintrag.ticker), now)
            elif now - eintrag.created_at >= VERKAUF_WARTEN or (
                # Beim Räumen gesendete Verkäufe behalten ihre Wartezeit.
                raeumen and not _wird_geraeumt(eintrag.created_at)
            ):
                self._stornieren(eintrag.client_order_id, now)

    def _verkaeufe_abschliessen(self, now: datetime) -> None:
        for trade in self._positionen():
            eintraege = [e for _, e in self._verkaeufe(trade) if e is not None]
            if sum((e.filled_quantity for e in eintraege), ZERO) < trade.stueck:
                continue
            erloes = sum(
                (e.filled_quantity * e.avg_price for e in eintraege if e.filled_quantity), ZERO
            )
            self._aendern(trade.accession, erloes=str(erloes), verkauft_at=to_db_time(now))
            self._abschaltung_pruefen(now)

    def _faellige_verkaufen(self, now: datetime, raeumen: bool) -> None:
        heute = regeln.tag(now)
        faellig = []
        for trade in self._positionen():
            if trade.tag < heute:
                buch.stoerung(self.conn, heute, "Bestand über Nacht")
            if raeumen or trade.tag < heute or trade.gekauft_at + regeln.HALTEN <= now:
                faellig.append(trade)
        if not boerse_offen(now):
            self._fehlt.clear()
            return
        # Ein anderer Prozess kann den Trade ausgebucht oder verkauft haben.
        ticker = {t.ticker for t in faellig}
        self._fehlt = {t: seit for t, seit in self._fehlt.items() if t in ticker}
        gesperrt = set(buch.sperrgruende(self.conn, "halt"))
        # Nie versucht zuerst: Ein `NotSent` beendet den Schritt und träfe sonst immer dieselbe.
        faellig.sort(key=lambda t: max((zeit for zeit, _ in self._verkaeufe(t)), default=_NIE))
        abstand = MINDESTABSTAND if raeumen else VERKAUF_NEU
        for trade in faellig:
            # Auch vor dem Halt geht neben einem ungeklärten Verkauf kein zweiter hinaus.
            if (
                not self._verkauf_ungeklaert(trade.ticker)
                and _notverkauf_pruefen(trade.ticker) not in gesperrt
                and self._darf_senden(trade, now, abstand)
                and not self._bestand_fehlt(trade.ticker, now)
            ):
                self._verkaufen(trade, now, abstand)

    def _bestand_fehlt(self, ticker: str, now: datetime) -> bool:
        """Ob der Bestand nicht für alle offenen Trades in `ticker` reicht.

        Der Verkauf unterbleibt sofort, der Halt folgt wie beim Abgleich erst nach
        `ABWEICHUNG_WARTEN`: Die Liste des Brokers kann nachhinken.
        """
        if self._laufende(ticker):  # verändert den Bestand noch
            self._fehlt.pop(ticker, None)
            return False
        noetig = sum((self._rest(t) for t in self._positionen() if t.ticker == ticker), ZERO)
        # Ein älterer Stand genügt, um nicht zu verkaufen, aber nicht, um zu verkaufen.
        if self._bestand.get(ticker, ZERO) >= noetig and self._bestand_at != now:
            self._bestand_holen(now)
        if self._bestand.get(ticker, ZERO) >= noetig:
            self._fehlt.pop(ticker, None)
            return False
        if now - self._fehlt.setdefault(ticker, now) >= ABWEICHUNG_WARTEN:
            grund = f"Bestand fehlt: {ticker}"
            self._anhalten(grund, now)
            buch.stoerung(self.conn, regeln.tag(now), grund)
        return True

    def _darf_senden(self, trade: Papertrade, now: datetime, abstand: timedelta) -> bool:
        """Kein Verkauf läuft mehr, und der letzte ist mindestens `abstand` her."""
        return all(
            (e is None or e.status.is_final) and now - zeit >= abstand
            for zeit, e in self._verkaeufe(trade)
        )

    def _verkaufen(
        self, trade: Papertrade, now: datetime, abstand: timedelta,
        hoechstens: Decimal | None = None,
    ) -> JournalEntry | None:
        """Sendet den Rest der Position. None: Ein Verkauf läuft noch oder ist zu frisch."""
        bisher = len(self._verkaeufe(trade))  # zuerst: Ein späterer Verkauf fällt so auf
        if not self._darf_senden(trade, now, abstand):
            return None
        rest = self._rest(trade)
        stueck = rest if hoechstens is None else min(rest, hoechstens)
        return self._verkauf_senden(trade.ticker, stueck, trade.accession, now, bisher=bisher)

    def _verkauf_senden(
        self, ticker: str, stueck: Decimal, signal: str, now: datetime, *, bisher: int | None = None
    ) -> JournalEntry | None:
        """`bisher`: Zahl der Verkäufe, auf der `stueck` beruht. None: kein Papertrade."""
        order = Order(
            portfolio="daytrader", ticker=ticker, side=Side.SELL, quantity=stueck,
            created_at=now, signal_ids=(signal,), rationale=f"Daytrader {signal}",
        )
        if bisher is not None:
            # Lauf und `notverkauf` sind zwei Prozesse. Kam der andere zuvor, stimmt die Zahl
            # nicht mehr, und es geht nichts hinaus. Ebenso nach `ausbuchen`.
            with self.conn:
                angelegt = self.conn.execute(
                    "INSERT INTO dt_verkaeufe (order_id, accession, gesendet_at) SELECT ?, ?, ?"
                    " WHERE (SELECT COUNT(*) FROM dt_verkaeufe WHERE accession = ?) = ?"
                    " AND NOT EXISTS (SELECT 1 FROM dt_paper"
                    " WHERE accession = ? AND ausgebucht_at IS NOT NULL)",
                    (order.id, signal, to_db_time(now), signal, bisher, signal),
                ).rowcount
            if not angelegt:
                return None
        return self.journal.send(order, now)

    # --- Sperren ------------------------------------------------------------------------

    def _abschaltung_pruefen(self, now: datetime) -> None:
        if verlust(self.conn, seit=buch.freigegeben_seit(self.conn)) >= regeln.ABSCHALTUNG:
            # `status` zeigt den Text, darum ohne Betrag des Verlusts.
            buch.sperren(self.conn, "abschaltung", "Verlustgrenze erreicht", now)

    def _sperrgrund(self, now: datetime) -> str | None:
        # Zuerst: Weder ein Halt noch der Tagesverlust soll die Abschaltung verdecken.
        self._abschaltung_pruefen(now)
        if buch.sperre(self.conn, "abschaltung") is not None:
            return "abgeschaltet"
        if buch.sperre(self.conn, "halt") is not None:
            return "angehalten"
        if verlust(self.conn, tag=regeln.tag(now)) >= regeln.TAGESVERLUST:
            return "tagesverlust"
        return None

    def _gebunden(self, now: datetime) -> Decimal:
        """Vom Budget verbraucht: Käufe von heute, unverkaufter Bestand und offene Käufe.

        Ein offener Kauf zählt mit `JE_KAUF`, seine Kosten stehen noch nicht fest.
        """
        summe = Decimal(0)
        for t in papertrades(self.conn):
            if t.gekauft_at is not None:
                if t.offen or regeln.tag(t.gekauft_at) == regeln.tag(now):
                    summe += t.kosten
            elif t.kauf_id is not None and t.ohne_order is None:
                summe += regeln.JE_KAUF
        return summe

    def _brokerfehler(self, error: BrokerError, now: datetime) -> None:
        """Der Text sagt, ob Schlüssel, Abfragegrenze, Börse oder Netz schuld sind."""
        buch.stoerung(self.conn, regeln.tag(now), str(error) or "Alpaca nicht erreichbar")

    def _ohne_order(
        self, s: Sighting, now: datetime, grund: str,
        *, alter: float | None = None, dauer: float | None = None,
    ) -> str:
        self._anlegen(s, now, ohne_order=grund, alter=alter, dauer=dauer)
        return grund

    def _anlegen(
        self, s: Sighting, now: datetime, *, kauf_id: str | None = None,
        ohne_order: str | None = None, alter: float | None = None, dauer: float | None = None,
    ) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO dt_paper (accession, ticker, tag, kauf_id, ohne_order,"
                " preis_alter_s, preis_dauer_s) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (s.accession, s.ticker, regeln.tag(now).isoformat(), kauf_id, ohne_order,
                 alter, dauer),
            )

    def _aendern(self, accession: str, **werte: str | None) -> None:
        # Die Spaltennamen sind nur fester Text aus diesem Modul.
        spalten = ", ".join(f"{name} = ?" for name in werte)
        with self.conn:
            self.conn.execute(
                f"UPDATE dt_paper SET {spalten} WHERE accession = ?", (*werte.values(), accession)
            )


def _notverkauf_pruefen(ticker: str) -> str:
    """Grund eines Halts. Solange er steht, verkauft `schritt` diesen Ticker nicht."""
    return f"Notverkauf prüfen: {ticker}"


def _wird_geraeumt(now: datetime) -> bool:
    heute = sitzung(regeln.tag(now))
    return heute is not None and now >= heute[1] - regeln.RAEUMEN


def _zeit(value: str | None) -> datetime | None:
    return None if value is None else from_db_time(value)
