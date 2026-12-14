"""Tests für den EDGAR-Nachlauf: Zählung der Signale pro Woche (docs/BEREICH-A.md, Offen 4).

Gezählt wird nur. Kein Test und keine Funktion hier rechnet eine Rendite.
"""

import sqlite3
from datetime import UTC, date, datetime
from decimal import Decimal as D
from pathlib import Path

import pytest

from test_backtest import FakePrices, company, shares
from test_sec_insider_history import quarter_zip

from finance_ai import nachlauf
from finance_ai.core import storage
from finance_ai.core.insider_history import mark_quarter_loaded
from finance_ai.core.models import OPPORTUNISTIC, ROUTINE, UNCLASSIFIED
from finance_ai.data.sec_insider_datasets import read_quarter
from finance_ai.nachlauf import Candidate
from finance_ai.paper_trading.daily_prices import PriceCheck, PriceStatus

NOW = datetime(2026, 12, 10, 23, tzinfo=UTC)
CAP = D("2000000000")
FIRST, LAST = date(2026, 4, 1), date(2026, 9, 30)  # Mittwoch bis Mittwoch


def cand(day, ticker="ABC", cap="500000000", pattern=OPPORTUNISTIC, n=[0]):
    n[0] += 1
    return Candidate(f"0000000000-26-{n[0]:06d}", day, ticker,
                     None if cap is None else D(cap), True, pattern)


def test_only_full_weeks_count_and_empty_weeks_stay_visible():
    weeks = nachlauf.weekly(
        [cand(date(2026, 4, 2)),  # angebrochene erste Woche: zählt nicht
         cand(date(2026, 4, 6)), cand(date(2026, 4, 12), "XYZ"), cand(date(2026, 4, 8)),
         cand(date(2026, 9, 28))],  # angebrochene letzte Woche
        FIRST, LAST,
    )

    assert (weeks[0].monday, weeks[-1].monday) == (date(2026, 4, 6), date(2026, 9, 21))
    assert len(weeks) == 25
    assert (weeks[0].signals, weeks[0].tickers) == (3, 2)
    assert all(w.signals == 0 for w in weeks[1:])


def test_stats_name_the_weeks_without_any_signal():
    weeks = nachlauf.weekly(
        [cand(date(2026, 4, 6)), cand(date(2026, 4, 7)), cand(date(2026, 4, 13)),
         cand(date(2026, 4, 20)), cand(date(2026, 4, 21)), cand(date(2026, 4, 22))],
        date(2026, 4, 6), date(2026, 5, 3),
    )
    stats = nachlauf.stats(weeks)

    assert (stats.weeks, stats.total, stats.empty_weeks) == (4, 6, 1)
    assert (stats.mean, stats.median, stats.minimum, stats.maximum) == (1.5, 1.5, 0, 3)


def test_joint_filing_takes_the_most_informative_pattern():
    assert nachlauf.filing_pattern([ROUTINE, OPPORTUNISTIC, UNCLASSIFIED]) == OPPORTUNISTIC
    assert nachlauf.filing_pattern([UNCLASSIFIED, ROUTINE]) == ROUTINE
    assert nachlauf.filing_pattern([UNCLASSIFIED]) == UNCLASSIFIED
    assert nachlauf.filing_pattern([]) == UNCLASSIFIED


def test_funnel_follows_the_filters_of_the_decision():
    report = nachlauf.summarize(
        [cand(date(2026, 4, 6)),
         cand(date(2026, 4, 6), pattern=ROUTINE),
         cand(date(2026, 4, 7), pattern=UNCLASSIFIED),
         cand(date(2026, 4, 7), cap="2000000001"),
         cand(date(2026, 4, 8), cap=None)],
        FIRST, LAST, CAP,
    )

    assert (report.signals, report.cap_unknown, report.cap_too_high, report.cap_ok) == (5, 1, 1, 3)
    assert report.patterns == {ROUTINE: 1, OPPORTUNISTIC: 1, UNCLASSIFIED: 1}
    assert report.groups["alle Signale"].total == 5
    assert report.groups["Börsenwert bis Grenze"].total == 3
    # Das Haupt-Portfolio schließt nur Routine aus, „unclassified“ läuft mit (Beschluss 17).
    assert report.groups["Haupt-Portfolio"].total == 2


