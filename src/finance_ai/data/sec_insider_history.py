"""Vorab-Laden der Insider-Historie aus den Quartalsdatensätzen der SEC (Bereich A).

Füllt die Tabelle `insider_trades` (core/insider_history.py) für den
Routine-Filter, Beschlüsse 13 und 14 in docs/BEREICH-A.md. Gelesen werden
dieselben ZIP-Dateien wie in `sec_insider_datasets.py`, aber je meldender
Person mit ihrer Owner-CIK (`RPTOWNERCIK`), nicht je Meldung.

Was geladen wird:
- Form 4 und Korrekturen (4/A), wie in latency/insider_history.py. Eine
  Korrektur wiederholt Trades. Meist ist das unschädlich, denn die Regel
  fragt nur, in welchen Monaten gehandelt wurde. Bekannte Schwäche: Berichtigt
  die Korrektur das Handelsdatum in einen anderen Monat, bleiben beide Monate
  stehen. Die Person wirkt dann eher wie ein Routine-Händler.
- Nur Käufe und Verkäufe am Markt (Codes P und S), aber jeder Größe. Andere
  Codes (Zuteilung, Optionsausübung, Schenkung) nutzt die Regel nicht. Mit
  ihnen wäre die Tabelle etwa zehnmal so groß, und sie wird täglich gesichert.
- Gemeinsame Meldungen stehen je Person einmal in der Tabelle.

Unterschiede zum XML einer Meldung:
- Es gibt nur das Meldedatum. Als Zeitpunkt gilt 17:30 Uhr New York am
  Meldetag, der späteste mögliche Annahmezeitpunkt. So zählt keine Meldung
  früher als in Wirklichkeit.
- Fehlt der Preis (er steht dann in einer Fußnote), wird 0 gespeichert. Der
  Trade zählt für das Muster der Monate trotzdem. `form4.parse_form4` lässt
  solche Transaktionen weg. Der laufende Scan muss sie für die Historie
  ebenfalls behalten, sonst weichen Vorab-Laden und Scan voneinander ab.
- Zeilen ohne Datum oder mit einem Handelsdatum nach der Meldung (Tippfehler
  in der Meldung) werden ausgelassen und gezählt. Ebenso Trades, bei denen die
  CIK der Person oder der Firma fehlt oder keine Zahl ist.

`line` ist die Position unter allen Aktiengeschäften der Meldung, sortiert nach
dem Schlüssel der SEC. Das entspricht der Reihenfolge im XML.
"""

from __future__ import annotations

import csv
import io
import sqlite3
import zipfile
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from finance_ai.core.insider_history import (
    OPEN_MARKET_CODES,
    InsiderTrade,
    mark_quarter_loaded,
    require_quarter,
    save_trades,
)
from finance_ai.data.form4 import clean_ticker
from finance_ai.data.sec_edgar import EASTERN
from finance_ai.data.sec_insider_datasets import FILING_CUTOFF, parse_date

FORMS = frozenset({"4", "4/A"})


@dataclass(frozen=True, slots=True)
class QuarterTrades:
    trades: list[InsiderTrade]
    skipped: int  # Trades ohne Datum, mit unmöglichem Datum oder ohne lesbare CIK


@dataclass(frozen=True, slots=True)
class QuarterLoad:
    quarter: str
    new: int  # neu gespeicherte Zeilen
    skipped: int


def read_quarter_trades(
    path: Path, codes: frozenset[str] = OPEN_MARKET_CODES
) -> QuarterTrades:
    """Alle Trades eines Quartals mit den Codes `codes`, je meldender Person."""
    with zipfile.ZipFile(path) as archive:
        filings = {
            row["ACCESSION_NUMBER"]: row
            for row in _rows(archive, "SUBMISSION.tsv")
            if row["DOCUMENT_TYPE"].strip() in FORMS
        }
        owners: dict[str, list[str]] = defaultdict(list)
        for row in _rows(archive, "REPORTINGOWNER.tsv"):
            if row["ACCESSION_NUMBER"] in filings:
                owners[row["ACCESSION_NUMBER"]].append(row["RPTOWNERCIK"].strip())
        by_filing: dict[str, list[dict[str, str]]] = defaultdict(list)
        for row in _rows(archive, "NONDERIV_TRANS.tsv"):
            if row["ACCESSION_NUMBER"] in filings:
                by_filing[row["ACCESSION_NUMBER"]].append(row)

    trades: list[InsiderTrade] = []
    skipped = 0
    for accession, rows in by_filing.items():
        filing = filings[accession]
        filed_at = datetime.combine(parse_date(filing["FILING_DATE"]), FILING_CUTOFF, tzinfo=EASTERN)
        rows.sort(key=lambda row: int(row["NONDERIV_TRANS_SK"]))
        for line, row in enumerate(rows):
            code = (row["TRANS_CODE"] or "").strip().upper()
            if code not in codes:
                continue
            day = _date(row["TRANS_DATE"])
            if day is None or day > filed_at.date() or not _is_cik(filing["ISSUERCIK"]):
                skipped += 1
                continue
            readable = [owner for owner in owners.get(accession, ()) if _is_cik(owner)]
            skipped += len(owners.get(accession, ())) - len(readable)
            trades.extend(
                InsiderTrade(
                    accession=accession,
                    line=line,
                    owner_cik=owner,
                    issuer_cik=filing["ISSUERCIK"].strip(),
                    ticker=clean_ticker(filing["ISSUERTRADINGSYMBOL"] or ""),
                    code=code,
                    acquired=row["TRANS_ACQUIRED_DISP_CD"].strip().upper() == "A",
                    shares=_amount(row["TRANS_SHARES"]),
                    price=_amount(row["TRANS_PRICEPERSHARE"]),
                    trade_date=day,
                    filed_at=filed_at,
                )
                for owner in readable
            )
    return QuarterTrades(trades, skipped)


