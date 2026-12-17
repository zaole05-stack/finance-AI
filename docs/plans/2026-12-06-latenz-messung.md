# Latenz-Messung am SEC-Atom-Feed – Implementierungsplan

> **Für ausführende Agenten:** PFLICHT-SKILL: superpowers:subagent-driven-development
> (empfohlen) oder superpowers:executing-plans, Aufgabe für Aufgabe. Schritte
> mit Checkbox (`- [ ]`).

Stand: 2026-12-06 · Bereich A (@zaole05-stack) · Stufe 0 des Day-Trading-Modus.

**Ziel:** Mit eigenen Daten messen, ob zwischen dem Moment, in dem wir eine
Form-4-Meldung frühestens sehen, und den 30 Minuten danach noch eine
Kursbewegung übrig ist, die die Kosten übersteigt.

**Warum:** Abschnitt 8 in `docs/WEG-ZUM-ECHTEN-GELD.md` (Branch
`docs/weg-zum-echten-geld`) verlangt vor jedem Geld für Day Trading eine
Begründung, was die KI sieht, das der Markt noch nicht eingepreist hat. Die
Studien sprechen dagegen: Bei Form 4 reagierten Kurs, Volumen und Spreads schon
rund 30 s vor der Veröffentlichung auf EDGAR (Rogers, Skinner & Zechman,
*JAR* 2017). Bei Fernseh-Analystenmeinungen verdienten nur Händler, die
innerhalb von 15 s handelten, und auch die nur wenig (Busse & Green, *JFE*
2002). Diese Messung prüft das für unseren eigenen Weg, bevor jemand für
schnellere Daten oder Server bezahlt.

**Architektur:** Ein Poller fragt den Atom-Feed jede Sekunde ab. Für jede neue
Form-4-Meldung speichert er den Zeitpunkt des Feed-Eintrags, den Zeitpunkt,
an dem wir sie gesehen haben, und die Annahmezeit der SEC. Außerdem prüft er
mit den Regeln des Insider-Experten, ob die Meldung ein Kaufsignal ist.
Minutenkurse von Yahoo werden täglich nachgeladen. Eine Auswertung berechnet
die Bewegung vor und nach unserem frühestmöglichen Einstieg und fällt das
vorher festgelegte Urteil. Alles liegt in einer eigenen SQLite-Datei.
`core/` und die Dateien von Bereich B werden nur gelesen, nicht geändert.

**Technik:** Python 3.12, sqlite3, yfinance (Intervall `1m`), pytest.

**Spec:** Dieser Plan selbst, Abschnitte „Ziel“ und „Vorab festgelegtes
Urteil“, dazu Abschnitt 8 in `docs/WEG-ZUM-ECHTEN-GELD.md`.

## Vorab festgelegtes Urteil

Steht fest, bevor die erste Meldung gemessen wird (wie beim Backtest: reine
Bestätigung, keine Auswahl).

| Begriff | Festlegung |
|---|---|
| Messgruppe | Meldungen, für die `insider.signal_from_filing` ein Signal liefert, **und** die in die reguläre Handelszeit fallen: `accepted_at` ≥ 09:30 ET und `seen_at` + 30 min ≤ 16:00 ET, am selben Tag |
| Vergleichsgruppe | Alle Meldungen mit mindestens einem Kauf (Code P) und Börsenkürzel. Wird nur beschrieben, ist nicht Teil des Urteils |
| Kurs vorher | Schlusskurs des letzten 1-Minuten-Balkens, der spätestens zu `accepted_at` endet |
| Einstieg | Eröffnungskurs des ersten 1-Minuten-Balkens, der zu oder nach `seen_at` beginnt |
| Ausstieg | Schlusskurs des letzten Balkens, der spätestens 30 min nach dem Einstieg endet |
| Veralteter Kurs | Liegt ein verwendeter Balken mehr als 5 min vom Zielzeitpunkt entfernt, zählt die Meldung als „ohne Kurs“. Sie wird gezählt und berichtet, nicht still verworfen |
| `vorher` | Einstieg / Kurs vorher − 1 |
| `nachher` | Ausstieg / Einstieg − 1 |
| Kostenhürde | 2 × `CostModel().slippage_rate` = 1,0 % pro Kauf und Verkauf. Fixe Gebühren und Steuer bleiben außen vor, das macht die Hürde eher zu niedrig |
| **Weiter** | n ≥ 30 **und** die untere Grenze des 90-%-Bootstrap-Intervalls des Mittelwerts von `nachher` > 1,0 %. Dann lohnt es sich, Stufe 1 und 2 zu untersuchen (schnellere Quellen, Server in den USA) |
| **Verworfen** | n ≥ 30 und die obere Grenze des Intervalls < 1,0 %. Dann ist Day Trading auf Form-4-Tempo für uns erledigt. Das Ergebnis kommt in `docs/WEG-ZUM-ECHTEN-GELD.md` |
| **Offen** | Alles andere. Einmal auf 8 Wochen verlängern, danach als „offen“ berichten |
| Laufzeit | 4 Wochen Handelstage |
| Bootstrap | Ziehen ganzer Handelstage (Meldungen eines Tages hängen zusammen), 10.000 Ziehungen, Seed 0 |

