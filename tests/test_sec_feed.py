"""Atom-Feed der SEC: unvollständige Seiten und Einträge."""

from finance_ai.data.sec_edgar import parse_current_feed

NUMBER = "0001999371-26-000001"


def feed(*entries):
    body = "".join(
        f"<entry><title>{title}</title><updated>2026-11-24T07:00:00-05:00</updated>"
        f'<category term="4"/><id>urn:tag:sec.gov,2008:accession-number={number}</id></entry>'
        for title, number in entries
    )
    return parse_current_feed(f'<feed xmlns="http://www.w3.org/2005/Atom">{body}</feed>')


def test_filing_whose_issuer_is_on_another_page_is_kept():
    page = feed(("4 - DOE JANE (0001000001) (Reporting)", NUMBER))

    assert [(e.ref.accession, e.ref.cik) for e in page.entries] == [(NUMBER, "0001000001")]


def test_unreadable_entry_does_not_hide_the_others():
    page = feed(
        ("ohne Nummer", "0001999371-26-000002"),
        ("4 - DOE JANE (0001000001) (Reporting)", "unlesbar"),
        ("4 - ACME (0002000002) (Issuer)", NUMBER),
    )

    assert [e.ref.accession for e in page.entries] == [NUMBER]
    assert page.size == 3
