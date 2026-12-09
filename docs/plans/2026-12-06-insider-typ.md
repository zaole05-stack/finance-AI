# Insider-Typ (Routine oder opportunistisch) – Implementierungsplan

> **Für ausführende Agenten:** PFLICHT-SKILL: superpowers:subagent-driven-development
> (empfohlen) oder superpowers:executing-plans, Aufgabe für Aufgabe. Schritte
> mit Checkbox (`- [ ]`).

Stand: 2026-12-06 · Bereich A (@zaole05-stack) · Nebenauswertung zur
Latenz-Messung (`docs/plans/2026-12-06-latenz-messung.md`).

**Ziel:** Jede Sichtung der Latenz-Messung danach einstufen, ob die meldenden
Insider „Routine“-Händler oder „opportunistische“ Händler sind. Danach die
Kursbewegung getrennt nach Typ berichten, mit einem vorab festgelegten
Nebenurteil für die opportunistischen Käufe.

**Warum:** Cohen, Malloy & Pomorski (*Journal of Finance* 67(3), 2012,
„Decoding Inside Information“, NBER w16454) finden die gesamte
Vorhersagekraft von Insider-Trades bei den opportunistischen Händlern. Eine
Long-Short-Strategie aus opportunistischen Käufen minus Verkäufen bringt
82 Basispunkte pro Monat (value-weight). Die Routine-Trades bringen etwa 0.
Opportunistische Käufe liegen im Folgemonat 90 Basispunkte über allen
Insider-Trades (t = 4,64), Routine-Käufe nur 14 (t = 0,81). Für uns ist das
ein größerer Hebel als weitere Millisekunden beim Abruf.

**Einschränkung, vorab:** Das Paper misst Monatsrenditen von 1986 bis 2007.
Ob der Unterschied auch in den 30 Minuten nach der Meldung auftritt, belegt
es nicht. Genau das prüft diese Nebenauswertung. Und nur etwa ein Drittel
aller Trades hat die nötigen drei Jahre Vorgeschichte (Tabelle I des Papers).
In 4–8 Wochen Messung kommen deshalb voraussichtlich weniger als 30
opportunistische Käufe zusammen. Das Nebenurteil lautet dann „offen“. Dieser
Plan liefert vor allem die Einstufung und eine Beschreibung, keinen Beweis.

**Architektur:** Die Vorgeschichte aller Insider kommt aus den
Quartalsdatensätzen der SEC („Insider Transactions Data Sets“, Formulare 3/4/5
seit 2006, tab-getrennt, UTF-8). Sie wird einmal geladen und in
`data/latency.sqlite` gespeichert. Die Eigentümer jeder Sichtung (CIK des
Insiders und des Emittenten) werden nach Börsenschluss aus der `.txt` der
Meldung nachgeladen. Der Poller bleibt unverändert, die Messung wird nicht
langsamer. Die Einstufung läuft im Bericht als lokale Abfrage.

**Technik:** Python 3.12, `zipfile`, `csv`, `xml.etree`, sqlite3, pytest.

**Spec:** Dieser Plan, Abschnitte „Regel“ und „Vorab festgelegtes
Nebenurteil“. Quellen:
- Paper: Abschnitt II, S. 11–12, und Fußnote 9.
- SEC-Datensätze: Seite https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets
  und Doku https://www.sec.gov/files/insider_transactions_readme.pdf.

## Regel (aus dem Paper, S. 11–12)