Die Messung arbeitet mit 1-Minuten-Balken. Sie kann Sekunden nicht auflösen.
Für unsere Frage reicht das: Unsere Kette aus Abruf, LLM und Broker braucht
ohnehin Sekunden. Gefragt ist, ob danach noch ein Fenster offen ist.

## Globale Vorgaben

- Höchstens 10 Anfragen pro Sekunde an die SEC. `EdgarClient` hält 8 ein.
  Seinen Standardwert nicht herabsetzen.
- `SEC_USER_AGENT` nur aus `finance_ai.config.sec_user_agent()`. Nie loggen,
  nie in die Datenbank schreiben.
- SQL nur mit Parametern.
- Alle Zeiten werden in UTC gespeichert, über `core.storage.to_db_time` und
  `from_db_time`. Handelszeiten werden in `America/New_York` geprüft.
- Datenbank: `data/latency.sqlite`, eigene Tabellen, kein Eingriff in
  `core/storage.py` und dessen Schema.
- Keine Änderung an Dateien von Bereich B (`sec_edgar.py`, `form4.py`,
  `experts/insider.py`, `evaluation/`, `tests/fixtures/edgar/`). Sie werden
  nur importiert bzw. gelesen.
- Neues Paket `src/finance_ai/latency/` ohne eigene CODEOWNERS-Zeile. Damit
  gilt der Standard `*` → @zaole05-stack.
- Yahoo liefert 1-Minuten-Balken nur über kurze Zeiträume: höchstens 8 Tage
  pro Abruf, laut yfinance-Doku nur innerhalb der letzten 60 Tage. Darum werden
  Kurse **jeden Handelstag** nach Börsenschluss für die Meldungen des Tages
  geladen.
- Tests ohne Netz. Netz-Tests nur mit `@pytest.mark.network`.
- Arbeitsbranch: `feat/latenz-messung` von `main`.

## Review-Schwerpunkte

1. **Lücke im Feed:** Kommen zwischen zwei Abrufen mehr Einträge als auf eine
   Seite passen, gehen Meldungen verloren. Erwartet: Eine Warnung im Log, und
   die Lücke wird in der Tabelle `gaps` gezählt (Aufgabe 2).
2. **Illiquide Small Caps:** Yahoo lässt Minuten ohne Handel einfach weg.
   Erwartet: Fehlt ein Balken in der Nähe, gilt die Meldung als „ohne Kurs“,
   statt dass ein Kurs von vor einer Stunde verwendet wird (Aufgabe 4).
3. **Meldung außerhalb der Handelszeit oder am Feiertag:** Erwartet: nicht in
   der Messgruppe, aber in der Zählung „außerhalb der Handelszeit“
   (Aufgabe 4).
4. **Abruf einer Meldung scheitert** (404, kaputtes XML): Erwartet: Die
   Meldung wird mit `error` gespeichert, der Poller läuft weiter, und sie wird
   nicht jede Sekunde erneut abgerufen (Aufgabe 2).
5. **Falsche Uhr am Rechner:** Erwartet: Der Bericht nennt, wie weit die Uhr
   beim Start daneben lag. Eine Abweichung über 2 s bricht den Start ab
   (Aufgabe 2).

---

### Aufgabe 1: Speicher für Sichtungen

**Dateien:**
- Neu: `src/finance_ai/latency/__init__.py` (leer, mit Docstring)
- Neu: `src/finance_ai/latency/sightings.py`
- Test: `tests/test_latency.py`

**Schnittstellen:**
- Nutzt: `core.storage.to_db_time`, `from_db_time`; `data.sec_edgar.FeedPage`,
  `FeedEntry`, `Filing`; `experts.insider.signal_from_filing`;
  `data.form4.parse_form4`.
- Liefert:
  - `@dataclass(frozen=True, slots=True) class Sighting:` mit den Feldern
    `accession: str`, `cik: str`, `feed_updated: datetime`,
    `seen_at: datetime`, `accepted_at: datetime | None`,
    `ticker: str | None`, `is_p_buy: bool`, `passes_rules: bool`,
    `error: str | None`
  - `connect(path: str | PathLike[str] = ":memory:") -> sqlite3.Connection`
    legt die Tabellen `sightings`, `gaps` und `minute_bars` an, falls sie
    fehlen (`minute_bars` wird in Aufgabe 3 genutzt)
  - `new_entries(page: FeedPage, known: set[str]) -> list[FeedEntry]`
  - `classify(entry: FeedEntry, seen_at: datetime, filing: Filing | None, error: str | None = None) -> Sighting`
  - `save_sighting(conn, s: Sighting) -> None` (doppelte `accession` → ignorieren)
  - `known_accessions(conn) -> set[str]`
  - `list_sightings(conn, since: datetime | None = None) -> list[Sighting]`

- [ ] **Schritt 1: Fehlschlagende Tests schreiben**

