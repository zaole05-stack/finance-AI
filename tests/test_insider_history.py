"""Tests für die Vorgeschichte aus den SEC-Datensätzen (docs/plans/2026-12-06-insider-typ.md, Aufgabe 1)."""

import io
import urllib.error
import zipfile
from datetime import date

import pytest

from finance_ai.latency.insider_history import (
    HistoryTrade,
    download_quarter,
    parse_form345,
    quarter_urls,
    quarters,
    save_quarter,
)
from finance_ai.latency.sightings import connect

SUB_HEAD = ["ACCESSION_NUMBER", "FILING_DATE", "PERIOD_OF_REPORT", "DOCUMENT_TYPE", "ISSUERCIK",
            "ISSUERTRADINGSYMBOL"]
OWN_HEAD = ["ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNERNAME", "RPTOWNER_RELATIONSHIP"]
TRANS_HEAD = ["ACCESSION_NUMBER", "NONDERIV_TRANS_SK", "TRANS_DATE", "TRANS_CODE",
              "TRANS_SHARES", "TRANS_ACQUIRED_DISP_CD"]


def _tsv(head, rows):
    return "\n".join("\t".join(r) for r in [head, *rows]) + "\n"


def make_zip(submission, owners, trans) -> bytes:
    """Kleine Zip im Format der SEC-Datensätze: Zeilen ohne Kopf, Kopf kommt hier dazu."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("SUBMISSION.tsv", _tsv(SUB_HEAD, submission))
        z.writestr("REPORTINGOWNER.tsv", _tsv(OWN_HEAD, owners))
        z.writestr("NONDERIV_TRANS.tsv", _tsv(TRANS_HEAD, trans))
    return buf.getvalue()


def sub(acc, doc="4", filed="10-JAN-2025", issuer="0000111"):
    return [acc, filed, filed, doc, issuer, "XYZ"]


def own(acc, cik="0000222"):
    return [acc, cik, "Max Muster", "Director"]


def tr(acc, code="P", day="05-JAN-2025", sk="1"):
    return [acc, sk, day, code, "100", "A" if code == "P" else "D"]


def test_parse_keeps_p_and_s_only():
    data = make_zip([sub("a1")], [own("a1")],
                    [tr("a1", "P", sk="1"), tr("a1", "S", sk="2"), tr("a1", "M", sk="3"),
                     tr("a1", "A", sk="4")])
    assert sorted(t.code for t in parse_form345(data)) == ["P", "S"]


def test_parse_skips_form_3_and_5():
    data = make_zip([sub("a1", "3"), sub("a2", "5"), sub("a3", "4/A")],
                    [own("a1"), own("a2"), own("a3")],
                    [tr("a1"), tr("a2"), tr("a3")])
    trades = parse_form345(data)
    assert len(trades) == 1


def test_parse_assigns_each_owner():
    data = make_zip([sub("a1")], [own("a1", "0000222"), own("a1", "333")], [tr("a1")])
    assert sorted(t.owner_cik for t in parse_form345(data)) == ["222", "333"]


def test_parse_dates():
    months = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
    rows = [tr("a1", day=f"05-{m}-2025", sk=str(i)) for i, m in enumerate(months)]
    data = make_zip([sub("a1", filed="02-feb-2026")], [own("a1")], rows)
    trades = parse_form345(data)
    assert sorted(t.trans_date for t in trades) == [date(2025, m, 5) for m in range(1, 13)]
    assert {t.filing_date for t in trades} == {date(2026, 2, 2)}


def test_cik_normalized():
    data = make_zip([sub("a1", issuer="0000935596")], [own("a1", "0000935596")], [tr("a1")])
    (t,) = parse_form345(data)
    assert (t.owner_cik, t.issuer_cik) == ("935596", "935596")


def test_save_quarter_idempotent():
    conn = connect()
    trade = HistoryTrade("222", "111", date(2025, 1, 5), date(2025, 1, 10), "P")
    assert save_quarter(conn, "2025q1", [trade, trade]) == 1
    save_quarter(conn, "2025q1", [trade])
    assert conn.execute("SELECT COUNT(*) FROM insider_trades").fetchone()[0] == 1
    assert [r[0] for r in conn.execute("SELECT quarter FROM history_quarters")] == ["2025q1"]
    row = conn.execute("SELECT trans_date, filing_date FROM insider_trades").fetchone()
    assert tuple(row) == ("2025-01-05", "2025-01-10")


def test_quarters_range():
    assert quarters("2025q4", "2026q2") == ["2025q4", "2026q1", "2026q2"]
    assert quarters("2024q1", "2024q1") == ["2024q1"]
    with pytest.raises(ValueError):
        quarters("2024q5", "2025q1")


def test_quarter_urls():
    urls = quarter_urls("2024q1")
    assert urls == [
        "https://www.sec.gov/files/datastandardsinnovation/data/insider-transactions-data-sets/2024q1_form345.zip",
        "https://www.sec.gov/files/structureddata/data/insider-transactions-data-sets/2024q1_form345.zip",
    ]


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_download_falls_back_on_404():
    seen = []

    def opener(request, timeout=None):
        seen.append((request.full_url, request.get_header("User-agent")))
        if len(seen) == 1:
            raise urllib.error.HTTPError(request.full_url, 404, "Not Found", None, None)
        return FakeResponse(b"zipbytes")

    assert download_quarter("2024q1", "Test test@example.org", opener) == b"zipbytes"
    assert [u for u, _ in seen] == quarter_urls("2024q1")
    assert all(ua == "Test test@example.org" for _, ua in seen)


def test_download_names_quarter_when_missing():
    def opener(request, timeout=None):
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", None, None)

    with pytest.raises(FileNotFoundError, match="2026q4"):
        download_quarter("2026q4", "Test test@example.org", opener)


@pytest.mark.network
def test_real_quarter_has_expected_files():
    from finance_ai.config import sec_user_agent

    trades = parse_form345(download_quarter("2024q1", sec_user_agent()))
    assert len(trades) > 1000
    assert {t.code for t in trades} == {"P", "S"}


def test_cli_history_loads_missing_quarters_only(tmp_path, monkeypatch, capsys):
    import finance_ai.config
    import finance_ai.latency.insider_history as history
    from finance_ai.latency.__main__ import main

    calls = []

    def fake_download(quarter, user_agent, opener=None):
        calls.append(quarter)
        if quarter == "2025q2":
            raise FileNotFoundError("Datensatz 2025q2 bei der SEC nicht gefunden")
        return make_zip([sub("a1")], [own("a1")], [tr("a1")])

    monkeypatch.setattr(history, "download_quarter", fake_download)
    monkeypatch.setattr(finance_ai.config, "sec_user_agent", lambda: "Test test@example.org")
    db = tmp_path / "l.sqlite"
    main(["history", "--from", "2025q1", "--to", "2025q2", "--db", str(db)])
    out = capsys.readouterr().out
    assert "2025q1" in out and "1 Trades" in out
    assert "2025q2" in out and "nicht gefunden" in out
    main(["history", "--from", "2025q1", "--to", "2025q2", "--db", str(db)])
    assert calls == ["2025q1", "2025q2", "2025q2"]


def test_parse_rejects_quarter_without_trades():
    """Ändert die SEC ein Format, darf ein leeres Quartal nicht als geladen gelten (Review I2)."""
    data = make_zip([sub("a1", "FORM 4")], [own("a1")], [tr("a1")])
    with pytest.raises(ValueError, match="keine Käufe oder Verkäufe"):
        parse_form345(data)


def test_cli_history_survives_corrupt_download(tmp_path, monkeypatch, capsys):
    """Abgebrochene oder kaputte Zip bricht die übrigen Quartale nicht ab (Review I1)."""
    import http.client

    import finance_ai.config
    import finance_ai.latency.insider_history as history
    from finance_ai.latency.__main__ import main

    def fake_download(quarter, user_agent, opener=None):
        if quarter == "2025q1":
            return b"not a zip"
        if quarter == "2025q2":
            raise http.client.IncompleteRead(b"abc")
        return make_zip([sub("a1")], [own("a1")], [tr("a1")])

    monkeypatch.setattr(history, "download_quarter", fake_download)
    monkeypatch.setattr(finance_ai.config, "sec_user_agent", lambda: "Test test@example.org")
    db = tmp_path / "l.sqlite"
    main(["history", "--from", "2025q1", "--to", "2025q3", "--db", str(db)])
    out = capsys.readouterr().out
    assert out.count("Fehler") == 2
    assert "2025q3  1 Trades" in out
