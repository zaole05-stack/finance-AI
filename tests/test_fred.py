import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest

from finance_ai.config import MissingSetting
from finance_ai.data import fred
from finance_ai.data.fred import ALLOWED_SERIES, FredError, MacroStore, fetch_alfred

ET = ZoneInfo("America/New_York")
FIXTURES = Path(__file__).parent / "fixtures" / "fred"


def fixture_fetcher(series: str) -> str:
    return (FIXTURES / f"{series}.json").read_text(encoding="utf-8")


@pytest.fixture
def store(tmp_path):
    with MacroStore(tmp_path / "macro.sqlite", fixture_fetcher) as macro:
        for series in sorted(ALLOWED_SERIES):
            assert macro.ensure(series)
        yield macro


def test_unbekannte_serie_ohne_url(monkeypatch):
    calls = []
    monkeypatch.setattr(fred, "urlopen", lambda *args, **kwargs: calls.append(args))
    with pytest.raises(ValueError):
        fetch_alfred("DGS10")
    assert calls == []


def test_shutdown_2013_cpi_erst_ab_31_oktober(store):
    before = store.last_known("CPIAUCNS", datetime(2013, 10, 30, 12, tzinfo=ET))
    after = store.last_known("CPIAUCNS", datetime(2013, 10, 31, 0, tzinfo=ET))
    assert before.day == date(2013, 8, 1)
    assert after.day == date(2013, 9, 1) and after.value == Decimal("234.149")


def test_sahm_datum_von_unrate(store):
    obs = store.last_known("SAHMREALTIME", datetime(2011, 2, 5, 0, tzinfo=ET))
    assert obs.day == date(2011, 1, 1)
    assert obs.value == Decimal("-0.13")
    assert obs.available_from == datetime(2011, 2, 5, 0, tzinfo=ET)
    assert store.last_known("SAHMREALTIME", datetime(2011, 2, 4, 23, tzinfo=ET)).day < date(2011, 1, 1)


def test_revision_zeigt_alten_wert(store):
    # UNRATE Jan. 2011: erst 9.0 (ab 2011-02-04), ab 2012-01-06 9.1
    assert store.last_known("UNRATE", datetime(2011, 6, 1, tzinfo=ET)).value == Decimal("9.0")


def test_revision_ohne_luecke_am_uebergabetag(store):
    # Die neue Vintage (2012-01-06) gilt ab dem 07.01.; bis dahin die alte, nicht „nichts“.
    old = store.last_known("UNRATE", datetime(2012, 1, 6, 23, tzinfo=ET))
    new = store.last_known("UNRATE", datetime(2012, 1, 7, 0, tzinfo=ET))
    assert (old.day, old.value) == (date(2011, 1, 1), Decimal("9.0"))
    assert (new.day, new.value) == (date(2011, 1, 1), Decimal("9.1"))
    # available_from bleibt der Tag der Erstveröffentlichung.
    assert new.available_from == datetime(2011, 2, 5, 0, tzinfo=ET)


def test_sahm_behaelt_die_erste_vintage(tmp_path):
    def fetcher(series):
        if series != "SAHMREALTIME":
            return fixture_fetcher(series)
        rows = [("2019-09-06", "2020-01-09", "-0.13"), ("2020-01-10", "9999-12-31", "0.07")]
        return json.dumps({"observations": [
            {"date": "2011-01-01", "realtime_start": s, "realtime_end": e, "value": v}
            for s, e, v in reversed(rows)]})

    with MacroStore(tmp_path / "macro.sqlite", fetcher) as macro:
        macro.ensure("SAHMREALTIME")
        for at in (datetime(2011, 2, 5, tzinfo=ET), datetime(2026, 1, 1, tzinfo=ET)):
            assert macro.last_known("SAHMREALTIME", at).value == Decimal("-0.13")


@pytest.mark.parametrize("series", ["CPIAUCNS", "SAHMREALTIME"])
def test_zeit_ohne_zeitzone_abgelehnt(store, series):
    with pytest.raises(ValueError):
        store.last_known(series, datetime(2013, 10, 31))
    with pytest.raises(ValueError):
        store.history(series, datetime(2013, 10, 31), 3)


