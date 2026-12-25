"""Zahlen im Backtest-Bericht und in der Datenprüfung. Nur ausgedachte Werte."""

from datetime import date

import pytest

from finance_ai.data.sec_company import Event
from finance_ai.evaluation import backtest_report as report
from finance_ai.paper_trading.daily_prices import PriceCheck, PriceStatus
from test_data_check import FakePrices, company, filing, run

PARTS = {
    "Einzelsignale": {"Anzahl": 1, "Mittel": 0.0123, "KI 95 %": [0.001, 0.0456]},
    "Fenster": {"Anzahl": 1, "Mittel": 0.0789, "Anteil vor ETF": 0.71, "Anteil ≥ 5 Pp": 0.42},
}


@pytest.mark.parametrize(
    ("rule", "shown", "hidden"), [("5pp", "42 %", "71 %"), ("vor-etf", "71 %", "42 %")]
)
def test_criteria_show_the_share_of_the_chosen_window_rule(rule, shown, hidden):
    windows, singles = report.criteria(
        {"Stufen": {report.DECIDING: {report.DEC: PARTS}}}, {"Fenster_Regel": rule}
    )

    assert shown in windows and hidden not in windows
    assert "+7,9 Pp" in windows
    assert "+1,2 Pp" in singles and "+0,1 Pp bis +4,6 Pp" in singles


def test_part_with_a_single_signal_and_window_shows_its_numbers():
    (row,) = report._part_rows({"A": PARTS}, ["fehlt", "A"])

    assert row == ["A", 1, 0, 0, "+1,2 Pp", "+0,1 Pp bis +4,6 Pp", 1, "+7,9 Pp", "71 %", "42 %"]


def test_only_unexplained_losses_and_bankruptcies_count_as_minus_55():
    gone = PriceCheck(PriceStatus.MISSING, None)
    takeover, bankruptcy = Event(date(2015, 4, 15), "DEFM14A"), Event(date(2015, 4, 1), "8-K 1.03")
    filings = [filing(n, f"T{n}", str(n)) for n in range(1, 5)]
    companies = {str(n): company(str(n), events=[takeover]) for n in range(1, 4)}
    companies["4"] = company("4", events=[bankruptcy])

    result = run(filings, companies, FakePrices({f"T{n}": gone for n in range(1, 5)}, {}))

    assert (result.signals, result.at_minus_55) == (4, 1)