| Begriff | Festlegung |
|---|---|
| Trades | Nur Käufe und Verkäufe über die Börse: `TRANS_CODE` P oder S. Keine Optionsausübungen, keine privaten Geschäfte. Käufe und Verkäufe zählen gleich |
| Stichtag | Eingestuft wird zu Beginn jedes Kalenderjahrs Y. Es zählen nur Meldungen mit `FILING_DATE` vor dem 01.01.Y. So fließt nichts ein, was man am Stichtag noch nicht wissen konnte |
| Vorgeschichte | Mindestens ein Trade in jedem der Jahre Y−3, Y−2 und Y−1 (nach `TRANS_DATE`). Sonst gilt: **ohne Historie** |
| Routine | Es gibt einen Kalendermonat, in dem der Insider in allen drei Jahren Y−3, Y−2 und Y−1 gehandelt hat |
| Opportunistisch | Vorgeschichte vorhanden, aber kein solcher Monat |
| Einheit | Paar aus Insider (`RPTOWNERCIK`) und Emittent (`ISSUERCIK`). *Entscheidung, nicht aus dem Paper:* Ein fester Rhythmus hängt meist an Vergütung und Handelsfenstern der Firma. Wenn das falsch ist, stufen wir Insider mit mehreren Firmen zu oft als „ohne Historie“ ein; das senkt nur n |
| Daten fehlen | Ist nicht jedes Quartal von (Y−3)q1 bis (Y−1)q4 geladen, gilt **Daten fehlen**, nie „opportunistisch“. Für Sichtungen in 2027 heißt das: Bis die SEC 2026q4 veröffentlicht, bleiben sie uneingestuft |
| Sichtung | Zählen die Eigentümer der Meldung, die Officer oder Director sind (wie in `insider.signal_from_filing`). Ist einer opportunistisch, ist die Sichtung opportunistisch. Sonst gilt: Routine, wenn einer Routine ist; sonst „Daten fehlen“, wenn das bei einem zutrifft; sonst „ohne Historie“ |
| Jahr Y einer Sichtung | Kalenderjahr von `accepted_at` in America/New_York |

Das Paper findet für Rückblicke von 1 bis 5 Jahren ähnliche Ergebnisse
(Fußnote 9). Drei Jahre ist die Mitte und steht hier fest.

## Vorab festgelegtes Nebenurteil

Steht fest vor dem ersten Messtag (07.12.2026). Das Haupturteil der
Latenz-Messung bleibt unverändert und hat Vorrang.

| Begriff | Festlegung |
|---|---|
| Gruppe | Messgruppe der Latenz-Messung **und** Insider-Typ opportunistisch |
| Urteil | Dieselben Regeln wie das Haupturteil: `analysis.verdict` mit n ≥ 30, 90-%-Bootstrap über Handelstage, Kostenhürde 1,0 % |
| Lesart | „Weiter“ im Nebenurteil bei „Verworfen“ oder „Offen“ im Haupturteil ist kein Freibrief. Es ist eine Hypothese für eine eigene, neu vorab festgelegte Messung. Zwei Tests auf denselben Daten erhöhen die Chance auf einen Zufallstreffer |
| Beschrieben, nicht geurteilt | Routine, ohne Historie, Daten fehlen, ohne Eigentümer-Abfrage: jeweils Anzahl und Kursbewegung |

## Globale Vorgaben

- Alle Vorgaben aus `docs/plans/2026-12-06-latenz-messung.md`, Abschnitt
  „Globale Vorgaben“, gelten weiter: höchstens 10 Anfragen/s an die SEC,
  `SEC_USER_AGENT` nur aus `config.sec_user_agent()`, nie geloggt, SQL nur mit
  Parametern, Zeiten in UTC, keine Änderung an Dateien von Bereich B.
- `form4.Owner` hat kein Feld für die CIK. Sie wird in `latency/owners.py` selbst
  aus dem XML gelesen (`reportingOwner/reportingOwnerId/rptOwnerCik`),
  `form4.py` bleibt unverändert. Bietet Bereich B später ein Feld an,
  wird umgestellt.
- CIKs immer normalisiert speichern: `str(int(cik))`. Das XML liefert führende
  Nullen (`0002087401`), die Datensätze möglicherweise nicht.
- Daten im Format `DD-MON-YYYY` mit einer eigenen Monatstabelle parsen, nicht
  mit `strptime("%b")`. Der Monatsname hängt sonst von der Systemsprache ab.
- Zip-Dateien werden nicht auf der Platte gespeichert, nur die gefilterten
  Zeilen in SQLite.
- Der Abruf der Eigentümer läuft mit höchstens 2 Anfragen/s
  (`min_interval=0.5`). Der Poller ist auf höchstens 7/s begrenzt
  (`MAX_POLL_RATE`, Korrektur nach dem Review: vorher erlaubte er 8/s, zusammen
  also genau 10/s ohne Reserve). Beide zusammen bleiben bei höchstens 9/s.
- Arbeitsbranch: `feat/latenz-messung`.

## Review-Schwerpunkte

1. **CIK mit und ohne führende Nullen:** Erwartet: Paare aus XML und Datensatz
   finden sich, `0000935596` und `935596` sind derselbe Insider (Aufgabe 1 und
   2, Test `test_cik_normalized`).
2. **Meldung mit `FILING_DATE` im Januar zu einem Trade vom Dezember:**
   Erwartet: Sie zählt nicht für die Einstufung zum 01.01., obwohl der Trade
   im Vorjahr liegt (Aufgabe 3, `test_late_filing_ignored`).
