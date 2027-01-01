"""Tests für die Einstufung der Insider-Signale im Lauf (betrieb.py). Kein Netz.

Eigene Datei, damit sie sich nicht mit den offenen Änderungen an test_betrieb.py
überschneidet.
"""

import sqlite3
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest
from test_betrieb import HOUR, START, once
from test_decision import RULES, T0
from test_insider import ALDX, FeedClient, constructed_feed

from finance_ai import betrieb
from finance_ai.core import storage
from finance_ai.core.insider_history import InsiderTrade, save_trades
from finance_ai.core.models import OPPORTUNISTIC, ROUTINE, UNCLASSIFIED
from finance_ai.core.settings import Settings
from finance_ai.core.testrun import create_test_run, default_portfolios
from finance_ai.decision.regelwerk import code_rules
from finance_ai.experts import insider

# Ein Eintrag vor dem letzten Scan (START ist 08:00 Uhr New York): Erst er zeigt,
# dass der Feed weit genug zurückreicht. Abgerufen wird er nicht.
EARLIER = ("0001368469-26-000010", "0001341235", "Issuer", "2026-11-24T07:00:00-05:00")
# Nach einer Pause reicht der Feed nur bis Dienstag 20 Uhr. Davor hilft der Tagesindex.
AFTER_A_BREAK = ("0001368469-26-000010", "0001341235", "Issuer", "2026-11-24T20:00:00-05:00")
BREAK_START = datetime(2026, 11, 24, 10, tzinfo=UTC)  # Dienstag 05:00 Uhr New York
BREAK_END = datetime(2026, 11, 25, 7, tzinfo=UTC)  # Mittwoch 02:00 Uhr New York


def reaching_feed(*entries):
    return constructed_feed(*entries, EARLIER)


@pytest.fixture
def db(tmp_path):
    conn = storage.connect(tmp_path / "finance_ai.sqlite")
    run = create_test_run(
        conn, "insider-91d", "Insider", "a", START, Settings(rules=RULES),
        default_portfolios([insider.EXPERT]), code_rules=code_rules(),
    )
    yield conn, run, tmp_path / "backups"
    conn.close()


# Echte Meldung vom 24.11.2026: Der CEO von Aldeyra (Owner-CIK 1579179, Emittent
# 1341235) kauft. Die Vorgeschichte in der Tabelle ist ausgedacht.

ALDX_OWNER, ALDX_ISSUER = "0001579179", "0001341235"
ALDX_FEED = (ALDX, ALDX_ISSUER, "Issuer", "2026-11-24T08:30:00-05:00")


def earlier_trades(conn, months):
    """Je ein Kauf des CEO in den Jahren 2023 bis 2025, im genannten Monat."""
    save_trades(conn, [
        InsiderTrade(
            accession=f"0000000000-{year % 100}-{month:06d}", line=0, owner_cik=ALDX_OWNER,
            issuer_cik=ALDX_ISSUER, ticker="ALDX", code="P", acquired=True, shares=D("100"),
            price=D("5"), trade_date=date(year, month, 10),
            filed_at=datetime(year, month, 12, 21, tzinfo=UTC),
        )
        for year, month in zip((2023, 2024, 2025), months, strict=False)
    ])


@pytest.mark.parametrize(
    ("months", "tag"),
    [((11, 11, 11), ROUTINE), ((1, 5, 9), OPPORTUNISTIC), ((11, 11), UNCLASSIFIED), ((), UNCLASSIFIED)],
)
def test_scan_tags_a_signal_with_the_trade_pattern_from_the_history(db, months, tag):
    conn, run, _ = db
    earlier_trades(conn, months)
    scan = betrieb.edgar_scan(
        FeedClient(reaching_feed(ALDX_FEED)), betrieb.history_classifier(conn)
    )

    storage.save_new_signals(conn, scan(START, T0))

    assert storage.get_signal(conn, f"insider:{ALDX}").tags == {tag}


def test_scan_without_classification_leaves_the_signal_untagged():
    scan = betrieb.edgar_scan(FeedClient(reaching_feed(ALDX_FEED)))

    assert [s.tags for s in scan(START, T0)] == [frozenset()]


def test_gap_days_are_classified_too(db):
    """Die ALDX-Meldung steht nur im Tagesindex vom Dienstag, nicht im Feed."""
    conn, _, _ = db
    earlier_trades(conn, (11, 11, 11))
    client = FeedClient(constructed_feed(AFTER_A_BREAK))

    signals = betrieb.edgar_scan(client, betrieb.history_classifier(conn))(BREAK_START, BREAK_END)

    assert {s.id: s.tags for s in signals}[f"insider:{ALDX}"] == {ROUTINE}


