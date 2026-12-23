"""Tests für die Trades einer Form-4-Meldung in der Insider-Historie. Kein Netz."""

from datetime import date, datetime
from decimal import Decimal as D
from pathlib import Path

import pytest

from finance_ai.core.insider_history import InsiderTrade
from finance_ai.data.form4_history import filing_trades
from finance_ai.data.sec_edgar import EASTERN, Filing, FilingRef, parse_submission

FIXTURES = Path(__file__).parent / "fixtures" / "edgar"
DBD = "0001368469-26-000010"  # Kauf am 31.07.2026, davor eine Bestandszeile
LEE = "0001183010-26-000071"  # drei Käufe aus einem 10b5-1-Plan
DGICA = "0000935596-26-000033"  # zwei Käufe eines reinen 10%-Eigentümers
ACCEPTED = datetime(2026, 11, 24, 16, 30, tzinfo=EASTERN)


def fixture(accession, cik):
    ref = FilingRef(accession, cik, f"edgar/data/{int(cik)}/{accession}.txt")
    return parse_submission(ref, (FIXTURES / f"{accession}.txt").read_text(encoding="utf-8"))


def transaction(code="P", acquired="A", shares="100", price="5", day="2026-11-20"):
    return f"""<nonDerivativeTransaction>
<transactionDate><value>{day}</value></transactionDate>
<transactionCoding><transactionCode>{code}</transactionCode></transactionCoding>
<transactionAmounts>
<transactionShares><value>{shares}</value></transactionShares>
<transactionPricePerShare><value>{price}</value></transactionPricePerShare>
<transactionAcquiredDisposedCode><value>{acquired}</value></transactionAcquiredDisposedCode>
</transactionAmounts>
</nonDerivativeTransaction>"""


HOLDING = "<nonDerivativeHolding><securityTitle><value>Common</value></securityTitle></nonDerivativeHolding>"


def constructed(*rows, owners=("0000000007",), issuer="0000000042", ticker="ABC"):
    """Ausgedachte Meldung im Format der echten. `rows` sind fertige XML-Zeilen der Tabelle."""
    people = "".join(
        f"<reportingOwner><reportingOwnerId><rptOwnerCik>{cik}</rptOwnerCik>"
        "<rptOwnerName>Person</rptOwnerName></reportingOwnerId></reportingOwner>"
        for cik in owners
    )
    xml = (
        "<ownershipDocument><issuer>"
        f"<issuerCik>{issuer}</issuerCik><issuerTradingSymbol>{ticker}</issuerTradingSymbol>"
        f"</issuer>{people}<nonDerivativeTable>{''.join(rows)}</nonDerivativeTable>"
        "</ownershipDocument>"
    )
    return Filing(FilingRef("0000000042-26-000001", "42", "edgar/data/42/x.txt"), ACCEPTED, xml, "2834")


def test_real_filing_gives_exactly_its_trade():
    """Die Bestandszeile davor zählt nicht mit: `line` ist die Position unter den Geschäften."""
    result = filing_trades(fixture(DBD, "0000028823"))

    assert result.skipped == 0
    assert result.trades == [
        InsiderTrade(
            accession=DBD, line=0, owner_cik="1368469", issuer_cik="28823", ticker="DBD",
            code="P", acquired=True, shares=D("700"), price=D("72.2898"),
            trade_date=date(2026, 7, 31),
            filed_at=datetime(2026, 7, 31, 16, 21, 2, tzinfo=EASTERN),
        )
    ]


def test_trades_without_a_signal_belong_to_the_history_too():
    """Die Regel fragt, in welchen Monaten gehandelt wurde: auch aus einem Plan, auch als Fonds."""
    plan = filing_trades(fixture(LEE, "0000058361")).trades
    fund = filing_trades(fixture(DGICA, "0000800457")).trades

    assert [(t.line, t.owner_cik, t.trade_date) for t in plan] == [
        (0, "2111899", date(2026, 11, 20)),
        (1, "2111899", date(2026, 11, 23)),
        (2, "2111899", date(2026, 11, 24)),
    ]
    assert [(t.line, t.owner_cik, t.shares) for t in fund] == [
        (0, "935596", D("7500")), (1, "935596", D("10000")),
    ]


