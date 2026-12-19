"""Tests: Befehl `startklar` (betrieb.py). Kein Netz."""

import sqlite3
from datetime import UTC, date, datetime, timedelta

import pytest
from test_decision import RULES

from finance_ai import betrieb
from finance_ai.core import storage
from finance_ai.core.backup import backup
from finance_ai.core.insider_history import mark_quarter_loaded
from finance_ai.core.settings import Settings
from finance_ai.core.testrun import create_test_run, default_portfolios, end_test_run
from finance_ai.decision.regelwerk import code_rules
from finance_ai.experts import insider

NOW = datetime(2026, 12, 15, 15, tzinfo=UTC)


def complete_history(conn, today=date(2026, 12, 15)):
    for year in (2023, 2024, 2025):
        for q in (1, 2, 3, 4):
            mark_quarter_loaded(conn, f"{year}q{q}", trades=1, at=NOW)
    for q in (1, 2, 3):
        mark_quarter_loaded(conn, f"{today.year}q{q}", trades=1, at=NOW)
    day = date(today.year, 10, 1)
    rows = []
    while day < today:
        rows.append((day.isoformat(), storage.to_db_time(NOW), 1, 1))
        day += timedelta(days=1)
    with conn:  # in einem Zug: einzeln über `mark_day_loaded` dauert es Sekunden
        conn.executemany("INSERT INTO insider_history_days VALUES (?, ?, ?, ?)", rows)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    """Datenbank mit vollständiger Historie, Backup-Ordner mit einer guten Kopie."""
    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.org")
    monkeypatch.setenv("FINANCE_AI_HEARTBEAT_URL", "https://hc-ping.com/test")
    monkeypatch.delenv("FINANCE_AI_BACKUP_DIR", raising=False)
    db = tmp_path / "data" / "finance_ai.sqlite"
    db.parent.mkdir()
    backups = tmp_path / "OneDrive" / "finance-ai"
    backups.mkdir(parents=True)
    conn = storage.connect(db)
    complete_history(conn)
    backup(conn, backups, "taeglich", NOW - timedelta(hours=1))

    class Setup:
        pass

    s = Setup()
    s.conn, s.db, s.backups = conn, db, backups
    yield s
    conn.close()


def startklar(s, *, backups="default", clock=lambda: NOW):
    args = ["--db", str(s.db)]
    if backups is not None:
        args += ["--backup-dir", str(s.backups if backups == "default" else backups)]
    return betrieb.main([*args, "startklar"], clock=clock)


def line(out, name):
    (found,) = [entry for entry in out.splitlines() if name in entry]
    return found


def test_everything_ready(setup, capsys):
    code = startklar(setup)

    out = capsys.readouterr().out
    assert code == 0
    assert "FEHLT" not in out and "WARNUNG" not in out
    assert line(out, "SEC_USER_AGENT").startswith("OK")
    assert line(out, "Insider-Historie 2026").startswith("OK")
    assert "Startklar." in out


def test_missing_sec_user_agent(setup, capsys, monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "")

    code = startklar(setup)

    assert code == 1
    assert line(capsys.readouterr().out, "SEC_USER_AGENT").startswith("FEHLT")


def test_backup_folder_must_be_chosen(setup, capsys):
    """Beschluss 8: Ohne Angabe läge die Kopie neben der Datenbank auf demselben Laptop."""
    code = startklar(setup, backups=None)

    assert code == 1
    assert "FINANCE_AI_BACKUP_DIR" in line(capsys.readouterr().out, "Backup-Ordner")


def test_backup_folder_from_the_environment_counts(setup, capsys, monkeypatch):
    monkeypatch.setenv("FINANCE_AI_BACKUP_DIR", str(setup.backups))

    assert startklar(setup, backups=None) == 0


def test_backup_folder_must_exist(setup, capsys, tmp_path):
    code = startklar(setup, backups=tmp_path / "fehlt")

    assert code == 1
    assert line(capsys.readouterr().out, "Backup-Ordner").startswith("FEHLT")