3. **Fehlendes Quartal:** Die SEC veröffentlicht mit Verzug, oder ein Download
   scheitert. Erwartet: „Daten fehlen“, nie „opportunistisch“ (Aufgabe 3,
   `test_missing_quarter`).
4. **Meldung mit mehreren Eigentümern**, etwa Fonds und Director: Erwartet:
   Nur Officer und Director zählen, die Kombinationsregel aus „Regel“ greift
   (Aufgabe 2 und 3).
5. **Neuester Ordner der SEC:** Die jüngsten Quartale liegen unter
   `/files/datastandardsinnovation/data/insider-transactions-data-sets/`, ältere
   unter `/files/structureddata/data/insider-transactions-data-sets/`.
   Erwartet: Bei 404 im ersten Ordner wird der zweite versucht, und eine
   klare Fehlermeldung nennt das Quartal, wenn beide fehlen (Aufgabe 1).

---

### Aufgabe 1: Vorgeschichte aus den SEC-Datensätzen

**Dateien:**
- Neu: `src/finance_ai/latency/insider_history.py`
- Ändern: `src/finance_ai/latency/sightings.py` (Schema), `src/finance_ai/latency/__main__.py`
- Test: `tests/test_insider_history.py`

**Schnittstellen:**
- Erzeugt: Tabellen `insider_trades(owner_cik TEXT, issuer_cik TEXT, trans_date TEXT, filing_date TEXT, code TEXT, PRIMARY KEY (owner_cik, issuer_cik, trans_date, filing_date, code))`
  und `history_quarters(quarter TEXT PRIMARY KEY)`. Daten als ISO-Datum `YYYY-MM-DD`.
- `@dataclass(frozen=True) HistoryTrade(owner_cik: str, issuer_cik: str, trans_date: date, filing_date: date, code: str)`
- `parse_form345(data: bytes) -> list[HistoryTrade]`
- `save_quarter(conn, quarter: str, trades: Iterable[HistoryTrade]) -> int`
- `quarter_urls(quarter: str) -> list[str]` (beide Ordner, neuester zuerst)
- `quarters(first: str, last: str) -> list[str]`, z. B. `quarters("2025q4", "2026q2") == ["2025q4", "2026q1", "2026q2"]`
- `download_quarter(quarter: str, user_agent: str, opener=urllib.request.urlopen) -> bytes`

Inhalt der Zip (laut SEC-Doku): `SUBMISSION.tsv` (Schlüssel
`ACCESSION_NUMBER`, Felder `FILING_DATE`, `DOCUMENT_TYPE`, `ISSUERCIK`),
`REPORTINGOWNER.tsv` (`ACCESSION_NUMBER`, `RPTOWNERCIK`) und
`NONDERIV_TRANS.tsv` (`ACCESSION_NUMBER`, `TRANS_DATE`, `TRANS_CODE`).
Gefiltert wird auf `DOCUMENT_TYPE` in {`4`, `4/A`} und `TRANS_CODE` in {`P`,
`S`}. Jeder Trade wird jedem Eigentümer der Meldung zugeordnet. Doppelte Zeilen
aus Änderungsmeldungen fallen über den Primärschlüssel weg; die Regel prüft
ohnehin nur, ob es in einem Monat einen Trade gab. Die Dateinamen in der Zip
vor dem ersten echten Lauf mit einem Download prüfen (Schritt 6).

- [ ] **Schritt 1: Fehlschlagende Tests schreiben.** In Tests eine kleine Zip
  im Speicher bauen (Helfer `make_zip(submission, owners, trans)` mit
  TSV-Zeilen):
  - `test_parse_keeps_p_and_s_only`: Codes P, S, M, A → nur P und S.
  - `test_parse_skips_form_3_and_5`: `DOCUMENT_TYPE` 3 und 5 fallen weg.
  - `test_parse_assigns_each_owner`: Meldung mit zwei Eigentümern → zwei Trades.
  - `test_parse_dates`: `"05-JAN-2025"` → `date(2025, 1, 5)`, für alle zwölf
    Monatskürzel.
  - `test_cik_normalized`: `"0000935596"` → `"935596"`.
  - `test_save_quarter_idempotent`: zweimal speichern → gleiche Zeilenzahl,
    `history_quarters` enthält das Quartal.
  - `test_quarters_range` und `test_quarter_urls` (beide Ordner, Dateiname
    `2024q1_form345.zip`).
  - `test_download_falls_back_on_404`: `opener`-Attrappe wirft für den ersten
    Ordner `HTTPError(404)` und liefert im zweiten Bytes. Der User-Agent steht
    im Header.
  - `test_download_names_quarter_when_missing`: beide 404 → `FileNotFoundError`,
    Text enthält das Quartal.
