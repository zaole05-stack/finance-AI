"""Tests für die Latenz-Messung am SEC-Atom-Feed (docs/plans/2026-12-06-latenz-messung.md)."""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from finance_ai.data.sec_edgar import (
    EASTERN,
    FeedEntry,
    FilingRef,
    parse_current_feed,
    parse_form4_index,
    parse_submission,
)
from finance_ai.latency.sightings import (
    classify,
    connect,
    known_accessions,
    list_sightings,
    new_entries,
    save_sighting,
)

FIXTURES = Path(__file__).parent / "fixtures" / "edgar"
ALDX = "0001193125-26-473131"  # CEO kauft ~243.000 USD, erfüllt die Regeln
CBK = "0000898432-26-000808"  # Kauf unter 25.000 USD
SEEN = datetime(2026, 11, 24, 12, 0, 5, tzinfo=UTC)
ATOM = (FIXTURES / "current_form4_20261126.atom").read_text(encoding="iso-8859-1")


def index_refs() -> dict[str, FilingRef]:
    text = (FIXTURES / "form.20261124.idx").read_text(encoding="utf-8")
    return {ref.accession: ref for ref in parse_form4_index(text)}


def ref_for(accession: str) -> FilingRef:
    return index_refs()[accession]


def filing(accession: str):
    text = (FIXTURES / f"{accession}.txt").read_text(encoding="utf-8")
    return parse_submission(ref_for(accession), text)


# --- Aufgabe 1: Sichtungen ----------------------------------------------------------


def test_new_entries_skips_known():
    page = parse_current_feed(ATOM)
    first = page.entries[0].ref.accession
    assert first not in {e.ref.accession for e in new_entries(page, {first})}
    assert len(new_entries(page, set())) == len(page.entries)


def test_classify_signal_filing():
    s = classify(FeedEntry(ref_for(ALDX), SEEN), SEEN, filing(ALDX))
    assert s.passes_rules and s.is_p_buy and s.ticker == "ALDX"
    assert s.accepted_at == datetime(2026, 11, 24, 6, 58, 32, tzinfo=EASTERN)


def test_classify_small_buy_is_p_buy_but_no_signal():
    s = classify(FeedEntry(ref_for(CBK), SEEN), SEEN, filing(CBK))
    assert s.is_p_buy and not s.passes_rules


def test_classify_failed_fetch_keeps_error():
    s = classify(FeedEntry(ref_for(ALDX), SEEN), SEEN, None, error="404")
    assert s.error == "404" and s.accepted_at is None and not s.passes_rules


def test_classify_broken_xml_keeps_acceptance_and_error():
    broken = replace(filing(ALDX), xml="<ownershipDocument><kaputt")
    s = classify(FeedEntry(ref_for(ALDX), SEEN), SEEN, broken)
    assert s.error.startswith("XML nicht lesbar") and s.accepted_at is not None
    assert not s.passes_rules and not s.is_p_buy


def test_save_and_list_roundtrip_is_idempotent():
    conn = connect()
    s = classify(FeedEntry(ref_for(ALDX), SEEN), SEEN, filing(ALDX))
    save_sighting(conn, s)
    save_sighting(conn, s)
    assert list_sightings(conn) == [s]
    assert known_accessions(conn) == {ALDX}
