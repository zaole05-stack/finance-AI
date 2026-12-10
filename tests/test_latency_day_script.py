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
