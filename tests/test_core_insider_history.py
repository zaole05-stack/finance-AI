from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

import pytest

from finance_ai.core import storage
from finance_ai.core.insider_history import (
    InsiderTrade,
    classify_owner,
    classify_trade_pattern,
    loaded_days,
    loaded_quarters,
    mark_day_loaded,
    mark_quarter_loaded,
    missing_days,
    missing_quarters,
    owner_trades,
    quarters_between,
    save_trades,
)
from finance_ai.core.models import OPPORTUNISTIC, ROUTINE, UNCLASSIFIED

ISSUER = "0000320193"


@pytest.fixture
def conn():
    connection = storage.connect()
    yield connection
    connection.close()


def trade(day, owner="0001234", code="P", line=0, filed=None, accession=None, issuer=ISSUER):
    filed = filed or datetime(day.year, day.month, day.day, 21, tzinfo=UTC) + timedelta(days=2)
    return InsiderTrade(
        accession=accession or f"0000-{day.isoformat()}-{owner}-{issuer}",
        line=line,
        owner_cik=owner,
        issuer_cik=issuer,
        ticker="ABCD",
        code=code,
        acquired=code == "P",
        shares=D("100"),
        price=D("12.5"),
        trade_date=day,
        filed_at=filed,
    )


NOW = datetime(2026, 11, 26, tzinfo=UTC)
Y = 2026


def every_year(month, years=(2023, 2024, 2025), code="P", **kw):
    return [trade(date(y, month, 10), code=code, **kw) for y in years]


# Regel nach Cohen, Malloy & Pomorski (2012), Abschnitt II, wie in
# docs/plans/2026-12-06-insider-typ.md, Abschnitt „Regel“.


def test_same_month_every_year_is_routine():
    assert classify_trade_pattern(every_year(11), Y) == ROUTINE


def test_common_month_need_not_be_the_month_of_the_new_trade():
    # Routine ist der Insider für das ganze Jahr Y, nicht nur im gemeinsamen Monat.
    assert classify_trade_pattern(every_year(3), Y) == ROUTINE


def test_sales_count_as_trading_history():
    assert classify_trade_pattern(every_year(11, code="S"), Y) == ROUTINE


def test_no_common_month_is_opportunistic():
    history = [trade(date(2023, 3, 1)), trade(date(2024, 6, 1)), trade(date(2025, 5, 1))]
    assert classify_trade_pattern(history, Y) == OPPORTUNISTIC


def test_month_missing_in_one_year_is_opportunistic():
    history = every_year(11, (2023, 2025)) + [trade(date(2024, 3, 1))]
    assert classify_trade_pattern(history, Y) == OPPORTUNISTIC


def test_extra_months_do_not_hide_a_common_month():
    history = every_year(3) + [trade(date(2025, 8, 1))]
    assert classify_trade_pattern(history, Y) == ROUTINE


def test_gap_year_is_unclassified():
    assert classify_trade_pattern(every_year(11, (2023, 2025)), Y) == UNCLASSIFIED


def test_first_buy_is_unclassified():
    assert classify_trade_pattern([], Y) == UNCLASSIFIED


def test_same_year_and_older_years_do_not_count():
    history = every_year(11, (2019, 2020, 2021)) + [trade(date(2026, 11, 1))]
    assert classify_trade_pattern(history, Y) == UNCLASSIFIED


def test_other_transaction_codes_are_ignored():
    # z. B. A = Zuteilung aus Vergütung, kein Handel am Markt
    assert classify_trade_pattern(every_year(11, code="A"), Y) == UNCLASSIFIED


def test_filing_from_january_does_not_count_for_that_year():
    """Trade im Dezember, gemeldet im Januar: am Stichtag 01.01. noch unbekannt."""
    late = trade(date(2025, 12, 30), filed=datetime(2026, 1, 2, 15, tzinfo=UTC))
    history = every_year(12, (2023, 2024)) + [late]
    assert classify_trade_pattern(history, Y) == UNCLASSIFIED


