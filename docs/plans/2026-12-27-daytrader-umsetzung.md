# Daytrader auf dem Paper-Konto: Umsetzungsplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

Stand: 2026-12-27 · Bereich A (@zaole05-stack)

**Ziel:** Ein Programm, das frische Insider-Käufe aus der Latenz-Messung am selben Tag auf einem Alpaca-Paper-Konto handelt, jede Entscheidung zusätzlich in einem Schattenbuch führt und nach 20 Handelstagen ein vorab festgelegtes Urteil ausgibt.

**Aufbau:** Neues Paket `src/finance_ai/daytrader/` mit eigener Datenbank `data/daytrader.sqlite`. Es liest `sightings` aus `data/latency.sqlite` nur lesend, entscheidet nach fünf festen Regeln und schreibt jede Entscheidung ins Schattenbuch. Im Paper-Modus gehen dieselben Entscheidungen über das vorhandene `OrderJournal` an einen neuen `AlpacaBroker`. Das Urteil rechnet nur aus dem Schattenbuch und den eigenen Ausführungen.

**Technik:** Python 3.12, sqlite3, `urllib` (keine neue Abhängigkeit), yfinance für Minutenkurse, pytest, PowerShell für das Tagesskript.

**Entwurf:** [2026-12-27-daytrader-entwurf.md](2026-12-27-daytrader-entwurf.md). Der Plan setzt ihn um. Wer baut, liest beide.

## Feste Vorgaben

- Arbeitsordner: eigener Worktree `C:\Users\zaole\Documents\finance-AI-daytrader`, Zweig `feat/daytrader` ab `origin/main`, eigene `.venv`. Der Hauptordner bleibt bis 05.01.2027 auf `docs/entscheidungsvorlage`: dort keinen Zweig wechseln, nichts an der Messung ändern.
- `data/latency.sqlite` wird nur gelesen (Verbindung mit `mode=ro`). Der Daytrader fragt die SEC nie selbst ab.
- `src/finance_ai/core/` wird nicht geändert.
- Alpaca nur Paper: `https://paper-api.alpaca.markets` steht als Konstante im Code und ist nicht einstellbar.
- Schlüssel `ALPACA_API_KEY` und `ALPACA_SECRET_KEY` trägt der Kontoinhaber selbst in `.env` ein. Sie stehen nie im Chat, in Tests, im Protokoll, in einer Fehlermeldung oder in `repr`.
- Grenzen: Budget 5.000 USD, 500 USD je Kauf in ganzen Stück (abgerundet), höchstens 10 Käufe je Tag, Tagesverlust 100 USD, Abschaltung bei 500 USD Verlust.
- Zeiten: Halten 30 min, Meldung höchstens 120 s alt, Verarbeitung höchstens 30 s nach `seen_at`, Kaufschluss 45 min vor Börsenschluss, Räumen 10 min vor Börsenschluss, Kosten im Schattenbuch 1,0 %.
- Urteil: 20 Handelstage, mindestens 100 Trades, 90-%-Intervall aus 10.000 Ziehungen ganzer Handelstage, Startwert 0.
- Erster gewerteter Lauf erst nach dem endgültigen Urteil der Latenz-Messung, frühestens am 06.01.2027 (bei OFFEN nach dem 03.02.2027). Vorher nur Probeläufe mit `--probe` gegen Kopien der Datenbanken.
- Kalender und Handelszeiten nur aus `finance_ai.boersenzeiten`, nicht aus `latency.analysis.HOLIDAYS` (endet im Februar 2027).
- Tests: `.venv\Scripts\python -m pytest`. Tests gegen das echte Paper-Konto nur mit `-m network`.
- Vor jedem Merge `/code-review`. Gemergt wird nur nach ausdrücklichem Ja des Kontoinhabers je PR, nie mit `gh --auto`.

## Abweichungen vom Entwurf

Neun Stellen legt der Plan anders oder genauer fest als der Entwurf. Bitte beim Lesen prüfen.

| Stelle | Entwurf | Plan | Grund |
|---|---|---|---|
| Stornieren | `cancel_order` kommt in `Broker` | eigenes Protokoll `KuendbarerBroker(Broker)` | `IbkrBroker` hat noch kein `cancel_order` und würde `Broker` sonst nicht mehr erfüllen |
| Alpaca-Zugriff | Bibliothek oder HTTP, offen | HTTP mit `urllib`, wie `data/sec_edgar.py` | sechs Endpunkte, keine neue Abhängigkeit |
| Tagesmeldung | Mail oder Push, offen | Ausgabe von `status` im Tagesprotokoll | Mail lässt sich später ergänzen |
| Zahl der Trades | Schattentrades | bewertete Schattentrades (mit Kurs) | ein Trade ohne Kurs hat keinen Ertrag |
| `freigeben` | hebt die Abschaltung auf | hebt alle Sperren auf und zählt den Verlust nur nach einer Abschaltung ab dann neu | sonst schaltet der nächste Lauf sofort wieder ab; nach einem bloßen Halt zählt der Verlust weiter |
| Probelauf | gegen eine Kopie | Schalter `--probe`, ohne ihn kein Start vor dem 06.01.2027 | verhindert einen versehentlichen gewerteten Start |
| `ausbuchen` | nicht vorgesehen | neuer Befehl: schließt Trades, deren Bestand bei Alpaca fehlt, ohne Erlös (`ausgebucht_at` in `dt_paper`) | sonst bliebe der Trade für immer offen und sperrte das Urteil |
| Fehlender Bestand | nicht vorgesehen | Halt „Bestand fehlt: <Ticker>“, kein Verkaufsversuch, solange er fehlt | sonst ginge jede Minute ein Verkauf hinaus, der abgelehnt wird |
| Bestandsabgleich | in jedem Schritt (Aufgabe 9) | alle 5 s; jede Sekunde nur bei laufender Order oder neuer Abweichung; jede Order höchstens einmal je Schritt abgefragt | Alpaca begrenzt die Abfragen, ein 429 ließe den ganzen Schritt ausfallen |

## Worauf die Prüfung achten soll

Fünf Fälle, die der Entwurf nahelegt, aber nicht ausschreibt. Jeder hat einen Test in der genannten Aufgabe.

1. `latency.sqlite` fehlt, ist gesperrt oder wird gerade geschrieben: Die Runde fällt aus, das Programm läuft weiter, nichts wird doppelt entschieden und keine Datei wird angelegt (Aufgabe 2).
2. Neustart mitten am Tag: keine Entscheidung und kein Kauf doppelt, überfällige Positionen werden sofort verkauft (Aufgaben 2 und 9).
3. Sichtung ohne Ticker oder ohne `accepted_at`, Ticker mit Punkt, Leerzeichen oder Sonderzeichen: ein Grund im Schattenbuch statt eines Absturzes, und kein ungeprüfter Text in einer URL (Aufgaben 1 und 7).
4. Verkürzter Handelstag (26.11.2027, Schluss 13:00) und Ende des Kalenders: Kaufschluss 12:15, Räumen 12:50; reicht der Kalender nicht bis zum Enddatum, bricht der Start ab (Aufgaben 1 und 4).
5. Alpaca antwortet mit 429, 5xx, kaputtem JSON oder unbekanntem Status: `BrokerError` oder `OutcomeUnknown`, nie eine zweite Order unter neuer ID ohne geklärten Ausgang (Aufgaben 7 und 9).

## Dateien

| Datei | Aufgabe |
|---|---|
| `src/finance_ai/daytrader/regeln.py` | Konstanten und die fünf Kaufregeln, ohne Datenbank |
| `src/finance_ai/daytrader/buch.py` | Tabellen in `daytrader.sqlite`, Schattenbuch, Tage, Sperren |
| `src/finance_ai/daytrader/quelle.py` | Sichtungen nur lesend aus `latency.sqlite` |
| `src/finance_ai/daytrader/lauf.py` | eine Runde und die Schleife |
| `src/finance_ai/daytrader/bewertung.py` | Schatten-Ertrag aus Minutenkursen |
| `src/finance_ai/daytrader/urteil.py` | Periode, Enddatum, Sperre, Urteil, Bericht |
| `src/finance_ai/daytrader/paper.py` | Stückzahl, Orders, Verkäufe, Verlustgrenzen |
| `src/finance_ai/daytrader/__main__.py` | Befehle |
| `src/finance_ai/broker/api.py`, `fake.py` | `KuendbarerBroker`, `FakeBroker.cancel_order` |
| `src/finance_ai/broker/alpaca.py` | `AlpacaBroker` |
| `src/finance_ai/config.py`, `.env.example` | `alpaca_zugang()` |
| `scripts/daytrader-day.ps1`, `scripts/register-daytrader-task.ps1` | Tagesbetrieb |
| `tests/test_daytrader_*.py`, `tests/test_broker_alpaca.py`, `tests/fixtures/alpaca/` | Tests |

Gemeinsame Testhilfe in `tests/daytrader_welt.py`:

```python
T0 = datetime(2027, 1, 6, 15, 0, tzinfo=UTC)  # Mittwoch, 10:00 in New York

def sichtung(**aenderung) -> Sighting:
    werte = dict(accession="0001-27-000001", cik="1", feed_updated=T0, seen_at=T0,
                 accepted_at=T0 - timedelta(seconds=60), ticker="ABC",
                 is_p_buy=True, passes_rules=True, error=None)
    return Sighting(**(werte | aenderung))
```

## Vorbereitung

- [ ] Worktree und Umgebung anlegen:

```powershell
git -C C:\Users\zaole\Documents\finance-AI fetch origin
git -C C:\Users\zaole\Documents\finance-AI worktree add -b feat/daytrader C:\Users\zaole\Documents\finance-AI-daytrader origin/main
```

```powershell
cd C:\Users\zaole\Documents\finance-AI-daytrader; python -m venv .venv; .venv\Scripts\pip install -e ".[dev]"
```

