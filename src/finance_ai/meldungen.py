"""Postausgang für Mail und Push (WEG-ZUM-ECHTEN-GELD.md, Abschnitt 6).

`melden` legt eine Meldung in der Datenbank ab, `zustellen` schickt am Ende des
Laufs alles Offene hinaus. Getrennt, damit ein Ausfall des Maildiensts weder
den Lauf stört noch die Meldung verschluckt: Der nächste Lauf versucht es
wieder. Der Schlüssel sorgt dafür, dass ein Ereignis nur einmal gemeldet wird.

Zugangsdaten kommen nur aus der `.env` und stehen in keiner Fehlermeldung.
Welcher Push-Dienst es wird, ist offen. `HttpPostKanal` ist deshalb vorläufig.
"""

from __future__ import annotations

import smtplib
import sqlite3
import ssl
import urllib.error
import urllib.request
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from email.message import EmailMessage
from typing import Protocol

from finance_ai.config import MailSettings, MissingSetting, mail_settings, push_url
from finance_ai.core.storage import from_db_time, to_db_time

MAIL, PUSH = "mail", "push"
TIMEOUT_SECONDS = 10
# Danach ist eine Warnung überholt. Sie bleibt im Postausgang sichtbar.
MAX_AGE = timedelta(days=3)
# Diese Zustände bleiben, bis jemand eingreift. Ihre Meldung veraltet nicht.
ABWEICHUNG, ABSCHALTUNG = "abweichung:", "abschaltung:"
BLEIBT = (ABWEICHUNG, ABSCHALTUNG)


class KanalFehler(RuntimeError):
    """Nicht zugestellt. Der Text enthält weder Adresse noch Zugangsdaten."""


class Kanal(Protocol):
    def send(self, betreff: str, text: str) -> None: ...


@dataclass(frozen=True, slots=True)
class Meldung:
    id: int
    account: str
    key: str
    kanal: str
    betreff: str
    text: str
    created_at: datetime
    versuche: int
    last_error: str | None


def melden(
    conn: sqlite3.Connection, account: str, key: str, kanaele: Iterable[str],
    betreff: str, text: str, now: datetime,
) -> bool:
    """Legt die Meldung je Kanal ab. False, wenn es sie unter dem Schlüssel schon gibt."""
    with conn:
        before = conn.total_changes
        conn.executemany(
            "INSERT INTO meldungen (account, key, kanal, betreff, text, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (account, key, kanal) DO NOTHING",
            [(account, key, kanal, betreff, text, to_db_time(now)) for kanal in kanaele],
        )
        return conn.total_changes > before


def offene(conn: sqlite3.Connection, account: str | None = None) -> list[Meldung]:
    """Nicht zugestellte Meldungen, älteste zuerst."""
    rows = conn.execute(
        "SELECT * FROM meldungen WHERE sent_at IS NULL AND (? IS NULL OR account = ?) ORDER BY id",
        (account, account),
    ).fetchall()
    return [
        Meldung(r["id"], r["account"], r["key"], r["kanal"], r["betreff"], r["text"],
                from_db_time(r["created_at"]), r["versuche"], r["last_error"])
        for r in rows
    ]


def zuruecknehmen(conn: sqlite3.Connection, account: str, zustand: str) -> None:
    """Löscht nicht zugestellte Meldungen zu einem Zustand, der vorbei ist.

    `zustand` ist einer aus `BLEIBT`. Ohne eigene Transaktion, der Aufrufer hat eine.
    """
    conn.execute(
        "DELETE FROM meldungen WHERE account = ? AND key LIKE ? AND sent_at IS NULL",
        (account, zustand + "%"),
    )


def zu_alt(m: Meldung, now: datetime) -> bool:
    return now - m.created_at > MAX_AGE and not m.key.startswith(BLEIBT)


