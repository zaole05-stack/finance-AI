"""Tests: Scheitert der Abruf einer einzelnen Meldung, steht das als Fehler im Protokoll.

Kein Netz. Der Feed ist ausgedacht, die Meldungen sind die echten aus
`tests/fixtures/edgar/`. Die Fehler sind die, die `EdgarClient.get` nach seinen
Wiederholungen weiterreicht. Zeiten sind in New York angegeben.

Der Scan-Zeitraum rückt trotzdem vor. Ihn festzuhalten wäre teurer als der
Verlust: Jeder Lauf lüde dann alles seit dem letzten vollständigen Scan neu, und
jeder neue Abruffehler dabei hielte den Zeitraum weiter fest. Ausnahme: Kommt gar
nichts durch, ist die SEC gesperrt, und der Zeitraum bleibt stehen.
"""

import urllib.error

import pytest
from test_betrieb import HOUR, START, db, once  # noqa: F401
from test_decision import T0
from test_insider import ALDX, CBK, constructed_feed
from test_scan_luecke import ALDX_SIGNAL, DBD, TUESDAY, GapClient, entry, ids, new_york

from finance_ai import betrieb

BEFORE = entry(DBD, "2026-11-24T07:00:00")  # vor START: Der Feed reicht bis zum letzten Scan


def timeout():
    return urllib.error.URLError("timed out")


def http_error(code: int):
    return urllib.error.HTTPError("https://www.sec.gov/Archives/x.txt", code, "Fehler", None, None)


class FlakyClient(GapClient):
    """Wie `GapClient`. Meldungen in `broken` scheitern, für die in `texts` kommt deren Text."""

    def __init__(self, pages=(), indexes=None, broken=None, texts=None):
        super().__init__(pages, indexes)
        self.broken = dict(broken or {})
        self.texts = texts or {}

    def get(self, url):
        accession = url.rsplit("/", 1)[-1].removesuffix(".txt")
        if accession in self.broken:
            raise self.broken[accession]
        if accession in self.texts:
            return self.texts[accession]
        return super().get(url)


def two_filings():
    return constructed_feed(
        entry(ALDX, "2026-11-24T09:00:00"), entry(CBK, "2026-11-24T08:30:00"), BEFORE
    )


def scan_of(client, since=START, now=T0):
    return betrieb.edgar_scan(client)(since, now)


def gap_of(client, since=START, now=T0):
    with pytest.raises(betrieb.IncompleteScan) as gap:
        scan_of(client, since, now)
    return gap.value


# --- Der Scan selbst -----------------------------------------------------------------


@pytest.mark.parametrize(
    "error", [timeout(), http_error(403), http_error(503), ConnectionResetError("abgebrochen")]
)
def test_failed_download_of_one_filing_leaves_the_scan_incomplete(error):
    gap = gap_of(FlakyClient([two_filings()], broken={CBK: error}))

    assert ids(gap.signals) == [ALDX_SIGNAL]  # die anderen Meldungen zählen trotzdem


def test_period_moves_on_past_a_failed_download():
    gap = gap_of(FlakyClient([two_filings()], broken={CBK: timeout()}))

    assert gap.complete_until == T0


def test_incomplete_scan_names_the_filing_and_the_error():
    gap = gap_of(FlakyClient([two_filings()], broken={CBK: timeout()}))

    assert str(gap) == (
        f"Der Abruf von 1 Meldung ist gescheitert, sie fehlt: {CBK} (<urlopen error timed out>)."
    )


def test_incomplete_scan_names_every_failed_filing():
    client = FlakyClient([two_filings()], broken={ALDX: http_error(403), CBK: timeout()})

    gap = gap_of(client)

    assert gap.signals == []
    assert str(gap) == (
        "Der Abruf von 2 Meldungen ist gescheitert, sie fehlen: "
        f"{ALDX} (HTTP Error 403: Fehler), {CBK} (<urlopen error timed out>)."
    )


def test_incomplete_scan_names_at_most_five_filings():
    """Bei einer Sperre der SEC scheitern alle. Das Protokoll soll lesbar bleiben."""
    numbers = [f"0000000000-26-00000{i}" for i in range(7)]
    feed = constructed_feed(*(entry(n, "2026-11-24T09:00:00") for n in numbers), BEFORE)

    gap = gap_of(FlakyClient([feed], broken={n: http_error(403) for n in numbers}))

    assert "Der Abruf von 7 Meldungen ist gescheitert, sie fehlen: " in str(gap)
    assert numbers[4] in str(gap) and numbers[5] not in str(gap)
    assert "und 2 weitere." in str(gap)