- [ ] **Schritt 2:** `.venv\Scripts\python -m pytest tests/test_insider_history.py -q`
  Erwartet: FAIL (Modul fehlt).
- [ ] **Schritt 3:** Umsetzen. Schema in `sightings._SCHEMA` ergänzen.
  CLI `history --from 2023q1 --to 2026q3 [--db]`: lädt nur Quartale, die noch
  nicht in `history_quarters` stehen, und gibt je Quartal die Zeilenzahl oder
  den Fehler aus. Ein fehlendes Quartal bricht die anderen nicht ab.
- [ ] **Schritt 4:** Tests laufen lassen. Erwartet: PASS.
- [ ] **Schritt 5:** Netz-Test `test_real_quarter_has_expected_files`
  (`@pytest.mark.network`): 2024q1 laden, die drei TSV-Dateien und die
  genutzten Spalten sind vorhanden, mehr als 1.000 Trades.
- [ ] **Schritt 6:** `.venv\Scripts\python -m pytest -m network tests/test_insider_history.py -q`
  Erwartet: PASS. Scheitert er an Datei- oder Spaltennamen, sind die echten
  Namen maßgeblich: Plan und Code anpassen, als Entscheidung festhalten.
- [ ] **Schritt 7:** Commit `Insider-Typ: Vorgeschichte aus den SEC-Datensätzen`.

### Aufgabe 2: Eigentümer der Sichtungen

**Dateien:**
- Neu: `src/finance_ai/latency/owners.py`
- Ändern: `src/finance_ai/latency/sightings.py` (Schema), `src/finance_ai/latency/__main__.py`
- Test: `tests/test_latency_owners.py`

**Schnittstellen:**
- Verwendet: `sec_edgar.FilingRef`, `fetch_filing`, `keepalive.KeepAliveClient`.
- Erzeugt: Tabellen `sighting_owners(accession TEXT, owner_cik TEXT, issuer_cik TEXT, PRIMARY KEY (accession, owner_cik))`
  und `owner_lookups(accession TEXT PRIMARY KEY, error TEXT)`.
- `owners_from_xml(xml: str) -> list[tuple[str, str]]`: Paare (owner_cik, issuer_cik),
  normalisiert, nur Eigentümer mit `isOfficer` oder `isDirector` (Werte `1`
  oder `true`, wie in `form4._flag`).
- `backfill_owners(conn, client) -> dict[str, int | str]`: für jede Sichtung mit
  `is_p_buy`, ohne `error` und ohne Zeile in `owner_lookups`. Die `.txt` wird
  über `FilingRef(accession, cik, f"edgar/data/{int(cik)}/{accession}.txt")`
  geladen. Ergebnis je Accession: Zahl der Insider oder der Fehlertext. Fehler
  landen in `owner_lookups.error` und werden beim nächsten Lauf erneut versucht.
  Erfolge werden nicht erneut abgerufen.

- [ ] **Schritt 1: Fehlschlagende Tests.**
  - `test_owners_from_fixture`: Aus `tests/fixtures/edgar/0000898432-26-000808.txt`
    (nur lesen, Eigentümer ist Officer) kommt genau `[("2087401", "1981546")]`.
  - `test_owners_skips_ten_percent_only`: ein XML mit einem Eigentümer, der nur
    `isTenPercentOwner` hat → leere Liste.
  - `test_owners_two_insiders`: zwei Officer → zwei Paare.
  - `test_backfill_saves_and_skips_done`: Client-Attrappe liefert die Fixture;
    zweiter Lauf ruft nichts mehr ab.
  - `test_backfill_retries_errors`: erster Abruf wirft `OSError` → Fehlertext
    gespeichert, zweiter Lauf versucht es erneut und speichert die Paare.
  - `test_backfill_ignores_non_buys`: Sichtung mit `is_p_buy = False` wird nicht
    abgerufen.
- [ ] **Schritt 2:** `.venv\Scripts\python -m pytest tests/test_latency_owners.py -q`
  Erwartet: FAIL.
