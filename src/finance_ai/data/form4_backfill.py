"""Nachladen der Insider-Historie aus den Tagesindizes der SEC (Bereich A).

Die Quartalsdatensätze (`sec_insider_history.py`) erscheinen erst nach
Quartalsende, der laufende Scan sieht Meldungen erst ab dem Teststart. Was
dazwischen gemeldet wurde, fehlt in `insider_trades`. Ab dem 01.01. des
Folgejahrs zählt dieses Jahr für die Einstufung (Beschlüsse 13 bis 15 in
docs/BEREICH-A.md): Wer nur in den fehlenden Wochen handelte, wäre dann
`unclassified`, und wessen gemeinsamer Monat in der Lücke liegt,
`opportunistic` statt `routine`.

`load_day` holt für einen Tag jede Form-4-Meldung aus dem Tagesindex und
speichert ihre Käufe und Verkäufe mit denselben Regeln wie der laufende Scan
(`form4_history.filing_trades`). Als bekannt gilt eine Meldung ab ihrer
Annahme bei der SEC, nicht ab dem Nachladen.

Eigenheiten:
- Ein Tag darf beliebig oft geladen werden. Vorhandene Zeilen bleiben, auch
  wenn sie aus dem Quartalsdatensatz stammen.
- Korrekturen (4/A) fehlen, wie im Scan. Der Quartalsdatensatz enthält sie.
  Ein nachgeladener Tag gilt deshalb nicht als geladenes Quartal.
- Eine Meldung, die sich nicht abrufen oder nicht lesen lässt, wird genannt
  und übersprungen. Scheitern mehrere Abrufe in Folge am Netz, bricht der Tag
  ab, statt jede weitere Meldung einzeln mit Wiederholungen zu versuchen.
- Jede Meldung ist ein Abruf. Im Quartalsdatensatz 2025q4 hatte ein Werktag
  zwischen 185 und 1590 Form-4-Meldungen (Median 555), am Wochenende keine.
  Ein veröffentlichter Index ganz ohne Form 4 ist deshalb verdächtig; das
  beurteilt der Aufrufer (`DayLoad.filings == 0`).
- Der Befehl ruft mit `REQUEST_INTERVAL` ab, weit unter der Grenze der SEC
  von 10 Abrufen je Sekunde: Die Grenze gilt je Absender, und der stündliche
  Lauf sowie die Latenzmessung rufen gleichzeitig ab. Die Dauer mit echten
  Antwortzeiten ist nicht gemessen.
"""

from __future__ import annotations

import http.client
import sqlite3
from dataclasses import dataclass
from datetime import date

from finance_ai.core.insider_history import save_trades
from finance_ai.data.form4_history import filing_trades
from finance_ai.data.sec_edgar import (
    EdgarClient,
    daily_index_url,
    parse_form4_index,
    parse_submission,
)

# So viele am Netz gescheiterte Abrufe in Folge beenden den Tag.
MAX_FAILURES_IN_A_ROW = 5
# Sekunden zwischen zwei Abrufen: höchstens 2 je Sekunde, wie `latency owners`.
REQUEST_INTERVAL = 0.5


@dataclass(frozen=True, slots=True)
class DayLoad:
    day: date
    published: bool  # False: Es gibt (noch) keinen Tagesindex.
    filings: int = 0  # Form-4-Meldungen im Index
    new: int = 0  # neu gespeicherte Trades
    skipped: int = 0  # Trades oder Personen, die die Historie auslässt
    failed: tuple[str, ...] = ()  # „Meldungsnummer: Grund“


def load_day(
    conn: sqlite3.Connection,
    client: EdgarClient,
    day: date,
    max_failures: int = MAX_FAILURES_IN_A_ROW,
) -> DayLoad:
    """Speichert die Käufe und Verkäufe aller Form-4-Meldungen eines Tages."""
    index = client.get(daily_index_url(day))
    if index is None:
        return DayLoad(day, published=False)
    refs = parse_form4_index(index)
    new = skipped = in_a_row = 0
    failed: list[str] = []
    for ref in refs:
        try:
            text = client.get(ref.txt_url)
        # Eine mitten abgebrochene Antwort (IncompleteRead) ist kein OSError.
        except (OSError, http.client.HTTPException) as error:
            in_a_row += 1
            if in_a_row >= max_failures:
                raise OSError(
                    f"{in_a_row} Abrufe in Folge gescheitert, zuletzt {ref.accession}: {error}"
                ) from error
            failed.append(f"{ref.accession}: {error}")
            continue
        in_a_row = 0
        if text is None:
            failed.append(f"{ref.accession}: bei der SEC nicht gefunden")
            continue
        try:
            result = filing_trades(parse_submission(ref, text))
        except ValueError as error:
            failed.append(f"{ref.accession}: {error}")
            continue
        if result.trades:
            new += save_trades(conn, result.trades)
        skipped += result.skipped
    return DayLoad(day, True, len(refs), new, skipped, tuple(failed))