def test_cutoff_is_new_year_in_new_york():
    # 31.12.2025, 23:30 in New York ist in UTC schon der 01.01.2026.
    filed = datetime(2026, 1, 1, 4, 30, tzinfo=UTC)
    history = every_year(12, (2023, 2024)) + [trade(date(2025, 12, 29), filed=filed)]
    assert classify_trade_pattern(history, Y) == ROUTINE


def test_years_parameter():
    assert classify_trade_pattern(every_year(11, (2025,)), Y, years=1) == ROUTINE
    with pytest.raises(ValueError):
        classify_trade_pattern([], Y, years=0)


def test_roundtrip_and_duplicates_are_ignored(conn):
    trades = every_year(11)
    assert save_trades(conn, trades) == 3
    assert save_trades(conn, trades) == 0
    assert owner_trades(conn, "1234", NOW) == trades


def test_cik_with_or_without_leading_zeros_is_the_same_person(conn):
    save_trades(conn, [trade(date(2025, 1, 2), owner="0001234")])
    assert len(owner_trades(conn, "1234", NOW)) == 1
    assert len(owner_trades(conn, "0001234", NOW)) == 1


def test_classify_owner_uses_year_of_signal(conn):
    save_trades(conn, every_year(3))
    assert classify_owner(conn, "1234", ISSUER, at=NOW) == ROUTINE
    # Im Jahr 2027 zählen 2024 bis 2026, und 2026 fehlt.
    assert classify_owner(conn, "1234", ISSUER, at=datetime(2027, 2, 1, tzinfo=UTC)) == UNCLASSIFIED


def test_classify_owner_year_in_new_york(conn):
    save_trades(conn, every_year(3))
    # 01.01.2027, 03:00 UTC ist in New York noch der 31.12.2026.
    assert classify_owner(conn, "1234", ISSUER, at=datetime(2027, 1, 1, 3, tzinfo=UTC)) == ROUTINE


def test_no_look_ahead_late_filing_never_counts_for_the_year(conn):
    late = trade(date(2025, 11, 10), filed=datetime(2026, 12, 1, tzinfo=UTC))
    save_trades(conn, every_year(11, (2023, 2024)) + [late])

    assert classify_owner(conn, "1234", ISSUER, at=NOW) == UNCLASSIFIED
    # Auch nach der Meldung nicht: Die Einstufung für 2026 steht am 01.01.2026 fest.
    assert classify_owner(conn, "1234", ISSUER, at=datetime(2026, 12, 2, tzinfo=UTC)) == UNCLASSIFIED


def test_other_people_do_not_count(conn):
    save_trades(conn, [trade(date(y, 11, 10), owner="999") for y in (2023, 2024, 2025)])
    assert classify_owner(conn, "1234", ISSUER, at=NOW) == UNCLASSIFIED


def test_trades_in_other_companies_do_not_count(conn):
    """Einheit ist das Paar aus Insider und Emittent."""
    save_trades(conn, every_year(11, issuer="999"))
    assert classify_owner(conn, "1234", ISSUER, at=NOW) == UNCLASSIFIED
    assert classify_owner(conn, "1234", "0000000999", at=NOW) == ROUTINE


def test_joint_filing_is_stored_per_person(conn):
    day = date(2025, 11, 10)
    shared = "0000-gemeinsam"
    assert save_trades(conn, [trade(day, "1", accession=shared), trade(day, "2", accession=shared)]) == 2


@pytest.mark.parametrize(
    "kwargs",
    [
        {"owner_cik": "Max Mustermann"},
        {"owner_cik": ""},
        {"line": -1},
        {"filed_at": datetime(2025, 1, 1)},
        {"trade_date": date(2025, 1, 5), "filed_at": datetime(2025, 1, 1, tzinfo=UTC)},
    ],
)
def test_invalid_trades(kwargs):
    base = dict(
        accession="a", line=0, owner_cik="1", issuer_cik="2", ticker=None, code="P",
        acquired=True, shares=D("1"), price=D("1"), trade_date=date(2025, 1, 1),
        filed_at=datetime(2025, 1, 2, tzinfo=UTC),
    )
    base.update(kwargs)
    with pytest.raises(ValueError):
        InsiderTrade(**base)