```python
FIXTURES = Path(__file__).parent / "fixtures" / "edgar"
ALDX = "0001193125-26-473131"  # CEO kauft ~243.000 USD, erfüllt die Regeln
CBK = "0000898432-26-000808"   # Kauf unter 25.000 USD
SEEN = datetime(2026, 11, 24, 12, 0, 5, tzinfo=UTC)

def test_new_entries_skips_known():
    page = parse_current_feed((FIXTURES / "current_form4_20261126.atom").read_text(encoding="iso-8859-1"))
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

def test_save_and_list_roundtrip_is_idempotent():
    conn = connect()
    s = classify(FeedEntry(ref_for(ALDX), SEEN), SEEN, filing(ALDX))
    save_sighting(conn, s); save_sighting(conn, s)
    assert list_sightings(conn) == [s]
    assert known_accessions(conn) == {ALDX}
```

`ref_for` und `filing` wie die gleichnamigen Hilfen in `tests/test_insider.py`
(Tagesindex `form.20261124.idx` + `.txt`-Fixture). Hier ins eigene Testmodul
kopieren, nicht aus `test_insider.py` importieren.

- [ ] **Schritt 2: Tests laufen lassen, sie schlagen fehl**

Befehl: `.venv\Scripts\python -m pytest tests/test_latency.py -v`
Erwartet: FAIL mit `ModuleNotFoundError: finance_ai.latency`

- [ ] **Schritt 3: `sightings.py` umsetzen**

`classify`: `ticker` und `is_p_buy` aus `parse_form4(filing.xml)`
(`is_p_buy` = mindestens eine Transaktion mit `code == "P"` und `acquired`).
`passes_rules` = `signal_from_filing(filing, seen_at) is not None`. Bei
`ValueError` aus dem Parser: `error` setzen, beide Flags `False`.

- [ ] **Schritt 4: Tests laufen lassen, sie bestehen**

Befehl: `.venv\Scripts\python -m pytest tests/test_latency.py -v`
Erwartet: 5 passed

- [ ] **Schritt 5: Commit**

```
git add src/finance_ai/latency tests/test_latency.py
git commit -m "Latenz-Messung: Speicher fuer Sichtungen"
```

### Aufgabe 2: Poller

**Dateien:**
- Neu: `src/finance_ai/latency/poll.py`
- Neu: `src/finance_ai/latency/__main__.py` (Unterbefehle `poll`, `prices`, `report`. `prices` und `report` folgen in Aufgabe 3 und 4)
- Test: `tests/test_latency.py`

**Schnittstellen:**
- Nutzt: Aufgabe 1; `sec_edgar.EdgarClient`, `current_feed_url`,
  `parse_current_feed`, `fetch_filing`; `config.sec_user_agent`.
- Liefert:
  - `POLL_PAGE_SIZE = 40`
  - `poll_once(client, conn, clock: Callable[[], datetime]) -> int`: Zahl
    neu gespeicherter Sichtungen
  - `clock_offset(client) -> timedelta`: lokale Uhr minus `Date`-Header der SEC.
    Er braucht einen HEAD-Abruf, den `EdgarClient` nicht anbietet. Darum
    hier ein eigener kurzer Abruf mit `urllib` und demselben User-Agent. Das
    ist eine einzelne Anfrage beim Start.
  - `run(client, conn, interval: float, clock, stop: Callable[[], bool], measure_offset: Callable[[], timedelta] | None = None) -> None`
    (`None` → `clock_offset(client)`)
  - CLI: `python -m finance_ai.latency poll [--interval 1.0] [--db data/latency.sqlite]`

- [ ] **Schritt 1: Fehlschlagende Tests schreiben**

```python
def test_poll_once_records_new_form4_with_seen_time():
    conn = connect()
    clock = StepClock(SEEN, step=timedelta(seconds=1))  # jeder Aufruf 1 s später
    n = poll_once(FakeClient(feed=ATOM, filings={}), conn, clock)
    assert n == len(parse_current_feed(ATOM).entries)
    # seen_at ist der Zeitpunkt direkt nach dem Feed-Abruf, für alle Einträge gleich
    assert {s.seen_at for s in list_sightings(conn)} == {SEEN}

def test_poll_once_second_call_fetches_nothing_new():
    conn, client = connect(), FakeClient(feed=ATOM, filings={})
    poll_once(client, conn, FixedClock(SEEN))
    before = client.calls
    assert poll_once(client, conn, FixedClock(SEEN)) == 0
    assert client.calls == before + 1  # nur der Feed

def test_poll_once_failed_filing_is_stored_once_and_not_retried():
    conn, client = connect(), FakeClient(feed=ATOM, filings={})  # .txt → None (404)
    poll_once(client, conn, FixedClock(SEEN))
    assert all(s.error for s in list_sightings(conn))
    assert poll_once(client, conn, FixedClock(SEEN)) == 0

def test_gap_is_recorded_when_no_known_entry_on_page():
    conn = connect()
    save_sighting(conn, old_sighting("0000000000-26-000001"))
    poll_once(FakeClient(feed=ATOM, filings={}), conn, FixedClock(SEEN))
    assert conn.execute("SELECT COUNT(*) FROM gaps").fetchone()[0] == 1

def test_run_refuses_to_start_with_clock_off_by_more_than_two_seconds():
    with pytest.raises(RuntimeError, match="Uhr"):
        run(FakeClient(feed=ATOM, filings={}), connect(), 1.0, FixedClock(SEEN),
            stop=lambda: True, measure_offset=lambda: timedelta(seconds=3))
```

