"""Tests: Befehl `historie-nachladen` (betrieb.py). Kein Netz."""

import sqlite3
from datetime import UTC, date, datetime

import pytest
from test_decision import RULES
from test_form4_backfill import NOV_24, Edgar, left_out_trade
from test_insider import ALDX, CBK, DGICA, LEE, NO_TICKER

from finance_ai import betrieb
from finance_ai.core import storage
from finance_ai.core.insider_history import loaded_days, mark_quarter_loaded
from finance_ai.core.settings import Settings
from finance_ai.core.testrun import create_test_run, default_portfolios, end_test_run
from finance_ai.data import form4_backfill, sec_edgar
from finance_ai.decision.regelwerk import code_rules
from finance_ai.experts import insider

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
NOV_24_AND_25 = NOV_24 | {"form.20261125.idx": NOV_24["form.20261124.idx"]}


class Created(list):
    """Einstellungen, mit denen der Befehl seinen EDGAR-Client anlegt."""

    client = None


@pytest.fixture
def cli(tmp_path, monkeypatch):
    """Ruft den Befehl mit einem EDGAR aus dem Speicher auf."""
    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.org")
    path = tmp_path / "finance_ai.sqlite"
    created = Created()

    def create(user_agent, **settings):
        created.append(settings)
        return created.client

    def call(client, *args, clock=lambda: NOW):
        created.client = client
        monkeypatch.setattr(sec_edgar, "EdgarClient", create)
        return betrieb.main(
            ["--db", str(path), "--backup-dir", str(tmp_path / "b"), "historie-nachladen", *args],
            clock=clock,
        )

    call.path = path
    call.created = created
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
    assert "Lade 2026-11-21 bis 2026-11-24 (4 Tage)" in out
    assert "2026-11-24: 5 Meldungen, 8 neue Trades" in out
    assert "2026-11-23: kein Tagesindex" in out
    assert "2026-11-22" not in out
    assert "1 Tage, 5 Meldungen, 8 neue Trades." in out
    assert trades_in(cli.path) == 8


def test_cli_sums_up_days_filings_and_trades(cli, capsys):
    cli(Edgar(NOV_24_AND_25), "--von", "2026-11-24", "--bis", "2026-11-25")

    assert "2 Tage, 10 Meldungen, 8 neue Trades." in capsys.readouterr().out


def test_cli_shows_trades_the_history_leaves_out(cli, capsys):
    cli(Edgar(NOV_24, {ALDX: left_out_trade()}), "--von", "2026-11-24", "--bis", "2026-11-24")

    assert "2026-11-24: 5 Meldungen, 7 neue Trades, 1 ausgelassen" in capsys.readouterr().out


def test_cli_lists_weekdays_without_index_between_loaded_days(cli, capsys):
    """Feiertag oder Lücke: Ohne Kalender muss ein Mensch es entscheiden können."""
    friday = NOV_24 | {"form.20261127.idx": NOV_24["form.20261124.idx"]}

    code = cli(Edgar(friday), "--von", "2026-11-24", "--bis", "2026-11-27")

    out = capsys.readouterr().out
    assert code == 0
    assert "Werktage ohne Tagesindex: 2026-11-25, 2026-11-26" in out


@pytest.mark.parametrize(
    "index",
    ["", "Description: Daily Index\n\nForm Type   Company Name\n", "<html>Wartung</html>"],
    ids=["leer", "nur Kopf", "HTML"],
)
def test_cli_does_not_trust_an_index_without_any_form_4(cli, capsys, index):
    """An jedem Werktag gibt es Hunderte Form 4. Keine einzige heißt: Index unvollständig."""
    code = cli(Edgar({"form.20261124.idx": index}), "--von", "2026-11-24", "--bis", "2026-11-24")

    out = capsys.readouterr().out
    assert code == 1
    assert "2026-11-24: Tagesindex ohne Form-4-Meldung" in out
    assert "--von 2026-11-24 --bis 2026-11-24" in out


def test_cli_slows_down_for_the_other_programs_that_ask_the_sec(cli):
    """Der stündliche Lauf und die Latenzmessung teilen sich die 10 Abrufe je Sekunde."""
    cli(Edgar(NOV_24), "--von", "2026-11-24", "--bis", "2026-11-24")

    (settings,) = cli.created
    assert settings["min_interval"] >= 0.5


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

    client = Edgar(NOV_24, down)

    with pytest.raises(SystemExit, match="Abgebrochen am 2026-11-24.*--von 2026-11-24"):
        cli(client, "--von", "2026-11-24", "--bis", "2026-11-25")

    assert len(client.filings_requested) == 5


