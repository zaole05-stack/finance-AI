"""Tests für den Postausgang. Kein Internet: nur ausgedachte Kanäle und ein lokaler Server."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from test_waechter import service  # noqa: F401  Fixture

from finance_ai import config, meldungen
from finance_ai.core import storage
from finance_ai.meldungen import HttpPostKanal, KanalFehler, SmtpKanal, melden, offene, zustellen

NOW = datetime(2027, 1, 4, 15, tzinfo=UTC)
HOUR = timedelta(hours=1)


class Kanal:
    def __init__(self, fehler=None):
        self.fehler, self.gesendet, self.versuche = fehler, [], 0

    def send(self, betreff, text):
        self.versuche += 1
        if self.fehler:
            raise self.fehler
        self.gesendet.append((betreff, text))


@pytest.fixture
def conn():
    c = storage.connect()
    yield c
    c.close()


def test_same_event_is_stored_once_per_channel(conn):
    assert melden(conn, "paper", "k1", ("mail", "push"), "B", "T", NOW)
    assert not melden(conn, "paper", "k1", ("mail", "push"), "anders", "T", NOW + HOUR)
    assert [(m.kanal, m.betreff) for m in offene(conn)] == [("mail", "B"), ("push", "B")]


def test_delivered_message_is_not_sent_again(conn):
    push = Kanal()
    melden(conn, "paper", "k1", ("push",), "B", "T", NOW)
    assert zustellen(conn, {"push": push}, NOW) == 1
    assert zustellen(conn, {"push": push}, NOW + HOUR) == 0
    assert push.gesendet == [("B", "T")] and offene(conn) == []


def test_failed_delivery_is_retried_next_run(conn):
    melden(conn, "paper", "k1", ("push",), "B", "T", NOW)
    assert zustellen(conn, {"push": Kanal(KanalFehler("HTTP 500"))}, NOW) == 0
    [m] = offene(conn)
    assert (m.versuche, m.last_error) == (1, "HTTP 500")
    push = Kanal()
    assert zustellen(conn, {"push": push}, NOW + HOUR) == 1


def test_unexpected_error_does_not_leak_its_text(conn):
    melden(conn, "paper", "k1", ("push",), "B", "T", NOW)
    zustellen(conn, {"push": Kanal(RuntimeError("https://geheim/abc"))}, NOW)
    assert offene(conn)[0].last_error == "RuntimeError"


def test_broken_channel_is_tried_once_per_run_and_does_not_block_the_other(conn):
    for i in range(3):
        melden(conn, "paper", f"k{i}", ("mail", "push"), "B", "T", NOW)
    mail, push = Kanal(KanalFehler("aus")), Kanal()
    assert zustellen(conn, {"mail": mail, "push": push}, NOW) == 3
    assert mail.versuche == 1


def test_missing_channel_keeps_the_message(conn):
    melden(conn, "paper", "k1", ("mail",), "B", "T", NOW)
    assert zustellen(conn, {}, NOW) == 0
    assert offene(conn)[0].versuche == 0


def test_message_older_than_three_days_is_not_sent_but_stays_visible(conn):
    melden(conn, "paper", "k1", ("push",), "B", "T", NOW)
    push = Kanal()
    assert zustellen(conn, {"push": push}, NOW + timedelta(days=3, hours=1)) == 0
    assert push.gesendet == [] and len(offene(conn)) == 1


def test_halt_and_shutdown_never_expire(conn):
    for key in ("abweichung:x", "abschaltung:x"):
        melden(conn, "paper", key, ("push",), "B", "T", NOW)
    assert zustellen(conn, {"push": Kanal()}, NOW + timedelta(days=9)) == 2


def test_push_redirect_is_an_error(service):  # noqa: F811
    """urllib folgte sonst mit einem GET ohne Inhalt, und die Meldung gälte als zugestellt."""
    import http.server
    import threading

    ziel, requests = service()

    class Umleitung(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            # Body lesen: Schließt Windows einen Socket mit ungelesenen Daten, sendet es RST
            # statt FIN, und der Client verliert die 302 (ConnectionAbortedError).
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(302)
            self.send_header("Location", ziel)
            self.end_headers()

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Umleitung)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(KanalFehler, match="HTTP 302"):
            HttpPostKanal(f"http://127.0.0.1:{server.server_port}/").send("B", "T")
    finally:
        server.shutdown()
        server.server_close()
    assert requests == []


# --- Kanäle ---------------------------------------------------------------------------


def test_push_posts_the_text(service):  # noqa: F811
    url, requests = service()
    HttpPostKanal(url).send("Betreff ä", "Zeile")
    assert [(m, b.decode()) for m, _, b in requests] == [("POST", "Betreff ä\nZeile")]


def test_push_error_does_not_name_the_address(service):  # noqa: F811
    url, _ = service(status=500)
    with pytest.raises(KanalFehler) as error:
        HttpPostKanal(url).send("B", "T")
    assert str(error.value) == "HTTP 500" and error.value.__cause__ is None


@pytest.mark.parametrize("port, klasse, starttls", [(587, "SMTP", True), (465, "SMTP_SSL", False)])
def test_mail_is_always_encrypted(monkeypatch, port, klasse, starttls):
    schritte, geprueft = [], []

    class Server:
        def __init__(self, host, p, timeout, context=None):
            schritte.append((host, p))
            self.pruefen(context)
        def pruefen(self, context):
            if context is not None:
                assert context.check_hostname
                assert context.verify_mode is meldungen.ssl.CERT_REQUIRED
                geprueft.append(True)
        def __enter__(self):
            return self
        def __exit__(self, *a):
            pass
        def starttls(self, context):
            schritte.append("starttls")
            self.pruefen(context)
        def login(self, user, password):
            schritte.append("login")
        def send_message(self, message):
            schritte.append((message["Subject"], message["To"], message.get_content().strip()))

    monkeypatch.setattr(meldungen.smtplib, klasse, Server)
    SmtpKanal(config.MailSettings("smtp.example.org", port, "u", "p", "von@example.org",
                                  "an@example.org")).send("Zeile1\nZeile2", "Text ä")
    assert schritte == [("smtp.example.org", port), *(["starttls"] if starttls else []), "login",
                        ("Zeile1 Zeile2", "an@example.org", "Text ä")]
    assert geprueft == [True]


def test_mail_error_does_not_leak_the_account(monkeypatch):
    def broken(*a, **kw):
        raise meldungen.smtplib.SMTPAuthenticationError(535, b"user geheim@example.org")

    monkeypatch.setattr(meldungen.smtplib, "SMTP", broken)
    with pytest.raises(KanalFehler) as error:
        SmtpKanal(config.MailSettings("h", 587, "u", "p", "a@b.c", "a@b.c")).send("B", "T")
    assert str(error.value) == "Mail: SMTPAuthenticationError 535"


# --- Einstellungen --------------------------------------------------------------------

MAIL = {
    "FINANCE_AI_SMTP_HOST": "smtp.example.org", "FINANCE_AI_SMTP_USER": "von@example.org",
    "FINANCE_AI_SMTP_PASSWORD": "geheim", "FINANCE_AI_MAIL_TO": "an@example.org",
}


def test_without_settings_there_are_no_channels():
    assert config.mail_settings() is None and config.push_url() is None
    assert meldungen.kanaele_aus_env() == ({}, [])


def test_mail_settings_from_env(monkeypatch):
    for k, v in MAIL.items():
        monkeypatch.setenv(k, v)
    s = config.mail_settings()
    assert (s.host, s.port, s.sender, s.to) == (
        "smtp.example.org", 587, "von@example.org", "an@example.org")
    assert "geheim" not in repr(s)


@pytest.mark.parametrize("name, value", [
    ("FINANCE_AI_SMTP_PASSWORD", ""), ("FINANCE_AI_MAIL_TO", "keine-adresse"),
    ("FINANCE_AI_SMTP_PORT", "abc"), ("FINANCE_AI_SMTP_PORT", "25"),
    ("FINANCE_AI_SMTP_HOST", "<server>"),
])
def test_incomplete_mail_settings_name_the_variable_not_the_value(monkeypatch, name, value):
    for k, v in {**MAIL, name: value}.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(config.MissingSetting, match=name) as error:
        config.mail_settings()
    assert "geheim" not in str(error.value)
    kanaele, hinweise = meldungen.kanaele_aus_env()
    assert kanaele == {} and name in hinweise[0]


@pytest.mark.parametrize("value", ["http://push.example/abc", "https://push.example/<thema>", "abc"])
def test_unusable_push_address(monkeypatch, value):
    monkeypatch.setenv("FINANCE_AI_PUSH_URL", value)
    with pytest.raises(config.MissingSetting) as error:
        config.push_url()
    assert value not in str(error.value)


def test_amounts_are_plain_numbers():
    assert meldungen.geld(Decimal("9950.5")) == "9.950,50"
    assert meldungen.prozent(Decimal("-0.1234")) == "-12,3 %"