def test_filing_in_the_index_and_in_the_feed_counts_once():
    since, now = new_york("2026-11-24T10:00:00"), new_york("2026-11-25T01:00:00")
    client = FlakyClient(
        [constructed_feed(entry(ALDX, "2026-11-24T20:00:00"))],
        {"form.20261124.idx": TUESDAY},
        broken={ALDX: timeout()},
    )

    gap = gap_of(client, since, now)

    assert "1 Meldung " in str(gap)


def test_filing_that_works_at_the_second_listing_is_not_missing():
    """Im Index scheitert der Abruf, im Feed danach gelingt er: Das Signal ist da."""
    since, now = new_york("2026-11-24T10:00:00"), new_york("2026-11-25T01:00:00")

    class OnceBroken(FlakyClient):
        def get(self, url):
            try:
                return super().get(url)
            except OSError:
                self.broken.clear()
                raise

    client = OnceBroken(
        [constructed_feed(entry(ALDX, "2026-11-24T20:00:00"))],
        {"form.20261124.idx": TUESDAY},
        broken={ALDX: timeout()},
    )

    assert ALDX_SIGNAL in ids(scan_of(client, since, now))


def test_filing_that_fails_only_at_the_second_listing_is_not_missing():
    """Im Index gelingt der Abruf, im Feed danach scheitert er: Das Signal ist trotzdem da."""
    since, now = new_york("2026-11-24T10:00:00"), new_york("2026-11-25T01:00:00")

    class LaterBroken(FlakyClient):
        seen = False

        def get(self, url):
            if ALDX in url and self.seen:
                raise timeout()
            self.seen = self.seen or ALDX in url
            return super().get(url)

    client = LaterBroken(
        [constructed_feed(entry(ALDX, "2026-11-24T20:00:00"))], {"form.20261124.idx": TUESDAY}
    )

    assert ALDX_SIGNAL in ids(scan_of(client, since, now))


def test_expert_still_sees_the_failed_download_and_skips_the_filing(caplog):
    """Der Scan hört nur mit. Was der Experte mit dem Fehler macht, bleibt dessen Sache."""
    gap_of(FlakyClient([two_filings()], broken={CBK: timeout()}))

    assert f"Meldung {CBK} übersprungen: <urlopen error timed out>" in caplog.text


def test_scan_without_a_failed_download_is_complete():
    assert ids(scan_of(FlakyClient([two_filings()]))) == [ALDX_SIGNAL]


def test_filing_that_is_gone_leaves_the_scan_incomplete():
    """Der Experte lässt eine Meldung ohne Text still aus. Im Protokoll soll sie stehen."""
    client = FlakyClient([two_filings()], texts={CBK: None})

    gap = gap_of(client)

    assert ids(gap.signals) == [ALDX_SIGNAL]
    assert f"{CBK} (nicht gefunden, HTTP 404)" in str(gap)


def test_filing_with_an_empty_answer_leaves_the_scan_incomplete():
    gap = gap_of(FlakyClient([two_filings()], texts={CBK: ""}))

    assert f"{CBK} (leere Antwort)" in str(gap)


def test_filing_that_cannot_be_read_counts_as_missing():
    """Ändert die SEC ihr Format, soll das im Protokoll stehen, nicht nur als Warnung."""
    client = FlakyClient([two_filings()], texts={CBK: "<SEC-DOCUMENT>kaputt"})

    gap = gap_of(client)

    assert ids(gap.signals) == [ALDX_SIGNAL] and gap.complete_until == T0
    assert f"{CBK} (nicht lesbar)" in str(gap)


def many_filings(count):
    numbers = [f"0000000000-26-00000{i}" for i in range(count)]
    return numbers, constructed_feed(
        *(entry(n, "2026-11-24T09:00:00") for n in numbers), entry(ALDX, "2026-11-24T08:30:00"), BEFORE)


def test_block_by_the_sec_holds_the_period_and_stops_asking():
    """Sonst wären alle Meldungen dieser Zeit verloren, und jeder Abruf verlängerte die Sperre."""
    numbers, feed = many_filings(7)
    client = FlakyClient([feed], broken={n: http_error(403) for n in (*numbers, ALDX)})
    asked = []
    original = client.get
    client.get = lambda url: asked.append(url) or original(url)

    gap = gap_of(client)

    assert gap.signals == [] and gap.complete_until is None
    assert sum("0000000000-26-" in url for url in asked) == betrieb.BLOCKED_AFTER