`FakeClient.get(url)`: liefert `feed` für URLs mit `getcurrent`, sonst
`filings.get(accession)` oder `None`, und zählt `calls`. Die Feed-Fixture
(26.11.) und die `.txt`-Fixtures (24.11.) überschneiden sich nicht. Darum
prüfen diese Tests nur Zählung, Zeiten und Fehlerfälle. Die Einordnung als
Signal ist schon in Aufgabe 1 getestet.

- [ ] **Schritt 2: Tests laufen lassen, sie schlagen fehl**

Befehl: `.venv\Scripts\python -m pytest tests/test_latency.py -v -k "poll or gap or clock"`
Erwartet: FAIL mit `ImportError` für `poll_once`

- [ ] **Schritt 3: `poll.py` und `__main__.py` umsetzen**

Ablauf von `poll_once`:
1. Feed-Seite 0 mit `count=POLL_PAGE_SIZE` laden.
2. `seen_at = clock()`.
3. Ist `known` nicht leer und überschneidet sich nicht mit der Seite: eine
   Zeile in `gaps` (`seen_at`, Zahl der Einträge) und `log.warning`.
4. Für jeden neuen Eintrag `fetch_filing` (bei `ValueError` oder `OSError`:
   `error` setzen), dann `classify` und `save_sighting`.

`run` prüft zuerst die Uhr. Der `Date`-Header hat nur ganze Sekunden, daher
die Grenze 2 s. Liegt der Betrag darüber, folgt `RuntimeError("Uhr weicht …
ab")`, sonst wird der Wert ins Log geschrieben.
Danach ruft `run` `poll_once` im Abstand `interval` auf, bis `stop()`
zutrifft. `KeyboardInterrupt` im CLI beendet ihn sauber. Fehler eines
einzelnen Durchlaufs (`OSError`) werden geloggt, der Poller läuft weiter.

- [ ] **Schritt 4: Tests laufen lassen, sie bestehen**

Befehl: `.venv\Scripts\python -m pytest tests/test_latency.py -v`
Erwartet: alle passed

- [ ] **Schritt 5: Kurzer echter Lauf (Netz, von Hand)**

Befehl: `.venv\Scripts\python -m finance_ai.latency poll --db data/latency-probe.sqlite`
an einem Handelstag 2 Minuten laufen lassen, dann Strg+C.
Erwartet: Log zeigt die Abweichung der Uhr ≤ 2 s, keine Warnung zur Ratengrenze,
`SELECT COUNT(*) FROM sightings` > 0. Danach `data/latency-probe.sqlite` löschen.

- [ ] **Schritt 6: Commit**

```
git add src/finance_ai/latency tests/test_latency.py
git commit -m "Latenz-Messung: Poller fuer den Atom-Feed"
```

### Aufgabe 3: Minutenkurse

**Dateien:**
- Neu: `src/finance_ai/latency/minute_prices.py`
- Ändern: `src/finance_ai/latency/__main__.py` (Unterbefehl `prices`)
- Test: `tests/test_latency.py`

**Schnittstellen:**
- Nutzt: `paper_trading.market_data.Bar`, `bars_from_frame`; Aufgabe 1
  (`list_sightings`, Tabelle `minute_bars`).
- Liefert:
  - `MINUTE = timedelta(minutes=1)`
  - `fetch_yahoo_minutes(ticker: str, start: datetime, end: datetime) -> list[Bar]`
    (`interval="1m"`, `auto_adjust=True`, `prepost=False`)
  - `save_bars(conn, bars: Iterable[Bar]) -> int`
  - `load_bars(conn, ticker: str, day: date) -> list[Bar]` (nach `start` sortiert)
  - `download_day(conn, day: date, fetcher=fetch_yahoo_minutes) -> dict[str, int | str]`:
    lädt für jeden Ticker mit Sichtung an `day` (Zeit in ET) die Balken
    09:30–16:00 ET. Ergebnis je Ticker: Anzahl Balken oder Fehlertext.
  - CLI: `python -m finance_ai.latency prices [--day YYYY-MM-DD] [--db …]`,
    Standard: heute in ET

- [ ] **Schritt 1: Fehlschlagende Tests schreiben**

