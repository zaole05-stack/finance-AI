"""Tests für die Einstufung der Insider-Signale im Lauf (betrieb.py). Kein Netz.

Eigene Datei, damit sie sich nicht mit den offenen Änderungen an test_betrieb.py
überschneidet.
"""

import sqlite3
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

import pytest
from test_betrieb import START, once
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
        FeedClient(constructed_feed(ALDX_FEED)), betrieb.history_classifier(conn)
    )

    storage.save_new_signals(conn, scan(START, T0))

    assert storage.get_signal(conn, f"insider:{ALDX}").tags == {tag}


def test_scan_without_classification_leaves_the_signal_untagged():
    scan = betrieb.edgar_scan(FeedClient(constructed_feed(ALDX_FEED)))

    assert [s.tags for s in scan(START, T0)] == [frozenset()]


def test_gap_days_are_classified_too(db, monkeypatch):
    conn, _, _ = db
    seen = []
    monkeypatch.setattr(insider, "scan_recent", lambda client, since, classify: [])
    monkeypatch.setattr(insider, "scan_day",
                        lambda client, day, classify: seen.append(classify) or [])
    classify = betrieb.history_classifier(conn)

    betrieb.edgar_scan(None, classify)(T0 - timedelta(days=2), T0)

    assert seen == [classify, classify]


def test_failed_classification_is_a_scan_error_and_the_scan_is_repeated(db):
    conn, run, backups = db

    def broken(owner_cik, issuer_cik, at):
        raise sqlite3.OperationalError("database is locked")

    result = once(conn, run, backups,
                  betrieb.edgar_scan(FeedClient(constructed_feed(ALDX_FEED)), broken))

    assert "Scan: " in result.error and ALDX in result.error and "locked" in result.error
    assert result.scan_until is None and result.new_signals == 0
    assert betrieb.scan_start(conn, run) == START
    assert storage.get_signal(conn, f"insider:{ALDX}") is None


def test_cli_run_classifies_with_the_history_of_its_database(db, tmp_path, monkeypatch):
    conn, run, backups = db
    earlier_trades(conn, (11, 11, 11))
    conn.close()
    seen = {}

    def fake_edgar_scan(client, classify=None):
        seen["classify"] = classify
        return lambda since, now: []

    def fake_run_once(conn, run, scan, prices, market_cap, backup_dir):
        seen["tag"] = seen["classify"](ALDX_OWNER, ALDX_ISSUER, T0)
        return betrieb.OperationRun(run.id, T0, T0, START, T0, 0, 0, (), None, None)

    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.org")
    monkeypatch.setattr(betrieb, "edgar_scan", fake_edgar_scan)
    monkeypatch.setattr(betrieb, "run_once", fake_run_once)

    betrieb.main(["--db", str(tmp_path / "finance_ai.sqlite"), "--backup-dir", str(backups),
                  "lauf", "--testlauf", run.id])

    assert seen["tag"] == ROUTINE
