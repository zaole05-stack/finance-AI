"""Tests: Befehl `historie-nachladen` (betrieb.py). Kein Netz."""

import sqlite3
from datetime import UTC, datetime

import pytest
from test_form4_backfill import NOV_24, Edgar
from test_insider import ALDX, CBK, DGICA, LEE, NO_TICKER

from finance_ai import betrieb
from finance_ai.core import storage
from finance_ai.core.insider_history import mark_quarter_loaded
from finance_ai.data import form4_backfill, sec_edgar

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


@pytest.fixture
def cli(tmp_path, monkeypatch):
    """Ruft den Befehl mit einem EDGAR aus dem Speicher auf."""
    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.org")
    path = tmp_path / "finance_ai.sqlite"

    def call(client, *args, clock=lambda: NOW):
        monkeypatch.setattr(sec_edgar, "EdgarClient", lambda user_agent: client)
        return betrieb.main(
            ["--db", str(path), "--backup-dir", str(tmp_path / "b"), "historie-nachladen", *args],
            clock=clock,
        )

    call.path = path
    return call


def trades_in(path):
    conn = storage.connect(path)
    try:
        return conn.execute("SELECT COUNT(*) FROM insider_trades").fetchone()[0]
    finally:
        conn.close()


def test_cli_backfills_each_day_and_says_what_it_found(cli, capsys):
    # 21. und 22.11.2026 sind Wochenende, am Montag, 23., gibt es hier keinen Index.
    code = cli(Edgar(NOV_24), "--von", "2026-11-21", "--bis", "2026-11-24")

    out = capsys.readouterr().out
    assert code == 0
    assert "2026-11-24: 5 Meldungen, 8 neue Trades" in out
    assert "2026-11-23: kein Tagesindex" in out
    assert "2026-11-21" not in out and "2026-11-22" not in out
    assert trades_in(cli.path) == 8


def test_cli_asks_to_repeat_when_the_last_days_have_no_index_yet(cli, capsys):
    code = cli(Edgar(NOV_24), "--von", "2026-11-24", "--bis", "2026-11-26")

    out = capsys.readouterr().out
    assert code == 1
    assert "--von 2026-11-25" in out and "noch nicht veröffentlicht" in out


def test_cli_weekend_at_the_end_is_no_reason_to_repeat(cli, capsys):
    friday = {"form.20261127.idx": NOV_24["form.20261124.idx"]}

    code = cli(Edgar(friday), "--von", "2026-11-27", "--bis", "2026-11-29")

    assert code == 0
    assert "wiederholen" not in capsys.readouterr().out


def test_cli_names_filings_it_could_not_load_and_fails(cli, capsys):
    client = Edgar(NOV_24, {CBK: OSError("Zeitüberschreitung")})

    code = cli(client, "--von", "2026-11-24", "--bis", "2026-11-24")

    out = capsys.readouterr().out
    assert code == 1
    assert "1 nicht geladen" in out
    assert f"{CBK}: Zeitüberschreitung" in out
    assert "--von 2026-11-24 --bis 2026-11-24" in out


def test_cli_stops_and_says_where_to_resume_when_the_network_is_down(cli):
    down = {a: OSError("keine Verbindung") for a in (ALDX, CBK, LEE, NO_TICKER, DGICA)}

    with pytest.raises(SystemExit, match="Abgebrochen am 2026-11-24.*--von 2026-11-24"):
        cli(Edgar(NOV_24, down), "--von", "2026-11-24", "--bis", "2026-11-25")


def test_cli_says_where_to_resume_when_the_database_fails(cli, monkeypatch):
    def locked(conn, trades):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(form4_backfill, "save_trades", locked)

    with pytest.raises(SystemExit, match="Abgebrochen am 2026-11-24: database is locked"):
        cli(Edgar(NOV_24), "--von", "2026-11-24", "--bis", "2026-11-24")


@pytest.mark.parametrize(
    ("quarters", "until", "requested"),
    [
        (("2026q2", "2026q3"), "2026-10-02", ["form.20261001.idx", "form.20261002.idx"]),
        (("2025q4",), "2026-01-01", ["form.20260101.idx"]),
    ],
)
def test_cli_starts_after_the_last_loaded_quarter_by_default(cli, quarters, until, requested):
    conn = storage.connect(cli.path)
    for quarter in quarters:
        mark_quarter_loaded(conn, quarter, 0, NOW)
    conn.close()
    client = Edgar({})

    cli(client, "--bis", until)

    assert client.requested == requested


def test_cli_without_loaded_quarter_needs_a_start_day(cli):
    with pytest.raises(SystemExit, match="historie-laden.*--von"):
        cli(Edgar({}), "--bis", "2026-10-02")


def test_cli_ends_yesterday_in_new_york_by_default(cli):
    client = Edgar({})
    late_evening = datetime(2026, 11, 25, 3, tzinfo=UTC)  # in New York noch der 24.11.

    cli(client, "--von", "2026-11-23", clock=lambda: late_evening)

    assert client.requested == ["form.20261123.idx"]


def test_cli_rejects_a_start_after_the_end(cli):
    with pytest.raises(SystemExit, match="liegt nach"):
        cli(Edgar({}), "--von", "2026-11-25", "--bis", "2026-11-24")


def test_cli_rejects_a_day_it_cannot_read(cli):
    with pytest.raises(SystemExit):
        cli(Edgar({}), "--von", "24.11.2026", "--bis", "2026-11-24")