- [ ] Entwurf und Plan aus dem Hauptordner nach `docs/plans/` im Worktree kopieren (im Hauptordner sind sie nicht eingecheckt) und committen: `Daytrader: Entwurf und Umsetzungsplan`.
- [ ] `.venv\Scripts\python -m pytest` läuft grün, bevor etwas geändert wird.

---

### Task 1: Kaufregeln und Schattenbuch

**Dateien:**
- Neu: `src/finance_ai/daytrader/__init__.py`, `regeln.py`, `buch.py`, `tests/daytrader_welt.py`
- Test: `tests/test_daytrader_regeln.py`, `tests/test_daytrader_buch.py`

**Schnittstellen:**
- Nutzt: `latency.sightings.Sighting`, `boersenzeiten.boerse_offen`, `boersenzeiten.sitzung`, `core.storage.connect`, `to_db_time`, `from_db_time`.
- Liefert in `regeln.py`:
  - `BUDGET = Decimal(5000)`, `JE_KAUF = Decimal(500)`, `MAX_KAEUFE = 10`, `TAGESVERLUST = Decimal(100)`, `ABSCHALTUNG = Decimal(500)`, `HALTEN = timedelta(minutes=30)`, `FRISCH = timedelta(seconds=120)`, `VERARBEITET = timedelta(seconds=30)`, `KAUF_BIS = timedelta(minutes=45)`, `RAEUMEN = timedelta(minutes=10)`, `KOSTEN = Decimal("0.01")`
  - `kaufgrund(s: Sighting, now: datetime, heute_gekauft: Sequence[str]) -> str | None`. `None` heißt kaufen. Sonst der erste zutreffende Grund in dieser Reihenfolge: `"kein_signal"`, `"kein_ticker"`, `"nicht_frisch"`, `"handelsfenster"`, `"schon_gekauft"`, `"tageslimit"`.
  - `tag(now: datetime) -> date`: Datum in New York.
- Liefert in `buch.py`:
  - `connect(path: str | PathLike[str] = ":memory:") -> sqlite3.Connection`: `core.storage.connect(path)` plus eigene Tabellen mit `CREATE TABLE IF NOT EXISTS`.
  - `Schattentrade(accession: str, ticker: str, tag: date, entschieden_at: datetime, einstieg: Decimal | None, ausstieg: Decimal | None, ertrag: Decimal | None, stand: str)` mit `stand` aus `"offen"`, `"bewertet"`, `"ohne_kurs"`.
  - `bekannt(conn) -> set[str]`
  - `entscheidung_speichern(conn, s: Sighting, now: datetime, grund: str | None) -> bool`: `False`, wenn die Accession schon entschieden ist. Bei `grund is None` entsteht in derselben Transaktion ein Schattentrade.
  - `schattentrades(conn, tag: date | None = None) -> list[Schattentrade]`
  - `gekauft(conn, tag: date) -> list[str]`: Ticker der Schattentrades des Tages.
  - `tag_merken(conn, tag: date, modus: str) -> None`, `stoerung(conn, tag: date, grund: str) -> None`, `tage(conn) -> list[Tag]` mit `Tag(tag: date, modus: str, stoerungen: tuple[str, ...])`.
  - `sperren(conn, art: str, grund: str, now: datetime) -> None`, `sperre(conn, art: str) -> str | None`, `freigeben(conn, now: datetime) -> None`, `freigegeben_seit(conn) -> datetime | None`. `art` ist `"halt"` oder `"abschaltung"`.

Tabellen: `dt_entscheidungen(accession PK, ticker, entschieden_at, grund)`, `dt_schatten(accession PK, ticker, tag, entschieden_at, einstieg, ausstieg, ertrag, stand)`, `dt_tage(tag PK, modus)`, `dt_stoerungen(tag, grund, UNIQUE(tag, grund))`, `dt_sperren(art PK, grund, seit)`, `dt_freigaben(freigegeben_at)`, dazu `minute_bars` mit demselben Schema wie in `latency/sightings.py`, damit `minute_prices.save_bars` und `load_bars` darauf laufen. Zeiten als Text über `to_db_time`, Beträge als Text.

Regel 4 des Entwurfs („keine offene Position und kein Kauf an dem Tag“) prüft `heute_gekauft`: Über Nacht bleibt nichts liegen, eine offene Position stammt also immer von heute. „Am selben Tag angenommen und gesehen“ folgt aus den 120 Sekunden.

- [ ] **Schritt 1: Tests schreiben, die scheitern**

```python
# tests/test_daytrader_regeln.py
ET = lambda h, m, s=0: datetime(2027, 1, 6, h + 5, m, s, tzinfo=UTC)  # Winterzeit

def test_kauf_wenn_alles_passt():
    assert kaufgrund(sichtung(), T0 + timedelta(seconds=5), []) is None

@pytest.mark.parametrize("aenderung, sekunden, gekauft, grund", [
    ({"passes_rules": False}, 5, [], "kein_signal"),
    ({"ticker": None}, 5, [], "kein_ticker"),
    ({"ticker": "AB C"}, 5, [], "kein_ticker"),
    ({"accepted_at": None}, 5, [], "nicht_frisch"),
    ({"accepted_at": T0 - timedelta(seconds=121)}, 5, [], "nicht_frisch"),
    ({}, 31, [], "nicht_frisch"),
    ({}, 5, ["ABC"], "schon_gekauft"),
    ({}, 5, [f"T{i}" for i in range(10)], "tageslimit"),
])
def test_grund(aenderung, sekunden, gekauft, grund):
    assert kaufgrund(sichtung(**aenderung), T0 + timedelta(seconds=sekunden), gekauft) == grund

def test_grenzen_gelten_einschliesslich():
    s = sichtung(accepted_at=T0 - timedelta(seconds=120))
    assert kaufgrund(s, T0 + timedelta(seconds=30), []) is None

@pytest.mark.parametrize("jetzt, erwartet", [
    (ET(9, 34, 59), "handelsfenster"), (ET(9, 35), None),
    (ET(15, 15), None), (ET(15, 15, 1), "handelsfenster"),
])
def test_handelsfenster(jetzt, erwartet):
    s = sichtung(seen_at=jetzt, accepted_at=jetzt - timedelta(seconds=10))
    assert kaufgrund(s, jetzt, []) == erwartet

def test_verkuerzter_handelstag():  # 26.11.2027, Schluss 13:00 ET
    spaet = datetime(2027, 11, 26, 17, 15, 1, tzinfo=UTC)
    s = sichtung(seen_at=spaet, accepted_at=spaet)
    assert kaufgrund(s, spaet, []) == "handelsfenster"
    frueh = spaet - timedelta(seconds=1)
    assert kaufgrund(sichtung(seen_at=frueh, accepted_at=frueh), frueh, []) is None

def test_ticker_mit_punkt_ist_erlaubt():
    assert kaufgrund(sichtung(ticker="BRK.B"), T0, []) is None
```

```python
# tests/test_daytrader_buch.py
def test_entscheidung_nur_einmal():
    conn = buch.connect()
    assert buch.entscheidung_speichern(conn, sichtung(), T0, None) is True
    assert buch.entscheidung_speichern(conn, sichtung(), T0, None) is False
    assert len(buch.schattentrades(conn)) == 1
    assert buch.bekannt(conn) == {"0001-27-000001"}

def test_grund_ergibt_keinen_schattentrade():
    conn = buch.connect()
    buch.entscheidung_speichern(conn, sichtung(), T0, "tageslimit")
    assert buch.schattentrades(conn) == []
    assert buch.bekannt(conn) == {"0001-27-000001"}

def test_gekauft_zaehlt_nur_den_tag():
    conn = buch.connect()
    buch.entscheidung_speichern(conn, sichtung(), T0, None)
    assert buch.gekauft(conn, date(2027, 1, 6)) == ["ABC"]
    assert buch.gekauft(conn, date(2027, 1, 7)) == []

def test_stoerung_je_tag_und_grund_einmal():
    conn = buch.connect()
    buch.tag_merken(conn, date(2027, 1, 6), "paper")
    buch.stoerung(conn, date(2027, 1, 6), "Alpaca nicht erreichbar")
    buch.stoerung(conn, date(2027, 1, 6), "Alpaca nicht erreichbar")
    assert buch.tage(conn)[0].stoerungen == ("Alpaca nicht erreichbar",)

def test_sperre_und_freigabe():
    conn = buch.connect()
    buch.sperren(conn, "halt", "Notverkauf prüfen", T0)
    assert buch.sperre(conn, "halt") == "Notverkauf prüfen"
    buch.freigeben(conn, T0 + timedelta(hours=1))
    assert buch.sperre(conn, "halt") is None
    assert buch.freigegeben_seit(conn) is None  # zählt nur nach einer Abschaltung neu
```

- [ ] **Schritt 2:** `.venv\Scripts\python -m pytest tests/test_daytrader_regeln.py tests/test_daytrader_buch.py -q`, erwartet: Fehler beim Import.
- [ ] **Schritt 3:** `regeln.py` und `buch.py` nach den Schnittstellen oben schreiben. Gültiger Ticker: `re.fullmatch(r"[A-Z]{1,6}(\.[A-Z]{1,2})?", ticker)`. „Bis zum Schluss“ kommt aus `sitzung(tag(now))`.
- [ ] **Schritt 4:** dieselben Tests laufen grün.
- [ ] **Schritt 5:** Commit `Daytrader: Kaufregeln und Schattenbuch`.

---

### Task 2: Signalquelle und eine Runde im Schattenmodus

**Dateien:**
- Neu: `src/finance_ai/daytrader/quelle.py`, `lauf.py`
- Test: `tests/test_daytrader_lauf.py`

