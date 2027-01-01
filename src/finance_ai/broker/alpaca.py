"""Alpaca über HTTP, nur für das Paper-Konto.

Echter Handel fehlt mit Absicht: Die Adresse des Paper-Kontos steht fest im Code
und lässt sich weder über ein Argument noch über die Umgebung ändern.

Am echten Paper-Konto ist noch nichts davon gelaufen. Felder und Statuscodes
stammen aus docs.alpaca.markets/us/reference (gelesen am 28.12.2026).

Regeln, die Geld und Schlüssel schützen:
- Kein Leerverkauf, kein Kauf auf Kredit, keine Order bei geschlossener Börse.
  Das alles ließe das Paper-Konto zu.
- Nach dem Senden gilt der Ausgang als unklar, solange Alpaca ihn nicht belegt.
- „Kennt der Broker nicht“ gilt nur bei einem 404 der API selbst (JSON), nicht bei
  der Fehlerseite eines Servers davor.
- In eine Adresse kommen nur geprüfte oder maskierte Teile.
- Umleitungen werden nicht befolgt: urllib nähme die Schlüssel zum neuen Ziel mit.
- Kein Fehlertext enthält Kopfzeilen oder Schlüssel.
"""

from __future__ import annotations

import http.client
import json
import re
import socket
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

from finance_ai.boersenzeiten import boerse_offen
from finance_ai.broker.api import (
    FREMD,
    ZERO,
    AbfrageLimit,
    BrokerError,
    BrokerOrder,
    NotSent,
    OrderStatus,
    OutcomeUnknown,
)
from finance_ai.config import AlpacaZugang
from finance_ai.core.models import Side

PAPER_URL = "https://paper-api.alpaca.markets"
DATEN_URL = "https://data.alpaca.markets"  # nur Kurse, hier gibt es keine Orders
TIMEOUT = 5  # Sekunden je Schritt am Socket (Verbinden, Lesen), nicht je Anfrage

_TICKER = re.compile(r"[A-Z]{1,6}(\.[A-Z]{1,2})?")
_ORDER_ID = re.compile(r"[A-Za-z0-9-]+")
_UNTER_MIKROSEKUNDEN = re.compile(r"(\.\d{6})\d+")

_STATUS = {
    "filled": OrderStatus.FILLED,
    "partially_filled": OrderStatus.PARTIALLY_FILLED,
    "canceled": OrderStatus.CANCELLED,
    "expired": OrderStatus.CANCELLED,
    "replaced": OrderStatus.CANCELLED,
    "rejected": OrderStatus.REJECTED,
} | dict.fromkeys(
    ("new", "accepted", "pending_new", "accepted_for_bidding", "pending_review", "pending_cancel",
     "pending_replace", "done_for_day", "stopped", "suspended", "calculated", "held"),
    OrderStatus.OPEN,
)


@dataclass(frozen=True, slots=True)
class Kurs:
    preis: Decimal
    zeit: datetime


# So lange gilt der Kurs aus `letzter_kurs` für die Prüfung vor dem nächsten Kauf.
KURS_GILT = timedelta(seconds=5)
# So weit darf ein Kurs vor der eigenen Uhr liegen. Mehr heißt: Die Uhr geht nach, und
# ein alter Kurs sähe frisch aus.
KURS_VORAUS = timedelta(seconds=5)


@dataclass(frozen=True, slots=True)
class Antwort:
    """`body` ist das gelesene JSON, der rohe Text bei unlesbarem JSON oder None ohne Inhalt."""

    status: int
    body: object


# Methode, URL, JSON-Körper. Wirft `Unerreichbar`, OSError oder HTTPException.
Transport = Callable[[str, str, dict | None], Antwort]


class Unerreichbar(Exception):
    """Die Anfrage ging nachweislich nicht hinaus."""


