"""Grenzfälle bei der Auswahl der Backtest-Daten: erster Tag, Kursende, leere Kurse."""

from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from finance_ai.data import sec_company as sc
from finance_ai.data import sec_insider_datasets as ds
from finance_ai.evaluation import backtest as bt
from finance_ai.paper_trading import daily_prices as dp
from test_backtest import DAY, HOLD, FakePrices, classify, company, filing, shares
from test_daily_prices import frame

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


# --- Firmendaten und Kursprüfung ------------------------------------------------


def test_share_count_is_valid_for_exactly_400_days():
    end = date(2014, 12, 31)
    info = company(shares=[shares(date(2015, 2, 1), end, 5)])

    assert info.shares_at(end + timedelta(days=400)) == 5
    assert info.shares_at(end + timedelta(days=401)) is None


def test_event_on_the_purchase_day_was_already_known():
    info = company(events=[sc.Event(DAY, sc.BANKRUPTCY_FORM)])

    assert info.vanish_reason(DAY) is sc.VanishReason.UNKNOWN
    assert info.missing_price_case(DAY, DAY + HOLD) is sc.MissingPrice.NO_EVENT


def test_reported_share_count_of_zero_is_ignored():
    entries = [{"filed": "2015-02-01", "end": "2014-12-31", "val": v} for v in (0, -1, 7)]
    tag = {"EntityCommonStockSharesOutstanding": {"units": {"shares": entries}}}

    assert [s.shares for s in sc._shares({"facts": {"dei": tag}})] == [7]


def test_day_with_a_price_of_zero_is_skipped():
    rows = [("2020-08-27", 0.0, 125.0, 122.5, 0.0), ("2020-08-28", 126.0, 124.8, 122.3, 0.0)]

    assert [b.day for b in dp.bars_from_frame(frame(rows))] == [date(2020, 8, 28)]


def test_price_tolerance_includes_exactly_25_percent(tmp_path):
    bars = dp.bars_from_frame(frame([("2020-08-28", 125.0, 125.0, 125.0, 0.0)]))
    with dp.DailyPriceStore(tmp_path / "p.sqlite", fetcher=lambda ticker: bars) as store:
        def status(reported):
            return dp.check_price(store, "ABC", None, date(2020, 8, 28), D(reported)).status

        assert status("100") is dp.PriceStatus.OK  # 25 über 100
        assert status("99.99") is dp.PriceStatus.MISMATCH
