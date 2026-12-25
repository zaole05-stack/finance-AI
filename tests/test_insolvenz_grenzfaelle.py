"""Was als Insolvenz oder Übernahme nach einer Meldung zählt. Nur ausgedachte Firmen und Kurse."""

from datetime import date, timedelta

import pytest

from finance_ai.data import sec_company as sc


def company(form, items):
    recent = {"form": [form], "filingDate": ["2015-04-01"], "items": [items]}
    return sc.company_from_json({"cik": "1", "filings": {"recent": recent}}, None, [])


@pytest.mark.parametrize(
    ("form", "items", "bankrupt"),
    [
        ("8-K", "1.03", True),
        ("8-K", "1.01,1.03,9.01", True),
        ("8-K", "2.02,9.01", False),  # Quartalszahlen
        ("8-K", "", False),
        ("10-Q", "1.03", False),
    ],
)
def test_only_an_8k_with_item_103_is_a_bankruptcy(form, items, bankrupt):
    forms = {e.form for e in company(form, items).events}

    assert (sc.BANKRUPTCY_FORM in forms) is bankrupt


def test_event_on_the_day_itself_is_not_later():
    info = company("8-K", "1.03")
    day = date(2015, 4, 1)

    assert info.vanish_reason(day) is sc.VanishReason.UNKNOWN
    assert info.vanish_reason(day - timedelta(days=1)) is sc.VanishReason.BANKRUPTCY
