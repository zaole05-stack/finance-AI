"""Grenzfälle: Abrufe bei der SEC, Lesen von Form 4 und Regeln des Insider-Experten."""

import io
import urllib.error
from datetime import UTC, date, datetime
from decimal import Decimal as D

import pytest

from finance_ai.data import sec_edgar
from finance_ai.data.form4 import Form4, Owner, Transaction, parse_form4
from finance_ai.data.sec_edgar import EdgarClient
from finance_ai.experts import insider

AT = datetime(2026, 11, 24, 21, tzinfo=UTC)
DAY = date(2026, 11, 24)


class Clock:
    """Uhr, die nur beim Schlafen weiterläuft."""

    def __init__(self):
        self.now = 1000.0
        self.slept = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    fake = Clock()
    monkeypatch.setattr(sec_edgar, "time", fake)
    return fake


def answers(monkeypatch, *replies):
    """Ersetzt den Abruf durch feste Antworten (Text oder HTTP-Fehler)."""
    left = list(replies)

    def urlopen(request, timeout):
        reply = left.pop(0)
        if isinstance(reply, int):
            raise urllib.error.HTTPError(request.full_url, reply, "x", {}, io.BytesIO(b""))
        return io.BytesIO(reply.encode())

    monkeypatch.setattr(sec_edgar.urllib.request, "urlopen", urlopen)


def test_client_keeps_the_interval_between_requests(clock, monkeypatch):
    """Mehr als zehn Abrufe je Sekunde sperrt die SEC."""
    answers(monkeypatch, "a", "b", "c")
    client = EdgarClient("test test@example.org", min_interval=0.5)

    client.get("https://www.sec.gov/1")
    client.get("https://www.sec.gov/2")
    clock.now += 0.25
    client.get("https://www.sec.gov/3")

    assert clock.slept == [0.5, 0.25]


def test_client_waits_longer_after_each_failure(clock, monkeypatch):
    answers(monkeypatch, 500, 500, "ok")
    client = EdgarClient("test test@example.org", min_interval=0, backoff=2)

    assert client.get("https://www.sec.gov/1") == "ok"
    assert clock.slept == [2, 4]


def form4_xml(shares="100", price="10"):
    def value(tag, text):
        return f"<{tag}><value>{text}</value></{tag}>" if text is not None else f"<{tag}/>"

    return (
        "<ownershipDocument><nonDerivativeTable><nonDerivativeTransaction>"
        "<transactionDate><value>2026-11-24</value></transactionDate>"
        "<transactionCoding><transactionCode>P</transactionCode></transactionCoding>"
        f"<transactionAmounts>{value('transactionShares', shares)}"
        f"{value('transactionPricePerShare', price)}"
        "<transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode>"
        "</transactionAmounts></nonDerivativeTransaction></nonDerivativeTable>"
        "</ownershipDocument>"
    )


@pytest.mark.parametrize(
    ("field", "text"), [("shares", None), ("price", None), ("shares", "0"), ("price", "0")]
)
def test_trade_without_shares_or_price_is_skipped(field, text):
    assert parse_form4(form4_xml(**{field: text})).transactions == ()


def test_trade_of_a_single_share_or_dollar_counts():
    assert len(parse_form4(form4_xml(shares="1")).transactions) == 1
    assert len(parse_form4(form4_xml(price="1")).transactions) == 1


OFFICER = Owner("Jane Doe", False, True, False, "CFO", "0001000001")


def buy(shares, price="10", acquired=True, day=DAY):
    return Transaction("P", acquired, D(shares), D(price), day)


def signal(*trades, owners=(OFFICER,)):
    return insider.signal_from_form4(
        Form4("0002000002", "Acme", "ACME", owners, trades, False),
        accession="0001999371-26-000001",
        source_url="https://www.sec.gov/x",
        observed_at=AT,
        issuer_sic="2834",
        created_at=AT,
    )


def test_purchase_of_exactly_the_minimum_is_a_signal():
    assert signal(buy("2500")) is not None
    assert signal(buy("2499")) is None


def test_purchase_code_on_a_disposal_does_not_count():
    """Widersprüchliche Zeile: Code P, aber abgegeben."""
    assert signal(buy("5000", acquired=False)) is None


def test_summary_names_the_period_and_the_other_owners():
    both = (OFFICER, Owner("John Doe", True, False, False, "", "0001000003"))

    one = signal(buy("5000")).summary
    assert one.endswith("am 2026-11-24.") and "gemeinsame" not in one
    two = signal(buy("5000", day=date(2026, 11, 20)), buy("5000"), owners=both).summary
    assert two.endswith("am 2026-11-20 bis 2026-11-24.")
    assert "(gemeinsame Meldung mit 1 weiteren)" in two