def test_cli_names_earlier_incomplete_days_when_it_stops_later(cli, capsys):
    """Sonst führt „Fortsetzen mit --von“ am unvollständigen Tag vorbei."""
    dead = [f"0000000001-26-00000{n}" for n in range(5)]
    indexes = NOV_24 | {
        "form.20261125.idx": "".join(
            f"4   Example Owner   1   20261125   edgar/data/1/{a}.txt\n" for a in dead
        )
    }
    replies = {CBK: OSError("Zeitüberschreitung")} | {a: OSError("keine Verbindung") for a in dead}

    with pytest.raises(SystemExit) as stop:
        cli(Edgar(indexes, replies), "--von", "2026-11-24", "--bis", "2026-11-25")

    message = str(stop.value)
    assert "Abgebrochen am 2026-11-25" in message and "--von 2026-11-25" in message
    assert "--von 2026-11-24 --bis 2026-11-24" in message
    assert f"{CBK}: Zeitüberschreitung" in capsys.readouterr().out


def test_cli_without_sec_user_agent_says_what_is_missing(cli, monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "")

    with pytest.raises(SystemExit, match="SEC_USER_AGENT fehlt"):
        cli(Edgar(NOV_24), "--von", "2026-11-24", "--bis", "2026-11-24")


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


def test_cli_start_day_wins_over_the_loaded_quarters(cli):
    conn = storage.connect(cli.path)
    mark_quarter_loaded(conn, "2026q3", 0, NOW)
    conn.close()
    client = Edgar({})

    cli(client, "--von", "2026-11-24", "--bis", "2026-11-24")

    assert client.requested == ["form.20261124.idx"]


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


def test_cli_rejects_a_day_it_cannot_read(cli, capsys):
    with pytest.raises(SystemExit) as stop:
        cli(Edgar({}), "--von", "24.11.2026", "--bis", "2026-11-24")

    assert stop.value.code == 2
    assert "JJJJ-MM-TT" in capsys.readouterr().err


def test_cli_warns_that_days_of_a_past_year_already_count(cli, capsys):
    """Ab dem 01.01. zählt das Vorjahr. Frühere Signale behalten ihr Tag."""
    in_january = datetime(2027, 1, 5, 12, tzinfo=UTC)

    cli(Edgar(NOV_24), "--von", "2026-11-24", "--bis", "2026-11-24", clock=lambda: in_january)

    assert "Tage aus 2026 zählen schon für die Einstufung" in capsys.readouterr().out


def test_cli_does_not_warn_about_the_running_year(cli, capsys):
    cli(Edgar(NOV_24), "--von", "2026-11-24", "--bis", "2026-11-24")

    assert "Einstufung" not in capsys.readouterr().out


def running_test(path, started_at, ended_at=None):
    conn = storage.connect(path)
    create_test_run(
        conn, "insider-91d", "Insider", "a", started_at, Settings(rules=RULES),
        default_portfolios([insider.EXPERT]), code_rules=code_rules(),
    )
    if ended_at:
        end_test_run(conn, "insider-91d", ended_at)
    conn.close()


def test_cli_says_when_the_start_day_of_the_test_is_not_covered(cli, capsys):
    """Der Scan sieht den Starttag erst ab der Startuhrzeit."""
    running_test(cli.path, datetime(2026, 11, 25, 15, tzinfo=UTC))

    cli(Edgar(NOV_24), "--von", "2026-11-24", "--bis", "2026-11-24")

    out = capsys.readouterr().out
    assert "Testlauf insider-91d" in out and "--von 2026-11-25 --bis 2026-11-25" in out


def test_cli_is_quiet_about_the_test_when_its_start_day_is_covered(cli, capsys):
    running_test(cli.path, datetime(2026, 11, 25, 15, tzinfo=UTC))

    cli(Edgar(NOV_24_AND_25), "--von", "2026-11-24", "--bis", "2026-11-25")

    assert "Testlauf" not in capsys.readouterr().out


def test_cli_takes_the_start_day_of_the_test_in_new_york(cli, capsys):
    running_test(cli.path, datetime(2026, 11, 25, 3, tzinfo=UTC))  # in New York noch der 24.11.

    cli(Edgar(NOV_24), "--von", "2026-11-24", "--bis", "2026-11-24")

    assert "Testlauf" not in capsys.readouterr().out


def test_cli_is_quiet_about_a_test_that_has_ended(cli, capsys):
    start = datetime(2026, 11, 25, 15, tzinfo=UTC)
    running_test(cli.path, start, ended_at=datetime(2026, 11, 26, 15, tzinfo=UTC))

    cli(Edgar(NOV_24), "--von", "2026-11-24", "--bis", "2026-11-24")

    assert "Testlauf" not in capsys.readouterr().out


def days_in(path):
    conn = storage.connect(path)
    try:
        return loaded_days(conn)
    finally:
        conn.close()


def test_cli_records_complete_days_and_holidays_before_a_loaded_day(cli):
    """Nur so kann der Lauf später prüfen, ob die Lücke geschlossen ist."""
    friday = NOV_24 | {"form.20261127.idx": NOV_24["form.20261124.idx"]}

    cli(Edgar(friday), "--von", "2026-11-24", "--bis", "2026-11-30")

    # 25. und 26.11. ohne Index vor einem Tag mit Index: Feiertag. 28./29.: Wochenende.
    # 30.11. ohne Index am Ende: vielleicht noch nicht veröffentlicht.
    assert days_in(cli.path) == {date(2026, 11, d) for d in (24, 25, 26, 27)}