def _is_cik(text: str | None) -> bool:
    return (text or "").strip().isdigit()


def _quarter_of(moment: datetime) -> str:
    day = moment.astimezone(EASTERN).date()
    return f"{day.year}q{(day.month - 1) // 3 + 1}"


def leading_owners(path: Path) -> dict[str, tuple[str, ...]]:
    """Je Meldung die Owner-CIKs der Führungskräfte (Officer oder Director).

    Nur ihretwegen entsteht ein Signal (experts/insider.py). Meldungen ohne
    Führungskraft fehlen im Ergebnis. Zeilen ohne lesbare CIK auch.
    """
    found: dict[str, list[str]] = defaultdict(list)
    with zipfile.ZipFile(path) as archive:
        for row in _rows(archive, "REPORTINGOWNER.tsv"):
            relationship = row["RPTOWNER_RELATIONSHIP"] or ""  # None bei abgeschnittener Zeile
            roles = {part.strip().lower() for part in relationship.split(",")}
            if roles & {"officer", "director"} and _is_cik(row["RPTOWNERCIK"]):
                found[row["ACCESSION_NUMBER"]].append(str(int(row["RPTOWNERCIK"])))
    return {accession: tuple(ciks) for accession, ciks in found.items()}


def load_quarter(conn: sqlite3.Connection, quarter: str, path: Path, now: datetime) -> QuarterLoad:
    """Speichert die Trades eines Quartals und merkt das Quartal als geladen.

    Darf beliebig oft laufen: Bekannte Trades bleiben unverändert.
    """
    require_quarter(quarter)
    try:
        result = read_quarter_trades(path)
    except zipfile.BadZipFile as error:
        # Meist eine Fehlerseite der SEC statt der ZIP-Datei. Der Download lädt
        # vorhandene Dateien nie neu, also muss die kaputte weg.
        path.unlink(missing_ok=True)
        raise ValueError(
            f"{path.name} ist keine ZIP-Datei und wurde gelöscht, "
            "beim nächsten Aufruf wird sie neu geladen"
        ) from error
    except KeyError as error:
        # Fehlende Datei im ZIP oder fehlende Spalte: Format geändert. Neu laden hilft nicht.
        raise ValueError(f"{path.name}: {error} fehlt (Format geändert?)") from error
    # Echte Quartale haben Zehntausende Trades. Keiner aus diesem Quartal heißt:
    # Format geändert oder falsche Datei. Dann darf es nicht als geladen gelten.
    if not any(_quarter_of(trade.filed_at) == quarter for trade in result.trades):
        raise ValueError(
            f"{path.name}: keine Käufe oder Verkäufe mit Meldedatum in {quarter} "
            "(Format geändert oder falsche Datei?)"
        )
    new = save_trades(conn, result.trades)
    mark_quarter_loaded(conn, quarter, len(result.trades), now)
    return QuarterLoad(quarter, new, result.skipped)


def _rows(archive: zipfile.ZipFile, name: str) -> Iterator[dict[str, str]]:
    with archive.open(name) as raw:
        text = io.TextIOWrapper(raw, encoding="utf-8", newline="")
        yield from csv.DictReader(text, delimiter="\t")


def _date(raw: str | None) -> date | None:
    try:
        return parse_date(raw or "")
    except (ValueError, KeyError):
        return None


def _amount(raw: str | None) -> Decimal:
    """Stückzahl oder Preis. Fehlt die Angabe, 0 (siehe Modulkopf)."""
    try:
        number = Decimal((raw or "").strip())
    except InvalidOperation:
        return Decimal(0)
    return number if number.is_finite() and number > 0 else Decimal(0)