class AlpacaBroker:
    def __init__(
        self, zugang: AlpacaZugang, *, transport: Transport | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        je_kauf: Decimal | None = None, kurs_alter: timedelta | None = None,
    ):
        """`je_kauf` und `kurs_alter`: Grenzen für jeden Kauf am letzten Kurs vor dem Senden."""
        self._zugang = zugang
        self._transport = transport or _http(zugang)
        self._clock = clock
        self._je_kauf = je_kauf
        self._kurs_alter = kurs_alter
        # Ticker, Kurs und Zeitpunkt der letzten Abfrage, bis ein Kauf sie verbraucht.
        self._gelesen: tuple[str, Kurs, datetime] | None = None

    # --- Schnittstelle `KuendbarerBroker` -----------------------------------------------

    def account_value(self) -> Decimal:
        return self._konto("equity")

    def cash(self) -> Decimal:
        return self._konto("cash")

    def positions(self) -> dict[str, Decimal]:
        """Alles außer US-Aktien steht unter `FREMD:…`: Es soll auffallen, statt zu fehlen."""
        antwort = self._abfrage("GET", f"{PAPER_URL}/v2/positions")
        if antwort.status != 200 or not isinstance(antwort.body, list):
            raise self._fehler(antwort)
        result: dict[str, Decimal] = {}
        for eintrag in antwort.body:
            symbol = _text(eintrag, "symbol")
            fremd = _text(eintrag, "asset_class") != "us_equity"
            stueck = _zahl(eintrag, "qty")
            if stueck:
                result[FREMD + symbol if fremd else symbol] = stueck
        return result

    def place_order(
        self, client_order_id: str, ticker: str, side: Side, quantity: Decimal
    ) -> BrokerOrder:
        side = Side(side)

        def abgelehnt(grund: str) -> BrokerOrder:
            return BrokerOrder(client_order_id, ticker, side, quantity, OrderStatus.REJECTED,
                               reason=grund)

        try:
            hindernis = self._hindernis(ticker, side, quantity)
        except BrokerError as error:
            raise NotSent(str(error)) from error
        if hindernis is not None:
            return abgelehnt(f"nicht gesendet: {hindernis}")

        order = {"symbol": ticker, "qty": str(int(quantity)), "side": side.value,
                 "type": "market", "time_in_force": "day", "client_order_id": client_order_id}
        try:
            antwort = self._transport("POST", f"{PAPER_URL}/v2/orders", order)
        except Unerreichbar as error:
            raise NotSent(self._netzfehler(error)) from None
        except (OSError, http.client.HTTPException) as error:
            raise OutcomeUnknown(self._netzfehler(error)) from None
        if antwort.status == 429:
            raise NotSent(self._meldung(antwort)) from self._fehler(antwort)
        try:
            if antwort.status in (403, 422) and isinstance(antwort.body, dict):
                # 422 kann auch heißen, dass es die Order unter dieser ID schon gibt.
                bekannt = self.order_status(client_order_id) if antwort.status == 422 else None
                return bekannt or abgelehnt(self._meldung(antwort))
            return self._stand(antwort, client_order_id)
        except BrokerError as error:
            raise OutcomeUnknown(str(error)) from error

    def order_status(
        self, client_order_id: str, *, seit: datetime | None = None,
        stueck: Decimal | None = None,
    ) -> BrokerOrder | None:
        # Die Abfrage über die ID nennt in der Doku keine Zeitgrenze, `seit` spielt keine Rolle.
        antwort = self._abfrage(
            "GET", f"{PAPER_URL}/v2/orders:by_client_order_id"
                   f"?client_order_id={quote(client_order_id, safe='')}")
        return None if _unbekannt(antwort) else self._stand(antwort, client_order_id)

    def cancel_order(self, client_order_id: str) -> BrokerOrder | None:
        stand = self.order_status(client_order_id)
        if stand is None or stand.status.is_final:
            return stand
        # 422: nicht mehr stornierbar, etwa weil sie gerade ausgeführt wurde.
        antwort = self._abfrage(
            "DELETE", f"{PAPER_URL}/v2/orders/{quote(stand.broker_order_id, safe='')}")
        if _unbekannt(antwort):
            return None
        if antwort.status not in (204, 422):
            raise self._fehler(antwort)
        return self.order_status(client_order_id)

    # --- Kurs ---------------------------------------------------------------------------

    def letzter_kurs(self, ticker: str) -> Kurs | None:
        """Letzter Handel an der Börse IEX. None: kein Kurs oder kein gültiger Ticker."""
        if not _TICKER.fullmatch(ticker):
            return None
        antwort = self._abfrage(
            "GET", f"{DATEN_URL}/v2/stocks/{quote(ticker, safe='')}/trades/latest?feed=iex")
        # 400 heißt hier: Die Kurs-API kennt den Ticker nicht. Das ändert kein neuer Versuch.
        if antwort.status in (400, 404) and isinstance(antwort.body, dict):
            return None
        if antwort.status != 200 or not isinstance(antwort.body, dict):
            raise self._fehler(antwort)
        trade = antwort.body.get("trade")
        if trade is None:
            return None
        preis = _zahl(trade, "p")
        if preis <= 0:
            raise BrokerError(f"Alpaca meldet für {ticker} keinen brauchbaren Kurs")
        kurs = Kurs(preis, _zeit(_text(trade, "t")))
        self._gelesen = (ticker, kurs, self._clock())
        return kurs

    def _kurs_fuer_kauf(self, ticker: str) -> Kurs | None:
        """Der Kurs, aus dem der Aufrufer gerade die Stückzahl berechnet hat, sonst ein neuer.

        An einem zweiten Kurs fielen Käufe bevorzugt dann aus, wenn der Preis steigt.
        """
        gelesen, self._gelesen = self._gelesen, None
        if gelesen is not None:
            gelesener_ticker, kurs, zeit = gelesen
            if gelesener_ticker == ticker and self._clock() - zeit <= KURS_GILT:
                return kurs
        kurs = self.letzter_kurs(ticker)
        self._gelesen = None
        return kurs

    # --- Vor dem Senden -----------------------------------------------------------------

    def _hindernis(self, ticker: str, side: Side, quantity: Decimal) -> str | None:
        """Warum die Order nie hinausgehen darf. `BrokerError`: nur gerade jetzt nicht."""
        if not _TICKER.fullmatch(ticker):
            return "Ticker hat eine unbekannte Schreibweise"
        if not quantity.is_finite() or quantity <= 0 or quantity != quantity.to_integral_value():
            return "Es gehen nur ganze Stück"
        if not boerse_offen(self._clock()):
            raise BrokerError("Die Börse ist geschlossen oder schließt gleich")
        if side is Side.SELL:
            bestand = self.positions().get(ticker, ZERO)
            if quantity > bestand:
                return f"Nur {bestand} Stück {ticker} im Bestand, kein Leerverkauf"
            return None
        kurs = self._kurs_fuer_kauf(ticker)
        if kurs is None:
            return f"Kein Kurs für {ticker}"
        betrag = quantity * kurs.preis
        if betrag > self.cash():
            return "Nicht genug Bargeld, kein Kauf auf Kredit"
        if self._je_kauf is not None and betrag > self._je_kauf:
            return f"Kurs gestiegen, die Order läge über {self._je_kauf} USD"
        # Nach der letzten Abfrage: Auch Kurs und Bargeld brauchen Zeit.
        if self._kurs_alter is not None:
            alter = self._clock() - kurs.zeit
            if alter > self._kurs_alter:
                return f"Kurs älter als {self._kurs_alter.total_seconds():.0f} Sekunden"
            if alter < -KURS_VORAUS:
                return "Kurs liegt in der Zukunft, die Uhr des Rechners geht nach"
        return None

    # --- Anfragen und Antworten ---------------------------------------------------------

    def _abfrage(self, methode: str, url: str) -> Antwort:
        """Alles außer dem Senden einer Order: Jede Störung ist ein `BrokerError`."""
        try:
            return self._transport(methode, url, None)
        except (Unerreichbar, OSError, http.client.HTTPException) as error:
            raise BrokerError(self._netzfehler(error)) from None

    def _konto(self, feld: str) -> Decimal:
        antwort = self._abfrage("GET", f"{PAPER_URL}/v2/account")
        if antwort.status != 200:
            raise self._fehler(antwort)
        return _zahl(antwort.body, feld)

    def _stand(self, antwort: Antwort, client_order_id: str) -> BrokerOrder:
        if antwort.status != 200:
            raise self._fehler(antwort)
        order = antwort.body
        if _text(order, "client_order_id") != client_order_id:
            raise BrokerError("Alpaca antwortet mit einer anderen Order")
        # Eine leere Kennung träfe beim Stornieren alle Orders des Kontos.
        nummer = _text(order, "id")
        if not _ORDER_ID.fullmatch(nummer):
            raise BrokerError("Alpaca meldet die Order ohne brauchbare Kennung")
        status = _STATUS.get(_text(order, "status"))
        if status is None:
            raise BrokerError("Alpaca meldet einen unbekannten Status der Order")
        seite = _text(order, "side")
        if seite not in ("buy", "sell"):
            raise BrokerError("Alpaca meldet die Order ohne Kauf oder Verkauf")
        stueck, ausgefuehrt = _zahl(order, "qty"), _zahl(order, "filled_qty")
        preis = None if order.get("filled_avg_price") is None else _zahl(order, "filled_avg_price")
        if (ausgefuehrt and preis is None) or (
            status is OrderStatus.FILLED and ausgefuehrt != stueck
        ):
            raise BrokerError("Ausführung und Status der Order passen bei Alpaca nicht zusammen")
        if status is OrderStatus.OPEN and ausgefuehrt:
            status = OrderStatus.PARTIALLY_FILLED
        return BrokerOrder(client_order_id, _text(order, "symbol"), Side(seite), stueck, status,
                           filled_quantity=ausgefuehrt, avg_price=preis, broker_order_id=nummer,
                           # Einen Grund nennt Alpaca in der Order nicht.
                           reason="Alpaca meldet rejected" if status is OrderStatus.REJECTED else "")

    def _fehler(self, antwort: Antwort) -> BrokerError:
        art = AbfrageLimit if antwort.status == 429 else BrokerError
        return art(self._meldung(antwort))

    def _meldung(self, antwort: Antwort) -> str:
        message = antwort.body.get("message") if isinstance(antwort.body, dict) else None
        return self._geschwaerzt(f"Alpaca {antwort.status}: {message or 'Antwort nicht lesbar'}")

    def _netzfehler(self, error: Exception) -> str:
        return self._geschwaerzt(f"Alpaca nicht erreichbar, {type(error).__name__}: {error}")

    def _geschwaerzt(self, text: str) -> str:
        """Für den Fall, dass eine Antwort oder ein Fehler einen Schlüssel wiederholt."""
        for wert in (self._zugang.key, self._zugang.secret):
            text = text.replace(wert, "***")
        return text