**Schnittstellen:**
- Nutzt: Aufgabe 1; `latency.sightings.list_sightings`, in Tests auch `sightings.connect` und `save_sighting`.
- Liefert:
  - `quelle.QuelleNichtLesbar(Exception)`
  - `quelle.neue_sichtungen(pfad: Path, bekannt: set[str], seit: datetime) -> list[Sighting]`: öffnet `sqlite3.connect(f"file:{pfad.as_posix()}?mode=ro", uri=True, timeout=1)`, liest mit `list_sightings(conn, since=seit)`, schließt sofort und gibt nur unbekannte Accessions zurück. Jeder `sqlite3.Error` wird zu `QuelleNichtLesbar`.
  - `lauf.Handel(Protocol)` mit `kaufen(s: Sighting, now: datetime) -> str | None` und `schritt(now: datetime) -> None` (Aufgabe 8 liefert die Umsetzung).
  - `lauf.runde(conn, latenz_db: Path, now: datetime, handel: Handel | None = None) -> bool`: `False`, wenn die Quelle nicht lesbar war. `seit` ist Mitternacht New York des laufenden Tages.
  - `lauf.lauf(conn, latenz_db: Path, *, modus: str, handel: Handel | None, clock: Callable[[], datetime], sleep: Callable[[float], None], bis: time | None, probe: bool) -> None`: jede Sekunde eine Runde bis `bis` (New Yorker Zeit). Merkt den Tag mit `tag_merken`. Ist die Quelle länger als 60 s am Stück nicht lesbar, trägt sie die Störung `"Signalquelle nicht lesbar"` ein.

- [ ] **Schritt 1: Tests schreiben, die scheitern**

```python
def latenz(tmp_path, *sichtungen) -> Path:
    pfad = tmp_path / "latency.sqlite"
    conn = sightings.connect(pfad)
    for s in sichtungen:
        sightings.save_sighting(conn, s)
    conn.close()
    return pfad

def test_runde_entscheidet_jede_sichtung_einmal(tmp_path):
    pfad = latenz(tmp_path, sichtung(),
                  sichtung(accession="0001-27-000002", ticker="XYZ", passes_rules=False))
    conn = buch.connect()
    assert runde(conn, pfad, T0 + timedelta(seconds=5)) is True
    assert runde(conn, pfad, T0 + timedelta(seconds=6)) is True
    assert [t.ticker for t in buch.schattentrades(conn)] == ["ABC"]
    assert len(buch.bekannt(conn)) == 2

def test_elfter_kauf_faellt_unter_das_tageslimit(tmp_path):
    pfad = latenz(tmp_path, *[sichtung(accession=f"0001-27-{i:06d}", ticker=f"T{'ABCDEFGHIJK'[i]}")
                              for i in range(11)])
    conn = buch.connect()
    runde(conn, pfad, T0 + timedelta(seconds=5))
    assert len(buch.schattentrades(conn)) == 10

def test_neustart_entscheidet_nichts_doppelt(tmp_path):
    pfad = latenz(tmp_path, sichtung())
    db = tmp_path / "daytrader.sqlite"
    runde(buch.connect(db), pfad, T0 + timedelta(seconds=5))
    conn = buch.connect(db)
    runde(conn, pfad, T0 + timedelta(seconds=9))
    assert len(buch.schattentrades(conn)) == 1

def test_fehlende_quelle_bricht_nicht_ab_und_legt_nichts_an(tmp_path):
    pfad = tmp_path / "gibt-es-nicht.sqlite"
    assert runde(buch.connect(), pfad, T0) is False
    assert not pfad.exists()

def test_gesperrte_quelle_bricht_nicht_ab(tmp_path):
    pfad = latenz(tmp_path, sichtung())
    schreiber = sqlite3.connect(pfad)
    schreiber.execute("BEGIN EXCLUSIVE")
    assert runde(buch.connect(), pfad, T0) is False

def test_quelle_bleibt_unveraendert(tmp_path):
    pfad = latenz(tmp_path, sichtung())
    vorher = pfad.read_bytes()
    runde(buch.connect(), pfad, T0 + timedelta(seconds=5))
    assert pfad.read_bytes() == vorher

def test_lauf_meldet_lange_unlesbare_quelle(tmp_path):
    sekunden = itertools.count()
    conn = buch.connect()
    lauf(conn, tmp_path / "fehlt.sqlite", modus="schatten", handel=None,
         clock=lambda: T0 + timedelta(seconds=next(sekunden)),
         sleep=lambda _: None, bis=time(10, 2), probe=True)
    assert "Signalquelle nicht lesbar" in buch.tage(conn)[0].stoerungen
```

- [ ] **Schritt 2:** `.venv\Scripts\python -m pytest tests/test_daytrader_lauf.py -q`, erwartet: Fehler beim Import.
- [ ] **Schritt 3:** `quelle.py` und `lauf.py` schreiben. In `runde` je neuer Sichtung: `grund = kaufgrund(s, now, buch.gekauft(conn, tag(now)))`, dann `entscheidung_speichern`; bei `grund is None` und gesetztem `handel` danach `handel.kaufen(s, now)`. Am Ende jeder Runde `handel.schritt(now)`, auch wenn die Quelle nicht lesbar war.
- [ ] **Schritt 4:** Tests grün.
- [ ] **Schritt 5:** Commit `Daytrader: Signalquelle und Runde im Schattenmodus`.

---

### Task 3: Schatten-Ertrag aus Minutenkursen

**Dateien:**
- Neu: `src/finance_ai/daytrader/bewertung.py`
- Test: `tests/test_daytrader_bewertung.py`

**Schnittstellen:**
- Nutzt: `buch`, `regeln.HALTEN`, `regeln.KOSTEN`, `latency.analysis.MAX_STALE` (5 min), `latency.minute_prices.fetch_yahoo_minutes`, `save_bars`, `load_bars`, `Fetcher`, `paper_trading.market_data.Bar`.
- Liefert:
  - `schatten_ertrag(entschieden_at: datetime, bars: Sequence[Bar]) -> tuple[Decimal, Decimal, Decimal] | None` (Einstieg, Ausstieg, Ertrag).
  - `bewerten(conn, tag: date, fetcher: Fetcher = fetch_yahoo_minutes) -> dict[str, int]` mit den Schlüsseln `"bewertet"`, `"ohne_kurs"`, `"offen"`.

Rechnung: Einstieg ist der Eröffnungskurs des ersten Balkens mit `start >= entschieden_at`. Ausstieg ist der Schlusskurs des letzten Balkens mit `end <= einstieg.start + HALTEN`. Liegt der Einstiegsbalken mehr als 5 min nach der Entscheidung oder endet der Ausstiegsbalken mehr als 5 min vor dem Ziel, gibt es keinen Kurs. Ertrag = Ausstieg / Einstieg − 1 − 0,01.

`bewerten` nimmt alle Trades des Tages mit Stand `"offen"` oder `"ohne_kurs"`, lädt je Ticker die Balken der Sitzung, speichert sie und trägt das Ergebnis ein. Wirft der Abruf einen Fehler oder liefert er keine Balken, behält der Trade seinen Stand; erst wenn `now` mindestens 5 Kalendertage nach dem Ende des Handelstags (New York) liegt, wird eine leere Antwort zu `"ohne_kurs"`. Balken ohne brauchbares Fenster ergeben sofort `"ohne_kurs"`.

- [ ] **Schritt 1: Tests schreiben, die scheitern**

```python
def balken(minute: int, open_: str, close: str) -> Bar:  # Minuten nach 10:00 ET
    start = T0 + timedelta(minutes=minute)
    return Bar("ABC", start, start + timedelta(minutes=1), Decimal(open_), Decimal(close))

ENTSCHIEDEN = T0 + timedelta(seconds=20)

def test_ertrag_nach_30_minuten_abzueglich_kosten():
    bars = [balken(1, "10.00", "10.05"), balken(15, "10.10", "10.20"),
            balken(30, "10.25", "10.30"), balken(31, "11.00", "11.00")]
    assert schatten_ertrag(ENTSCHIEDEN, bars) == (Decimal("10.00"), Decimal("10.30"), Decimal("0.02"))

def test_ohne_balken_kein_kurs():
    assert schatten_ertrag(ENTSCHIEDEN, []) is None

def test_einstieg_hoechstens_fuenf_minuten_spaeter():
    spaet = [balken(6, "10", "10"), balken(35, "10", "10")]
    assert schatten_ertrag(ENTSCHIEDEN, spaet) is None
    knapp = [balken(5, "10", "10"), balken(34, "10", "11")]
    assert schatten_ertrag(ENTSCHIEDEN, knapp) is not None

def test_ausstieg_hoechstens_fuenf_minuten_vor_dem_ziel():
    # Einstieg 10:01, Ziel 10:31
    assert schatten_ertrag(ENTSCHIEDEN, [balken(1, "10", "10"), balken(24, "10", "10")]) is None
    assert schatten_ertrag(ENTSCHIEDEN, [balken(1, "10", "10"), balken(25, "10", "10")]) is not None

def test_bewerten_traegt_ein_und_laedt_bewertete_nicht_neu():
    conn = buch.connect()
    buch.entscheidung_speichern(conn, sichtung(), ENTSCHIEDEN, None)
    abrufe = []
    def fetcher(ticker, start, end):
        abrufe.append(ticker)
        return [balken(1, "10.00", "10.00"), balken(30, "10.25", "10.30")]
    assert bewerten(conn, date(2027, 1, 6), fetcher) == {"bewertet": 1, "ohne_kurs": 0, "offen": 0}
    bewerten(conn, date(2027, 1, 6), fetcher)
    assert abrufe == ["ABC"]
    assert buch.schattentrades(conn)[0].ertrag == Decimal("0.02")

def test_abruffehler_laesst_den_trade_offen():
    conn = buch.connect()
    buch.entscheidung_speichern(conn, sichtung(), ENTSCHIEDEN, None)
    def kaputt(*_):
        raise RuntimeError("Yahoo antwortet nicht")
    assert bewerten(conn, date(2027, 1, 6), kaputt) == {"bewertet": 0, "ohne_kurs": 0, "offen": 1}
```

- [ ] **Schritt 2:** Test ausführen, erwartet: Fehler beim Import.
- [ ] **Schritt 3:** `bewertung.py` schreiben.
- [ ] **Schritt 4:** Tests grün.
- [ ] **Schritt 5:** Commit `Daytrader: Schatten-Ertrag aus Minutenkursen`.