- [ ] **Schritt 3:** Umsetzen. CLI `owners [--db]` mit
  `KeepAliveClient(ua, timeout=10.0, min_interval=0.5, retries=1)`; Ausgabe wie
  bei `prices`.
- [ ] **Schritt 4:** Tests. Erwartet: PASS.
- [ ] **Schritt 5:** Commit `Insider-Typ: Eigentümer der Sichtungen nachladen`.

### Aufgabe 3: Einstufung

**Dateien:**
- Neu: `src/finance_ai/latency/insider_type.py`
- Test: `tests/test_insider_type.py`

**Schnittstellen:**
- Verwendet: Tabellen aus Aufgabe 1 und 2.
- Erzeugt:
  - `class InsiderType(Enum)` mit `ROUTINE = "Routine"`,
    `OPPORTUNISTISCH = "opportunistisch"`, `OHNE_HISTORIE = "ohne Historie"`
    und `DATEN_FEHLEN = "Daten fehlen"`.
  - `history_complete(conn, year: int) -> bool`
  - `classify_insider(conn, owner_cik: str, issuer_cik: str, year: int) -> InsiderType`
  - `sighting_type(conn, accession: str, year: int) -> InsiderType | None`.
    Ergebnis `None` heißt: noch keine Eigentümer-Abfrage oder keine. Eine
    Abfrage ohne Officer oder Director ergibt `OHNE_HISTORIE`.

- [ ] **Schritt 1: Fehlschlagende Tests** (Trades direkt in die Tabellen
  schreiben, alle Quartale 2023q1–2025q4 als geladen markieren, Y = 2026):
  - `test_routine_same_month_three_years`: März 2023, 2024 und 2025 → ROUTINE.
  - `test_opportunistic_no_common_month`: März 2023, Juni 2024, Mai 2025 →
    OPPORTUNISTISCH.
  - `test_two_of_three_years_is_not_routine`: März 2023 und 2024, im Jahr 2025
    nur Juli → OPPORTUNISTISCH.
  - `test_missing_year_no_history`: 2023 und 2025, nichts in 2024 → OHNE_HISTORIE.
  - `test_late_filing_ignored`: Trade 2025-12-30, `filing_date` 2026-01-02, ist
    der einzige Trade 2025 → OHNE_HISTORIE.
  - `test_other_issuer_does_not_count`: Gleicher Insider, Trades 2024 bei einer
    anderen Firma → OHNE_HISTORIE.
  - `test_missing_quarter`: 2025q4 nicht geladen → DATEN_FEHLEN, auch wenn die
    Trades sonst ROUTINE ergäben.
  - `test_sighting_any_opportunistic_wins`, `test_sighting_routine_over_no_history`,
    `test_sighting_without_lookup_is_none`,
    `test_sighting_lookup_without_insiders_no_history`.
- [ ] **Schritt 2:** `.venv\Scripts\python -m pytest tests/test_insider_type.py -q`
  Erwartet: FAIL.
- [ ] **Schritt 3:** Umsetzen. Eine Abfrage je Paar:
  `SELECT trans_date FROM insider_trades WHERE owner_cik = ? AND issuer_cik = ? AND code IN ('P','S') AND filing_date < ? AND trans_date >= ? AND trans_date < ?`.
  Dann Monate je Jahr als Mengen bilden; ROUTINE, wenn die Schnittmenge der
  drei Mengen nicht leer ist.
- [ ] **Schritt 4:** Tests. Erwartet: PASS.
- [ ] **Schritt 5:** Commit `Insider-Typ: Einstufung nach Cohen/Malloy/Pomorski`.

### Aufgabe 4: Bericht und Nebenurteil

**Dateien:**
- Ändern: `src/finance_ai/latency/analysis.py`
- Test: `tests/test_latency.py`

**Schnittstellen:**
- Verwendet: `sighting_type`, `verdict`, `_outcomes`, `_moves`, `hurdle`.
- Erzeugt: Abschnitt `## Insider-Typ (Nebenauswertung)` nach „Kursbewegung“.

Inhalt des Abschnitts:
- Eine Zeile Nebenurteil: `**{Urteil}** für opportunistische Käufe: n = …, 90-%-Intervall …`.
  Der Wortlaut folgt dem Haupturteil.
- Eine Tabelle `| Insider-Typ | Anzahl mit Kurs | vorher Mittel | vorher Median | nachher Mittel | nachher Median |`
  mit einer Zeile je `InsiderType` und der Zeile „ohne Eigentümer-Abfrage“.
  Alle Zeilen gelten für die Messgruppe.
