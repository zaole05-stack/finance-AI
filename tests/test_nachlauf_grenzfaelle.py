"""Grenzfälle der Zählung im EDGAR-Nachlauf. Gezählt wird nur, keine Rendite."""

from datetime import date

import pytest

from finance_ai import nachlauf
from finance_ai.core.models import ROUTINE, UNCLASSIFIED
from finance_ai.data.sec_insider_datasets import read_quarter
from finance_ai.evaluation.backtest import END
from test_backtest import FakePrices
from test_nachlauf import CAP, FIRST, LAST, NOW, cand
from test_sec_insider_history import quarter_zip


def count(filings, first, last):
    return nachlauf.count(filings, lambda cik: None, FakePrices(), {}, lambda *a: UNCLASSIFIED,
                          first, last, CAP, NOW)


def test_market_cap_exactly_at_the_limit_counts():
    report = nachlauf.summarize([cand(date(2026, 4, 6), cap=str(CAP))], FIRST, LAST, CAP)

    assert (report.cap_ok, report.cap_too_high) == (1, 0)


def test_filings_on_the_first_and_last_day_count(tmp_path):
    (gpus,) = [f for f in read_quarter(quarter_zip(tmp_path)) if f.filing_date == date(2026, 8, 31)]
    day = gpus.filing_date

    assert count([gpus], day, date(2026, 9, 30)).filings == 1
    assert count([gpus], date(2026, 7, 1), day).filings == 1


def test_period_may_end_on_the_last_day_of_the_backtest():
    assert count([], date(2026, 7, 1), END).filings == 0


def test_stats_count_different_shares_per_week():
    monday, following = date(2026, 4, 6), date(2026, 4, 13)
    weeks = nachlauf.weekly(
        [cand(monday, "ABC"), cand(monday, "ABC"), cand(monday, "XYZ"), cand(following, "ABC")],
        monday, date(2026, 4, 19),
    )
    stats = nachlauf.stats(weeks)

    assert (stats.tickers_mean, stats.tickers_minimum) == (1.5, 1)
    assert stats.per_week == tuple(weeks)


def test_period_without_a_full_week_gives_empty_stats():
    weeks = nachlauf.weekly([cand(date(2026, 4, 7))], date(2026, 4, 7), date(2026, 4, 12))

    assert weeks == []
    assert (nachlauf.stats(weeks).weeks, nachlauf.stats(weeks).mean) == (0, 0.0)


def test_waiting_time_doubles_and_there_is_none_after_the_last_attempt():
    pauses, failed = [], []

    def broken(cik):
        raise TimeoutError

    assert nachlauf.retrying(broken, failed, attempts=3, pause=pauses.append)("1") is None
    assert pauses == [2.0, 4.0]


@pytest.mark.parametrize(("companies", "prices"), [(["1"], 0), ([], 4)])
def test_report_names_failed_requests(companies, prices):
    report = nachlauf.summarize([], FIRST, LAST, CAP)
    assert "gescheitert" not in nachlauf.markdown(report)

    report.failed_companies, report.failed_prices = companies, prices

    assert (f"Firmendaten bei {len(companies)} Firmen (zählen oben als „ohne Firmendaten“), "
            f"Kurse bei {prices} Signalen") in nachlauf.markdown(report)


def test_report_shows_the_counted_numbers():
    report = nachlauf.summarize(
        [cand(date(2026, 4, 6)), cand(date(2026, 4, 7), "XYZ"),
         cand(date(2026, 4, 8), pattern=ROUTINE), cand(date(2026, 4, 9), cap=None)],
        date(2026, 4, 6), date(2026, 4, 19), CAP,
    )
    text = nachlauf.markdown(report)

    assert "| davon Börsenwert bis 2 Mrd. USD | 3 |" in text
    assert "| Haupt-Portfolio | 2 | 2 | 1.0 | 1.0 | 0 | 2 | 1 | 1.0 | 0 |" in text
    assert "| 06.04.2026 | 4 | 3 | 2 |" in text
    assert "| 13.04.2026 | 0 | 0 | 0 |" in text