def test_luecke_okt_2025_kein_wert(store):
    obs = store.history("CPIAUCNS", datetime(2025, 12, 20, tzinfo=ET), 3)
    assert date(2025, 10, 1) not in [o.day for o in obs]
    assert [o.day for o in obs] == [date(2025, 8, 1), date(2025, 9, 1), date(2025, 11, 1)]


def test_tagesreihe_ab_zweitem_folgetag(store):
    # Nachtrag A.10: FRED veröffentlicht den Wert von Tag d erst im Laufe von d+1.
    assert store.last_known("T10Y3M", datetime(2011, 7, 6, 23, tzinfo=ET)).day < date(2011, 7, 5)
    assert store.last_known("T10Y3M", datetime(2011, 7, 7, 0, tzinfo=ET)).day == date(2011, 7, 5)


def test_nichts_bekannt_vor_dem_ersten_wert(store):
    at = datetime(1980, 1, 1, tzinfo=ET)
    assert store.last_known("CPIAUCNS", at) is None
    assert store.history("SAHMREALTIME", at, 5) == []


def test_ensure_laedt_nur_einmal_und_nach_frist_neu(tmp_path):
    calls = []

    def fetcher(series):
        calls.append(series)
        return fixture_fetcher(series)

    with MacroStore(tmp_path / "macro.sqlite", fetcher) as macro:
        macro.ensure("SAHMREALTIME")
        macro.ensure("SAHMREALTIME")
        macro.ensure("UNRATE", refresh_after=timedelta(hours=1))
        assert sorted(calls) == ["SAHMREALTIME", "UNRATE"]
        macro.ensure("UNRATE", refresh_after=timedelta(0))
        assert calls.count("UNRATE") == 2
        with pytest.raises(ValueError):
            macro.ensure("DGS10")
        assert "DGS10" not in calls


@pytest.mark.parametrize("answer", ['{"observations": []}', "<html>Wartung</html>"])
def test_unbrauchbare_antwort_behaelt_den_speicher(tmp_path, answer):
    answers = [fixture_fetcher("T10Y3M"), answer]
    with MacroStore(tmp_path / "macro.sqlite", lambda _: answers.pop(0)) as macro:
        assert macro.ensure("T10Y3M")
        if answer.startswith("<"):
            with pytest.raises(FredError):
                macro.ensure("T10Y3M", refresh_after=timedelta(0))
        else:
            assert macro.ensure("T10Y3M", refresh_after=timedelta(0))
        assert macro.last_known("T10Y3M", datetime(2011, 8, 1, tzinfo=ET)).value == Decimal("3.11")


@pytest.mark.parametrize("sahm_kaputt", [False, True])
def test_unrate_fehler_blockiert_sahmrealtime_nicht(tmp_path, sahm_kaputt):
    """Scheitert UNRATE, wird SAHMREALTIME trotzdem geladen; gemeldet wird jeder Fehler."""
    calls = []

    def fetcher(series):
        calls.append(series)
        if len(calls) <= 2:
            return fixture_fetcher(series)
        if series == "UNRATE":
            raise FredError("FRED UNRATE: HTTP 502")
        if sahm_kaputt:
            raise FredError("FRED SAHMREALTIME: HTTP 503")
        return fixture_fetcher(series)

    with MacroStore(tmp_path / "macro.sqlite", fetcher) as macro:
        assert macro.ensure("SAHMREALTIME")
        with pytest.raises(FredError) as fehler:
            macro.ensure("SAHMREALTIME", refresh_after=timedelta(0))
        assert calls[2:] == ["UNRATE", "SAHMREALTIME"]
        assert "FRED UNRATE: HTTP 502" in str(fehler.value)
        assert ("FRED SAHMREALTIME: HTTP 503" in str(fehler.value)) is sahm_kaputt
        assert macro.last_known("SAHMREALTIME", datetime(2011, 2, 5, tzinfo=ET)) is not None


