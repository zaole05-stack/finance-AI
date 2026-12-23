"""Lebenszeichen an einen Wächter außerhalb des Laptops (WEG-ZUM-ECHTEN-GELD.md, Abschnitt 6).

Ein Programm kann nicht selbst melden, dass es nicht läuft. Deshalb ruft jeder
`lauf` am Ende eine Adresse bei healthchecks.io auf. Bleibt der Aufruf aus,
schickt der Dienst einen Push (Einrichtung: docs/BETRIEB.md).

Das Lebenszeichen heißt nur „das Programm ist durchgelaufen“. Es geht auch
hinaus, wenn im Protokoll ein Fehler steht, und enthält keine Daten des Laufs.

Wer die Adresse kennt, kann selbst Lebenszeichen senden. Sie steht deshalb in
keiner Meldung und in keiner Ausnahme.
"""

from __future__ import annotations

import urllib.error
import urllib.request

TIMEOUT_SECONDS = 10


class HeartbeatError(RuntimeError):
    """Das Lebenszeichen ist nicht angekommen. Der Text nennt die Adresse nicht."""


def send_heartbeat(url: str) -> None:
    """Ruft die Adresse einmal auf. Ohne Wiederholung: Der nächste Lauf sendet wieder."""
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT_SECONDS) as response:
            answer = response.read(200).decode("utf-8", errors="replace").strip()
    except urllib.error.HTTPError as error:
        error.close()
        raise HeartbeatError(f"HTTP {error.code}") from None
    except Exception as error:  # noqa: BLE001  Netz und Adresse werfen Verschiedenes
        raise HeartbeatError(f"Dienst nicht erreichbar, {type(error).__name__}") from None
    # healthchecks.io antwortet auch bei unbekannter Kennung mit 200: „OK (not found)“.
    if answer == "OK":
        return
    if answer.startswith("OK ("):
        raise HeartbeatError(answer[3:].strip("()"))
    raise HeartbeatError("unerwartete Antwort")
