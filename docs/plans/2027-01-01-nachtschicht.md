# Nachtschicht 01.01.2027 – Stand, Belege, Fragen

Branch `claude/nacht-finance-f2c187`, Basis `main` (`fedf204`, mit PR #86). Nichts gepusht.

## Erledigt

| Punkt | Ergebnis | Commit |
|---|---|---|
| Routine-Ausschluss | War schon verdrahtet, die Doku war veraltet. Neuer Test vom Feed über Historie und Tag bis zur Order: Routinekäufe gehen nur ins Kontroll-Portfolio. `BEREICH-A.md`, `PLAN.md` und `BETRIEB.md` berichtigt. | `927bd48` |
| Testläufe im Dashboard (Offen 7) | Neuer Tab „Testläufe“: eingefrorene Regeln, Abweichungen im Code, Portfolios mit den eingefrorenen Einstellungen ausgewertet, letzte Läufe, Bug-Fixes. Ohne Urteil, siehe Entscheidung 2. Im Browser gegen eine Testdatenbank geprüft, Anzeigen ändert die Datei nicht. | `927bd48`, `f15a5ac` |
| Streamlit | Abgekündigtes `use_container_width` entfernt. Ohne Versionsobergrenze hätte ein Update das Dashboard brechen können. | `f15a5ac` |
| Lückenanalyse, Befund 8 | `build_signals` zählt Meldungen außerhalb des Backtest-Zeitraums und schreibt die Zahl ins Protokoll. Die Auswertung bleibt gleich. `IncompleteRead` war schon behandelt. | `71086a1` |
| ruff | 6 ungenutzte Importe entfernt. | `71086a1` |
| Scan bricht ab | Eine Meldung mit übergroßer Zahl ließ jeden Scan scheitern, Stunde für Stunde. Sie wird jetzt übersprungen. | `1914995` |
| Dashboard, Meldungstext | Begründungen mit Text aus Meldungen erscheinen nicht mehr als Markdown. Links darin sind dadurch nicht mehr anklickbar. | `1914995` |
| `.gitignore` | `.env.*` ausgeschlossen, `.env.example` bleibt. | `1914995` |
| Gesperrte Datenbank | `betrieb.py` wartet bis zu 60 statt 5 Sekunden. Sonst fehlten Protokoll, Pilot und Lebenszeichen. | `179eed6` |
| Tab „Testläufe“ | Fehlt ein Kurs, fehlt nur das betroffene Portfolio. | `179eed6` |

Die Entscheidungsrunde steckt in `26a02e1`, `32c70ee`, `39544bb`, `c0d91ad`, `239647e` und
`bfb85ce`, Einzelheiten unter „Entscheidungen“.

Jede Korrektur von `1914995` bis `179eed6` außer `.gitignore` hat einen Test, und die Tests zum
Scan und zum Dashboard fielen vorher durch.

## Entscheidungen vom 01.01.2027

Ole hat die offenen Fragen nachts an Claude gegeben: je drei Möglichkeiten prüfen, die
beste nehmen. **Simuliert** heißt: eigene Rechnung mit Zufallskursen, keine echten Renditen.
**Gezählt** heißt: am Code oder an vorhandenen Daten gemessen. **Abgewogen** heißt: nur
durchdacht, nichts gemessen. Die Handelsregeln wurden bewusst nicht an echten Renditen
verglichen. Sonst wäre der Backtest schon verbraucht. Die Fragen im Wortlaut stehen in
`git show a8cf290:docs/plans/2027-01-01-nachtschicht.md`.

### Handelsregeln (E3 bis E11, Fragen 9, 11, 13)

| Frage | Drei Möglichkeiten (gewählt ist fett) | Warum | Art |
|---|---|---|---|
| E3 Insider | **nur opportunistische** · ohne Routine · alle | Der Vorteil ist nur für opportunistische belegt. Kostet viel: Im Nachlauf waren 87 % der Signale nicht einstufbar, übrig blieben knapp 5 je Woche. | Studie, gezählt |
| E4 Haltedauer | **30** · 60 · 91 Tage | Cohen u. a. messen einen Monat. Für länger haben wir keinen Beleg. | Studie |
| E5 Plätze | 10 · **15** · 20 | Bei 3,7 Käufen je Woche: abgelehnt 36 / 16 / 5 %, investiert 83 / 77 / 66 %. 15 liegt dazwischen. | simuliert |
| E6 Reihenfolge | Führung zuerst · **kein Vorrang** · eigene Regel | Kein Beleg für den Vorrang, die Studie spricht eher dagegen. | Studie |
| E7 Kein Platz frei | ablehnen · **3 Tage warten** · 7 Tage warten | Abgelehnt 22 / 16 / 11 %. 7 Tage wären besser gefüllt, aber Signale gelten nur 3 Tage, und der Backtest wartet genauso. | simuliert |
| E8 Börsenwert | Yahoo · **Rechnung mit SEC-Aktienzahl** · Yahoo als Ersatz | Nur so testet der Backtest dieselbe Regel. Kostet rund ein Fünftel der Signale. | gezählt |
| E9 Fenster-Regel | **`vor-etf`** · `5pp` · nur Mittelwert | Bei echten 5 Punkten Vorsprung und 15 % Streuung bestehen 47 / 17 / 50 %. Ohne Vorsprung 3,1 / 0,6 / 3,3 %. Tragen wenige Ausreißer alles, bestehen 0,1 / 0 / 59 %. | simuliert |
| E10 Dünner Handel | Volumengrenze · höhere Kosten fest · **muss auch bei doppelter Slippage bestehen** | Für eine Volumengrenze fand ich keine Quelle. 1 % je Seite liegt über den typischen Kosten bei Novy-Marx und Velikov. | Studie |
| E11 ETF | **IWM** · IWC · beide | War schon eingestellt. IWC läuft im Backtest als Vergleich mit. | abgewogen |
| 11 Budget je Platz | Startkapital · Depotwert · **Depotwert, höchstens das freie Geld je freiem Platz** | In fallenden Kursen fehlt für 24 / 2,5 / 0 % der Käufe das Geld, in steigenden für 0,5 / 3 / 0 %. Erst Depotwert, nach der Gegenprüfung ergänzt. | simuliert |
| 13 Kürzel passt nicht zur Firma | nur melden · Liste aller Kürzel laden · **Abgleich mit den SEC-Firmendaten** | Die Firmendaten lädt E8 ohnehin. Bei Widerspruch kein Kauf. | abgewogen |

### Technik und Betrieb

| Frage | Drei Möglichkeiten (gewählt ist fett) | Stand |
|---|---|---|
| 1 Tab „Testläufe“, E13 | entfernen · verstecken · **behalten** | bleibt, er liest nur |
| 2 Altes Urteil | lassen · neu rechnen · **aus der Übersicht nehmen** | `32c70ee` |
| 3 Übersicht | lassen · umrechnen · **Testläufe ausblenden** | `32c70ee` |
| 4 Ende eines Testlaufs | nach Zeit · Erinnerung · **nur per Befehl** | unverändert |
| 5 Kursabrufe | nur neue Balken · WAL · **nicht umbauen** | unverändert, Splits wären sonst falsch |
| 6 ruff in der CI | `E9` (0 Funde) · **`E9,F`** (57, alle F811 in Tests, dort ausgenommen) · `E4,E7,E9,F` (64) | `26a02e1` |
| 7 Branch `feat/testlauf-historie-pruefen` | mergen · behalten · **löschen** | wartet auf Oles Ja zum Löschen |
| 8 Jahreswechsel | automatisch laden · Warnung · **von Hand** | Ole: `startklar`, dann `historie-nachladen` |
| 10 Börsenkürzel | sofort · **nach der Messung** · nie | wartet, der Code läuft in der Messung mit |
| 12 Teilverkäufe | am Ende · **sofort anteilig** · Kaufstopp bei jedem Verlust | `26a02e1` |
| 14 Kurs aus der Zukunft | 1 · **5** · 15 Sekunden | `26a02e1` |
| 15 Dashboard im WLAN | offen · Passwort · **nur dieser Rechner** | `26a02e1` |
| 16 Administratorrechte | lassen · sofort ändern · **nach der Messung** | wartet |
| 17 SEC sperrt | weiter · nach jedem Fehler stoppen · **nach 5 Fehlern in Folge stoppen** | `39544bb`, nach der Gegenprüfung auf „in Folge“ geändert. Fallen 10 % der Abrufe zufällig aus, trifft das bei 1.000 Meldungen etwa 1 von 100 Läufen, der nächste holt alles nach |
| 18 Unlesbare Meldung | nur Log · Lauf anhalten · **im Protokoll melden** | `39544bb` |
| 19 Keine Kurse mehr | nichts · abschreiben · **offene Orders anzeigen** | `32c70ee` |
| 20 `latency/sightings.py` | sofort · **nach der Messung** · nie | wartet |
| 21 Stichtag | heute · genau am Ende · **erster Kurs, mit dem alle Orders ausgeführt sind** | `32c70ee` |
| 22 Lange Pause | 7 Tage je Lauf · längeres Zeitlimit · **einmal von Hand** | steht in `BETRIEB.md` |
| 23 Kurse aktualisieren | lassen · nur eingefrorener ETF · **beide ETFs laden** | `32c70ee` |

Bei 1 bis 5, 7, 8, 10 bis 16 und 18 bis 23 sind die verworfenen Möglichkeiten nur abgewogen,
nicht gebaut (11 ist simuliert). Ausnahmen: Bei 21 und 22 war je eine andere Lösung gebaut und
ist durch die Gegenprüfung gefallen.

### Was das nach dem Merge bedeutet

- Laufende Testläufe nehmen danach keine Entscheidungen mehr an, weil ihr eingefrorenes
  Regelwerk nicht mehr zum Code passt. Also einen neuen Testlauf anlegen.
- In der echten Datenbank gespeicherte Einstellungen gehen vor. Vor dem neuen Testlauf im Tab
  „Einstellungen“ prüfen: 15 Plätze, 15.000 USD, 30 Tage. Ich habe die Datenbank nicht geöffnet.
- Backtest: Aufruf jetzt mit `--fenster-regel vor-etf`. Der Stresstest beginnt erst 2009, weil
  die Einstufung drei Vorjahre braucht. Das Jahr 2008 fehlt ihm dadurch.

### Quellen

- Cohen, Malloy, Pomorski: gelesen ist diese Nacht nur die
  [Zusammenfassung der Autoren](https://corpgov.law.harvard.edu/2012/02/03/decoding-inside-information/),
  das Arbeitspapier ist in [BEREICH-A](../BEREICH-A.md) Offen 1 ausgewertet.
- Novy-Marx, Velikov: [Autorenkopie](https://mysimon.rochester.edu/novy-marx/research/ToAatTC.pdf),
  auszugsweise gelesen.
- Signalmenge: [Nachlauf](2026-12-11-nachlauf-signalmenge.md).

## Prüfungen

Ausgangsmessung auf `fedf204`: 1920 bestanden, 1 durchgefallen, 12 abgewählt (`network`).
Durchgefallen war `test_latency_day_script.py::test_day_keeps_restarting_poll_until_end`
unter Volllast („91 s statt 128 s“). Allein wiederholt: bestanden.

Zwischenlauf auf `179eed6`: 2 durchgefallen, beide in `test_scan_abruffehler.py`, durch meine
Änderung an unlesbaren Meldungen. Zurückgenommen in `5e0f663`, siehe Entscheidung 18.

Eine zweite Gegenprüfung fand Fehler in der 7-Tage-Grenze und im Stichtag aus `179eed6`.
Beides ist in `a085779` zurückgenommen, siehe Entscheidungen 21 und 22.

**Endlauf auf `bfb85ce`** (nach der Entscheidungsrunde), alle 74 Testdateien: **1965 bestanden,
0 durchgefallen**, 12 abgewählt (`network`). Die Latenztests liefen dabei getrennt vom Rest.
Im Lauf davor auf `239647e` fiel `test_retries_once_when_asked` unter Last durch.

Eine dritte Gegenprüfung fand nach der Entscheidungsrunde drei Fehler, behoben in `bfb85ce`: Eine
SEC-Sperre mitten im Scan blieb unerkannt, nach Kursgewinnen fehlte Bargeld für den letzten Platz,
und eine fremde Meldung sperrte ein Kürzel bis zu 30 Tage (jetzt 4). Dazu überholte Texte.
Bewusst so gelassen: Bei einer SEC-Störung wartet ein Signal auf den Börsenwert und verfällt
nach 3 Tagen. Testläufe ohne Broker-Konto haben keine Verlustwarnung mehr.

Früherer Endlauf auf `a085779`, alle 73 Testdateien: 1935 bestanden, 3 durchgefallen, 12 abgewählt (`network`).
Durchgefallen sind Latenztests, bei hoher Last auf dem Rechner (CPU kurz danach bei 100 %):
`test_slow_answer_times_out_fast_and_next_request_reconnects` und `test_retries_once_when_asked`
in `test_latency_keepalive.py`, dazu `test_day_keeps_restarting_poll_until_end` in
`test_latency_day_script.py`. Beide Dateien allein wiederholt: 7 und 5 bestanden. Der Branch
ändert am Latenz-Code nichts. Auf `5e0f663` liefen alle 1940 Tests in einem Durchgang grün.

- ruff mit `E9,F` ohne F811 (Fixtures): sauber.
- gitleaks über alle Commits des Branches: keine Funde.
- Sicherheitsprüfung des Diffs durch lesende Prüfer, vor und nach der Entscheidungsrunde: kein Fund.
- Browser, mit Testdatenbank: Tabs „Testläufe“ und „Briefings“ angesehen, vor der Entscheidungsrunde.
- Nicht geprüft: bekannte Schwachstellen in Abhängigkeiten, echtes Yahoo und echte SEC (12 Netztests).