---

### Task 4: Periode, Sperre und Urteil

**Dateien:**
- Neu: `src/finance_ai/daytrader/urteil.py`
- Test: `tests/test_daytrader_urteil.py`

**Schnittstellen:**
- Nutzt: `buch`, `boersenzeiten.ist_handelstag`, `boersenzeiten.kalender_bis`, `latency.analysis.bootstrap_mean_ci(by_day, draws=10_000, seed=0, level=0.90)`.
- Liefert:
  - `FRUEHESTER_START = date(2027, 1, 6)`, `PERIODE = 20`, `MIN_TRADES = 100`
  - `Urteil(StrEnum)`: `WEITER`, `VERWORFEN`, `OFFEN`
  - `Periode(start: date, ende: date, verlaengert: bool)`
  - `handelstag_nach(start: date, n: int) -> date`: der n-te Handelstag, `start` mitgezählt. `ValueError`, wenn der Kalender vorher endet oder `start` kein Handelstag ist.
  - `periode_starten(conn, start: date) -> Periode`: `ValueError` vor `FRUEHESTER_START` und wenn schon eine Periode besteht.
  - `periode(conn) -> Periode | None`
  - `urteilen(schatten: Mapping[date, Sequence[float]], paper: Mapping[date, Sequence[float]] | None = None) -> Urteil`
  - `Gesperrt(Exception)`
  - `bericht(conn, heute: date) -> str`: `Gesperrt` bis einschließlich Enddatum und solange ein Trade der Periode `"offen"` ist.

Tabelle `dt_periode(id INTEGER PRIMARY KEY CHECK (id = 1), start, ende, verlaengert)`.

Regeln: WEITER bei mindestens 100 bewerteten Trades und unterer Grenze des Schatten-Ertrags über 0; ist `paper` gegeben, muss auch dessen untere Grenze über 0 liegen. VERWORFEN bei mindestens 100 Trades und oberer Grenze des Schatten-Ertrags unter 0. Sonst OFFEN. `bericht` übergibt `paper` nur, wenn jeder Tag der Periode im Modus `"paper"` lief; sonst steht der Paper-Ertrag als Nebenzahl im Text. Beim ersten OFFEN verlängert `bericht` die Periode um 20 Handelstage ab dem Handelstag nach dem alten Ende, setzt `verlaengert` und gibt nur „OFFEN, verlängert bis …“ ohne Erträge zurück. Nach der Verlängerung ist OFFEN endgültig. Der Bericht nennt außerdem das Urteil ohne gestörte Tage und den Vergleich mit dem ETF als Nebenzahlen; beide ändern das Urteil nicht.

- [ ] **Schritt 1: Tests schreiben, die scheitern**

```python
def tage(n_tage: int, je_tag: int, wert: float) -> dict[date, list[float]]:
    return {date(2027, 1, 6) + timedelta(days=i): [wert] * je_tag for i in range(n_tage)}

def test_enddatum_ueberspringt_wochenenden_und_feiertag():
    assert handelstag_nach(date(2027, 1, 6), 20) == date(2027, 2, 3)  # 18.01. ist Feiertag

def test_kalenderende_bricht_ab():
    with pytest.raises(ValueError):
        handelstag_nach(date(2028, 12, 18), 20)  # Montag, der Kalender endet am 31.12.2028

def test_kein_start_vor_dem_6_januar_und_nur_eine_periode():
    conn = buch.connect()
    with pytest.raises(ValueError):
        periode_starten(conn, date(2027, 1, 5))
    assert periode_starten(conn, date(2027, 1, 6)).ende == date(2027, 2, 3)
    with pytest.raises(ValueError):
        periode_starten(conn, date(2027, 1, 7))

@pytest.mark.parametrize("schatten, paper, erwartet", [
    (tage(20, 5, 0.02), None, Urteil.WEITER),
    (tage(20, 5, -0.02), None, Urteil.VERWORFEN),
    (tage(11, 9, 0.02), None, Urteil.OFFEN),           # 99 Trades
    (tage(20, 5, 0.02), tage(20, 5, -0.01), Urteil.OFFEN),
    (tage(20, 5, 0.02), tage(20, 5, 0.01), Urteil.WEITER),
    (tage(20, 5, -0.02), tage(20, 5, 0.01), Urteil.VERWORFEN),
    ({}, None, Urteil.OFFEN),
])
def test_urteil(schatten, paper, erwartet):
    assert urteilen(schatten, paper) is erwartet

def test_gemischte_tage_bleiben_offen():
    gemischt = tage(10, 5, 0.05) | {d + timedelta(days=30): [-0.05] * 5 for d in tage(10, 5, 0)}
    assert urteilen(gemischt) is Urteil.OFFEN

def test_bericht_ist_bis_zum_enddatum_gesperrt():
    conn = buch.connect()
    periode_starten(conn, date(2027, 1, 6))
    with pytest.raises(Gesperrt):
        bericht(conn, date(2027, 2, 3))

def test_offener_trade_sperrt_den_bericht():
    conn = buch.connect()
    periode_starten(conn, date(2027, 1, 6))
    buch.entscheidung_speichern(conn, sichtung(), T0, None)
    with pytest.raises(Gesperrt):
        bericht(conn, date(2027, 2, 4))

def test_erstes_offen_verlaengert_einmal_und_zeigt_keine_ertraege():
    conn = buch.connect()
    periode_starten(conn, date(2027, 1, 6))
    text = bericht(conn, date(2027, 2, 4))
    assert "OFFEN" in text and "%" not in text
    assert periode(conn) == Periode(date(2027, 1, 6), handelstag_nach(date(2027, 2, 4), 20), True)
    with pytest.raises(Gesperrt):
        bericht(conn, date(2027, 2, 5))
```

- [ ] **Schritt 2:** Test ausführen, erwartet: Fehler beim Import.
- [ ] **Schritt 3:** `urteil.py` schreiben.
- [ ] **Schritt 4:** Tests grün.
- [ ] **Schritt 5:** Commit `Daytrader: Periode, Sperre und Urteil`.

---

### Task 5: Befehle und Tagesbetrieb im Schattenmodus

**Dateien:**
- Neu: `src/finance_ai/daytrader/__main__.py`, `scripts/daytrader-day.ps1`, `scripts/register-daytrader-task.ps1`
- Test: `tests/test_daytrader_befehle.py`, `tests/test_daytrader_day_script.py`

**Schnittstellen:**
- Nutzt: Aufgaben 1 bis 4.
- Liefert: `main(argv: list[str] | None = None, *, clock: Callable[[], datetime] = …) -> None` mit
  - `lauf [--modus schatten|paper] [--bis HH:MM] [--probe] [--db PFAD] [--latenz-db PFAD]`. Standard: `schatten`, `data/daytrader.sqlite`, `data/latency.sqlite`. Ohne `--probe` startet `lauf` beim ersten Aufruf die Periode; vor dem 06.01.2027 endet es dann mit Exitcode 2 und dem Hinweis auf `--probe`. Mit `--probe` wird keine Periode angelegt, und beide Pfade müssen ausdrücklich angegeben sein. `--modus paper` endet bis Aufgabe 9 mit Exitcode 2.
  - `bewerten [--tag JJJJ-MM-TT] [--db PFAD]`, Standard: heute in New York.
  - `status [--db PFAD]`: Modus, Periode mit Enddatum, gelaufene Tage, Zahl der Entscheidungen je Grund, Zahl der Schattentrades je Stand, Störungen, Sperren. Bis zum Enddatum kein Ertrag, kein Kurs, kein Gewinn oder Verlust.
  - `urteil [--db PFAD]`: Ausgabe von `bericht`; bei `Gesperrt` Exitcode 2 mit dem Grund.
- `scripts/daytrader-day.ps1` mit denselben Parametern wie `scripts/latency-day.ps1` (`-Until`, `-NoWait`, `-Db`, `-Python`, `-LogDir`, `-RetrySeconds`) und zusätzlich `-Modus` (Standard `schatten`): wartet auf 09:25 ET, startet `lauf --bis 16:05` nach jedem Abbruch neu, danach ab 16:12 ET `bewerten`, danach `status` ins Protokoll `data\logs\daytrader-JJJJ-MM-TT.log`. Lehnt `lauf` ab (Code 2), folgen `bewerten` und `status` sofort. Exitcode 1, wenn `lauf` nicht bis zum Ende lief.
- `scripts/register-daytrader-task.ps1`: Aufgabe `finance-AI Daytrader`, Montag bis Freitag 14:00 Ortszeit und bei der Anmeldung, wie `register-latency-task.ps1`, aber ohne höchste Rechte (das Skript stellt keine Uhr).

- [ ] **Schritt 1: Tests schreiben, die scheitern** (`balken` aus Aufgabe 3 zieht dafür nach `tests/daytrader_welt.py` um)

```python
# tests/test_daytrader_befehle.py
def test_status_zeigt_zahlen_aber_keine_ertraege(tmp_path, capsys):
    db = tmp_path / "d.sqlite"
    conn = buch.connect(db)
    periode_starten(conn, date(2027, 1, 6))
    buch.entscheidung_speichern(conn, sichtung(), T0, None)
    bewerten(conn, date(2027, 1, 6), lambda *_: [balken(1, "10.00", "10.00"), balken(30, "10", "10.30")])
    main(["status", "--db", str(db)], clock=lambda: T0)
    text = capsys.readouterr().out
    assert "2027-02-03" in text and "bewertet: 1" in text
    assert "%" not in text and "0.02" not in text and "10.30" not in text

def test_urteil_vor_dem_enddatum_bricht_ab(tmp_path):
    db = tmp_path / "d.sqlite"
    periode_starten(buch.connect(db), date(2027, 1, 6))
    with pytest.raises(SystemExit) as ende:
        main(["urteil", "--db", str(db)], clock=lambda: T0)
    assert ende.value.code == 2

def test_gewerteter_lauf_startet_nicht_vor_dem_6_januar(tmp_path):
    with pytest.raises(SystemExit) as ende:
        main(["lauf", "--db", str(tmp_path / "d.sqlite"), "--latenz-db", str(tmp_path / "l.sqlite")],
             clock=lambda: datetime(2027, 1, 5, 15, 0, tzinfo=UTC))
    assert ende.value.code == 2

def test_probelauf_braucht_beide_pfade():
    with pytest.raises(SystemExit) as ende:
        main(["lauf", "--probe"], clock=lambda: T0)
    assert ende.value.code == 2

def test_probelauf_legt_keine_periode_an(tmp_path):
    db = tmp_path / "d.sqlite"
    main(["lauf", "--probe", "--bis", "10:00", "--db", str(db),
          "--latenz-db", str(tmp_path / "l.sqlite")], clock=lambda: T0 + timedelta(minutes=1))
    assert periode(buch.connect(db)) is None
```