def _unbekannt(antwort: Antwort) -> bool:
    return antwort.status == 404 and isinstance(antwort.body, dict)


def _text(eintrag: object, feld: str) -> str:
    wert = eintrag.get(feld) if isinstance(eintrag, dict) else None
    if not isinstance(wert, str):
        raise BrokerError(f"In der Antwort von Alpaca fehlt {feld}")
    return wert


def _zahl(eintrag: object, feld: str) -> Decimal:
    wert = eintrag.get(feld) if isinstance(eintrag, dict) else None
    try:
        zahl = Decimal(str(wert))
    except InvalidOperation:
        zahl = None
    if zahl is None or not zahl.is_finite():
        raise BrokerError(f"In der Antwort von Alpaca ist {feld} keine Zahl")
    return zahl


def _zeit(text: str) -> datetime:
    try:
        zeit = datetime.fromisoformat(_UNTER_MIKROSEKUNDEN.sub(r"\1", text))
    except ValueError:
        zeit = None
    if zeit is None or zeit.utcoffset() is None:
        raise BrokerError("Alpaca meldet einen Kurs ohne brauchbare Zeit")
    return zeit


# --- Transport über urllib --------------------------------------------------------------


class _KeineUmleitung(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _http(zugang: AlpacaZugang) -> Transport:
    opener = urllib.request.build_opener(_KeineUmleitung)
    kopf = {"APCA-API-KEY-ID": zugang.key, "APCA-API-SECRET-KEY": zugang.secret,
            "Accept": "application/json", "Content-Type": "application/json"}

    def senden(methode: str, url: str, body: dict | None) -> Antwort:
        daten = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(url, data=daten, headers=kopf, method=methode)
        try:
            with opener.open(request, timeout=TIMEOUT) as response:
                return Antwort(response.status, _json(response.read()))
        except urllib.error.HTTPError as error:
            with error:
                return Antwort(error.code, _json(error.read()))
        except urllib.error.URLError as error:
            # Nur diese beiden belegen, dass keine Verbindung zustande kam.
            if isinstance(error.reason, (socket.gaierror, ConnectionRefusedError)):
                raise Unerreichbar(str(error.reason)) from error
            raise

    return senden


def _json(inhalt: bytes) -> object:
    if not inhalt:
        return None
    try:
        return json.loads(inhalt, parse_float=Decimal)
    except ValueError:
        return inhalt.decode("utf-8", errors="replace")