def test_failed_classification_is_a_scan_error_and_the_next_run_catches_up(db):
    conn, run, backups = db
    client = FeedClient(reaching_feed(ALDX_FEED), reaching_feed(ALDX_FEED))

    def broken(owner_cik, issuer_cik, at):
        raise sqlite3.OperationalError("database is locked")

    failed = once(conn, run, backups, betrieb.edgar_scan(client, broken))

    assert "Scan: " in failed.error and ALDX in failed.error and "locked" in failed.error
    assert failed.scan_until is None and failed.new_signals == 0
    assert storage.get_signal(conn, f"insider:{ALDX}") is None

    again = once(conn, run, backups,
                 betrieb.edgar_scan(client, betrieb.history_classifier(conn)), at=T0 + HOUR)

    assert again.scan_since == START and again.new_signals == 1
    assert storage.get_signal(conn, f"insider:{ALDX}").tags == {UNCLASSIFIED}


def test_classification_is_as_of_new_year_of_the_filing_year(db):
    """Stand ist der 01.01. des Meldejahrs in New York, nicht der Tag des Laufs.

    Folge am Jahreswechsel: Ab dem 01.01.2027 zählen 2024 bis 2026. Fehlt 2026 in
    der Tabelle, ist derselbe Insider ab Mitternacht nicht mehr einstufbar.
    """
    conn, _, _ = db
    earlier_trades(conn, (11, 11, 11))
    classify = betrieb.history_classifier(conn)
    new_york = timezone(timedelta(hours=-5))

    assert classify(ALDX_OWNER, ALDX_ISSUER, datetime(2026, 12, 31, 23, 30, tzinfo=new_york)) == ROUTINE
    assert classify(ALDX_OWNER, ALDX_ISSUER, datetime(2027, 1, 1, 0, 10, tzinfo=new_york)) == UNCLASSIFIED


def test_cli_run_classifies_with_the_history_of_its_database(db, tmp_path, monkeypatch):
    conn, run, backups = db
    earlier_trades(conn, (11, 11, 11))
    conn.close()
    seen = {}

    def fake_edgar_scan(client, classify=None, on_filing=None, test_start=None):
        seen["classify"] = classify
        return lambda since, now: []

    def fake_run_once(conn, run, scan, prices, market_cap, backup_dir):
        seen["tag"] = seen["classify"](ALDX_OWNER, ALDX_ISSUER, T0)
        return betrieb.OperationRun(
            test_run=run.id, started_at=T0, finished_at=T0, scan_since=START, scan_until=T0,
            new_signals=0, orders=0, missing_prices=(), backup=None, error=None,
        )

    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.org")
    monkeypatch.setattr(betrieb, "edgar_scan", fake_edgar_scan)
    monkeypatch.setattr(betrieb, "run_once", fake_run_once)

    betrieb.main(["--db", str(tmp_path / "finance_ai.sqlite"), "--backup-dir", str(backups),
                  "lauf", "--testlauf", run.id])

    assert seen["tag"] == ROUTINE


@pytest.mark.parametrize(
    ("months", "bought_by", "main_reason", "control_reason"),
    [
        ((11, 11, 11), {"kontrolle:routine"}, "Tag-Filter: routine ausgeschlossen", None),
        ((1, 5, 9), {"main", "shadow:insider"}, None, "Tag-Filter: braucht routine"),
    ],
)
def test_run_sends_routine_buys_only_to_the_control_portfolio(
    db, months, bought_by, main_reason, control_reason
):
    """Vom Feed über die Historie bis zur Order (Beschlüsse 15 bis 17)."""
    conn, run, backups = db
    earlier_trades(conn, months)
    scan = betrieb.edgar_scan(
        FeedClient(reaching_feed(ALDX_FEED)), betrieb.history_classifier(conn)
    )

    # Der Scan stempelt mit der echten Uhr, der Testlauf rechnet mit T0.
    result = once(conn, run, backups,
                  lambda since, now: [replace(s, created_at=now) for s in scan(since, now)])

    assert result.ok

    orders = {o.portfolio.removeprefix(f"{run.id}/") for o in storage.list_orders(conn)}
    assert orders == bought_by
    for key, expected in (("main", main_reason), ("kontrolle:routine", control_reason)):
        (decision,) = storage.list_decisions(conn, f"{run.id}/{key}")
        if expected is None:
            assert decision["order_id"] is not None
        else:
            assert (decision["order_id"], decision["reason"]) == (None, expected)