`tests/test_daytrader_day_script.py` folgt `tests/test_latency_day_script.py` (Ersatz-Python als `.cmd`, `windows_only`): Das Protokoll enthält `lauf`, `bewerten` und `status` in dieser Reihenfolge; scheitert `lauf` bis `-Until`, ist der Exitcode 1 und `bewerten` läuft trotzdem.

- [ ] **Schritt 2:** Tests ausführen, erwartet: Fehler beim Import bzw. fehlendes Skript.
- [ ] **Schritt 3:** `__main__.py` und beide Skripte schreiben.
- [ ] **Schritt 4:** Tests grün, dann die ganze Suite: `.venv\Scripts\python -m pytest`.
- [ ] **Schritt 5:** Commit `Daytrader: Befehle und Tagesskript`.
- [ ] **Schritt 6:** Probelauf im Schattenmodus gegen eine Kopie von `data/latency.sqlite` (kopieren, nicht verschieben), Ausgabe von `status` prüfen. PR 1 (Aufgaben 1 bis 5) öffnen, `/code-review`, auf das Ja des Kontoinhabers warten.

---

### Task 6: Stornieren in der Broker-Schicht

**Dateien:**
- Ändern: `src/finance_ai/broker/api.py`, `src/finance_ai/broker/fake.py`, `src/finance_ai/broker/__init__.py` (Export)
- Test: `tests/test_broker_fake.py`

**Schnittstellen:**
- Liefert in `api.py`:

```python
@runtime_checkable
class KuendbarerBroker(Broker, Protocol):
    def cancel_order(self, client_order_id: str) -> BrokerOrder | None:
        """Storniert den offenen Rest. Gibt den Stand danach zurück.

        Der Stand kann noch offen sein, wenn der Broker die Stornierung erst
        annimmt. Eine abgeschlossene Order bleibt, wie sie ist. None: Der
        Broker kennt die ID nicht.
        """
```

- `FakeBroker.cancel_order(client_order_id: str) -> BrokerOrder | None` und die Störung `FakeBroker.hold_next() -> None`: Die nächste Order wird angenommen und bleibt `OPEN` ohne Ausführung, bis `fill_rest` oder `cancel_order` kommt.

- [ ] **Schritt 1: Tests schreiben, die scheitern**

```python
def test_storno_beendet_teilausfuehrung_und_behaelt_die_stuecke():
    broker = FakeBroker(D("1000"), {"ABC": D("10")})
    broker.fill_next_partially(D("4"))
    broker.place_order("a", "ABC", Side.BUY, D("10"))
    stand = broker.cancel_order("a")
    assert (stand.status, stand.filled_quantity) == (OrderStatus.CANCELLED, D("4"))
    assert broker.positions() == {"ABC": D("4")}

def test_storno_einer_offenen_order_ohne_ausfuehrung():
    broker = FakeBroker(D("1000"), {"ABC": D("10")})
    broker.hold_next()
    assert broker.place_order("a", "ABC", Side.BUY, D("10")).status is OrderStatus.OPEN
    assert broker.cancel_order("a").status is OrderStatus.CANCELLED
    assert broker.positions() == {} and broker.cash() == D("1000")

def test_storno_aendert_abgeschlossene_order_nicht():
    broker = FakeBroker(D("1000"), {"ABC": D("10")})
    broker.place_order("a", "ABC", Side.BUY, D("10"))
    assert broker.cancel_order("a").status is OrderStatus.FILLED

def test_storno_unbekannter_id():
    assert FakeBroker(D("1"), {}).cancel_order("x") is None

def test_fake_erfuellt_das_neue_protokoll():
    assert isinstance(FakeBroker(D("1"), {}), KuendbarerBroker)
```

- [ ] **Schritt 2:** `.venv\Scripts\python -m pytest tests/test_broker_fake.py -q`, erwartet: `ImportError` für `KuendbarerBroker`.
- [ ] **Schritt 3:** umsetzen. `Broker` selbst bleibt unverändert.
- [ ] **Schritt 4:** `.venv\Scripts\python -m pytest tests/test_broker_fake.py tests/test_broker_journal.py tests/test_broker_ibkr.py tests/test_pilot_schritt.py -q`, alles grün.
- [ ] **Schritt 5:** Commit `Broker: Stornieren als eigenes Protokoll, FakeBroker kann es`.

---

### Task 7: AlpacaBroker

**Dateien:**
- Neu: `src/finance_ai/broker/alpaca.py`, `tests/test_broker_alpaca.py`, `tests/fixtures/alpaca/*.json`
- Ändern: `src/finance_ai/config.py`, `.env.example`, `docs/BROKER.md` (Abschnitt „Alpaca Paper“)

**Schnittstellen:**
- Nutzt: `broker.api` (alle Fehlerklassen, `BrokerOrder`, `OrderStatus`, `FREMD`, `KuendbarerBroker`), `boersenzeiten.boerse_offen`.
- Liefert in `config.py`: `AlpacaZugang(key: str = field(repr=False), secret: str = field(repr=False))` und `alpaca_zugang() -> AlpacaZugang`. Liest `ALPACA_API_KEY` und `ALPACA_SECRET_KEY`; fehlt eine, `MissingSetting` mit dem Namen der Variablen und ohne Wert.
- Liefert in `alpaca.py`:
  - `PAPER_URL = "https://paper-api.alpaca.markets"`, `DATEN_URL = "https://data.alpaca.markets"`
  - `Kurs(preis: Decimal, zeit: datetime)`
  - `Antwort(status: int, body: object)`; `Transport = Callable[[str, str, dict | None], Antwort]` (Methode, URL, JSON-Körper)
  - `Unerreichbar(Exception)`: Die Anfrage ging nachweislich nicht hinaus (Name nicht auflösbar, Verbindung abgelehnt).
  - `AlpacaBroker(zugang: AlpacaZugang, *, transport: Transport | None = None, clock: Callable[[], datetime] = …)` mit `account_value`, `cash`, `positions`, `place_order`, `order_status`, `cancel_order` und `letzter_kurs(ticker: str) -> Kurs | None`.

Vor dem Bauen die Felder gegen die Doku prüfen (Stand 27.12.2026 gelesen: `docs.alpaca.markets/us/reference/getorderbyclientorderid`, `…/stocklatesttrades-1`, `…/docs/market-data-faq`) und für jeden Endpunkt eine Beispielantwort aus der Doku als Fixture ablegen, ohne Kontonummer und ohne Schlüssel.

| Methode | Anfrage | Antwort |
|---|---|---|
| `account_value`, `cash` | `GET {PAPER_URL}/v2/account` | `equity`, `cash` |
| `positions` | `GET {PAPER_URL}/v2/positions` | je Eintrag `symbol`, `qty`, `asset_class`; alles außer `us_equity` unter `FREMD + symbol` |
| `place_order` | `POST {PAPER_URL}/v2/orders` mit `symbol`, `qty`, `side`, `type: "market"`, `time_in_force: "day"`, `client_order_id` | 200: Order; 403 und 422: `REJECTED` mit `message` als Grund |
| `order_status` | `GET {PAPER_URL}/v2/orders:by_client_order_id?client_order_id=…` | 404: `None` |
| `cancel_order` | erst `order_status` für die Alpaca-ID, dann `DELETE {PAPER_URL}/v2/orders/{id}` | 204 und 422: danach Stand neu lesen; 404: `None` |
| `letzter_kurs` | `GET {DATEN_URL}/v2/stocks/{symbol}/trades/latest?feed=iex` | `trade.p`, `trade.t`; 404 oder kein `trade`: `None` |

Kopfzeilen: `APCA-API-KEY-ID`, `APCA-API-SECRET-KEY`. Zeitlimit je Anfrage 5 s. Zeitstempel kommen mit neun Nachkommastellen und werden vor `datetime.fromisoformat` auf Mikrosekunden gekürzt. Reihenfolge der Anfragen beim Kauf: Kurs, Konto, `POST`; beim Verkauf: Positionen, `POST`.

Status: `filled` wird `FILLED`; `partially_filled` wird `PARTIALLY_FILLED`; `canceled`, `expired`, `replaced` werden `CANCELLED`; `rejected` wird `REJECTED`; `new`, `accepted`, `pending_new`, `accepted_for_bidding`, `pending_cancel`, `pending_replace`, `done_for_day`, `stopped`, `suspended`, `calculated`, `held` werden `OPEN`, mit `filled_qty > 0` aber `PARTIALLY_FILLED`. Ein unbekannter Status wirft `BrokerError`. `filled_qty` und `filled_avg_price` kommen als Text und werden `Decimal`.

Vor dem Senden prüft `place_order` selbst und lehnt mit `REJECTED` ab, ohne zu senden: Ticker passt nicht auf `[A-Z]{1,6}(\.[A-Z]{1,2})?`; Stückzahl nicht ganz; Verkauf über den Bestand (kein Leerverkauf); Kauf ohne Kurs oder mit `qty × letzter_kurs > cash` (kein Kredit, das Paper-Konto hätte sonst Margin). Ist die Börse laut `boerse_offen(clock())` zu, wirft es `NotSent`.

