"""Tests für das Vorab-Laden der Insider-Historie aus den Quartalsdatensätzen der SEC.

Die Fixture in tests/fixtures/insider_datasets/ beschreibt tests/test_insider_datasets.py.
Zusätzliche Zeilen für Sonderfälle werden hier angehängt, die Fixture bleibt unverändert.
"""

import zipfile
from datetime import UTC, date, datetime
from decimal import Decimal as D
from pathlib import Path

import pytest

from finance_ai.core import storage
from finance_ai.core.insider_history import classify_owner, loaded_quarters, owner_trades
from finance_ai.core.models import ROUTINE
from finance_ai.data import sec_insider_history as history
from finance_ai.data.sec_edgar import EASTERN
from finance_ai.evaluation.backtest_runs import load_history

EXCERPT = Path(__file__).parent / "fixtures" / "insider_datasets"
DBD = "0001368469-26-000010"
GPUS = "0001214659-26-011255"
DLHC = "0001628280-26-051490"
AULT, AULT_COMPANY = "1212502", "1734770"
NOW = datetime(2026, 12, 10, 23, tzinfo=UTC)


def trans_row(accession, key, day, code, shares="100.0", price="10.0", acquired="A") -> str:
    """Eine Zeile für NONDERIV_TRANS.tsv, nur die gelesenen Spalten gefüllt."""
    header = (EXCERPT / "NONDERIV_TRANS.tsv").read_text(encoding="utf-8").splitlines()[0].split("\t")
    values = {
        "ACCESSION_NUMBER": accession, "NONDERIV_TRANS_SK": str(key), "TRANS_DATE": day,
        "TRANS_CODE": code, "TRANS_SHARES": shares, "TRANS_PRICEPERSHARE": price,
        "TRANS_ACQUIRED_DISP_CD": acquired,
    }
    return "\t".join(values.get(column, "") for column in header)


def quarter_zip(tmp_path, extra_trans=(), name="2026q3_form345.zip", change=None) -> Path:
    """`change(name, text)` darf den Inhalt einer Datei ersetzen."""
    path = tmp_path / name
    with zipfile.ZipFile(path, "w") as archive:
        for tsv in EXCERPT.glob("*.tsv"):
            text = tsv.read_text(encoding="utf-8")
            if tsv.name == "NONDERIV_TRANS.tsv" and extra_trans:
                text = text.rstrip("\n") + "\n" + "\n".join(extra_trans) + "\n"
            if change is not None:
                text = change(tsv.name, text)
            archive.writestr(tsv.name, text)
    return path


def by_filing(result, accession):
    return [t for t in result.trades if t.accession == accession]


def test_every_owner_of_a_joint_filing_gets_every_trade(tmp_path):
    trades = by_filing(history.read_quarter_trades(quarter_zip(tmp_path)), GPUS)

    assert {t.owner_cik for t in trades} == {AULT, AULT_COMPANY}
    ault = sorted((t for t in trades if t.owner_cik == AULT), key=lambda t: t.line)
    assert [t.line for t in ault] == [0, 1, 2, 3, 4]
    # Reihenfolge wie in der Meldung, nach dem Schlüssel der SEC
    assert [(t.code, t.trade_date.day) for t in ault] == [
        ("P", 27), ("P", 28), ("S", 28), ("P", 28), ("P", 31)]
    first = ault[0]
    assert (first.shares, first.price, first.acquired) == (D("10000.0"), D("0.34"), True)
    assert (first.issuer_cik, first.ticker) == ("896493", "GPUS")
    assert ault[2].acquired is False


def test_filing_time_is_the_latest_possible_acceptance(tmp_path):
    (trade,) = by_filing(history.read_quarter_trades(quarter_zip(tmp_path)), DBD)

    assert trade.filed_at == datetime(2026, 7, 31, 17, 30, tzinfo=EASTERN)
    assert trade.trade_date == date(2026, 7, 31)


def test_corrections_count_as_history_too(tmp_path):
    # Wie in latency/insider_history.py: Form 4 und 4/A.
    assert len(by_filing(history.read_quarter_trades(quarter_zip(tmp_path)), DLHC)) == 2