@pytest.mark.parametrize("answer", ['{"observations": []}', "<html>Wartung</html>", "fehler"])
def test_erfolgloser_refresh_wartet_vor_dem_naechsten_versuch(tmp_path, monkeypatch, answer):
    """Nach einer leeren oder kaputten Antwort nicht bei jedem Lauf neu laden."""
    from finance_ai.data import fred

    jetzt = [datetime(2026, 12, 18, 18, tzinfo=ET)]

    class Uhr(datetime):
        @classmethod
        def now(cls, tz=None):
            return jetzt[0].astimezone(tz)

    monkeypatch.setattr(fred, "datetime", Uhr)
    calls = []

    def fetcher(series):
        calls.append(series)
        if len(calls) == 1:
            return fixture_fetcher(series)
        if answer == "fehler":
            raise FredError("FRED T10Y3M: HTTP 502")
        return answer

    def versuch(stunden):
        jetzt[0] += timedelta(hours=stunden)
        try:
            macro.ensure("T10Y3M", refresh_after=timedelta(hours=12))
        except FredError:
            pass

    with MacroStore(tmp_path / "macro.sqlite", fetcher) as macro:
        macro.ensure("T10Y3M")
        versuch(13)
        versuch(1)
        versuch(1)
        assert len(calls) == 2
        versuch(1)
        assert len(calls) == 3
        assert fred.RETRY_AFTER == timedelta(hours=3)
        assert macro.last_known("T10Y3M", datetime(2011, 8, 1, tzinfo=ET)).value == Decimal("3.11")


@pytest.mark.parametrize(
    ("series", "realtime"),
    [("CPIAUCNS", True), ("UNRATE", True), ("SAHMREALTIME", True), ("T10Y3M", False), ("BAA10Y", False)],
)
def test_abruf_mit_vintages_nur_fuer_monatsreihen(monkeypatch, series, realtime):
    monkeypatch.setenv("FRED_API_KEY", "geheim123")
    urls = []

    def fake_urlopen(url, timeout):
        urls.append(url)
        return BytesIO(b'{"observations": []}')

    monkeypatch.setattr(fred, "urlopen", fake_urlopen)
    assert json.loads(fetch_alfred(series)) == {"observations": []}
    query = parse_qs(urlsplit(urls[0]).query)
    assert query["series_id"] == [series] and query["file_type"] == ["json"]
    assert query.get("realtime_start") == (["1776-07-04"] if realtime else None)
    assert query.get("realtime_end") == (["9999-12-31"] if realtime else None)


@pytest.mark.parametrize(
    "error",
    [
        lambda url: HTTPError(url, 502, f"Bad Gateway {url}", None, None),
        lambda url: URLError(f"keine Verbindung zu {url}"),
        lambda url: TimeoutError(url),
    ],
)
def test_fehler_ohne_schluessel(monkeypatch, error):
    monkeypatch.setenv("FRED_API_KEY", "geheim123")

    def fail(url, timeout):
        raise error(url)

    monkeypatch.setattr(fred, "urlopen", fail)
    with pytest.raises(FredError) as info:
        fetch_alfred("CPIAUCNS")
    assert "geheim123" not in str(info.value) + repr(info.value)
    assert "CPIAUCNS" in str(info.value)
    assert info.value.__context__ is None and info.value.__cause__ is None


def test_antwort_ohne_utf8(monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "geheim123")
    monkeypatch.setattr(fred, "urlopen", lambda url, timeout: BytesIO(b"\xff\xfe"))
    with pytest.raises(FredError) as info:
        fetch_alfred("CPIAUCNS")
    assert info.value.__context__ is None


def test_ohne_schluessel(monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", " ")
    with pytest.raises(MissingSetting):
        fetch_alfred("CPIAUCNS")


@pytest.mark.network
def test_netz_cpi_september_2013():
    rows = json.loads(fetch_alfred("CPIAUCNS"))["observations"]
    starts = [r["realtime_start"] for r in rows if r["date"] == "2013-09-01"]
    assert min(starts) == "2013-10-30"


def test_abgeschnittene_antwort_ist_ein_fehler(tmp_path, monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "testwert")

    def abgeschnitten(serie):
        return json.dumps({"count": 100001, "limit": 100000, "observations": [
            {"date": "2026-11-01", "realtime_start": "2026-11-05",
             "realtime_end": "9999-12-31", "value": "1.0"}]})

    with MacroStore(tmp_path / "macro.sqlite", abgeschnitten) as macro:
        with pytest.raises(FredError, match="unvollständig") as fehler:
            macro.ensure("T10Y3M")
        assert macro.last_known("T10Y3M", datetime(2026, 12, 20, tzinfo=ET)) is None
    assert "testwert" not in str(fehler.value)