# Gleiche Regel wie die Nebenauswertung der Latenz-Messung (latency/insider_type.py).
# Weichen die beiden Umsetzungen voneinander ab, schlägt dieser Test fehl.

HISTORIES = {
    "routine": [(2023, 3), (2024, 3), (2025, 3), (2025, 8)],
    "opportunistisch": [(2023, 3), (2024, 6), (2025, 5)],
    "zwei von drei": [(2023, 3), (2024, 3), (2025, 7)],
    "Lücke": [(2023, 3), (2025, 3)],
    "leer": [],
}


@pytest.mark.parametrize("name", HISTORIES)
def test_same_result_as_latency_insider_type(name):
    from finance_ai.latency.insider_history import HistoryTrade, quarters, save_quarter
    from finance_ai.latency.insider_type import InsiderType, classify_insider
    from finance_ai.latency.sightings import connect as latency_connect

    days = [date(y, m, 15) for y, m in HISTORIES[name]]
    latency = latency_connect()
    save_quarter(latency, "2023q1", [HistoryTrade("1234", "320193", d, d, "P") for d in days])
    for q in quarters("2023q2", "2025q4"):
        save_quarter(latency, q, [])
    expected = {
        InsiderType.ROUTINE: ROUTINE,
        InsiderType.OPPORTUNISTISCH: OPPORTUNISTIC,
        InsiderType.OHNE_HISTORIE: UNCLASSIFIED,
    }[classify_insider(latency, "1234", "320193", Y)]

    ours = [trade(d, filed=datetime(d.year, d.month, d.day, 21, tzinfo=UTC)) for d in days]
    assert classify_trade_pattern(ours, Y) == expected


def test_classify_owner_reads_filings_up_to_new_year_in_new_york(conn):
    in_time = trade(date(2025, 12, 29), filed=datetime(2026, 1, 1, 4, 30, tzinfo=UTC))  # 23:30 ET
    too_late = trade(date(2025, 12, 30), filed=datetime(2026, 1, 1, 5, 0, tzinfo=UTC))  # 00:00 ET
    save_trades(conn, every_year(12, (2023, 2024)) + [in_time])
    assert classify_owner(conn, "1234", ISSUER, at=NOW) == ROUTINE

    other = storage.connect()
    save_trades(other, every_year(12, (2023, 2024)) + [too_late])
    assert classify_owner(other, "1234", ISSUER, at=NOW) == UNCLASSIFIED
    other.close()


def test_missing_quarters_are_those_the_classification_needs_and_lacks(conn):
    """Beschluss 14: Die Historie muss vor dem Teststart vollständig sein."""
    needed = [f"{y}q{q}" for y in (2023, 2024, 2025) for q in (1, 2, 3, 4)]
    assert missing_quarters(conn, 2026) == needed

    for quarter in needed:
        if quarter != "2024q2":
            mark_quarter_loaded(conn, quarter, trades=10, at=NOW)
    mark_quarter_loaded(conn, "2026q1", trades=10, at=NOW)  # wird für 2026 nicht gebraucht

    assert missing_quarters(conn, 2026) == ["2024q2"]
    assert loaded_quarters(conn) == set(needed) - {"2024q2"} | {"2026q1"}


def test_marking_a_quarter_twice_keeps_the_first_entry(conn):
    mark_quarter_loaded(conn, "2025q4", trades=10, at=NOW)
    mark_quarter_loaded(conn, "2025q4", trades=0, at=NOW + timedelta(days=1))

    row = conn.execute("SELECT trades, loaded_at FROM insider_history_quarters").fetchone()
    assert (row["trades"], storage.from_db_time(row["loaded_at"])) == (10, NOW)


def test_quarter_name_is_checked(conn):
    with pytest.raises(ValueError, match="Quartal"):
        mark_quarter_loaded(conn, "2025Q4", trades=1, at=NOW)


