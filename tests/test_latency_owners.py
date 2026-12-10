"""Tests für die Eigentümer der Sichtungen (docs/plans/2026-12-06-insider-typ.md, Aufgabe 2)."""

from datetime import UTC, datetime
from pathlib import Path

from finance_ai.latency.owners import backfill_owners, owners_from_xml
from finance_ai.latency.sightings import Sighting, connect, save_sighting

FIXTURES = Path(__file__).parent / "fixtures" / "edgar"
ACC = "0000898432-26-000808"
TEXT = (FIXTURES / f"{ACC}.txt").read_text(encoding="utf-8")
SEEN = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)


def owner(cik: str, director="0", officer="0", ten="0") -> str:
    return f"""<reportingOwner>
  <reportingOwnerId><rptOwnerCik>{cik}</rptOwnerCik><rptOwnerName>X</rptOwnerName></reportingOwnerId>
  <reportingOwnerRelationship><isDirector>{director}</isDirector><isOfficer>{officer}</isOfficer>
  <isTenPercentOwner>{ten}</isTenPercentOwner></reportingOwnerRelationship>
</reportingOwner>"""


def doc(*owners: str, issuer="0000111") -> str:
    return (f"<ownershipDocument><issuer><issuerCik>{issuer}</issuerCik></issuer>"
            f"{''.join(owners)}</ownershipDocument>")


def test_owners_from_fixture():
    xml = TEXT.split("<XML>", 1)[1].split("</XML>", 1)[0].strip()
    assert owners_from_xml(xml) == [("2087401", "1981546")]


def test_owners_skips_ten_percent_only():
    assert owners_from_xml(doc(owner("0000333", ten="1"))) == []


def test_owners_two_insiders():
    xml = doc(owner("0000333", officer="true"), owner("444", director="1"))
    assert owners_from_xml(xml) == [("333", "111"), ("444", "111")]


class FakeClient:
    def __init__(self, text: str | None = TEXT, fail: int = 0):
        self.text, self.fail, self.urls = text, fail, []

    def get(self, url: str) -> str | None:
        self.urls.append(url)
        if self.fail:
            self.fail -= 1
            raise OSError("Zeitüberschreitung")
        return self.text


def _sight(conn, accession=ACC, is_p_buy=True, error=None, cik="1981546"):
    save_sighting(conn, Sighting(accession, cik, SEEN, SEEN, SEEN, "XYZ", is_p_buy, is_p_buy, error))


def _pairs(conn):
    return [tuple(r) for r in conn.execute(
        "SELECT accession, owner_cik, issuer_cik FROM sighting_owners ORDER BY owner_cik")]


def test_backfill_saves_and_skips_done():
    conn = connect()
    _sight(conn)
    client = FakeClient()
    assert backfill_owners(conn, client) == {ACC: 1}
    assert client.urls == [f"https://www.sec.gov/Archives/edgar/data/1981546/{ACC}.txt"]
    assert _pairs(conn) == [(ACC, "2087401", "1981546")]
    assert backfill_owners(conn, client) == {}
    assert len(client.urls) == 1


def test_backfill_retries_errors():
    conn = connect()
    _sight(conn)
    result = backfill_owners(conn, FakeClient(fail=1))
    assert "Zeitüberschreitung" in result[ACC]
    assert conn.execute("SELECT error FROM owner_lookups").fetchone()[0] == result[ACC]
    assert backfill_owners(conn, FakeClient()) == {ACC: 1}
    assert _pairs(conn) == [(ACC, "2087401", "1981546")]
    assert conn.execute("SELECT error FROM owner_lookups").fetchone()[0] is None


def test_backfill_missing_filing_is_error():
    conn = connect()
    _sight(conn)
    assert "404" in backfill_owners(conn, FakeClient(text=None))[ACC]


def test_backfill_ignores_non_buys_and_errors():
    conn = connect()
    _sight(conn, "a-1", is_p_buy=False)
    _sight(conn, "a-2", error="alt")
    client = FakeClient()
    assert backfill_owners(conn, client) == {}
    assert client.urls == []


def test_cli_owners_uses_slow_client(tmp_path, monkeypatch, capsys):
    import finance_ai.config
    import finance_ai.latency.keepalive as keepalive
    import finance_ai.latency.owners as owners
    from finance_ai.latency.__main__ import main

    made = []

    class Client:
        def __init__(self, user_agent, **kwargs):
            made.append(kwargs)

        def close(self):
            made.append("closed")

    monkeypatch.setattr(keepalive, "KeepAliveClient", Client)
    monkeypatch.setattr(owners, "backfill_owners", lambda conn, client: {ACC: 1, "x-1": "Abruf fehlgeschlagen: x"})
    monkeypatch.setattr(finance_ai.config, "sec_user_agent", lambda: "Test test@example.org")
    main(["owners", "--db", str(tmp_path / "l.sqlite")])
    assert made[0]["min_interval"] == 0.5
    assert made[-1] == "closed"
    out = capsys.readouterr().out
    assert ACC in out and "Abruf fehlgeschlagen" in out and "2 Meldungen" in out