Fehler: `Unerreichbar` und 429 beim Senden werden `NotSent`. Zeitüberschreitung, 5xx und unlesbares JSON nach `POST` werden `OutcomeUnknown`. Bei allen anderen Aufrufen werden sie `BrokerError`. Der Text eines Fehlers enthält Status und `message`, nie Kopfzeilen.

- [ ] **Schritt 1: Tests schreiben, die scheitern** (Schein-Transport, kein Netz)

```python
class Leitung:
    """Schein-Transport: gibt vorbereitete Antworten und merkt sich die Anfragen."""
    def __init__(self, *antworten): self.antworten, self.anfragen = list(antworten), []
    def __call__(self, methode, url, body=None):
        self.anfragen.append((methode, url, body))
        antwort = self.antworten.pop(0)
        if isinstance(antwort, Exception):
            raise antwort
        return antwort

ZUGANG = AlpacaZugang("test-key", "test-secret")
KONTO = Antwort(200, {"equity": "5000", "cash": "5000"})
KURS = Antwort(200, {"symbol": "ABC", "trade": {"p": 20.0, "t": "2027-01-06T14:59:58.100000000Z"}})  # Alpaca liefert Nanosekunden
def order(status, filled="0", preis=None):
    return Antwort(200, {"id": "o-1", "client_order_id": "c1", "symbol": "ABC", "side": "buy",
                         "qty": "25", "status": status, "filled_qty": filled, "filled_avg_price": preis})
def broker(*antworten):
    leitung = Leitung(*antworten)
    return AlpacaBroker(ZUGANG, transport=leitung, clock=lambda: T0), leitung

def test_kauf_geht_als_tagesgueltige_market_order_ans_paper_konto():
    b, leitung = broker(KURS, KONTO, order("accepted"))
    assert b.place_order("c1", "ABC", Side.BUY, D("25")).status is OrderStatus.OPEN
    methode, url, body = leitung.anfragen[-1]
    assert (methode, url) == ("POST", "https://paper-api.alpaca.markets/v2/orders")
    assert body == {"symbol": "ABC", "qty": "25", "side": "buy", "type": "market",
                    "time_in_force": "day", "client_order_id": "c1"}

def test_jede_handelsanfrage_geht_an_die_paper_adresse():
    b, leitung = broker(KONTO, Antwort(200, []), order("filled", "25", "20.1"), Antwort(404, {}))
    b.cash(); b.positions(); b.order_status("c1"); b.order_status("c2")
    assert all(url.startswith("https://paper-api.alpaca.markets/") for _, url, _ in leitung.anfragen)

@pytest.mark.parametrize("status, filled, erwartet", [
    ("filled", "25", OrderStatus.FILLED), ("partially_filled", "10", OrderStatus.PARTIALLY_FILLED),
    ("canceled", "10", OrderStatus.CANCELLED), ("expired", "0", OrderStatus.CANCELLED),
    ("rejected", "0", OrderStatus.REJECTED), ("new", "0", OrderStatus.OPEN),
    ("pending_cancel", "10", OrderStatus.PARTIALLY_FILLED), ("done_for_day", "0", OrderStatus.OPEN),
])
def test_status(status, filled, erwartet):
    b, _ = broker(order(status, filled, "20.1"))
    stand = b.order_status("c1")
    assert (stand.status, stand.filled_quantity) == (erwartet, D(filled))

def test_unbekannter_status_ist_ein_fehler():
    b, _ = broker(order("etwas_neues"))
    with pytest.raises(BrokerError):
        b.order_status("c1")

def test_unbekannte_id_ist_none():
    assert broker(Antwort(404, {"message": "order not found"}))[0].order_status("c9") is None

@pytest.mark.parametrize("ticker, stueck, antworten, grund", [
    ("AB C", "5", [], "Ticker"), ("ABC/../x", "5", [], "Ticker"),
    ("ABC", "2.5", [], "ganze"),
    ("ABC", "300", [KURS, KONTO], "Bargeld"),
    ("ABC", "5", [Antwort(404, {})], "Kurs"),
])
def test_ablehnung_vor_dem_senden(ticker, stueck, antworten, grund):
    b, leitung = broker(*antworten)
    stand = b.place_order("c1", ticker, Side.BUY, D(stueck))
    assert stand.status is OrderStatus.REJECTED and grund in stand.reason
    assert not any(methode == "POST" for methode, _, _ in leitung.anfragen)

def test_kein_leerverkauf():
    b, leitung = broker(Antwort(200, [{"symbol": "ABC", "qty": "3", "asset_class": "us_equity"}]))
    assert b.place_order("c1", "ABC", Side.SELL, D("5")).status is OrderStatus.REJECTED

def test_boerse_zu_ist_not_sent():
    b = AlpacaBroker(ZUGANG, transport=Leitung(), clock=lambda: T0 - timedelta(hours=3))
    with pytest.raises(NotSent):
        b.place_order("c1", "ABC", Side.BUY, D("5"))

@pytest.mark.parametrize("antwort, fehler", [
    (Unerreichbar("kein Netz"), NotSent), (Antwort(429, {"message": "rate limit"}), NotSent),
    (TimeoutError(), OutcomeUnknown), (Antwort(503, "<html>"), OutcomeUnknown),
])
def test_fehler_beim_senden(antwort, fehler):
    b, _ = broker(KURS, KONTO, antwort)
    with pytest.raises(fehler):
        b.place_order("c1", "ABC", Side.BUY, D("25"))

def test_ablehnung_von_alpaca_ist_rejected_kein_fehler():
    b, _ = broker(KURS, KONTO, Antwort(403, {"message": "insufficient buying power"}))
    stand = b.place_order("c1", "ABC", Side.BUY, D("25"))
    assert stand.status is OrderStatus.REJECTED and "buying power" in stand.reason

def test_storno_liest_danach_den_stand():
    b, leitung = broker(order("partially_filled", "10", "20"), Antwort(204, None), order("canceled", "10", "20"))
    assert b.cancel_order("c1").status is OrderStatus.CANCELLED
    assert leitung.anfragen[1][:2] == ("DELETE", "https://paper-api.alpaca.markets/v2/orders/o-1")

def test_letzter_kurs_mit_zeit():
    b, leitung = broker(KURS)
    assert b.letzter_kurs("ABC") == Kurs(D("20.0"), datetime(2027, 1, 6, 14, 59, 58, 100000, tzinfo=UTC))
    assert leitung.anfragen[0][1] == "https://data.alpaca.markets/v2/stocks/ABC/trades/latest?feed=iex"

def test_fremder_bestand_bekommt_das_kennzeichen():
    b, _ = broker(Antwort(200, [{"symbol": "BTCUSD", "qty": "0.5", "asset_class": "crypto"}]))
    assert b.positions() == {"FREMD:BTCUSD": D("0.5")}

def test_schluessel_stehen_in_keiner_ausgabe(monkeypatch):
    assert "test-secret" not in repr(ZUGANG) and "test-key" not in repr(ZUGANG)
    b, _ = broker(Antwort(401, {"message": "forbidden"}))
    with pytest.raises(BrokerError) as fehler:
        b.cash()
    assert "test-secret" not in str(fehler.value)
    monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
    monkeypatch.setenv("ALPACA_API_KEY", "abc123")
    with pytest.raises(MissingSetting) as fehlt:
        alpaca_zugang()
    assert "ALPACA_SECRET_KEY" in str(fehlt.value) and "abc123" not in str(fehlt.value)

def test_journal_sendet_ueber_alpaca_nur_einmal():
    b, leitung = broker(KURS, KONTO, TimeoutError(), order("filled", "25", "20.1"))
    journal = OrderJournal(storage.connect(), b, "daytrader-paper")
    auftrag = Order("daytrader", "ABC", Side.BUY, D("25"), T0, ("0001-27-000001",), "Daytrader", id="c1")
    assert journal.send(auftrag, T0).status is OrderStatus.PENDING
    assert journal.send(auftrag, T0).status is OrderStatus.FILLED
    assert sum(1 for methode, _, _ in leitung.anfragen if methode == "POST") == 1

@pytest.mark.network
def test_echtes_paper_konto_antwortet():
    b = AlpacaBroker(alpaca_zugang())
    assert b.account_value() > 0 and isinstance(b.positions(), dict)
```

- [ ] **Schritt 2:** `.venv\Scripts\python -m pytest tests/test_broker_alpaca.py -q`, erwartet: Fehler beim Import.
- [ ] **Schritt 3:** `config.py`, `alpaca.py` und den Standard-Transport mit `urllib.request` schreiben. Der Ticker wird geprüft und mit `urllib.parse.quote` in die URL gesetzt. `.env.example` bekommt zwei auskommentierte Zeilen ohne Wert.
- [ ] **Schritt 4:** Tests grün; `isinstance(AlpacaBroker(ZUGANG), KuendbarerBroker)` in einem Test bestätigt.
- [ ] **Schritt 5:** Commit `Broker: Alpaca-Adapter, nur Paper-Konto`.

---

### Task 8: Paper-Käufe und Verlustgrenzen

**Dateien:**
- Neu: `src/finance_ai/daytrader/paper.py`
- Ändern: `src/finance_ai/daytrader/buch.py` (zwei Tabellen)
- Test: `tests/test_daytrader_paper.py`

