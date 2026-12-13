"""Trades einer einzelnen Form-4-Meldung für die Insider-Historie (Bereich A).

Der laufende Scan ergänzt damit die Tabelle `insider_trades`
(core/insider_history.py), Beschluss 14 in docs/BEREICH-A.md: Die Historie wird
vor dem Teststart aus den Quartalsdatensätzen der SEC geladen, danach ergänzt
der Scan sie. Sonst fehlen am Jahreswechsel die Trades seit dem letzten
veröffentlichten Quartal, und ein Routine-Händler ist nicht mehr einstufbar.

Dieselben Regeln wie beim Vorab-Laden aus den Quartalsdatensätzen:
- Nur Käufe und Verkäufe am Markt (Codes P und S), aber jeder Größe und von
  jeder meldenden Person, auch ohne Signal: aus einem 10b5-1-Plan, von Fonds,
  unter dem Mindestwert.
- Gemeinsame Meldungen stehen je Person einmal in der Tabelle.
- `line` ist die Position unter allen Aktiengeschäften der Meldung
  (`nonDerivativeTransaction`). Bestandszeilen zählen nicht mit.
- Fehlt Kurs oder Stückzahl (der Kurs steht dann in einer Fußnote), wird 0
  gespeichert. Für das Muster der Monate zählt der Trade trotzdem.
  `form4.parse_form4` lässt solche Transaktionen weg, deshalb liest dieses
  Modul die Tabelle selbst.
- Ausgelassen und gezählt werden Trades ohne lesbares Datum, mit einem
  Handelsdatum nach der Meldung und Personen ohne lesbare CIK. Lesbar heißt
  hier: höchstens zehn ASCII-Ziffern. Das Vorab-Laden prüft nur auf Ziffern
  und zählt Ausgelassenes je Zeile statt je Person.

Unterschiede zum Quartalsdatensatz:
- `filed_at` ist der echte Annahmezeitpunkt, nicht 17:30 Uhr am Meldetag.
- Der Datensatz rundet Kurse (72,29 statt 72,2898). Gespeichert bleibt, was
  zuerst kam. Die Regel nutzt weder Kurs noch Stückzahl.
- Korrekturen (4/A) sieht der Scan nicht, der Datensatz enthält sie.

Eine Meldung liefert immer alle ihre Käufe und Verkäufe auf einmal. Lädt
später der Quartalsdatensatz dieselbe Meldung, kann deshalb kein Monat
verloren gehen, auch wenn die Reihenfolge der Zeilen einmal abweichen sollte.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from finance_ai.core.insider_history import OPEN_MARKET_CODES, InsiderTrade
from finance_ai.data.form4 import clean_ticker
from finance_ai.data.sec_edgar import Filing


@dataclass(frozen=True, slots=True)
class FilingTrades:
    trades: list[InsiderTrade]
    skipped: int  # Trades ohne mögliches Datum, Personen oder Emittent ohne lesbare CIK


def filing_trades(filing: Filing, codes: frozenset[str] = OPEN_MARKET_CODES) -> FilingTrades:
    """Alle Trades der Meldung mit den Codes `codes`, je meldender Person.

    `ValueError`, wenn das XML keine Form-4-Meldung ist.
    """
    try:
        root = ET.fromstring(filing.xml.strip())
    except ET.ParseError as error:
        raise ValueError(f"Ungültiges XML: {error}") from error
    if root.tag != "ownershipDocument":
        raise ValueError(f"Kein Form-4-Dokument: <{root.tag}>")

    rows = [
        (line, node)
        for line, node in enumerate(root.findall("nonDerivativeTable/nonDerivativeTransaction"))
        if _text(node, "transactionCoding/transactionCode").upper() in codes
    ]
    if not rows:
        return FilingTrades([], 0)
    issuer = _text(root, "issuer/issuerCik")
    if not _is_cik(issuer):
        return FilingTrades([], len(rows))
    owners = [_text(node, "reportingOwnerId/rptOwnerCik") for node in root.findall("reportingOwner")]
    readable = [owner for owner in owners if _is_cik(owner)]
    skipped = len(owners) - len(readable)
    ticker = clean_ticker(_text(root, "issuer/issuerTradingSymbol"))
    filed_on = filing.accepted_at.date()

    trades: list[InsiderTrade] = []
    for line, node in rows:
        day = _date(_text(node, "transactionDate/value"))
        if day is None or day > filed_on:
            skipped += 1
            continue
        amounts = "transactionAmounts/"
        trades.extend(
            InsiderTrade(
                accession=filing.ref.accession,
                line=line,
                owner_cik=owner,
                issuer_cik=issuer,
                ticker=ticker,
                code=_text(node, "transactionCoding/transactionCode").upper(),
                acquired=_text(node, amounts + "transactionAcquiredDisposedCode/value").upper() == "A",
                shares=_amount(_text(node, amounts + "transactionShares/value")),
                price=_amount(_text(node, amounts + "transactionPricePerShare/value")),
                trade_date=day,
                filed_at=filing.accepted_at,
            )
            for owner in readable
        )
    return FilingTrades(trades, skipped)


def _is_cik(text: str) -> bool:
    """Höchstens zehn Ziffern, wie EDGAR sie vergibt."""
    return text.isascii() and text.isdigit() and len(text) <= 10


def _text(node: ET.Element, path: str) -> str:
    found = node.find(path)
    return (found.text or "").strip() if found is not None else ""


def _date(raw: str) -> date | None:
    # Manche Meldungen hängen eine Zeitzone an, z. B. "2026-11-24-05:00".
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _amount(raw: str) -> Decimal:
    """Stückzahl oder Kurs. Fehlt die Angabe oder ist sie unlesbar, 0."""
    try:
        number = Decimal(raw)
    except InvalidOperation:
        return Decimal(0)
    return number if number.is_finite() and number > 0 else Decimal(0)