```python
def test_download_day_stores_bars_only_for_tickers_seen_that_day():
    conn = connect(); save_sighting(conn, sighting("ALDX", accepted=et(2026, 11, 24, 10, 0)))
    calls = []
    def fetch(t, s, e): calls.append(t); return [bar("ALDX", et(2026, 11, 24, 10, 0), "1.00", "1.01")]
    assert download_day(conn, date(2026, 11, 24), fetch) == {"ALDX": 1}
    assert calls == ["ALDX"]
    assert load_bars(conn, "ALDX", date(2026, 11, 24))[0].close == Decimal("1.01")

def test_download_day_records_fetch_error_and_continues():
    conn = connect()
    for t in ("AAA", "BBB"): save_sighting(conn, sighting(t, accepted=et(2026, 11, 24, 10, 0)))
    def fetch(t, s, e):
        if t == "AAA": raise OSError("timeout")
        return [bar(t, et(2026, 11, 24, 10, 0), "1", "1")]
    result = download_day(conn, date(2026, 11, 24), fetch)
    assert "timeout" in result["AAA"] and result["BBB"] == 1

def test_save_bars_overwrites_same_minute():
    conn = connect()
    save_bars(conn, [bar("X", et(2026, 11, 24, 10, 0), "1", "1")])
    save_bars(conn, [bar("X", et(2026, 11, 24, 10, 0), "1", "2")])
    assert [b.close for b in load_bars(conn, "X", date(2026, 11, 24))] == [Decimal("2")]
```

- [ ] **Schritt 2: Tests laufen lassen, sie schlagen fehl**

Befehl: `.venv\Scripts\python -m pytest tests/test_latency.py -v -k "bars or download"`
Erwartet: FAIL mit `ImportError`

- [ ] **Schritt 3: `minute_prices.py` umsetzen, Unterbefehl `prices` ergänzen**

`fetch_yahoo_minutes` folgt dem Muster von
`market_data.fetch_yahoo_hourly`, mit `bars_from_frame(ticker, frame, MINUTE)`.
`download_day` fängt `Exception` vom Fetcher ab, weil yfinance sehr
verschiedene Ausnahmen wirft (siehe `daily_prices.py`), und speichert den Text.

- [ ] **Schritt 4: Tests laufen lassen, sie bestehen**

Befehl: `.venv\Scripts\python -m pytest tests/test_latency.py -v`
Erwartet: alle passed

- [ ] **Schritt 5: Netz-Test**

```python
@pytest.mark.network
def test_yahoo_returns_minute_bars_for_spy_last_trading_day():
    bars = fetch_yahoo_minutes("SPY", *last_session_et())
    assert len(bars) > 300 and all(b.end - b.start == MINUTE for b in bars)
```

Befehl: `.venv\Scripts\python -m pytest tests/test_latency.py -m network -v`
Erwartet: passed

- [ ] **Schritt 6: Commit**

```
git add src/finance_ai/latency tests/test_latency.py
git commit -m "Latenz-Messung: Minutenkurse von Yahoo"
```

### Aufgabe 4: Auswertung und Urteil

**Dateien:**
- Neu: `src/finance_ai/latency/analysis.py`
- Ändern: `src/finance_ai/latency/__main__.py` (Unterbefehl `report`)
- Test: `tests/test_latency.py`

**Schnittstellen:**
- Nutzt: Aufgaben 1 und 3; `paper_trading.costs.CostModel`.
- Liefert:
  - `HORIZON = timedelta(minutes=30)`, `MAX_STALE = timedelta(minutes=5)`,
    `MIN_N = 30`, `LEVEL = 0.90`
  - `in_session(s: Sighting) -> bool` (Regel „Messgruppe“, ohne `passes_rules`)
  - `@dataclass(frozen=True) class Outcome: sighting: Sighting; before: Decimal; after: Decimal`
  - `outcome(s: Sighting, bars: Sequence[Bar]) -> Outcome | None` (None = ohne Kurs)
  - `bootstrap_mean_ci(by_day: Mapping[date, Sequence[float]], draws=10_000, seed=0, level=LEVEL) -> tuple[float, float]`
  - `class Verdict(Enum): WEITER, VERWORFEN, OFFEN`
  - `verdict(outcomes: Sequence[Outcome], hurdle: Decimal) -> tuple[Verdict, tuple[float, float] | None]`
  - `hurdle(costs: CostModel = CostModel()) -> Decimal` = `2 * costs.slippage_rate`
  - `render_report(conn, clock_offset_note: str) -> str`: Markdown
  - CLI: `python -m finance_ai.latency report [--db …] [--out docs/LATENZ-MESSUNG.md]`

- [ ] **Schritt 1: Fehlschlagende Tests schreiben**