- Einen Satz mit Quelle: Cohen, Malloy & Pomorski (2012), Monatsrenditen; die
  30-Minuten-Frage ist nicht Teil des Papers.

- [ ] **Schritt 1: Fehlschlagende Tests.**
  - `test_report_insider_type_section`: Messgruppe mit je einer routinemäßigen,
    einer opportunistischen und einer nicht abgefragten Sichtung, jeweils mit
    Kursen. Der Abschnitt zeigt die Anzahl 1 in den drei Zeilen und „OFFEN“
    für opportunistische Käufe (n < 30).
  - `test_side_verdict_uses_only_opportunistic`: 30 opportunistische Ergebnisse
    mit `nachher` 3 % und 30 routinemäßige mit −3 % → Nebenurteil WEITER,
    Haupturteil unverändert.
  - `test_main_verdict_unchanged_by_types`: Das Haupturteil im Bericht ist mit
    und ohne Einstufungstabellen gleich.
- [ ] **Schritt 2:** `.venv\Scripts\python -m pytest tests/test_latency.py -q`
  Erwartet: die neuen Tests FAIL.
- [ ] **Schritt 3:** Umsetzen. `_outcomes` für die Messgruppe nur einmal
  berechnen, nach Typ aufteilen, dann `verdict(…)` auf die opportunistische
  Teilmenge anwenden.
- [ ] **Schritt 4:** Volle Suite `.venv\Scripts\python -m pytest -q`.
  Erwartet: alles grün.
- [ ] **Schritt 5:** Commit `Insider-Typ: Bericht mit Nebenurteil`.

### Aufgabe 5: Betrieb und Doku

**Dateien:** `README.md` (Abschnitt „Latenz-Messung“),
`docs/plans/2026-12-06-latenz-messung.md` (Verweis im Nachtrag).

- [ ] **Schritt 1:** README um zwei Befehle ergänzen:
  - einmalig `python -m finance_ai.latency history --from 2023q1 --to 2026q3`;
  - täglich nach `prices` den Befehl `python -m finance_ai.latency owners`.
  
  Ab Januar 2027 `history --to 2026q4` erneut ausführen, sobald die SEC das
  Quartal veröffentlicht. Bis dahin bleiben Sichtungen aus 2027 bei
  „Daten fehlen“.
- [ ] **Schritt 2:** Im Latenz-Plan unter „Nachtrag“ eine Zeile: Nebenurteil
  nach Insider-Typ, festgelegt in `docs/plans/2026-12-06-insider-typ.md` vor
  dem ersten Messtag.
- [ ] **Schritt 3:** Einmal echt laden (`history`, dann `owners` auf der
  Probe-Datenbank) und Laufzeit sowie Zeilenzahl in den Plan-Nachtrag
  schreiben.
- [ ] **Schritt 4:** Volle Suite, Commit `Insider-Typ: Betrieb dokumentiert`.

## Nicht Teil dieses Plans

- **Einstufung in Echtzeit im Poller.** Für die Messung reicht die
  Nachbereitung. Für späteren echten Handel ist es eine lokale Abfrage
  (Aufgabe 3), aber die Insider-CIK muss dann beim Abruf der `.txt` gelesen
  werden.
- **Historischer Test mit Tageskursen.** Opportunistische Käufe von 2006 bis
  heute aus denselben SEC-Datensätzen gegen Tagesrenditen. Das hätte genug n
  für ein Urteil, gehört aber zur Auswertung von Bereich B (`evaluation/`,
  @Jumikage). Das wäre ein eigener Plan in Absprache.
- **Feinere Varianten aus dem Paper** (gleicher Monat und gleiche Größe,
  Einstufung pro Trade) und andere Rückblicke als drei Jahre.
- **Verkäufe** als Signal.

## Nachtrag 06.12.2026: erster echter Lauf

- `history --from 2023q1 --to 2026q3` auf einer leeren Probe-Datenbank:
  15 Quartale in 74 s, 296 664 Zeilen in `insider_trades` (P und S aus
  Form 4 und 4/A, je Eigentümer), Datenbank danach rund 30 MB.
- `owners` mit der Meldung 0000898432-26-000808: 1 Abruf in 2,3 s, ein
  Insider (2087401 bei 1981546), Einstufung für 2026 „ohne Historie“.
