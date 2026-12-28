"""Paper-Käufe und Verlustgrenzen.

Jede Sichtung bekommt höchstens eine Zeile in `dt_paper`, und die entsteht vor dem
Senden: Auch nach einem Absturz geht für sie keine zweite Order hinaus. Orders
laufen nur über das `OrderJournal`. Verluste zählen nur aus den eigenen
Ausführungen, nie aus dem Kontowert.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Protocol

from finance_ai.broker.alpaca import Kurs
from finance_ai.broker.api import BrokerError, KuendbarerBroker, NotSent, OrderStatus
from finance_ai.broker.journal import OrderJournal
from finance_ai.core.models import Order, Side
from finance_ai.core.storage import from_db_time, to_db_time
from finance_ai.daytrader import buch, regeln
from finance_ai.latency.sightings import Sighting

KONTO = "daytrader-paper"
KAUF_WARTEN = timedelta(seconds=20)

_NICHT_ERREICHBAR = "broker_nicht_erreichbar"


class Kursquelle(Protocol):
    def letzter_kurs(self, ticker: str) -> Kurs | None: ...


@dataclass(frozen=True, slots=True)
class Papertrade:
    accession: str
    ticker: str
    kauf_id: str | None  # None: Es ging nachweislich keine Order hinaus
    stueck: Decimal  # ausgeführte Stück, 0 ohne Ausführung
    kosten: Decimal
    gekauft_at: datetime | None  # None ohne `ohne_order`: Ausgang noch offen
    erloes: Decimal | None
    verkauft_at: datetime | None
    ohne_order: str | None
    preis_alter_s: float | None  # Alter des Kurses, mit dem die Stückzahl gerechnet wurde
    preis_dauer_s: float | None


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
            kauf_id=r["kauf_id"],
            stueck=Decimal(r["stueck"]),
            kosten=Decimal(r["kosten"]),
            gekauft_at=_zeit(r["gekauft_at"]),
            erloes=None if r["erloes"] is None else Decimal(r["erloes"]),
            verkauft_at=_zeit(r["verkauft_at"]),
            ohne_order=r["ohne_order"],
            preis_alter_s=r["preis_alter_s"],
            preis_dauer_s=r["preis_dauer_s"],
        )
        for r in conn.execute(query + " ORDER BY rowid", params)
    ]


def verlust(
    conn: sqlite3.Connection, *, tag: date | None = None, seit: datetime | None = None
) -> Decimal:
    """Kosten minus Erlös der abgeschlossenen Trades, Gewinne gegengerechnet, mindestens 0.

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
    return max(summe, Decimal(0))


class PaperHandel:
    """Die Orders neben dem Schattenbuch (`lauf.Handel`)."""

    def __init__(self, conn: sqlite3.Connection, broker: KuendbarerBroker, kurse: Kursquelle):
        self.conn = conn
        self.broker = broker
        self.kurse = kurse
        self.journal = OrderJournal(conn, broker, KONTO)

    def kaufen(self, s: Sighting, now: datetime) -> str | None:
        """None: Eine Order ging hinaus. Sonst der Grund dagegen."""
        row = self.conn.execute(
            "SELECT ohne_order FROM dt_paper WHERE accession = ?", (s.accession,)
        ).fetchone()
        if row is not None:
            return row["ohne_order"]

        grund = self._sperrgrund(now)
        if grund is not None:
            return self._ohne_order(s, now, grund)

        begonnen = time.monotonic()
        try:
            kurs = self.kurse.letzter_kurs(s.ticker)
        except BrokerError:
            self._nicht_erreichbar(now)
            return self._ohne_order(s, now, _NICHT_ERREICHBAR)
        dauer = time.monotonic() - begonnen
        if kurs is None:
            return self._ohne_order(s, now, "kein_kurs", dauer=dauer)
        messung = {"alter": (now - kurs.zeit).total_seconds(), "dauer": dauer}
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
        except NotSent:
            self._nicht_erreichbar(now)
            self._aendern(s.accession, kauf_id=None, ohne_order=_NICHT_ERREICHBAR)
            return _NICHT_ERREICHBAR
        except BrokerError:
            # Die Absicht steht im Journal, der Ausgang ist offen: `schritt` klärt ihn.
            self._nicht_erreichbar(now)
            return _NICHT_ERREICHBAR
        if eintrag.status is OrderStatus.REJECTED:
            grund = f"abgelehnt: {eintrag.reason}"
            self._aendern(s.accession, ohne_order=grund)
            return grund
        return None

    def schritt(self, now: datetime) -> None:
        """Klärt offene Käufe und storniert, was nach `KAUF_WARTEN` noch läuft."""
        self.journal.sync(now)
        for trade in papertrades(self.conn):
            if trade.kauf_id is not None and trade.gekauft_at is None and trade.ohne_order is None:
                self._kauf_abschliessen(trade, now)

    def _kauf_abschliessen(self, trade: Papertrade, now: datetime) -> None:
        eintrag = self.journal.get(trade.kauf_id)
        if (
            eintrag is not None
            and not eintrag.status.is_final
            and now - eintrag.created_at >= KAUF_WARTEN
        ):
            try:
                self.broker.cancel_order(trade.kauf_id)
            except BrokerError:
                self._nicht_erreichbar(now)
                return
            self.journal.sync(now)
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

    def _sperrgrund(self, now: datetime) -> str | None:
        if buch.sperre(self.conn, "halt") is not None:
            return "angehalten"
        # Vor dem Tagesverlust: Die Abschaltung soll sofort stehen, nicht erst am nächsten Tag.
        if (
            buch.sperre(self.conn, "abschaltung") is None
            and verlust(self.conn, seit=buch.freigegeben_seit(self.conn)) >= regeln.ABSCHALTUNG
        ):
            # `status` zeigt den Text, darum ohne Betrag des Verlusts.
            buch.sperren(self.conn, "abschaltung", "Verlustgrenze erreicht", now)
        if buch.sperre(self.conn, "abschaltung") is not None:
            return "abgeschaltet"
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
                if t.verkauft_at is None or regeln.tag(t.gekauft_at) == regeln.tag(now):
                    summe += t.kosten
            elif t.kauf_id is not None and t.ohne_order is None:
                summe += regeln.JE_KAUF
        return summe

    def _nicht_erreichbar(self, now: datetime) -> None:
        buch.stoerung(self.conn, regeln.tag(now), "Alpaca nicht erreichbar")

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


def _zeit(value: str | None) -> datetime | None:
    return None if value is None else from_db_time(value)