```python
def test_outcome_uses_last_close_before_accept_and_first_open_after_seen():
    s = sighting("X", accepted=et(2026, 11, 24, 10, 0, 30), seen=et(2026, 11, 24, 10, 0, 50))
    bars = [bar("X", et(2026,11,24,9,59), "1.00", "1.00"),   # endet 10:00:00 → Kurs vorher 1.00
            bar("X", et(2026,11,24,10,1), "1.02", "1.02"),   # erster Beginn ≥ seen → Einstieg 1.02
            bar("X", et(2026,11,24,10,30), "1.05", "1.0302")]# endet 10:31 = Einstieg + 30 min → Ausstieg
    o = outcome(s, bars)
    assert o.before == Decimal("0.02") and o.after == Decimal("0.01")

def test_outcome_none_when_nearest_bar_is_stale():
    s = sighting("X", accepted=et(2026,11,24,10,0), seen=et(2026,11,24,10,0,5))
    bars = [bar("X", et(2026,11,24,9,40), "1", "1"), bar("X", et(2026,11,24,10,1), "1", "1"),
            bar("X", et(2026,11,24,10,30), "1", "1")]
    assert outcome(s, bars) is None  # Kurs vorher 19 min alt

def test_in_session_excludes_after_close_and_late_afternoon():
    assert not in_session(sighting("X", accepted=et(2026,11,24,16,5), seen=et(2026,11,24,16,5,3)))
    assert not in_session(sighting("X", accepted=et(2026,11,24,15,40), seen=et(2026,11,24,15,40,3)))
    assert in_session(sighting("X", accepted=et(2026,11,24,10,0), seen=et(2026,11,24,10,0,3)))

def test_verdict_rules():
    h = Decimal("0.01")
    assert verdict(outcomes_with_after([0.001] * 29, days=10), h)[0] is Verdict.OFFEN       # n < 30
    assert verdict(outcomes_with_after([0.03] * 40, days=10), h)[0] is Verdict.WEITER
    assert verdict(outcomes_with_after([0.0] * 40, days=10), h)[0] is Verdict.VERWORFEN

def test_bootstrap_is_reproducible_and_draws_whole_days():
    by_day = {date(2026,11,d): [float(d)] * 3 for d in range(2, 12)}
    assert bootstrap_mean_ci(by_day) == bootstrap_mean_ci(by_day)
    lo, hi = bootstrap_mean_ci(by_day)
    assert 2 <= lo <= hi <= 11

def test_report_counts_every_group():
    text = render_report(conn_with_mixed_sightings(), "Uhr: +0,2 s")
    for label in ("Messgruppe", "ohne Kurs", "außerhalb der Handelszeit",
                  "Lücken im Feed", "Abruffehler", "seen_at − accepted_at", "Urteil"):
        assert label in text
```

- [ ] **Schritt 2: Tests laufen lassen, sie schlagen fehl**

Befehl: `.venv\Scripts\python -m pytest tests/test_latency.py -v -k "outcome or session or verdict or bootstrap or report"`
Erwartet: FAIL mit `ImportError`

- [ ] **Schritt 3: `analysis.py` umsetzen, Unterbefehl `report` ergänzen**

Der Bericht enthält:
- Zählungen: alle Sichtungen, Abruffehler, Lücken, Vergleichsgruppe,
  Messgruppe, davon „ohne Kurs“ und „außerhalb der Handelszeit“.
- Verzögerung `seen_at − accepted_at` und `feed_updated − accepted_at`:
  Median, 90. Perzentil, Maximum.
- `vorher` und `nachher` für die Messgruppe: Mittelwert und Median, dazu für
  die Vergleichsgruppe nur zur Beschreibung.
- Das Urteil mit Intervall und Hürde.

`seen_at − accepted_at` enthält die Sekunden-Rundung der Annahmezeit. Das als
Satz im Bericht nennen.

- [ ] **Schritt 4: Tests laufen lassen, sie bestehen**

Befehl: `.venv\Scripts\python -m pytest -v`
Erwartet: alle passed, keine bestehenden Tests rot

- [ ] **Schritt 5: Commit**

```
git add src/finance_ai/latency tests/test_latency.py
git commit -m "Latenz-Messung: Auswertung mit vorab festgelegtem Urteil"
```

### Aufgabe 5: Betrieb und Doku

**Dateien:**
- Ändern: `README.md` (kurzer Abschnitt „Latenz-Messung“)

- [ ] **Schritt 1: README-Abschnitt**

Drei Befehle mit Zeitpunkt:
- `poll` an Handelstagen von 09:25 bis 16:05 ET (15:25–22:05 MEZ)
- `prices` nach 16:10 ET am selben Tag
- `report` nach 4 Wochen

Dazu der Hinweis: Rechner und Netz müssen durchlaufen, Energiesparmodus aus.
Die Uhr prüft `poll` beim Start selbst.

- [ ] **Schritt 2: Prüfen, dass die Datenbank nicht committet wird**

Befehl: `git check-ignore data/latency.sqlite`
Erwartet: gibt den Pfad aus (`.gitignore` schließt `/data/` und `*.sqlite` schon aus, keine Änderung nötig)

- [ ] **Schritt 3: Commit**

```
git add README.md
git commit -m "Latenz-Messung: Betrieb dokumentiert"
```

## Nachtrag 06.12.2026: schnellerer Poller (vor dem ersten Messtag)

Probeabrufe von diesem Rechner: neue Verbindung je Abruf 140–330 ms, gehaltene
Verbindung 40–60 ms, einzelne Abrufe hingen 2,7–17,9 s. Der Poller fragte
nacheinander ab (30 s Timeout mit Wiederholungen), ein Hänger machte uns also
blind. Geändert, das vorab festgelegte Urteil bleibt unverändert:

- `latency/keepalive.py`: gehaltene Verbindung, Timeout 2 s, keine Wiederholung
  beim Feed.
- Zwei Feed-Threads, je 1 s, um 0,5 s versetzt; `.txt` in eigenem Thread
  (höchstens 5/s). Zusammen höchstens 7 Abrufe/s, die SEC erlaubt 10.