def test_count_reads_a_quarter_and_classifies_each_signal(tmp_path):
    """Auszug 2026q3: Von vier Form 4 erfüllen DBD und GPUS die Regeln des Experten."""
    filings = list(read_quarter(quarter_zip(tmp_path)))
    info = {
        "896493": company("896493", shares=[shares(date(2026, 5, 1), date(2026, 3, 31), 10_000_000)]),
        "28823": company("28823", shares=[shares(date(2026, 5, 1), date(2026, 3, 31), 40_000_000)]),
    }
    owners = {"0001214659-26-011255": ("1212502",), "0001368469-26-000010": ("1368469",)}
    asked = []

    def pattern_of(owner_cik, issuer_cik, at):
        asked.append((owner_cik, issuer_cik, at.date()))
        return ROUTINE if owner_cik == "1212502" else UNCLASSIFIED

    prices = FakePrices(PriceCheck(PriceStatus.MISSING, None))  # Börsenwert aus dem Meldepreis
    report = nachlauf.count(
        filings, lambda cik: info.get(str(int(cik))), prices, owners, pattern_of,
        date(2026, 7, 1), date(2026, 9, 30), CAP, NOW,
    )

    assert (report.filings, report.base_rules, report.no_company) == (4, 2, 0)
    assert (report.signals, report.cap_ok, report.cap_too_high) == (2, 1, 1)  # DBD: 40 Mio. × 72,29
    assert report.patterns == {ROUTINE: 1, OPPORTUNISTIC: 0, UNCLASSIFIED: 0}
    assert ("1212502", "896493", date(2026, 8, 31)) in asked
    assert report.cap_from_reported_price == 2


def test_count_ignores_filings_outside_the_period(tmp_path):
    filings = list(read_quarter(quarter_zip(tmp_path)))
    report = nachlauf.count(
        filings, lambda cik: None, FakePrices(), {}, lambda *a: UNCLASSIFIED,
        date(2026, 8, 1), date(2026, 9, 30), CAP, NOW,
    )

    assert (report.filings, report.base_rules, report.no_company) == (1, 1, 1)  # nur GPUS, 31.08.


def test_markdown_shows_counts_but_no_returns():
    report = nachlauf.summarize([cand(date(2026, 4, 6))], FIRST, LAST, CAP)
    text = nachlauf.markdown(report)

    assert "Signale pro Woche" in text and "Haupt-Portfolio" in text
    assert "Rendite" not in text.replace("Keine Rendite", "")


def test_lookup_retries_and_records_what_stays_broken():
    """Die SEC bricht große Antworten manchmal ab (http.client.IncompleteRead)."""
    from http.client import IncompleteRead

    calls = []

    def flaky(cik):
        calls.append(cik)
        if cik == "2" or len(calls) == 1:
            raise IncompleteRead(b"")
        return "Firma"

    failed = []
    lookup = nachlauf.retrying(flaky, failed, attempts=3, pause=lambda seconds: None)

    assert lookup("1") == "Firma" and lookup("2") is None
    assert failed == ["2"] and calls.count("2") == 3


def test_prices_without_network_give_the_cap_from_the_reported_price():
    check = nachlauf.NoPrices().check("ABC", None, date(2026, 4, 6), D("10"))

    assert check.status is PriceStatus.MISSING
    assert nachlauf.NoPrices().raw_close("ABC", date(2026, 4, 6)) is None


def test_count_refuses_a_period_the_signal_builder_would_silently_drop():
    # evaluation/backtest.py lässt Meldungen nach seinem Enddatum ohne Hinweis weg.
    with pytest.raises(ValueError, match="endet"):
        nachlauf.count([], lambda cik: None, FakePrices(), {}, lambda *a: UNCLASSIFIED,
                       date(2026, 10, 1), date(2026, 12, 31), CAP, NOW)


def history_file(tmp_path, years=(2023, 2024, 2025)):
    path = tmp_path / "historie.sqlite"
    conn = storage.connect(path)
    for year in years:
        for quarter in (1, 2, 3, 4):
            mark_quarter_loaded(conn, f"{year}q{quarter}", 30000, NOW)
    conn.close()
    return path


def test_history_is_only_read(tmp_path):
    conn = nachlauf.open_history(history_file(tmp_path), FIRST, LAST)

    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        conn.execute("DELETE FROM insider_history_quarters")
    conn.close()


def test_file_without_history_is_refused_and_left_alone(tmp_path):
    """Eine fremde Datenbank darf weder migriert noch gesichert werden."""
    path = tmp_path / "fremd.sqlite"
    other = sqlite3.connect(path)
    other.execute("CREATE TABLE notizen (text TEXT)")
    other.commit()
    other.close()
    before = path.read_bytes()

    with pytest.raises(SystemExit, match="historie-laden"):
        nachlauf.open_history(path, FIRST, LAST)

    assert path.read_bytes() == before
    assert [entry.name for entry in tmp_path.iterdir()] == ["fremd.sqlite"]