**Schnittstellen:**
- Nutzt: `OrderJournal(conn, broker, account)`, `journal.send(order, now)`, `journal.sync(now)`, `journal.get(id)`, `KuendbarerBroker`, `core.models.Order`, `buch`, `regeln`.
- Liefert:
  - `KONTO = "daytrader-paper"`, `KAUF_WARTEN = timedelta(seconds=20)`
  - `Kursquelle(Protocol)`: `letzter_kurs(ticker: str) -> Kurs | None`
  - `stueckzahl(preis: Decimal) -> int`: `JE_KAUF // preis`, 0 bei `preis > JE_KAUF` oder `preis <= 0`.
  - `Papertrade(accession, ticker, kauf_id: str | None, stueck: Decimal, kosten: Decimal, gekauft_at: datetime | None, erloes: Decimal | None, verkauft_at: datetime | None, ohne_order: str | None, preis_alter_s: float | None, preis_dauer_s: float | None)`
  - `papertrades(conn, tag: date | None = None) -> list[Papertrade]`
  - `verlust(conn, *, tag: date | None = None, seit: datetime | None = None) -> Decimal`: Summe aus Kosten minus Erlös der abgeschlossenen Trades, mindestens 0.
  - `PaperHandel(conn, broker: KuendbarerBroker, kurse: Kursquelle)` mit `kaufen(s: Sighting, now: datetime) -> str | None` und `schritt(now: datetime) -> None`. `kaufen` gibt `None` zurück, wenn eine Order hinausging, sonst den Grund: `"angehalten"`, `"abgeschaltet"`, `"tagesverlust"`, `"kein_kurs"`, `"kurs_ueber_grenze"`, `"broker_nicht_erreichbar"`, `"abgelehnt: …"`. Der Grund steht danach in `ohne_order`; ein Kauf, der später ohne Ausführung endet, bekommt dort `"nicht ausgeführt"`. Steht die Accession schon in `dt_paper`, sendet `kaufen` nichts und gibt den gespeicherten Grund zurück.

Tabellen: `dt_paper(accession PK, ticker, tag, kauf_id, stueck, kosten, gekauft_at, erloes, verkauft_at, ohne_order, preis_alter_s, preis_dauer_s)`, `dt_verkaeufe(order_id PK, accession, gesendet_at)`.

Ablauf von `kaufen`: Sperren prüfen, dann Tagesverlust (`verlust(tag=heute) >= 100`) und Abschaltung (`verlust(seit=freigegeben_seit) >= 500`, dann `sperren("abschaltung", …)`). Kurs holen, Dauer und Alter merken. Order mit `Order(portfolio="daytrader", ticker=…, side=BUY, quantity=…, created_at=now, signal_ids=(accession,), rationale=f"Daytrader {accession}")` über `journal.send`. `NotSent` und `BrokerError` ergeben `"broker_nicht_erreichbar"` und die Störung `"Alpaca nicht erreichbar"`. Ein alter Kurs blockiert nicht; sein Alter wird gespeichert.

In `schritt` für Käufe: `journal.sync(now)`. Ist ein Kauf `FILLED`, werden `stueck`, `kosten = filled_quantity × avg_price` und `gekauft_at = now` eingetragen. Ist er 20 s nach dem Senden nicht abgeschlossen, `broker.cancel_order(kauf_id)` und danach noch einmal `journal.sync(now)`. Endet er `CANCELLED` mit Ausführung, läuft der Trade mit den ausgeführten Stück weiter; ohne Ausführung, `REJECTED` oder `LOST` gibt es keinen Paper-Trade (`ohne_order` mit dem Grund). Die Verluste rechnen nur aus diesen Ausführungen, nie aus dem Kontowert.

- [ ] **Schritt 1: Tests schreiben, die scheitern**

```python
class Kurse:
    def __init__(self, broker): self.broker = broker
    def letzter_kurs(self, ticker):
        preis = self.broker.prices.get(ticker)
        return None if preis is None else Kurs(preis, T0)

def welt(preise=None, cash="5000"):
    conn = buch.connect()
    broker = FakeBroker(D(cash), preise or {"ABC": D("20")})
    return conn, broker, PaperHandel(conn, broker, Kurse(broker))

@pytest.mark.parametrize("preis, stueck", [("20", 25), ("33.33", 15), ("500", 1), ("500.01", 0), ("0", 0)])
def test_stueckzahl(preis, stueck):
    assert stueckzahl(D(preis)) == stueck

def test_kauf_fuer_hoechstens_500_dollar():
    conn, broker, handel = welt()
    assert handel.kaufen(sichtung(), T0) is None
    handel.schritt(T0 + timedelta(seconds=1))
    trade = papertrades(conn)[0]
    assert (trade.stueck, trade.kosten, trade.gekauft_at) == (D("25"), D("500"), T0 + timedelta(seconds=1))

@pytest.mark.parametrize("preise, grund", [({}, "kein_kurs"), ({"ABC": D("501")}, "kurs_ueber_grenze")])
def test_kein_kauf_ohne_brauchbaren_kurs(preise, grund):
    conn, broker, handel = welt(preise or {"XYZ": D("1")})
    assert handel.kaufen(sichtung(), T0) == grund
    assert broker.received == [] and papertrades(conn)[0].ohne_order == grund

def test_abgelehnter_kauf_ergibt_keinen_trade():
    conn, broker, handel = welt()
    broker.reject_next("gesperrt")
    assert handel.kaufen(sichtung(), T0).startswith("abgelehnt")

def test_teilausfuehrung_wird_nach_20_sekunden_storniert():
    conn, broker, handel = welt()
    broker.fill_next_partially(D("10"))
    handel.kaufen(sichtung(), T0)
    handel.schritt(T0 + timedelta(seconds=19))
    assert papertrades(conn)[0].gekauft_at is None
    handel.schritt(T0 + timedelta(seconds=20))
    trade = papertrades(conn)[0]
    assert (trade.stueck, trade.kosten) == (D("10"), D("200"))
    assert broker.positions() == {"ABC": D("10")}

def test_kauf_ohne_ausfuehrung_ergibt_keinen_trade():
    conn, broker, handel = welt()
    broker.hold_next()
    handel.kaufen(sichtung(), T0)
    handel.schritt(T0 + timedelta(seconds=20))
    assert papertrades(conn)[0].ohne_order == "nicht ausgeführt" and broker.positions() == {}

def test_broker_nicht_erreichbar_ist_eine_stoerung():
    conn, broker, handel = welt()
    buch.tag_merken(conn, date(2027, 1, 6), "paper")
    broker.refuse_next("keine Verbindung")
    assert handel.kaufen(sichtung(), T0) == "broker_nicht_erreichbar"
    assert buch.tage(conn)[0].stoerungen == ("Alpaca nicht erreichbar",)

def verlusttrade(conn, nummer, tag_zeit, kosten, erloes):
    """Legt einen abgeschlossenen Papertrade direkt in dt_paper an."""

def test_tagesverlust_sperrt_kaeufe_nur_an_dem_tag():
    conn, broker, handel = welt()
    verlusttrade(conn, 1, T0, "500", "400")
    assert handel.kaufen(sichtung(), T0 + timedelta(minutes=1)) == "tagesverlust"
    morgen = T0 + timedelta(days=1)
    assert handel.kaufen(sichtung(accession="0001-27-000009", seen_at=morgen), morgen) is None

def test_99_dollar_verlust_sperrt_noch_nicht():
    conn, broker, handel = welt()
    verlusttrade(conn, 1, T0, "500", "401")
    assert handel.kaufen(sichtung(), T0 + timedelta(minutes=1)) is None

def test_abschaltung_bei_500_dollar_bis_zur_freigabe():
    conn, broker, handel = welt()
    for i in range(5):
        verlusttrade(conn, i, T0 - timedelta(days=i + 1), "500", "400")
    assert handel.kaufen(sichtung(), T0) == "abgeschaltet"
    assert buch.sperre(conn, "abschaltung") is not None
    buch.freigeben(conn, T0 + timedelta(minutes=1))
    assert handel.kaufen(sichtung(accession="0001-27-000009"), T0 + timedelta(minutes=2)) is None

def test_gewinne_gleichen_verluste_aus():
    conn, _, _ = welt()
    verlusttrade(conn, 1, T0, "500", "400"); verlusttrade(conn, 2, T0, "500", "560")
    assert verlust(conn, tag=date(2027, 1, 6)) == D("40")
```

- [ ] **Schritt 2:** Test ausführen, erwartet: Fehler beim Import.
- [ ] **Schritt 3:** `paper.py` schreiben; `verlusttrade` in der Testdatei ausschreiben.
- [ ] **Schritt 4:** Tests grün.
- [ ] **Schritt 5:** Commit `Daytrader: Paper-Käufe und Verlustgrenzen`.

---

### Task 9: Paper-Verkäufe, Störungen und Befehle

**Dateien:**
- Ändern: `src/finance_ai/daytrader/paper.py`, `src/finance_ai/daytrader/__main__.py`, `docs/BROKER.md`
- Test: `tests/test_daytrader_paper.py`, `tests/test_daytrader_befehle.py`

**Schnittstellen:**
- Nutzt: Aufgabe 8; `broker.abgleich.reconcile_journal(journal, now)`, `journal.running()`, `journal.close_forgotten(now)`, `boersenzeiten.sitzung`, `boerse_offen`.
- Liefert:
  - `VERKAUF_WARTEN = timedelta(seconds=60)`, `VERKAUF_NEU = timedelta(minutes=1)`
  - `PaperHandel.schritt(now)` vollständig (Reihenfolge unten).
  - `PaperHandel.notverkauf(ticker: str, now: datetime) -> str`: storniert offene Orders des Tickers, verkauft den Bestand laut `broker.positions()` mit neuer ID, auch bei gesetzter Sperre. Die Sperre bleibt.
  - Befehle `notverkauf --ticker ABC --bestaetigen` und `freigeben --bestaetigen` (ohne `--bestaetigen`: Ausgabe, was geschähe, Exitcode 2). `lauf --modus paper` baut `AlpacaBroker(alpaca_zugang())` als Broker und Kursquelle.

Reihenfolge in `schritt(now)`; ein `BrokerError` an irgendeiner Stelle beendet den Schritt, trägt die Störung `"Alpaca nicht erreichbar"` ein und wirft nicht weiter:

