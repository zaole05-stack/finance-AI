"""Tests für den täglichen Betrieb der Latenz-Messung (scripts/latency-day.ps1, poll --until).

Das Tagesskript läuft gegen ein Ersatz-Python (eine .cmd-Datei), nie gegen die SEC.
"""

import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from finance_ai.data.sec_edgar import EASTERN

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "latency-day.ps1"

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="PowerShell-Skript für Windows")


def run_day(tmp_path: Path, fake_cmd: str, seconds: int, retry: int = 1) -> tuple[int, str]:
    """Startet das Tagesskript ohne Warten, `--until` = jetzt + `seconds` in ET."""
    fake = tmp_path / "fake-python.cmd"
    fake.write_text(fake_cmd, encoding="ascii")
    until = (datetime.now(UTC) + timedelta(seconds=seconds)).astimezone(EASTERN)
    logs = tmp_path / "logs"
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT),
         "-NoWait", "-Until", until.strftime("%H:%M:%S"), "-Python", str(fake),
         "-LogDir", str(logs), "-RetrySeconds", str(retry), "-Db", str(tmp_path / "x.sqlite")],
        capture_output=True, timeout=seconds + 60,
    )
    log = "".join(p.read_text(encoding="utf-8-sig") for p in logs.glob("latency-*.log"))
    return done.returncode, log


@windows_only
def test_day_keeps_restarting_poll_until_end(tmp_path):
    """Ein früh scheiternder poll wird bis --until neu gestartet, nicht nach 5 Versuchen aufgegeben."""
    # Ein Versuch dauert etwa 2 s (w32tm, cmd, 1 s Pause). 20 s lassen Luft über 5 Versuche,
    # auch wenn w32tm ohne Netz länger braucht.
    code, log = run_day(tmp_path, "@echo fake %*\r\n@exit /b 1\r\n", seconds=20)
    assert log.count("poll vorzeitig beendet") > 5, log
    assert "prices" in log and "owners" in log
    assert code == 1  # Messung fehlgeschlagen: die Aufgabe zeigt einen Fehler


@windows_only
def test_day_reports_success_when_poll_runs_to_end(tmp_path):
    """poll läuft bis --until und endet mit 0: kein Neustart, Exitcode 0."""
    # Der Puffer bis --until muss den Start von PowerShell mit Add-Type abdecken (oft über
    # 2 s), sonst meldet das Skript „zu spät gestartet“. Der Ersatz-poll läuft darüber hinaus.
    # Nur poll wartet (~15 s); %3 ist der Unterbefehl nach "-m finance_ai.latency".
    fake = '@if "%3"=="poll" ping -n 16 127.0.0.1 >nul\r\n@exit /b 0\r\n'
    code, log = run_day(tmp_path, fake, seconds=10)
    assert "poll bis" in log and "Ende" in log, log
    assert "poll vorzeitig beendet" not in log
    assert code == 0


def run_day_again(tmp_path: Path, earlier_log: str) -> tuple[int, str]:
    """Zweiter Start am selben Tag nach --until (Anmelde-Trigger), Protokoll des ersten Laufs liegt schon da."""
    logs = tmp_path / "logs"
    logs.mkdir()
    today = datetime.now(UTC).astimezone(EASTERN)
    (logs / f"latency-{today:%Y-%m-%d}.log").write_text(earlier_log, encoding="utf-8")
    fake = tmp_path / "fake-python.cmd"
    fake.write_text("@echo fake %*\r\n@exit /b 0\r\n", encoding="ascii")
    until = today - timedelta(seconds=5)
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT),
         "-NoWait", "-Until", until.strftime("%H:%M:%S"), "-Python", str(fake),
         "-LogDir", str(logs), "-RetrySeconds", "1", "-Db", str(tmp_path / "x.sqlite")],
        capture_output=True, timeout=60,
    )
    return done.returncode, "".join(p.read_text(encoding="utf-8-sig") for p in logs.glob("latency-*.log"))


@windows_only
def test_day_already_finished_does_nothing(tmp_path):
    """Anmeldung am Abend nach einem fertigen Tag: kein zweites prices/owners, kein Fehler."""
    code, log = run_day_again(tmp_path, "16:12:00 ET  prices\n16:12:30 ET  owners\n16:13:00 ET  Ende, poll vollständig\n")
    assert "Tag schon abgeschlossen" in log, log
    assert log.count("ET  prices") == 1
    assert code == 0


@windows_only
def test_day_interrupted_by_restart_still_runs_prices(tmp_path):
    """Neustart mitten im Handel, Anmeldung nach --until: prices und owners laufen noch."""
    code, log = run_day_again(tmp_path, "09:41:30 ET  poll bis 16:05 ET (Versuch 1)\n")
    assert "Tag schon abgeschlossen" not in log
    assert log.count("ET  prices") == 1 and "ET  owners" in log
    assert code == 1  # poll war nicht vollständig


def test_cli_poll_passes_until_to_run(monkeypatch, tmp_path):
    """`poll --until` kommt beim Poller an. Startet nie einen echten Poller: run ist ersetzt."""
    import finance_ai.config as config
    import finance_ai.latency.poll as poll
    from finance_ai.latency.__main__ import main

    stops = []
    monkeypatch.setattr(poll, "run", lambda *a, stop, **kw: stops.append(stop))
    monkeypatch.setattr(config, "sec_user_agent", lambda: "test test@example.com")
    assert poll.run is not None and len(stops) == 0  # ersetzt, bevor main läuft

    main(["poll", "--until", "00:00", "--db", str(tmp_path / "a.sqlite")])
    main(["poll", "--db", str(tmp_path / "b.sqlite")])
    assert stops[0]() is True  # jede Uhrzeit liegt ab 00:00
    assert stops[1]() is False