def test_database_must_not_live_in_onedrive(tmp_path, capsys, monkeypatch):
    """Beschluss 8: Sperrfehler und Konfliktkopien."""
    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.org")
    db = tmp_path / "OneDrive - Privat" / "finance_ai.sqlite"
    db.parent.mkdir()
    backups = tmp_path / "b"
    backups.mkdir()

    code = betrieb.main(["--db", str(db), "--backup-dir", str(backups), "startklar"],
                        clock=lambda: NOW)

    assert code == 1
    assert line(capsys.readouterr().out, "Datenbank").startswith("FEHLT")


def test_no_copy_yet_is_a_warning(setup, capsys, tmp_path):
    """Vor dem ersten Lauf gibt es oft noch keine Kopie: Der Lauf legt sie an."""
    empty = tmp_path / "leer"
    empty.mkdir()

    code = startklar(setup, backups=empty)

    out = capsys.readouterr().out
    assert code == 0
    assert line(out, "Backup zurückspielen").startswith("WARNUNG")
    assert "backup-pruefen" in line(out, "Backup zurückspielen")


def test_copy_that_cannot_be_restored(setup, capsys):
    for path in setup.backups.iterdir():
        path.write_bytes(b"kaputt")

    code = startklar(setup)

    assert code == 1
    assert line(capsys.readouterr().out, "Backup zurückspielen").startswith("FEHLT")


def test_history_gap_for_this_year(setup, capsys):
    setup.conn.execute("DELETE FROM insider_history_quarters WHERE quarter = '2024q2'")
    setup.conn.commit()

    code = startklar(setup)

    found = line(capsys.readouterr().out, "Insider-Historie 2026")
    assert code == 1
    assert found.startswith("FEHLT") and "2024-04-01 bis 2024-06-28" in found
    assert "historie-laden" in found


def test_gap_in_the_running_year_is_a_warning_for_new_year(setup, capsys):
    setup.conn.execute("DELETE FROM insider_history_days WHERE day >= '2026-10-01'")
    setup.conn.commit()

    code = startklar(setup)

    found = line(capsys.readouterr().out, "Insider-Historie 2027")
    assert code == 0
    assert found.startswith("WARNUNG") and "2026-10-01 bis 2026-12-14" in found
    assert "historie-nachladen" in found


def test_today_is_not_yet_needed(setup, capsys):
    """Den Tagesindex von heute gibt es erst morgen."""
    assert startklar(setup) == 0
    assert "2026-12-15" not in capsys.readouterr().out


def run(conn, rules, ended=False):
    create_test_run(
        conn, "insider-91d", "Insider", "a", NOW - timedelta(days=3), Settings(rules=RULES),
        default_portfolios([insider.EXPERT]), code_rules=rules,
    )
    if ended:
        end_test_run(conn, "insider-91d", NOW - timedelta(days=1))


def test_running_test_with_the_same_rules(setup, capsys):
    run(setup.conn, code_rules())

    assert startklar(setup) == 0
    assert line(capsys.readouterr().out, "insider-91d").startswith("OK")


def test_running_test_whose_rules_changed_in_the_code(setup, capsys):
    frozen = code_rules()
    group = next(iter(frozen))
    frozen = {**frozen, group: {**frozen[group], "Erfunden": "alt"}}
    run(setup.conn, frozen)

    code = startklar(setup)

    found = line(capsys.readouterr().out, "insider-91d")
    assert code == 1
    assert found.startswith("FEHLT") and f"{group}.Erfunden" in found


def test_ended_test_is_not_checked(setup, capsys):
    run(setup.conn, {"Alt": {"x": 1}}, ended=True)

    assert startklar(setup) == 0
    assert "insider-91d" not in capsys.readouterr().out


def test_copy_from_a_newer_program_version_is_not_usable(setup, capsys):
    (copy,) = setup.backups.iterdir()
    raw = sqlite3.connect(copy)
    raw.execute("PRAGMA user_version = 9999")
    raw.commit()
    raw.close()

    code = startklar(setup)

    assert code == 1
    assert line(capsys.readouterr().out, "Backup zurückspielen").startswith("FEHLT")