def test_incomplete_history_is_refused(tmp_path):
    path = history_file(tmp_path, years=(2023, 2025))

    with pytest.raises(SystemExit, match="2024q1, 2024q2, 2024q3, 2024q4"):
        nachlauf.open_history(path, FIRST, LAST)


def test_command_stops_before_any_download_when_history_is_missing(tmp_path):
    with pytest.raises(SystemExit, match="fehlt"):
        nachlauf.main(["--von", "2026q2", "--bis", "2026q3",
                       "--historie", str(tmp_path / "gibt-es-nicht.sqlite"),
                       "--data", str(tmp_path)])

    assert list(tmp_path.iterdir()) == []


def test_command_stops_before_any_download_when_history_is_incomplete(tmp_path):
    path = history_file(tmp_path, years=(2023, 2024))

    with pytest.raises(SystemExit, match="2025q1"):
        nachlauf.main(["--von", "2026q2", "--bis", "2026q3", "--historie", str(path),
                       "--data", str(tmp_path / "data")])

    assert not (tmp_path / "data").exists()


@pytest.mark.parametrize(("wanted", "report", "numbers"), [
    (None, "data/nachlauf.md", "data/nachlauf.json"),
    ("aus/lauf.md", "aus/lauf.md", "aus/lauf.json"),
    ("aus/lauf.json", "aus/lauf.md", "aus/lauf.json"),  # überschrieb sich vorher selbst
    ("aus/lauf", "aus/lauf", "aus/lauf.json"),
])
def test_report_and_numbers_never_share_a_file(wanted, report, numbers):
    paths = nachlauf.report_paths(None if wanted is None else Path(wanted), Path("data"))

    assert paths == (Path(report), Path(numbers))


def test_quarters_turn_into_their_first_and_last_day():
    assert nachlauf._quarter_days("2026q2", "2026q3") == (FIRST, LAST)
    assert nachlauf._quarter_days("2025q4", "2025q4") == (date(2025, 10, 1), date(2025, 12, 31))


def test_lookup_does_not_hide_programming_errors():
    """Nur Netzfehler gelten als „ohne Firmendaten“, ein Fehler im Code bricht ab."""

    def broken(cik):
        raise KeyError("filings")

    lookup = nachlauf.retrying(broken, [], attempts=3, pause=lambda seconds: None)

    with pytest.raises(KeyError):
        lookup("1")


def test_lookup_retries_a_truncated_json_answer():
    import json

    def truncated(cik):
        return json.loads('{"cik": ')

    failed = []
    assert nachlauf.retrying(truncated, failed, pause=lambda seconds: None)("7") is None
    assert failed == ["7"]


def test_prices_stop_when_every_request_fails():
    """Scheitert jeder Abruf, liegt es am Code oder an Yahoo, nicht an einzelnen Aktien."""

    class Broken:
        def check(self, ticker, info, day, price):
            raise TypeError("'NoneType' object is not subscriptable")

    prices = nachlauf.TolerantPrices(Broken(), give_up_after=3)
    for _ in range(2):
        assert prices.check("X", None, date(2026, 5, 4), D(1)).status is PriceStatus.MISSING
    with pytest.raises(RuntimeError, match="jeder Kursabruf"):
        prices.check("X", None, date(2026, 5, 4), D(1))


def test_prices_keep_going_once_one_request_worked():
    calls = []

    class Flaky:
        def check(self, ticker, info, day, price):
            calls.append(ticker)
            if len(calls) == 1:
                return PriceCheck(PriceStatus.OK, ticker)
            raise ValueError("kein Kurs")

    prices = nachlauf.TolerantPrices(Flaky(), give_up_after=3)
    for _ in range(6):
        prices.check("X", None, date(2026, 5, 4), D(1))
    assert prices.failed == 5


def test_damaged_quarter_file_is_deleted_and_named(tmp_path):
    good = quarter_zip(tmp_path)
    broken = tmp_path / "2026q2_form345.zip"
    broken.write_text("<html>Fehlerseite</html>", encoding="utf-8")

    with pytest.raises(SystemExit, match="2026q2_form345.zip.*gelöscht"):
        nachlauf.read_leaders([broken, good])

    assert not broken.exists() and good.exists()


def test_quarter_file_with_changed_format_is_named(tmp_path):
    def renamed(name, text):
        return text.replace("RPTOWNER_RELATIONSHIP", "ROLLE", 1) if name == "REPORTINGOWNER.tsv" else text

    with pytest.raises(SystemExit, match="RPTOWNER_RELATIONSHIP"):
        nachlauf.read_leaders([quarter_zip(tmp_path, change=renamed)])