def zustellen(conn: sqlite3.Connection, kanaele: Mapping[str, Kanal], now: datetime) -> int:
    """Schickt offene Meldungen hinaus, gibt die Anzahl der zugestellten zurück.

    Wirft nicht wegen eines Kanals. Scheitert einer, ist für diesen Lauf Schluss
    mit ihm, sonst wartete der Lauf für jede Meldung einzeln auf das Zeitlimit.
    """
    sent, broken = 0, set()
    for m in offene(conn):
        kanal = kanaele.get(m.kanal)
        if kanal is None or m.kanal in broken or zu_alt(m, now):
            continue
        try:
            kanal.send(m.betreff, m.text)
        except Exception as error:  # noqa: BLE001  jeder Kanal wirft anderes
            broken.add(m.kanal)
            reason = str(error) if isinstance(error, KanalFehler) else type(error).__name__
            with conn:
                conn.execute(
                    "UPDATE meldungen SET versuche = versuche + 1, last_error = ? WHERE id = ?",
                    (reason, m.id),
                )
            continue
        with conn:
            conn.execute(
                "UPDATE meldungen SET versuche = versuche + 1, last_error = NULL, sent_at = ?"
                " WHERE id = ?",
                (to_db_time(now), m.id),
            )
        sent += 1
    return sent


class SmtpKanal:
    def __init__(self, settings: MailSettings):
        self._s = settings

    def send(self, betreff: str, text: str) -> None:
        s = self._s
        message = EmailMessage()
        message["Subject"] = " ".join(betreff.split())
        message["From"], message["To"] = s.sender, s.to
        message.set_content(text)
        context = ssl.create_default_context()
        try:
            if s.port == 465:
                server = smtplib.SMTP_SSL(s.host, s.port, timeout=TIMEOUT_SECONDS, context=context)
            else:
                server = smtplib.SMTP(s.host, s.port, timeout=TIMEOUT_SECONDS)
            with server:
                if s.port != 465:
                    server.starttls(context=context)
                server.login(s.user, s.password)
                server.send_message(message)
        except Exception as error:  # noqa: BLE001  Netz, TLS und SMTP werfen Verschiedenes
            code = getattr(error, "smtp_code", "")
            raise KanalFehler(f"Mail: {type(error).__name__} {code}".strip()) from None


class _KeineUmleitung(urllib.request.HTTPRedirectHandler):
    """urllib folgt einer Umleitung mit GET ohne Inhalt. Die Meldung wäre verloren."""

    def redirect_request(self, *args, **kwargs):
        return None


class HttpPostKanal:
    """Schickt den Text per POST an eine geheime Adresse. Vorläufig (Modultext)."""

    def __init__(self, url: str):
        self._url = url

    def send(self, betreff: str, text: str) -> None:
        request = urllib.request.Request(
            self._url, data=f"{betreff}\n{text}".encode(), method="POST",
            headers={"Content-Type": "text/plain; charset=utf-8"},
        )
        try:
            opener = urllib.request.build_opener(_KeineUmleitung)
            with opener.open(request, timeout=TIMEOUT_SECONDS):
                pass
        except urllib.error.HTTPError as error:
            error.close()
            raise KanalFehler(f"HTTP {error.code}") from None
        except Exception as error:  # noqa: BLE001
            raise KanalFehler(f"Dienst nicht erreichbar, {type(error).__name__}") from None


def kanaele_aus_env() -> tuple[dict[str, Kanal], list[str]]:
    """Eingerichtete Kanäle und Hinweise zu unbrauchbaren Einstellungen."""
    kanaele: dict[str, Kanal] = {}
    hinweise = []
    for name, read, make in ((MAIL, mail_settings, SmtpKanal), (PUSH, push_url, HttpPostKanal)):
        try:
            settings = read()
        except MissingSetting as error:
            hinweise.append(str(error))
            continue
        if settings:
            kanaele[name] = make(settings)
    return kanaele, hinweise


def geld(value: Decimal) -> str:
    return f"{value:,.2f}".translate(str.maketrans(",.", ".,"))


def prozent(ratio: Decimal) -> str:
    return f"{ratio * 100:+.1f} %".replace(".", ",")