- Tabelle `polls` (Beginn, Dauer, Status, neue Meldungen); der Bericht zeigt
  Fehler, Dauer und die längste Pause ohne erfolgreichen Abruf.

## Nachtrag 06.12.2026: Nebenauswertung nach Insider-Typ

Vor dem ersten Messtag festgelegt in `docs/plans/2026-12-06-insider-typ.md`:
Die Messgruppe wird nach Cohen, Malloy & Pomorski (2012) in Routine- und
opportunistische Insider aufgeteilt, mit einem Nebenurteil für die
opportunistischen Käufe nach denselben Regeln. Das Urteil oben bleibt
unverändert und hat Vorrang.

## Nachtrag 07.12.2026: gestörte Tage

Festgelegt nach dem ersten Messtag, der viele abgebrochene Abrufe hatte,
und bevor irgendein Kursergebnis angesehen wurde (es gab noch keins).

- Ein Handelstag (ET) gilt als **gestört**, wenn mehr als 5 % seiner Abrufe
  scheitern oder wir zusammen mehr als 300 s blind waren (Fehlerquote am
  10.12.2026 gestrichen, siehe Nachtrag unten). Blind heißt: mehr
  als 10 s zwischen den Enden zweier erfolgreicher Abrufe desselben Laufs.
  Die Pause zählt für den Tag des späteren Abrufs. Zwischen zwei Läufen zählt
  keine Pause; die Meldungen nach einem Neustart fallen ohnehin in den
  Rückstand beim Start. (Am 13.12.2026 ersetzt: Blind zählt nur in der
  Handelszeit, dort auch vor dem ersten und zwischen zwei Läufen, siehe
  Nachtrag unten.)
- **Das Urteil oben bleibt unverändert und zählt alle Tage.** Ausfälle sind
  echte Kosten unseres Aufbaus; sie herauszurechnen würde das Ergebnis schönen.
- Der Bericht zeigt je Tag Abrufe, Fehlerquote, Blindzeit und längste Pause,
  dazu das Urteil nur über die Sichtungen ungestörter Tage (Tag von `seen_at`)
  als Nebenangabe. Es entscheidet nichts. Weicht es vom Haupturteil ab, heißt
  das: Die Technik verzerrt die Messung, und sie wird vor einer Wiederholung
  verbessert.

## Nachtrag 10.12.2026: gestört nur noch über die Blindzeit

Festgelegt nach dem dritten Messtag. `report` lief noch nie, und kein
Kursergebnis wurde angesehen.

**Anlass:** An jedem Messtag scheiterten 15–24 % der Feed-Abrufe, gleichmäßig
über alle Handelsstunden (10.12.: 14,6–16,3 % je Stunde), fast alle mit
`TimeoutError` nach 2 s. Die 5-%-Grenze hätte jeden Tag als gestört markiert,
und die Nebenangabe wäre leer geblieben.

**Ursache, gemessen am 10.12. nach Handelsschluss** (eine gehaltene Verbindung,
1 Abruf/s, Timeout 30 s, je 60 Abrufe, abwechselnd):

| Seite | Median | p90 | Maximum | über 2 s |
|---|---|---|---|---|
| Feed (`browse-edgar`, dynamisch) | 0,27 s | 3,4 s | 15,9 s | 8 |
| `robots.txt` (statisch) | 0,05 s | 0,17 s | 0,57 s | 0 |

Die Zeit fällt vollständig vor dem ersten Byte an. Verbindungsaufbau 0,2 s,
kein Neuaufbau nötig. Netz, TLS und Client scheiden aus: Die SEC erzeugt den
Feed langsam. Die Fehlerquote misst also die Quelle, nicht unseren Aufbau.

**Geändert:**

- Ein Handelstag gilt nur noch als **gestört**, wenn wir zusammen mehr als
  300 s blind waren (Pausen über 10 s ohne erfolgreichen Abruf). Die
  Fehlerquote zählt nicht mehr, der Bericht zeigt sie weiter.
- Blind zählt jetzt auch vom Laufbeginn bis zum ersten erfolgreichen Abruf und
  vom letzten erfolgreichen Abruf bis zum Ende des letzten Versuchs. Ohne die
  Fehlerquote würde ein Ausfall ohne zweiten Erfolg sonst gar nicht zählen.
- Der Timeout von 2 s bleibt. Ein längerer würde Abbrüche nur in langsame
  Erfolge umbenennen, ohne dass wir weniger blind wären. Was zählt, ist, ob der
  zweite Thread die Lücke füllt. Genau das misst die Blindzeit.
- **Das Haupturteil bleibt unverändert und zählt alle Tage.**

Nach der neuen Regel: 07.12. gestört (3.747 s blind), 09.12. gestört
(2.747 s, `poll` endete vorzeitig), 10.12. gestört (311 s, längste Pause
42,8 s). Am 08.12. lief `poll` nicht.

## Nachtrag 13.12.2026: Laufzeit, Verlängerung, kein früher Blick