def test_only_buys_and_sales_at_the_market_are_read(tmp_path):
    award = trans_row(DBD, 9033784, "31-JUL-2026", "A", price="")
    result = history.read_quarter_trades(quarter_zip(tmp_path, [award]))

    assert {t.code for t in result.trades} == {"P", "S"}
    assert len(result.trades) == 15 and result.skipped == 0


def test_line_is_the_position_among_all_transactions_of_the_filing(tmp_path):
    # Die Zuteilung steht vor dem Verkauf: Der Verkauf bleibt Zeile 2, wie im XML.
    award = trans_row(DBD, 9033784, "31-JUL-2026", "A", price="")
    sale = trans_row(DBD, 9033785, "31-JUL-2026", "S", acquired="D")
    trades = by_filing(history.read_quarter_trades(quarter_zip(tmp_path, [award, sale])), DBD)

    assert [(t.code, t.line) for t in sorted(trades, key=lambda t: t.line)] == [("P", 0), ("S", 2)]


def test_sale_without_price_still_counts_as_a_trade(tmp_path):
    # Preis nur in einer Fußnote: Für das Muster der Monate zählt der Trade trotzdem.
    sale = trans_row(DBD, 9033784, "30-JUL-2026", "S", price="", acquired="D")
    trades = by_filing(history.read_quarter_trades(quarter_zip(tmp_path, [sale])), DBD)

    assert [(t.code, t.price) for t in sorted(trades, key=lambda t: t.line)] == [
        ("P", D("72.29")), ("S", D(0))]


def test_unreadable_rows_are_skipped_and_counted(tmp_path):
    rows = [
        trans_row(DBD, 9033784, "31-JUL-2206", "P"),  # Tippfehler im Jahr: nach der Meldung
        trans_row(DBD, 9033785, "", "S", acquired="D"),  # ohne Datum
    ]
    result = history.read_quarter_trades(quarter_zip(tmp_path, rows))

    assert len(by_filing(result, DBD)) == 1 and result.skipped == 2


def test_owner_without_a_usable_cik_is_skipped_and_counted(tmp_path):
    """Sonst blockiert eine kaputte Zeile das ganze Quartal."""

    def broken(name, text):
        if name == "REPORTINGOWNER.tsv":
            return text.replace(f"{DBD}\t0001368469\t", f"{DBD}\t\t")
        return text

    whole = history.read_quarter_trades(quarter_zip(tmp_path))
    result = history.read_quarter_trades(quarter_zip(tmp_path, change=broken))

    assert by_filing(result, DBD) == []
    assert len(result.trades) == len(whole.trades) - len(by_filing(whole, DBD))
    assert result.skipped == len(by_filing(whole, DBD))


def test_leading_owner_without_a_usable_cik_is_left_out(tmp_path):
    def broken(name, text):
        if name == "REPORTINGOWNER.tsv":
            return text.replace(f"{DBD}\t0001368469\t", f"{DBD}\tn/a\t")
        return text

    leaders = history.leading_owners(quarter_zip(tmp_path, change=broken))

    assert DBD not in leaders and leaders[GPUS] == (AULT,)


def test_quarter_without_trades_is_not_remembered(tmp_path):
    """Leer heißt: Format geändert. Das Quartal darf nicht als geladen gelten."""

    def emptied(name, text):
        return text.splitlines()[0] + "\n" if name == "NONDERIV_TRANS.tsv" else text

    conn = storage.connect()
    with pytest.raises(ValueError, match="2026q3"):
        history.load_quarter(conn, "2026q3", quarter_zip(tmp_path, change=emptied), NOW)

    assert loaded_quarters(conn) == set()


def test_file_of_another_quarter_is_refused(tmp_path):
    conn = storage.connect()
    with pytest.raises(ValueError, match="2025q4"):
        history.load_quarter(conn, "2025q4", quarter_zip(tmp_path), NOW)

    assert loaded_quarters(conn) == set()
    assert owner_trades(conn, AULT, NOW) == []