def test_cli_does_not_record_a_day_with_filings_it_could_not_load(cli):
    client = Edgar(NOV_24, {CBK: OSError("Zeitüberschreitung")})

    cli(client, "--von", "2026-11-24", "--bis", "2026-11-24")

    assert days_in(cli.path) == set()


def test_cli_does_not_record_an_index_without_any_form_4(cli):
    cli(Edgar({"form.20261124.idx": ""}), "--von", "2026-11-24", "--bis", "2026-11-24")

    assert days_in(cli.path) == set()


def test_cli_records_the_days_before_it_stops(cli):
    dead = [f"0000000001-26-00000{n}" for n in range(5)]
    indexes = NOV_24 | {
        "form.20261125.idx": "".join(
            f"4   Example Owner   1   20261125   edgar/data/1/{a}.txt\n" for a in dead
        )
    }

    with pytest.raises(SystemExit):
        cli(Edgar(indexes, {a: OSError("keine Verbindung") for a in dead}),
            "--von", "2026-11-24", "--bis", "2026-11-25")

    assert days_in(cli.path) == {date(2026, 11, 24)}


@pytest.mark.parametrize(
    ("day", "quarter"),
    [
        (date(2027, 1, 1), "2026q4"),
        (date(2027, 3, 31), "2026q4"),
        (date(2027, 4, 1), "2027q1"),
        (date(2027, 9, 30), "2027q2"),
        (date(2027, 12, 31), "2027q3"),
    ],
)
def test_history_is_loaded_up_to_the_last_finished_quarter(day, quarter):
    assert betrieb._previous_quarter(day) == quarter


DEC_3 = datetime(2026, 12, 3, 12, tzinfo=UTC)
ONE_DAY = ("--von", "2026-11-24", "--bis", "2026-11-24")


def test_cli_day_is_complete_when_the_sec_has_deleted_a_filing(cli, capsys):
    """Am 19.10.2026 stand 0001999371-26-023092 im Index, gab es aber nicht mehr.
    Ohne diese Regel bliebe der Tag für immer offen, und ab Januar wartete der Scan."""
    code = cli(Edgar(NOV_24, {CBK: None}), *ONE_DAY, clock=lambda: DEC_3)

    out = capsys.readouterr().out
    assert code == 0
    assert "1 bei der SEC gelöscht" in out and CBK in out
    assert "wiederholen" not in out
    assert days_in(cli.path) == {date(2026, 11, 24)}


@pytest.mark.parametrize("now, complete", [
    (datetime(2026, 12, 1, 3, tzinfo=UTC), False),  # in New York noch der 30.11.
    (NOW, True),
])
def test_cli_waits_seven_days_before_a_missing_filing_counts_as_deleted(cli, capsys, now, complete):
    code = cli(Edgar(NOV_24, {CBK: None}), *ONE_DAY, clock=lambda: now)

    assert code == (0 if complete else 1)
    assert bool(days_in(cli.path)) is complete
    assert ("ab 2026-12-01" in capsys.readouterr().out) is not complete


@pytest.mark.parametrize("missing, complete", [(3, True), (4, False)])
def test_cli_many_missing_filings_are_a_fault_and_not_deletions(cli, capsys, missing, complete):
    gone = {a: None for a in (ALDX, CBK, LEE, NO_TICKER)[:missing]}

    code = cli(Edgar(NOV_24, gone), *ONE_DAY, clock=lambda: DEC_3)

    assert code == (0 if complete else 1)
    assert bool(days_in(cli.path)) is complete
    assert ("wiederholen" in capsys.readouterr().out) is not complete


def test_cli_deleted_filing_does_not_hide_one_that_failed(cli, capsys):
    client = Edgar(NOV_24, {CBK: None, LEE: OSError("Zeitüberschreitung")})

    assert cli(client, *ONE_DAY, clock=lambda: DEC_3) == 1

    assert f"{LEE}: Zeitüberschreitung" in capsys.readouterr().out
    assert days_in(cli.path) == set()


def test_cli_index_that_appears_later_replaces_the_holiday(cli):
    """Der Feiertag steht mit null Meldungen da, sonst bliebe er trotz Index stehen."""
    index = NOV_24["form.20261124.idx"]
    cli(Edgar({"form.20261125.idx": index}), "--von", "2026-11-24", "--bis", "2026-11-25")
    cli(Edgar({"form.20261124.idx": index}), *ONE_DAY)

    conn = storage.connect(cli.path)
    filings = dict(conn.execute("SELECT day, filings FROM insider_history_days"))
    conn.close()
    assert filings["2026-11-24"] == 5