@pytest.mark.parametrize("failing, held", [(4, False), (5, True)])
def test_only_five_failures_in_a_row_hold_the_period(failing, held):
    numbers, feed = many_filings(failing)
    gap = gap_of(FlakyClient([feed], broken={n: timeout() for n in numbers}))
    assert ids(gap.signals) == ([] if held else [ALDX_SIGNAL])
    assert gap.complete_until == (None if held else T0)


@pytest.mark.parametrize("before, after, held", [(0, 6, True), (4, 4, False)])
def test_block_in_the_middle_of_a_scan_holds_the_period_too(before, after, held):
    """Eine Antwort dazwischen beginnt die Zählung neu, die gelesene Meldung bleibt."""
    numbers, _ = many_filings(before + after)
    at = "2026-11-24T09:00:00"
    feed = constructed_feed(*(entry(n, at) for n in numbers[:before]), entry(ALDX, at),
                            *(entry(n, at) for n in numbers[before:]), BEFORE)
    gap = gap_of(FlakyClient([feed], broken={n: timeout() for n in numbers}))
    assert ids(gap.signals) == [ALDX_SIGNAL]
    assert gap.complete_until == (None if held else T0)


def test_failed_download_from_a_daily_index_counts_too():
    """Der Feed reicht nur bis Dienstagabend zurück, den Rest liefert der Index vom Dienstag."""
    since, now = new_york("2026-11-24T10:00:00"), new_york("2026-11-25T01:00:00")
    client = FlakyClient(
        [constructed_feed(entry(DBD, "2026-11-24T20:00:00"))],
        {"form.20261124.idx": TUESDAY},
        broken={ALDX: timeout()},
    )

    gap = gap_of(client, since, now)

    assert gap.complete_until == now
    assert ALDX_SIGNAL not in ids(gap.signals) and ALDX in str(gap)


def test_open_day_and_failed_download_are_both_in_the_error():
    """Der offene Tag hält den Zeitraum. Der gescheiterte Abruf steht nur dabei."""
    since, now = new_york("2026-11-24T15:00:00"), new_york("2026-11-25T15:00:00")
    client = FlakyClient(
        [constructed_feed(entry(DBD, "2026-11-25T11:00:00"))],
        {"form.20261124.idx": TUESDAY},
        broken={ALDX: timeout()},
    )

    gap = gap_of(client, since, now)

    assert gap.complete_until == new_york("2026-11-25T00:00:00")
    assert "erscheint erst nach Tagesende" in str(gap)
    assert str(gap).endswith(f"sie fehlt: {ALDX} (<urlopen error timed out>).")


def test_failures_of_one_scan_do_not_show_up_in_the_next():
    client = FlakyClient([two_filings(), two_filings()], broken={CBK: timeout()})
    scan = betrieb.edgar_scan(client)
    with pytest.raises(betrieb.IncompleteScan):
        scan(START, T0)
    client.broken.clear()

    assert ids(scan(START, T0)) == [ALDX_SIGNAL]


# --- Der Lauf ------------------------------------------------------------------------


def test_run_keeps_the_signals_and_logs_the_lost_filing(db):
    conn, run, backups = db
    client = FlakyClient([two_filings()], broken={CBK: timeout()})

    result = once(conn, run, backups, betrieb.edgar_scan(client))

    assert result.new_signals == 1
    assert not result.ok and result.error.startswith("Scan: Der Abruf von 1 Meldung")
    assert CBK in result.error


def test_run_after_a_failed_download_starts_where_the_last_one_ended(db):
    conn, run, backups = db
    client = FlakyClient([two_filings(), constructed_feed(BEFORE)], broken={CBK: timeout()})
    scan = betrieb.edgar_scan(client)

    first = once(conn, run, backups, scan)
    second = once(conn, run, backups, scan, at=T0 + HOUR)

    assert first.scan_until == T0
    assert second.scan_since == T0 and second.ok


def test_log_line_does_not_call_the_scan_incomplete_when_the_period_moved_on(db):
    """„Scan unvollständig“ heißt: Der nächste Lauf scannt denselben Zeitraum wieder."""
    conn, run, backups = db
    client = FlakyClient([two_filings()], broken={CBK: timeout()})

    line = betrieb._line(once(conn, run, backups, betrieb.edgar_scan(client)), run)

    assert "· 1 neue Signale ·" in line and "unvollständig" not in line
    assert f"FEHLER Scan: Der Abruf von 1 Meldung ist gescheitert, sie fehlt: {CBK}" in line