Festgelegt nach dem vierten Messtag. `report` lief noch nie, und kein
Kursergebnis wurde angesehen. Gezählt wurde nur, wie viele Sichtungen in die
Messgruppe fallen (ohne Kurse): 33 (07.12.: 3, 09.12.: 1, 10.12.: 9,
11.12.: 20).

**Anlass:** „4 Wochen Handelstage“ legte weder den letzten Tag fest noch, ob
Tage ohne oder mit abgebrochenem Lauf (08.12., 09.12.) mitzählen. Und die
Messgruppe erreicht n ≥ 30 schon nach vier Tagen. Ohne feste Regel könnte man
jetzt `report` laufen lassen und bei passendem Ergebnis aufhören. Das wäre
ein Abbruch nach Wunsch, und das Intervall würde nicht mehr stimmen.

**Festgelegt:**

- **Laufzeit:** 20 Handelstage der NYSE ab dem 07.12.2026, nach Kalender
  gezählt (Feiertage wie `HOLIDAYS` in `analysis.py`). Letzter Messtag ist der
  **05.01.2027**. Tage ohne oder mit abgebrochenem Lauf zählen mit und werden
  nicht hinten angehängt. Das folgt dem Grundsatz vom 07.12.: Ausfälle sind
  echte Kosten unseres Aufbaus.
- **Kein früher Blick:** `report` läuft erst nach dem Kursabruf für den
  05.01.2027, auch wenn n ≥ 30 vorher erreicht ist. `prices` darf vorher
  laufen und muss es auch, weil Yahoo Minutenkurse nur für die letzten Wochen
  liefert. Seine Ausgabe zeigt keine Bewegungen.
- **Verlängerung:** Lautet das Urteil „Offen“, läuft die Messung bis
  einschließlich zum 40. Handelstag, dem **03.02.2027**. Dann wird einmal
  ausgewertet und berichtet, was herauskommt. Eine weitere Verlängerung gibt
  es nicht.
- **Sperrfristen:** Ab Mitte Dezember dürften Insider-Käufe seltener werden.
  Viele Firmen sperren den Handel von Insidern vor dem Quartalsende bis nach
  den Zahlen (Bettis, Coles & Lemmon, *JFE* 2000). Das ändert nichts am
  Urteil. Der Bericht zeigt die Messgruppe je Woche, damit erkennbar ist, ob
  das Ergebnis an wenigen Tagen hängt.
- **Das Haupturteil bleibt unverändert** (Messgruppe, Kostenhürde, n ≥ 30,
  90-%-Intervall über ganze Handelstage).

**Im Code abgesichert** (nach dem Code-Review vom 13.12.2026):

- `report` zählt nur Sichtungen mit `seen_at` (ET) vom 07.12.2026 bis zum
  05.01.2027, mit `--verlaengert` bis zum 03.02.2027. Die Windows-Aufgabe
  läuft weiter; spätere Tage gehen so nicht ins Urteil ein.
- `report` bricht ab, solange der letzte Messtag nicht vorbei ist (ET).
- Blindzeit, Ergänzung zum Nachtrag vom 10.12.: Endet ein Lauf vor
  Börsenschluss und startet an dem Tag kein neuer (`poll` abgestürzt), ist der
  Rest bis zum Schluss blind. Ein Handelstag im Zeitraum ganz ohne Lauf steht
  mit 6,5 h blind in der Tagestabelle. Beides betrifft nur die Nebenangabe ohne
  gestörte Tage. Der 09.12. war schon vorher gestört, der 08.12. kommt neu
  dazu.
- Blindzeit nur in der Handelszeit (zweite Ergänzung, gleicher Tag, ersetzt
  die Regel „zwischen zwei Läufen zählt keine Pause“ vom 07.12.): Blind ist
  jede Pause über 10 s ohne erfolgreichen Abruf zwischen 09:30 und
  Börsenschluss, gleich ob in einem Lauf, vor dem ersten Lauf (später Start),
  zwischen zwei Läufen oder nach einem Absturz. Die Minuten vor 09:30 und nach
  Schluss zählen nicht. Begründung: Meldungen aus einer Lücke landen im
  Rückstand beim Start und fehlen in der Messgruppe, die Lücke kostet also
  Messfälle wie jede andere. Wirkung auf die bisherigen Tage: 07.12. jetzt
  13.391 s blind (der Vormittag vor dem Start um 12:13 zählt), 09.12.
  22.861 s, 10.12. 300,5 s (knapp gestört, vorher 311 s), 11.12. 174 s
  (ungestört).

## Nicht Teil dieses Plans

- Die Zeit des LLM und der Order-Ausführung. Erst sinnvoll, wenn das Urteil
  „Weiter“ lautet.
- Der Nachrichten-Stream von Alpaca/Benzinga. Kostenloser Zugang und Nutzung
  mit Alpaca Europe sind ungeklärt. Falls „Weiter“: eigener Plan mit derselben
  Messung.
- Verkaufs-Meldungen und negative Nachrichten. Busse & Green finden dort ein
  langsameres Nachlaufen. Das wäre ein eigenes, vorab festgelegtes Urteil.