def test_only_open_market_trades_are_kept_and_the_position_counts_all_transactions():
    filing = constructed(
        transaction(code="A", price="0"),  # Zuteilung
        HOLDING,
        transaction(code="S", acquired="D", shares="40", price="9.5", day="2026-11-23"),
        transaction(code="M"),  # Optionsausübung
        transaction(code="P"),
    )

    trades = filing_trades(filing).trades

    assert [(t.line, t.code, t.acquired) for t in trades] == [(1, "S", False), (3, "P", True)]
    assert (trades[0].shares, trades[0].price, trades[0].trade_date) == (
        D("40"), D("9.5"), date(2026, 11, 23)
    )
    assert trades[0].filed_at == ACCEPTED


def test_trade_without_readable_price_is_kept_with_zero():
    """Der Kurs steht dann in einer Fußnote. Für das Muster der Monate zählt der Trade trotzdem."""
    trades = filing_trades(constructed(transaction(price=""), transaction(shares="viele"))).trades

    assert [(t.line, t.shares, t.price) for t in trades] == [(0, D("100"), D("0")), (1, D("0"), D("5"))]


@pytest.mark.parametrize("raw", ["-5", "NaN", "Infinity"])
def test_impossible_amount_is_stored_as_zero_like_in_the_quarterly_loader(raw):
    trades = filing_trades(constructed(transaction(price=raw), transaction(shares=raw))).trades

    assert [(t.shares, t.price) for t in trades] == [(D("100"), D("0")), (D("0"), D("5"))]


def test_joint_filing_is_stored_once_per_person():
    trades = filing_trades(constructed(transaction(), owners=("0000000007", "8"))).trades

    assert [(t.line, t.owner_cik) for t in trades] == [(0, "7"), (0, "8")]


@pytest.mark.parametrize("day", ["", "kein Datum", "2026-11-25"])
def test_trade_without_possible_date_is_left_out_and_counted(day):
    """Ohne Datum, unlesbar oder nach der Annahme der Meldung (24.11.)."""
    result = filing_trades(constructed(transaction(day=day), transaction()))

    assert [t.line for t in result.trades] == [1]
    assert result.skipped == 1


def test_date_with_time_zone_is_read():
    trades = filing_trades(constructed(transaction(day="2026-11-24-05:00"))).trades

    assert [t.trade_date for t in trades] == [date(2026, 11, 24)]


@pytest.mark.parametrize("cik", ["", "abc", "²", "12345678901"])
def test_person_without_readable_cik_is_left_out_and_counted(cik):
    result = filing_trades(constructed(transaction(), owners=(cik, "0000000007")))

    assert [t.owner_cik for t in result.trades] == ["7"]
    assert result.skipped == 1


def test_issuer_without_readable_cik_leaves_nothing():
    result = filing_trades(constructed(transaction(), transaction(code="A"), issuer=""))

    assert result.trades == []
    assert result.skipped == 1


def test_placeholder_ticker_is_stored_as_none():
    assert filing_trades(constructed(transaction(), ticker="NONE")).trades[0].ticker is None


def test_filing_without_share_table_has_no_trades():
    filing = constructed()
    empty = Filing(filing.ref, filing.accepted_at,
                   filing.xml.replace("<nonDerivativeTable></nonDerivativeTable>", ""), "2834")

    assert filing_trades(empty).trades == []


@pytest.mark.parametrize("xml", ["<ownershipDocument>", "<html></html>"])
def test_broken_filing_is_a_value_error(xml):
    filing = constructed()

    with pytest.raises(ValueError, match="Ungültiges XML|Kein Form-4-Dokument"):
        filing_trades(Filing(filing.ref, filing.accepted_at, xml, "2834"))
