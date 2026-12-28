"""Tests für den Tagesbetrieb des Daytraders (scripts/daytrader-day.ps1).

Das Tagesskript läuft gegen ein Ersatz-Python (eine .cmd-Datei). Die Aufgabe wird nie
eingerichtet: scripts/register-daytrader-task.ps1 wird nur gelesen.
"""

import re
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_latency_day_script import log_times, windows_only

from finance_ai.data.sec_edgar import EASTERN

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
SCRIPT = SCRIPTS / "daytrader-day.ps1"
REGISTER = SCRIPTS / "register-daytrader-task.ps1"

OK = "@echo fake %*\r\n@exit /b 0\r\n"


def skript(run_dir: Path, fake_cmd: str, until: datetime, *weitere) -> tuple[int, str]:
    run_dir.mkdir(exist_ok=True)
    fake = run_dir / "fake-python.cmd"
    fake.write_text(fake_cmd, encoding="ascii")
    logs = run_dir / "logs"
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT),
         "-NoWait", "-Until", until.strftime("%H:%M:%S"), "-Python", str(fake),
         "-LogDir", str(logs), "-RetrySeconds", "1", "-Db", str(run_dir / "x.sqlite"), *weitere],
        capture_output=True, timeout=180,
    )
    log = "".join(p.read_text(encoding="utf-8-sig") for p in logs.glob("daytrader-*.log"))
    return done.returncode, log


def tag_laufen(tmp_path: Path, fake, *weitere) -> tuple[int, str]:
    """Lauf bis in einigen Sekunden. Startet PowerShell zu langsam für einen `lauf`,
    folgt ein neuer Versuch mit mehr Puffer. `fake`: Aufruf mit dem Puffer."""
    for n, seconds in enumerate((12, 40, 90)):
        until = (datetime.now(UTC) + timedelta(seconds=seconds)).astimezone(EASTERN)
        if until.date() != (until - timedelta(seconds=seconds + 60)).date():
            pytest.skip("--until läge zu nah an Mitternacht ET")
        code, log = skript(tmp_path / f"run{n}", fake(seconds), until, *weitere)
        if log_times(log, "lauf bis"):
            return code, log
    pytest.fail(f"lauf kam nie an die Reihe:\n{log}")


def reihenfolge(log: str) -> list[str]:
    """Befehle, die beim Ersatz-Python ankamen, ohne Wiederholungen hintereinander."""
    befehle = [z.split()[3] for z in log.splitlines() if z.startswith("fake ")]
    return [b for i, b in enumerate(befehle) if i == 0 or befehle[i - 1] != b]


@windows_only
def test_tag_laeuft_bewertet_und_meldet_den_status(tmp_path):
    # Nur lauf wartet, länger als der ganze Puffer; %3 ist der Befehl.
    def fake(seconds: int) -> str:
        return (f'@echo fake %*\r\n@if "%3"=="lauf" ping -n {seconds + 6} 127.0.0.1 >nul\r\n'
                "@exit /b 0\r\n")

    code, log = tag_laufen(tmp_path, fake)
    assert reihenfolge(log) == ["lauf", "bewerten", "status"], log
    assert "--modus schatten --bis" in log and "x.sqlite" in log, log
    assert "lauf vorzeitig beendet" not in log
    assert "Ende, lauf vollständig" in log
    assert code == 0


@windows_only
def test_scheiternder_lauf_wird_neu_gestartet_und_bewerten_laeuft_trotzdem(tmp_path):
    fake = '@echo fake %*\r\n@if "%3"=="lauf" exit /b 1\r\n@exit /b 0\r\n'
    code, log = tag_laufen(tmp_path, lambda _: fake, "-Modus", "schatten")
    assert log.count("lauf vorzeitig beendet") >= 2, log
    assert reihenfolge(log) == ["lauf", "bewerten", "status"], log
    assert "--modus schatten" in log
    assert "Ende, lauf NICHT vollständig" in log
    assert code == 1


@windows_only
def test_zweiter_start_nach_fertigem_tag_tut_nichts(tmp_path):
    jetzt = datetime.now(UTC).astimezone(EASTERN)
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / f"daytrader-{jetzt:%Y-%m-%d}.log").write_text(
        "16:13:00 ET  Ende, lauf vollständig\n", encoding="utf-8"
    )
    code, log = skript(tmp_path, OK, jetzt - timedelta(seconds=5))
    assert "Tag schon abgeschlossen" in log, log
    assert reihenfolge(log) == []
    assert code == 0


@windows_only
def test_start_nach_bis_bewertet_noch(tmp_path):
    """Neustart mitten im Handel, Anmeldung nach --until."""
    jetzt = datetime.now(UTC).astimezone(EASTERN)
    code, log = skript(tmp_path, OK, jetzt - timedelta(seconds=5))
    assert reihenfolge(log) == ["bewerten", "status"], log
    assert code == 1


@windows_only
def test_unbekannter_modus_startet_nichts(tmp_path):
    code, log = skript(tmp_path, OK, datetime.now(EASTERN), "-Modus", "echt")
    assert code != 0 and log == ""


@windows_only
def test_aufgabenskript_ist_gueltiges_powershell():
    """Nur geparst, nicht ausgeführt."""
    befehl = (
        "$fehler = $null; [System.Management.Automation.Language.Parser]::ParseFile("
        f"'{REGISTER}', [ref]$null, [ref]$fehler) | Out-Null; $fehler; exit $fehler.Count"
    )
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", befehl], capture_output=True, timeout=60
    )
    assert done.returncode == 0, done.stdout


def test_aufgabe_ohne_hoechste_rechte():
    text = REGISTER.read_text(encoding="utf-8-sig")
    assert "'finance-AI Daytrader'" in text and "daytrader-day.ps1" in text
    assert "-RunLevel" not in text


@windows_only
def test_abgelehnter_lauf_wird_nicht_neu_gestartet(tmp_path):
    """Exitcode 2 bleibt: falsche Argumente, Start vor dem 06.01.2027, Kalender."""
    fake = '@echo fake %*\r\n@if "%3"=="lauf" exit /b 2\r\n@exit /b 0\r\n'
    code, log = tag_laufen(tmp_path, lambda _: fake, "-Modus", "paper")
    assert "--modus paper --bis" in log, log
    assert log.count("lauf bis") == 1 and log.count("kein neuer Versuch") == 1, log
    assert reihenfolge(log) == ["lauf", "bewerten", "status"], log
    assert "Ende, lauf NICHT vollständig" in log
    assert code == 1


def test_aufgabe_reicht_den_modus_durch_standard_schatten():
    text = REGISTER.read_text(encoding="utf-8-sig")
    assert re.search(r"param\(\s*\[ValidateSet\('schatten', 'paper'\)\]\s*"
                     r"\[string\]\$Modus = 'schatten'\s*\)", text)
    assert '-File `"$script`" -Modus $Modus"' in text