1. `journal.sync(now)`; Käufe abschließen (Aufgabe 8).
2. Abgleich wie `pilot/schritt._abgleichen`: `reconcile_journal`, bei Unterschieden einmal wiederholen, `close_forgotten`. Ein Unterschied bei einem Ticker ohne laufende Order setzt `sperren("halt", …)`.
3. Hat ein Verkauf den Stand `PENDING` (Ausgang unbekannt): nichts senden, `sperren("halt", "Notverkauf prüfen: <Ticker>")`.
4. Verkäufe abschließen: `FILLED` trägt `erloes` und `verkauft_at` ein. Teilverkäufe summieren sich.
5. Ist ein Verkauf 60 s nach dem Senden offen: `cancel_order`, danach noch einmal `journal.sync(now)`. Erst wenn er abgeschlossen ist, darf der Rest neu hinaus.
6. Fällige Verkäufe senden, wenn `boerse_offen(now)`: Position mit `gekauft_at + 30 min <= now` und ohne laufenden Verkauf. Nach `REJECTED`, `CANCELLED` oder `NotSent` frühestens 1 min nach dem Senden der gescheiterten Order, immer mit neuer Order-ID und nur für den Rest.
7. Räumen ab `Schluss − 10 min`: alle offenen Käufe und Verkäufe stornieren, jede Position sofort verkaufen; die Wartezeit aus Schritt 6 gilt dann nicht.
8. Position von einem früheren Tag: sofort verkaufen, sobald die Börse offen ist, Störung `"Bestand über Nacht"`.

Verkäufe laufen auch bei Tagesverlust, Abschaltung und Halt weiter, außer für den Ticker aus Schritt 3.

- [ ] **Schritt 1: Tests schreiben, die scheitern**

```python
def gekauft(preise=None):
    conn, broker, handel = welt(preise)
    buch.tag_merken(conn, date(2027, 1, 6), "paper")
    handel.kaufen(sichtung(), T0)
    handel.schritt(T0)
    return conn, broker, handel

def test_verkauf_nach_30_minuten():
    conn, broker, handel = gekauft()
    handel.schritt(T0 + timedelta(minutes=29, seconds=59))
    assert broker.positions() == {"ABC": D("25")}
    broker.prices["ABC"] = D("21")
    handel.schritt(T0 + timedelta(minutes=30))
    handel.schritt(T0 + timedelta(minutes=30, seconds=1))
    trade = papertrades(conn)[0]
    assert broker.positions() == {} and trade.erloes == D("525")

def test_abgelehnter_verkauf_geht_nach_einer_minute_mit_neuer_id_hinaus():
    conn, broker, handel = gekauft()
    broker.reject_next("gestört")
    handel.schritt(T0 + timedelta(minutes=30))
    handel.schritt(T0 + timedelta(minutes=30, seconds=59))
    assert broker.positions() == {"ABC": D("25")}
    handel.schritt(T0 + timedelta(minutes=31))
    assert broker.positions() == {}
    assert len(set(broker.received)) == 3  # Kauf und zwei Verkäufe

def test_haengender_verkauf_wird_storniert_und_der_rest_neu_gesendet():
    conn, broker, handel = gekauft()
    broker.fill_next_partially(D("10"))
    handel.schritt(T0 + timedelta(minutes=30))
    handel.schritt(T0 + timedelta(minutes=31))        # 60 s offen: Storno
    handel.schritt(T0 + timedelta(minutes=32))        # Rest neu
    handel.schritt(T0 + timedelta(minutes=32, seconds=1))
    assert broker.positions() == {} and papertrades(conn)[0].erloes == D("500")

def test_unbekannter_ausgang_haelt_an_und_sendet_nichts_mehr():
    conn, broker, handel = gekauft()
    broker.drop_next()
    handel.schritt(T0 + timedelta(minutes=30))
    handel.schritt(T0 + timedelta(minutes=32))
    assert "Notverkauf prüfen" in buch.sperre(conn, "halt")
    assert len(broker.received) == 1
    assert handel.kaufen(sichtung(accession="0001-27-000009", ticker="XYZ"), T0) == "angehalten"

def test_raeumen_zehn_minuten_vor_schluss():
    conn, broker, handel = gekauft()
    broker.reject_next("gestört")
    handel.schritt(T0 + timedelta(hours=5, minutes=49, seconds=30))   # 15:49:30 ET
    handel.schritt(T0 + timedelta(hours=5, minutes=50))               # 15:50 ET, keine Minute Wartezeit
    assert broker.positions() == {}

def test_neustart_verkauft_ueberfaellige_position_sofort():
    conn, broker, _ = gekauft()
    neu = PaperHandel(conn, broker, Kurse(broker))
    neu.schritt(T0 + timedelta(minutes=40))
    assert broker.positions() == {}

def test_neustart_kauft_nicht_noch_einmal():
    conn, broker, _ = gekauft()
    neu = PaperHandel(conn, broker, Kurse(broker))
    neu.kaufen(sichtung(), T0 + timedelta(seconds=5))
    assert broker.positions() == {"ABC": D("25")}

def test_bestand_ueber_nacht_wird_zur_eroeffnung_verkauft_und_gemeldet():
    conn, broker, handel = gekauft()
    morgen_offen = T0 + timedelta(days=1) - timedelta(minutes=25)     # 09:35 ET
    buch.tag_merken(conn, date(2027, 1, 7), "paper")
    handel.schritt(morgen_offen)
    assert broker.positions() == {}
    assert "Bestand über Nacht" in buch.tage(conn)[-1].stoerungen

def test_verkauf_laeuft_trotz_abschaltung():
    conn, broker, handel = gekauft()
    buch.sperren(conn, "abschaltung", "Verlust", T0)
    handel.schritt(T0 + timedelta(minutes=30))
    assert broker.positions() == {}

def test_fremder_bestand_haelt_an():
    conn, broker, handel = welt({"ABC": D("20"), "XYZ": D("5")})
    broker.place_order("fremd", "XYZ", Side.BUY, D("1"))
    handel.schritt(T0)
    assert buch.sperre(conn, "halt") is not None

def test_brokerfehler_im_schritt_ist_eine_stoerung_kein_absturz(monkeypatch):
    conn, broker, handel = gekauft()
    monkeypatch.setattr(broker, "positions", lambda: (_ for _ in ()).throw(BrokerError("503")))
    handel.schritt(T0 + timedelta(minutes=1))
    assert "Alpaca nicht erreichbar" in buch.tage(conn)[0].stoerungen

def test_notverkauf_verkauft_trotz_halt_und_laesst_ihn_stehen():
    conn, broker, handel = gekauft()
    buch.sperren(conn, "halt", "Notverkauf prüfen: ABC", T0)
    handel.notverkauf("ABC", T0 + timedelta(minutes=5))
    assert broker.positions() == {} and buch.sperre(conn, "halt") is not None
```

In `tests/test_daytrader_befehle.py`: `notverkauf --ticker ABC` und `freigeben` ohne `--bestaetigen` enden mit Exitcode 2 und ändern nichts; `status` zeigt im Paper-Modus Zahl der Orders, fehlende Orders je Grund und Sperren, aber keinen Erlös und keinen Verlustbetrag.

- [ ] **Schritt 2:** Tests ausführen, erwartet: die neuen Tests scheitern.
- [ ] **Schritt 3:** `schritt`, `notverkauf` und die Befehle schreiben. `docs/BROKER.md` um Betrieb, Sperren und `notverkauf`/`freigeben` ergänzen.
- [ ] **Schritt 4:** `.venv\Scripts\python -m pytest`, alles grün.
- [ ] **Schritt 5:** Commit `Daytrader: Paper-Verkäufe, Störungen, Notverkauf und Freigabe`. PR 2 (Aufgaben 6 bis 9) öffnen, `/code-review`, auf das Ja des Kontoinhabers warten.

---

### Task 10: Nachtrag, Probetag und Start

**Dateien:**
- Ändern: `docs/WEG-ZUM-ECHTEN-GELD.md` (§8), `docs/daytrader.html`, `README.md` (ein Absatz mit den Befehlen)

- [ ] **Schritt 1:** Nachtrag in §8: Stufe 3 (eigener Testlauf) ist auf Entscheidung des Kontoinhabers vom 27.12.2026 vor das Urteil der Stufe 0 gezogen, als Lauf auf einem Paper-Konto ohne echtes Geld. WEITER erlaubt nur, über Stufe 1, Stufe 2 und ein echtes Budget zu entscheiden. In `docs/daytrader.html` die Zeilen „Eigener Testlauf und Backtest“ und „Kaufen und verkaufen“ der Tabelle „Funktionen“ auf den neuen Stand setzen; die Zeilen „Schnellere Quellen, Server in den USA“ und „Nachrichten und Social Media lesen“ bleiben offen und nennen ihre Bedingung. Commit, PR 3, `/code-review`, Ja des Kontoinhabers.
- [ ] **Schritt 2 (Kontoinhaber):** Bei Alpaca ein „Paper Only Account“ mit 5.000 USD Startguthaben anlegen, die beiden Schlüssel selbst in `.env` im Worktree und im Hauptordner eintragen. Nicht in den Chat schreiben.
- [ ] **Schritt 3:** `.venv\Scripts\python -m pytest -m network tests/test_broker_alpaca.py` im Worktree: Das Konto antwortet.
- [ ] **Schritt 4:** Probetag, der nicht zählt: `python -m finance_ai.daytrader lauf --modus paper --probe --db <Kopie> --latenz-db <Kopie>` während der Handelszeit, danach `bewerten` und `status`. Prüfen: Orders im Journal, Bestand am Ende leer, keine Sperre. Der Kontoinhaber schaut dabei nicht auf Gewinn und Verlust im Alpaca-Dashboard der gewerteten Periode; am Probetag ist es unschädlich.
- [ ] **Schritt 5 (nach dem endgültigen Urteil, frühestens 06.01.2027):** Nach dem Ende der Latenz-Messung den Hauptordner auf `main` stellen (die nicht eingecheckten Kopien von Entwurf und Plan dort vorher löschen), `scripts\register-daytrader-task.ps1 -Modus paper` vom Kontoinhaber ausführen lassen. Der erste Lauf ohne `--probe` startet die Periode und speichert das Enddatum.
