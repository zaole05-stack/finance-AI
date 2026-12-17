"""Tests für den täglichen Betrieb der Latenz-Messung (scripts/latency-day.ps1, poll --until).

Das Tagesskript läuft gegen ein Ersatz-Python (eine .cmd-Datei), nie gegen die SEC.
"""

import re
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from finance_ai.data.sec_edgar import EASTERN

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "latency-day.ps1"

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="PowerShell-Skript für Windows")


def run_once(run_dir: Path, fake_cmd: str, seconds: int, retry: int) -> tuple[int, str, int]:
    """Ein Lauf des Tagesskripts ohne Warten, `--until` = jetzt + `seconds` in ET.

    Gibt Exitcode, Protokoll und die Sekunden zurück, die dem Skript nach seinem Start
    („Start“ im Protokoll) bis `--until` blieben. Den Start von PowerShell mit Add-Type
    kann niemand vorhersagen: Auf dem Windows-Runner von GitHub dauerte er schon über 20 s.
    """
    run_dir.mkdir()
    fake = run_dir / "fake-python.cmd"
    fake.write_text(fake_cmd, encoding="ascii")
    until = (datetime.now(UTC) + timedelta(seconds=seconds)).astimezone(EASTERN).replace(microsecond=0)
    if until.date() != (until - timedelta(seconds=seconds + 60)).date():
        pytest.skip("--until läge zu nah an Mitternacht ET")
    logs = run_dir / "logs"
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT),
         "-NoWait", "-Until", until.strftime("%H:%M:%S"), "-Python", str(fake),
         "-LogDir", str(logs), "-RetrySeconds", str(retry), "-Db", str(run_dir / "x.sqlite")],
        capture_output=True, timeout=seconds + 120,
    )
    log = "".join(p.read_text(encoding="utf-8-sig") for p in logs.glob("latency-*.log"))
    start = log_times(log, "Start")
    assert start, log
    available = _seconds(until.strftime("%H:%M:%S")) - start[0]
    return done.returncode, log, available


def _seconds(hms: str) -> int:
    h, m, s = map(int, hms.split(":"))
    return h * 3600 + m * 60 + s


def log_times(log: str, text: str) -> list[int]:
    """Uhrzeiten (Sekunden seit Mitternacht ET) der Protokollzeilen, die mit `text` beginnen."""
    pattern = rf"^(\d\d:\d\d:\d\d) ET  {re.escape(text)}"
    return [_seconds(t) for t in re.findall(pattern, log, re.MULTILINE)]


def run_day(
    tmp_path: Path,
    fake_cmd: str | Callable[[int], str],
    seconds: int,
    need: int | Callable[[str], int],
    retry: int = 1,
) -> tuple[int, str]:
    """Wie run_once, aber mit genug Zeit nach dem Start: Blieben weniger als `need` Sekunden
    bis `--until`, folgt ein Lauf mit entsprechend größerem Puffer. `need` darf vom Protokoll
    des Laufs abhängen (etwa von der gemessenen Dauer eines Versuchs), `fake_cmd` von
    `seconds` (Aufruf mit dem Puffer)."""
    for n in range(3):
        cmd = fake_cmd(seconds) if callable(fake_cmd) else fake_cmd
        code, log, available = run_once(tmp_path / f"run{n}", cmd, seconds, retry)
        wanted = need(log) if callable(need) else need
        if available >= wanted:
            return code, log
        seconds += wanted - available + 5  # fehlende Zeit dieses Laufs nachholen, plus Luft
    pytest.fail(
        f"Dreimal zu wenig Zeit nach dem Start: {available} s statt {wanted} s. Ursache kann "
        f"ein langsamer Start von PowerShell oder ein langsamer Versuch (w32tm) sein:\n{log}"
    )


@windows_only
def test_day_keeps_restarting_poll_until_end(tmp_path):
    """Ein früh scheiternder poll wird bis --until neu gestartet, nicht nach 5 Versuchen aufgegeben."""
    # Ein Versuch dauert lokal etwa 2 s, auf dem Windows-Runner von GitHub etwa 5 s, weil
    # w32tm dort 4 s braucht. Damit mehr als 5 Versuche sicher in die Zeit passen, richtet
    # sich der Puffer nach dem längsten gemessenen Abstand zwischen zwei Versuchen.
    def need(log: str) -> int:
        starts = log_times(log, "poll bis")
        gap = max((b - a for a, b in zip(starts, starts[1:], strict=False)), default=5)
        return 7 * max(gap, 1) + 2

    code, log = run_day(tmp_path, "@echo fake %*\r\n@exit /b 1\r\n", seconds=20, need=need)
    assert log.count("poll vorzeitig beendet") > 5, log
    # Aufgehört hat das Skript erst, als --until erreicht war: Der letzte Versuch begann
    # frühestens 2 s vor --until (Sekunden im Protokoll abgeschnitten, poll braucht etwas).
    until = _seconds(re.search(r"poll bis (\d\d:\d\d:\d\d) ET", log).group(1))
    assert log_times(log, "poll bis")[-1] >= until - 2, log
    assert "prices" in log and "owners" in log
    assert code == 1  # Messung fehlgeschlagen: die Aufgabe zeigt einen Fehler


@windows_only
def test_day_reports_success_when_poll_runs_to_end(tmp_path):
    """poll läuft bis --until und endet mit 0: kein Neustart, Exitcode 0."""
    # Der Ersatz-poll wartet länger als der ganze Puffer, läuft also sicher über --until
    # hinaus, wie lange PowerShell auch zum Start braucht.
    # Nur poll wartet; %3 ist der Unterbefehl nach "-m finance_ai.latency".
    def fake(seconds: int) -> str:
        return f'@if "%3"=="poll" ping -n {seconds + 6} 127.0.0.1 >nul\r\n@exit /b 0\r\n'

    code, log = run_day(tmp_path, fake, seconds=10, need=3)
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
