"""Grenzfälle bei der Auswahl der Backtest-Daten: erster Tag, Kursende, leere Kurse."""

from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from finance_ai.data import sec_insider_datasets as ds
from finance_ai.evaluation import backtest as bt
from test_backtest import DAY, HOLD, FakePrices, classify, company, filing, shares

ROW = {
    "TRANS_SHARES": "100", "TRANS_PRICEPERSHARE": "10.5", "TRANS_DATE": "31-JUL-2026",
    "TRANS_CODE": "P", "TRANS_ACQUIRED_DISP_CD": "A",
}


def test_first_day_of_the_period_counts():
    assert bt.section_for(date(2006, 1, 1)) is bt.Section.STRESS
    assert bt.section_for(date(2005, 12, 31)) is None


@pytest.mark.parametrize(
    ("missing_days", "status"), [(0, bt.SignalStatus.OK), (1, bt.SignalStatus.NO_PRICE)]
)
def test_prices_must_reach_the_last_holding_day(missing_days, status):
    info = company(shares=[shares(date(2015, 2, 1), date(2014, 12, 31))])
    prices = FakePrices(last_day=DAY + HOLD - timedelta(days=missing_days), closes={DAY: D("12")})

    assert classify(filing(), info, prices).status is status


def test_complete_row_becomes_a_transaction():
    tx = ds._transaction(ROW)

    assert (tx.code, tx.acquired, tx.shares, tx.price, tx.day) == (
        "P", True, D("100"), D("10.5"), date(2026, 7, 31),
    )


@pytest.mark.parametrize("field", ["TRANS_SHARES", "TRANS_PRICEPERSHARE"])
@pytest.mark.parametrize("value", ["", "0", "-5", "NaN"])
def test_row_without_usable_number_is_no_transaction(field, value):
    assert ds._transaction({**ROW, field: value}) is None


def test_row_without_date_is_no_transaction():
    assert ds._transaction({**ROW, "TRANS_DATE": ""}) is None
