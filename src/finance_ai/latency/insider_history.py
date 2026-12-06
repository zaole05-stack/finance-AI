"""Vorgeschichte aller Insider aus den Quartalsdatensätzen der SEC.

„Insider Transactions Data Sets“: Formulare 3/4/5 seit 2006, je Quartal eine
Zip mit tab-getrennten UTF-8-Dateien. Gebraucht werden nur Käufe und Verkäufe
über die Börse (Code P und S) aus Form 4 und 4/A, für die Einstufung in
`insider_type.py`. Doku: https://www.sec.gov/files/insider_transactions_readme.pdf
"""

from __future__ import annotations

import csv
import io
import re
import sqlite3
import urllib.error
import urllib.request
import zipfile
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

# Neueste Quartale liegen im ersten Ordner, ältere im zweiten.
FOLDERS = (
    "https://www.sec.gov/files/datastandardsinnovation/data/insider-transactions-data-sets/",
    "https://www.sec.gov/files/structureddata/data/insider-transactions-data-sets/",
)
FORMS = {"4", "4/A"}
CODES = {"P", "S"}
_MONTHS = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], start=1)}
_QUARTER = re.compile(r"^(\d{4})q([1-4])$")


@dataclass(frozen=True, slots=True)
class HistoryTrade:
    owner_cik: str
    issuer_cik: str
    trans_date: date
    filing_date: date
    code: str


def normalize_cik(cik: str) -> str:
    return str(int(cik))


def _date(value: str) -> date:
    """`DD-MON-YYYY` ohne `strptime("%b")`, das von der Systemsprache abhängt."""
    day, month, year = value.strip().split("-")
    return date(int(year), _MONTHS[month.upper()], int(day))


def _rows(z: zipfile.ZipFile, name: str) -> Iterable[dict[str, str]]:
    with z.open(name) as raw:
        text = io.TextIOWrapper(raw, encoding="utf-8", newline="")
        yield from csv.DictReader(text, delimiter="\t", quoting=csv.QUOTE_NONE)


def parse_form345(data: bytes) -> list[HistoryTrade]:
    """Käufe und Verkäufe (P, S) aus Form 4 und 4/A, je Eigentümer der Meldung."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        filings = {
            r["ACCESSION_NUMBER"]: (normalize_cik(r["ISSUERCIK"]), _date(r["FILING_DATE"]))
            for r in _rows(z, "SUBMISSION.tsv")
            if r["DOCUMENT_TYPE"].strip() in FORMS
        }
        owners: dict[str, list[str]] = defaultdict(list)
        for r in _rows(z, "REPORTINGOWNER.tsv"):
            if r["ACCESSION_NUMBER"] in filings:
                owners[r["ACCESSION_NUMBER"]].append(normalize_cik(r["RPTOWNERCIK"]))
        trades = []
        for r in _rows(z, "NONDERIV_TRANS.tsv"):
            acc, code = r["ACCESSION_NUMBER"], r["TRANS_CODE"].strip()
            if code not in CODES or acc not in filings:
                continue
            issuer, filed = filings[acc]
            day = _date(r["TRANS_DATE"])
            trades.extend(HistoryTrade(o, issuer, day, filed, code) for o in owners[acc])
    if not trades:  # echte Quartale haben Zehntausende; leer heißt: Format geändert
        raise ValueError("keine Käufe oder Verkäufe aus Form 4 erkannt (Format geändert?)")
    return trades


def save_quarter(conn: sqlite3.Connection, quarter: str, trades: Iterable[HistoryTrade]) -> int:
    """Speichert die Trades eines Quartals. Ergebnis: Zahl neuer Zeilen."""
    rows = [(t.owner_cik, t.issuer_cik, t.trans_date.isoformat(), t.filing_date.isoformat(), t.code)
            for t in trades]
    with conn:
        before = conn.total_changes
        conn.executemany("INSERT OR IGNORE INTO insider_trades VALUES (?, ?, ?, ?, ?)", rows)
        added = conn.total_changes - before
        conn.execute("INSERT OR IGNORE INTO history_quarters VALUES (?)", (quarter,))
    return added


def loaded_quarters(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT quarter FROM history_quarters")}


def _split(quarter: str) -> tuple[int, int]:
    match = _QUARTER.match(quarter)
    if not match:
        raise ValueError(f"Quartal im Format JJJJqN erwartet, nicht {quarter!r}")
    return int(match.group(1)), int(match.group(2))


def quarters(first: str, last: str) -> list[str]:
    year, q = _split(first)
    end = _split(last)
    result = []
    while (year, q) <= end:
        result.append(f"{year}q{q}")
        year, q = (year + 1, 1) if q == 4 else (year, q + 1)
    return result


def quarter_urls(quarter: str) -> list[str]:
    _split(quarter)
    return [f"{folder}{quarter}_form345.zip" for folder in FOLDERS]


def download_quarter(quarter: str, user_agent: str, opener=urllib.request.urlopen) -> bytes:
    """Lädt die Zip eines Quartals. Bei 404 wird der andere Ordner versucht."""
    for url in quarter_urls(quarter):
        request = urllib.request.Request(url, headers={"User-Agent": user_agent})
        try:
            with opener(request, timeout=120) as response:
                return response.read()
        except urllib.error.HTTPError as err:
            if err.code != 404:
                raise
    raise FileNotFoundError(f"Datensatz {quarter} bei der SEC nicht gefunden (noch nicht veröffentlicht?)")
