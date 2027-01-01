"""Börsenwert im Betrieb: Aktienzahl laut SEC, Kürzel gegen den Emittenten geprüft (E8)."""

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest

from finance_ai.core import storage
from finance_ai.core.insider_history import InsiderTrade, save_trades
from finance_ai.decision.agent import MarketCapUnavailable
from finance_ai.decision.market_cap import sec_market_cap
from finance_ai.paper_trading.prices import NoPriceError, StaticPriceSource
from test_decision import sig
from test_sec_company import FakeClient

NOW = datetime(2026, 11, 30, 15, tzinfo=UTC)
PRICES = StaticPriceSource({"DBD": [(NOW - timedelta(days=1), D("50")), (NOW + timedelta(days=1), D("99"))]})


@pytest.fixture
def conn():
    connection = storage.connect()
    yield connection
    connection.close()


def report(conn, ticker="DBD", issuer="28823", n=0, age=timedelta(hours=2)):
    from dataclasses import replace

    at = NOW - age
    accession = f"0000000000-26-{n:06d}"
    signal = replace(sig(ticker), id=f"insider:{accession}", observed_at=at, created_at=at)
    storage.save_new_signals(conn, [signal])
    save_trades(conn, [InsiderTrade(
        accession=accession, line=0, owner_cik="1", issuer_cik=issuer, ticker=ticker, code="P",
        acquired=True, shares=D("1"), price=D("1"), trade_date=at.date(), filed_at=at,
    )])


def lookup(conn, tmp_path, client=None, prices=PRICES):
    return sec_market_cap(conn, client or FakeClient(), prices, tmp_path, lambda: NOW)


def test_shares_from_the_sec_times_last_price(conn, tmp_path):
    from finance_ai.data.sec_company import load_company

    report(conn)
    shares = load_company(FakeClient(), "28823", tmp_path / "x").shares_at(NOW.date())
    assert shares and lookup(conn, tmp_path)("DBD") == shares * D("50")


def test_ticker_the_sec_lists_for_another_company_is_unknown(conn, tmp_path):
    """Tippfehler im Kürzel: Sonst kaufte das System eine fremde Aktie."""
    report(conn, ticker="DBX")
    prices = StaticPriceSource({"DBX": [(NOW - timedelta(days=1), D("50"))]})
    assert lookup(conn, tmp_path, prices=prices)("DBX") is None


def test_ticker_without_filing_or_with_two_companies_is_unknown(conn, tmp_path):
    assert lookup(conn, tmp_path)("DBD") is None
    report(conn)
    report(conn, issuer="99", n=1)
    assert lookup(conn, tmp_path)("DBD") is None


def test_same_company_with_and_without_leading_zeros(conn, tmp_path):
    report(conn)
    report(conn, issuer="0000028823", n=1)
    assert lookup(conn, tmp_path)("DBD") is not None


def test_old_signals_do_not_count(conn, tmp_path):
    report(conn, issuer="99", age=timedelta(days=40))
    report(conn, n=1)
    assert lookup(conn, tmp_path)("DBD") is not None


def test_missing_share_count_is_unknown(conn, tmp_path):
    report(conn)
    assert lookup(conn, tmp_path, FakeClient(facts=False))("DBD") is None


def test_outage_is_not_unknown(conn, tmp_path):
    class Down:
        def get(self, url):
            raise ConnectionError("keine Verbindung")

    report(conn)
    with pytest.raises(MarketCapUnavailable, match="ConnectionError"):
        lookup(conn, tmp_path, Down())("DBD")


def test_missing_price_is_passed_on(conn, tmp_path):
    report(conn)
    with pytest.raises(NoPriceError):
        lookup(conn, tmp_path, prices=StaticPriceSource({}))("DBD")


def test_company_data_is_loaded_again_after_a_day(conn, tmp_path):
    report(conn)
    lookup(conn, tmp_path)("DBD")
    unused, again = FakeClient(), FakeClient()
    lookup(conn, tmp_path, unused)("DBD")
    (cache,) = tmp_path.glob("CIK*.json")
    old = cache.stat().st_mtime - 2 * 86400
    os.utime(cache, (old, old))
    lookup(conn, tmp_path, again)("DBD")
    assert unused.urls == [] and again.urls