def test_quarters_between_crosses_years():
    assert quarters_between("2025q3", "2026q2") == ["2025q3", "2025q4", "2026q1", "2026q2"]
    assert quarters_between("2026q2", "2026q1") == []
    with pytest.raises(ValueError, match="Quartal"):
        quarters_between("2025", "2026q1")


def all_quarters_loaded(conn, years=(2023, 2024, 2025), but=()):
    for year in years:
        for q in (1, 2, 3, 4):
            if f"{year}q{q}" not in but:
                mark_quarter_loaded(conn, f"{year}q{q}", trades=10, at=NOW)


def test_no_missing_days_when_the_three_years_are_loaded_as_quarters(conn):
    all_quarters_loaded(conn)

    assert missing_days(conn, 2026) == []


def test_missing_days_are_the_weekdays_of_a_missing_quarter(conn):
    all_quarters_loaded(conn, but={"2025q4"})

    missing = missing_days(conn, 2026)

    assert missing[0] == date(2025, 10, 1) and missing[-1] == date(2025, 12, 31)
    assert all(day.weekday() < 5 for day in missing)
    assert len(missing) == 66  # Werktage Oktober bis Dezember 2025, Feiertage eingeschlossen


def test_loaded_days_close_the_gap_of_a_missing_quarter(conn):
    """Beschluss 14: Die Wochen vor dem Teststart kommen aus den Tagesindizes."""
    all_quarters_loaded(conn, years=(2024, 2025))
    all_quarters_loaded(conn, years=(2026,), but={"2026q4"})
    day = date(2026, 10, 1)
    while day <= date(2026, 12, 31):
        if day != date(2026, 11, 26):
            mark_day_loaded(conn, day, filings=500, trades=900, at=NOW)
        day += timedelta(days=1)

    assert missing_days(conn, 2027) == [date(2026, 11, 26)]


def test_days_the_scan_covers_are_not_missing(conn):
    """Ab dem Tag nach dem Teststart liefert der Scan die Meldungen."""
    all_quarters_loaded(conn, years=(2024, 2025))
    all_quarters_loaded(conn, years=(2026,), but={"2026q4"})
    for day in range(1, 31):
        mark_day_loaded(conn, date(2026, 11, day), filings=500, trades=900, at=NOW)

    assert missing_days(conn, 2027, until=date(2026, 11, 30)) == [
        date(2026, 10, d) for d in range(1, 32) if date(2026, 10, d).weekday() < 5
    ]
    assert missing_days(conn, 2027, until=date(2026, 9, 30)) == []


def test_a_day_is_marked_once(conn):
    mark_day_loaded(conn, date(2026, 11, 24), filings=5, trades=8, at=NOW)
    mark_day_loaded(conn, date(2026, 11, 24), filings=0, trades=0, at=NOW + timedelta(days=1))

    row = conn.execute("SELECT filings, trades, loaded_at FROM insider_history_days").fetchone()
    assert (row["filings"], row["trades"], storage.from_db_time(row["loaded_at"])) == (5, 8, NOW)
    assert loaded_days(conn) == {date(2026, 11, 24)}


def test_a_holiday_that_later_has_an_index_is_replaced(conn):
    mark_day_loaded(conn, date(2026, 11, 26), filings=0, trades=0, at=NOW)
    mark_day_loaded(conn, date(2026, 11, 26), filings=400, trades=700, at=NOW + timedelta(days=1))
    mark_day_loaded(conn, date(2026, 11, 26), filings=0, trades=0, at=NOW + timedelta(days=2))

    row = conn.execute("SELECT filings, trades FROM insider_history_days").fetchone()
    assert (row["filings"], row["trades"]) == (400, 700)


def test_missing_days_reach_back_to_the_first_day_of_the_first_year(conn):
    missing = missing_days(conn, 2027)

    assert (missing[0], missing[-1]) == (date(2024, 1, 1), date(2026, 12, 31))