def test_load_quarter_saves_trades_and_remembers_the_quarter(tmp_path):
    conn = storage.connect()
    path = quarter_zip(tmp_path)

    first = history.load_quarter(conn, "2026q3", path, NOW)
    again = history.load_quarter(conn, "2026q3", path, NOW)

    assert (first.new, first.skipped) == (15, 0)
    assert again.new == 0  # zweimal laden schadet nicht
    assert loaded_quarters(conn) == {"2026q3"}
    assert len(owner_trades(conn, AULT, NOW)) == 5


def test_loaded_history_classifies_an_owner(tmp_path):
    """Drei Jahre, jedes Mal im August gehandelt: Routine im vierten Jahr."""
    conn = storage.connect()
    paths = []
    for year in (2023, 2024, 2025):
        rows = [trans_row(f"0001214659-{year % 100}-000001", year, f"15-AUG-{year}", "P")]
        submissions = (EXCERPT / "SUBMISSION.tsv").read_text(encoding="utf-8")
        owners = (EXCERPT / "REPORTINGOWNER.tsv").read_text(encoding="utf-8")
        path = tmp_path / f"{year}q3_form345.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("SUBMISSION.tsv", submissions.replace(GPUS, rows[0].split("\t")[0])
                             .replace("31-AUG-2026", f"17-AUG-{year}"))
            archive.writestr("REPORTINGOWNER.tsv", owners.replace(GPUS, rows[0].split("\t")[0]))
            header = (EXCERPT / "NONDERIV_TRANS.tsv").read_text(encoding="utf-8").splitlines()[0]
            archive.writestr("NONDERIV_TRANS.tsv", header + "\n" + rows[0] + "\n")
        paths.append(path)
    load_history(conn, paths, NOW)

    assert loaded_quarters(conn) == {"2023q3", "2024q3", "2025q3"}
    assert classify_owner(conn, AULT, "896493", NOW) == ROUTINE
    for path in paths:
        path.unlink()
    load_history(conn, paths, NOW)  # bekannte Quartale liest der Backtest nicht erneut


def test_invalid_quarter_name_is_refused(tmp_path):
    with pytest.raises(ValueError, match="Quartal"):
        history.load_quarter(storage.connect(), "2026-3", quarter_zip(tmp_path), NOW)


def test_damaged_download_is_deleted_so_the_next_call_loads_it_again(tmp_path):
    """Die SEC liefert manchmal eine Fehlerseite statt der ZIP-Datei."""
    path = tmp_path / "2026q3_form345.zip"
    path.write_text("<html>Request Rate Threshold Exceeded</html>", encoding="utf-8")
    conn = storage.connect()

    with pytest.raises(ValueError, match="2026q3_form345.zip.*gelöscht"):
        history.load_quarter(conn, "2026q3", path, NOW)

    assert not path.exists()
    assert loaded_quarters(conn) == set()


def test_missing_column_is_reported_as_changed_format(tmp_path):
    def renamed(name, text):
        return text.replace("RPTOWNERCIK", "OWNER_CIK", 1) if name == "REPORTINGOWNER.tsv" else text

    path = quarter_zip(tmp_path, change=renamed)
    conn = storage.connect()

    with pytest.raises(ValueError, match="RPTOWNERCIK"):
        history.load_quarter(conn, "2026q3", path, NOW)

    assert loaded_quarters(conn) == set()


def test_leading_owners_are_officers_and_directors_only(tmp_path):
    owners = history.leading_owners(quarter_zip(tmp_path))

    assert owners[GPUS] == (AULT,)  # die Firma daneben hält nur über 10 %
    assert owners[DBD] == ("1368469",)
    assert DLHC not in owners  # nur 10-%-Halter


def test_leading_owners_survive_a_row_without_relationship(tmp_path):
    def cut(name, text):
        if name != "REPORTINGOWNER.tsv":
            return text
        return text.rstrip("\n") + f"\n{DBD}\t0000000042\n"  # Zeile endet nach der CIK

    owners = history.leading_owners(quarter_zip(tmp_path, change=cut))

    assert owners[DBD] == ("1368469",)
