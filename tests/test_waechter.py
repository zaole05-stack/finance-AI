"""Tests für das Lebenszeichen an den Wächter. Nur ein Server auf diesem Rechner, kein Internet."""

import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from test_decision import RULES, T0

from finance_ai import betrieb, config, waechter
from finance_ai.core import storage
from finance_ai.core.settings import Settings
from finance_ai.core.testrun import create_test_run, default_portfolios
from finance_ai.decision.regelwerk import code_rules
from finance_ai.experts import insider

SECRET = "5bf66975-d4c7-4bf5-bcc8-b8d8a82ea278"
URL = f"https://hc-ping.com/{SECRET}"


@pytest.fixture
def service():
    """Startet einen Dienst mit fester Antwort und merkt sich die Anfragen."""
    servers = []

    def start(status=200, body=b"OK"):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                length = int(self.headers.get("Content-Length") or 0)
                requests.append((self.command, self.path, self.rfile.read(length)))
                self.send_response(status)
                self.end_headers()
                self.wfile.write(body)

            do_POST = do_GET

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}/{SECRET}", requests

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


# --- Adresse aus der .env --------------------------------------------------------------


@pytest.mark.parametrize("value", [None, "", "  "])
def test_without_setting_there_is_no_watchdog(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("FINANCE_AI_HEARTBEAT_URL", raising=False)
    else:
        monkeypatch.setenv("FINANCE_AI_HEARTBEAT_URL", value)
    assert config.heartbeat_url() is None


def test_setting_is_read_without_surrounding_spaces(monkeypatch):
    monkeypatch.setenv("FINANCE_AI_HEARTBEAT_URL", f" {URL} ")
    assert config.heartbeat_url() == URL


@pytest.mark.parametrize("value", [
    f"http://hc-ping.com/{SECRET}",  # unverschlüsselt
    f"file:///{SECRET}",
    SECRET,
    "https://hc-ping.com",  # ohne Kennung
    "https://hc-ping.com/",
    f"https://hc-ping.com/{SECRET}/fail",  # würde jede Stunde Alarm auslösen
    f"https://hc-ping.com/{SECRET}/start",
    f"https://hc-ping.com/{SECRET}/log",
    f"https://hc-ping.com/{SECRET}/1",  # Exit-Code 1 heißt Fehler
    f"https://[hc-ping.com/{SECRET}",
    f"https://hc-ping.com/{SECRET} x",
    "https://hc-ping.com/<kennung>",  # Platzhalter aus .env.example
    f"https://hc-ping.com:abc/{SECRET}",
])
def test_unusable_address_is_refused_without_repeating_it(monkeypatch, value):
    monkeypatch.setenv("FINANCE_AI_HEARTBEAT_URL", value)
    with pytest.raises(config.MissingSetting) as caught:
        config.heartbeat_url()
    assert "FINANCE_AI_HEARTBEAT_URL" in str(caught.value)
    assert SECRET not in str(caught.value)


# --- Senden ----------------------------------------------------------------------------


def test_heartbeat_reaches_the_service_without_any_content(service):
    url, requests = service()
    waechter.send_heartbeat(url)
    assert requests == [("GET", f"/{SECRET}", b"")]


@pytest.mark.parametrize(("status", "body", "expected"), [
    (200, b"OK (not found)", "not found"),  # Dienst kennt die Kennung nicht, meldet aber 200
    (200, b"OK (rate limited)", "rate limited"),
    (200, b"<html>Hotel-WLAN, bitte anmelden</html>", "unerwartete Antwort"),
    (404, b"", "404"),
    (500, b"", "500"),
])
def test_unaccepted_heartbeat_is_an_error_without_the_address(service, status, body, expected):
    url, _ = service(status, body)
    with pytest.raises(waechter.HeartbeatError) as caught:
        waechter.send_heartbeat(url)
    assert expected in str(caught.value)
    assert SECRET not in str(caught.value)


def test_unreachable_service_is_an_error_without_the_address():
    server = HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    port = server.server_port
    server.server_close()
    with pytest.raises(waechter.HeartbeatError) as caught:
        waechter.send_heartbeat(f"http://127.0.0.1:{port}/{SECRET}")
    assert SECRET not in str(caught.value)


# --- Im stündlichen Lauf ---------------------------------------------------------------


@pytest.fixture
def lauf(tmp_path, monkeypatch):
    """`lauf` über die Befehlszeile, nur `run_once` ist ausgedacht."""
    db = tmp_path / "finance_ai.sqlite"
    conn = storage.connect(db)
    create_test_run(
        conn, "t1", "Test", "a", T0 - timedelta(hours=2), Settings(rules=RULES),
        default_portfolios([insider.EXPERT]), code_rules=code_rules(),
    )
    conn.close()
    monkeypatch.setenv("SEC_USER_AGENT", "Max Muster max@example.org")
    monkeypatch.setenv("FINANCE_AI_HEARTBEAT_URL", URL)
    sent = []
    monkeypatch.setattr(waechter, "send_heartbeat", sent.append)

    def start(error=None, crash=None):
        def run_once(conn, run, *args, **kwargs):
            if crash:
                raise crash
            return betrieb.OperationRun(run.id, T0, T0, T0, T0, 0, 0, (), None, error)

        monkeypatch.setattr(betrieb, "run_once", run_once)
        return betrieb.main(
            ["--db", str(db), "--backup-dir", str(tmp_path / "b"), "lauf", "--testlauf", "t1"]
        )

    return start, sent


def test_run_sends_one_heartbeat(lauf):
    start, sent = lauf
    assert start() == 0
    assert sent == [URL]


def test_run_with_a_logged_error_still_sends_a_heartbeat(lauf):
    # Das Programm läuft ja. Einzelne Fehler gehören ins Protokoll (WEG, Abschnitt 6).
    start, sent = lauf
    assert start(error="Scan: SEC nicht erreichbar") == 1
    assert sent == [URL]


def test_crashed_run_sends_no_heartbeat(lauf):
    start, sent = lauf
    with pytest.raises(OSError, match="Platte voll"):
        start(crash=OSError("Platte voll"))
    assert sent == []


def test_failed_heartbeat_is_shown_but_does_not_change_the_result(lauf, monkeypatch, capsys):
    start, _ = lauf

    def broken(url):
        raise waechter.HeartbeatError("HTTP 500")

    monkeypatch.setattr(waechter, "send_heartbeat", broken)
    assert start() == 0
    assert "Wächter: Lebenszeichen nicht angekommen (HTTP 500)" in capsys.readouterr().out


def test_unusable_address_does_not_stop_the_run(lauf, monkeypatch, capsys):
    start, sent = lauf
    monkeypatch.setenv("FINANCE_AI_HEARTBEAT_URL", SECRET)
    assert start() == 0
    out = capsys.readouterr().out
    assert sent == [] and "FINANCE_AI_HEARTBEAT_URL" in out and SECRET not in out


def test_run_without_watchdog_stays_silent_about_it(lauf, monkeypatch, capsys):
    start, sent = lauf
    monkeypatch.setenv("FINANCE_AI_HEARTBEAT_URL", "")
    assert start() == 0
    assert sent == [] and "Wächter" not in capsys.readouterr().out


# --- Einrichten ------------------------------------------------------------------------


def test_check_command_sends_a_heartbeat_without_touching_the_database(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FINANCE_AI_HEARTBEAT_URL", URL)
    sent = []
    monkeypatch.setattr(waechter, "send_heartbeat", sent.append)
    db = tmp_path / "finance_ai.sqlite"
    assert betrieb.main(["--db", str(db), "waechter-pruefen"]) == 0
    assert sent == [URL] and not db.exists()
    assert "angekommen" in capsys.readouterr().out


def test_check_command_fails_when_nothing_is_set_or_accepted(monkeypatch, capsys):
    monkeypatch.setenv("FINANCE_AI_HEARTBEAT_URL", "")
    assert betrieb.main(["waechter-pruefen"]) == 1
    assert "nicht gesetzt" in capsys.readouterr().out

    def broken(url):
        raise waechter.HeartbeatError("not found")

    monkeypatch.setenv("FINANCE_AI_HEARTBEAT_URL", URL)
    monkeypatch.setattr(waechter, "send_heartbeat", broken)
    assert betrieb.main(["waechter-pruefen"]) == 1
    assert "not found" in capsys.readouterr().out


@pytest.mark.parametrize(("value", "status"), [("", "WARNUNG"), (SECRET, "FEHLT"), (URL, "OK")])
def test_readiness_names_the_watchdog(tmp_path, monkeypatch, value, status):
    monkeypatch.setenv("FINANCE_AI_HEARTBEAT_URL", value)
    conn = storage.connect(tmp_path / "finance_ai.sqlite")
    checks = betrieb.readiness(conn, tmp_path / "finance_ai.sqlite", tmp_path, True, T0)
    conn.close()
    found = [c for c in checks if c.name == "Wächter"]
    assert [c.status for c in found] == [status]
    assert SECRET not in found[0].text
