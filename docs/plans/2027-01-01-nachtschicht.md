# Nachtschicht 01.01.2027 – Stand, Belege, Fragen

Branch `claude/nacht-finance-f2c187`, Basis `main` (`fedf204`, mit PR #86). Nichts gepusht.

## Erledigt

| Punkt | Ergebnis | Commit |
|---|---|---|
| Routine-Ausschluss | War schon verdrahtet, die Doku war veraltet. Neuer Test vom Feed über Historie und Tag bis zur Order: Routinekäufe gehen nur ins Kontroll-Portfolio. `BEREICH-A.md`, `PLAN.md` und `BETRIEB.md` berichtigt. | `927bd48` |
| Testläufe im Dashboard (Offen 7) | Neuer Tab „Testläufe“: eingefrorene Regeln, Abweichungen im Code, Portfolios mit den eingefrorenen Einstellungen ausgewertet, letzte Läufe, Bug-Fixes. Ohne Urteil, siehe Frage 2. Im Browser gegen eine Testdatenbank geprüft, Anzeigen ändert die Datei nicht. | `927bd48`, `f15a5ac` |
| Streamlit | Abgekündigtes `use_container_width` entfernt. Ohne Versionsobergrenze hätte ein Update das Dashboard brechen können. | `f15a5ac` |
| Lückenanalyse, Befund 8 | `build_signals` zählt Meldungen außerhalb des Backtest-Zeitraums und schreibt die Zahl ins Protokoll. Die Auswertung bleibt gleich. `IncompleteRead` war schon behandelt. | `71086a1` |
| ruff | 6 ungenutzte Importe entfernt. | `71086a1` |
| Scan bricht ab | Eine Meldung mit übergroßer Zahl ließ jeden Scan scheitern, Stunde für Stunde. Sie wird jetzt übersprungen. | `1914995` |
| Dashboard, Meldungstext | Begründungen mit Text aus Meldungen erscheinen nicht mehr als Markdown. Links darin sind dadurch nicht mehr anklickbar. | `1914995` |
| `.gitignore` | `.env.*` ausgeschlossen, `.env.example` bleibt. | `1914995` |
| Gesperrte Datenbank | `betrieb.py` wartet bis zu 60 statt 5 Sekunden. Sonst fehlten Protokoll, Pilot und Lebenszeichen. | `179eed6` |
| Tab „Testläufe“ | Fehlt ein Kurs, fehlt nur das betroffene Portfolio. | `179eed6` |

Jede Korrektur ab `1914995` außer `.gitignore` hat einen Test, und die Tests zum
Scan und zum Dashboard fielen vorher durch.

## Fragen an Ole

1. **Tab „Testläufe“ trotz E13?** E13 der Entscheidungsvorlage schlägt vor, die
   Anzeige bis nach dem Piloten zu verschieben. Der Auftrag nannte sie als Kandidat.
   *Empfehlung:* behalten, sie liest nur. Daran hängt: ob der Tab gemergt wird.
2. **`verdict()` in `evaluation/report.py`** rechnet noch mit 6 Monaten und 20 %
   Verlustgrenze. Seit dem 25.12. gelten Backtest und 25 % unter Einzahlung
   (KONZEPT.md). *Empfehlung:* Spalte „Urteil“ aus der Übersicht nehmen.
   Daran hängt: Die Übersicht zeigt sonst ein überholtes Urteil.
3. **Übersicht und Tab „Einstellungen“** nutzen die heutigen Einstellungen, auch für
   Portfolios aus Testläufen. *Empfehlung:* Testlauf-Portfolios in der Übersicht
   ausblenden und „Einstellungen“ als Vorlage für neue Testläufe beschriften.
4. **Ende eines Testlaufs** setzt nur `testlauf-beenden`, nie die Zeit.
   *Empfehlung:* so lassen, bis feststeht, wofür der Papiertest noch da ist.
5. **Kursabrufe E1 und E2** (nur neue Balken laden, WAL): nicht umgesetzt. Nach einem
   Aktiensplit stünden alte, nicht bereinigte neben neuen Kursen. *Empfehlung:* nur
   umsetzen, wenn die Laufzeit stört, dann mit Neuladen nach jedem Split.
6. **ruff in der CI:** Mit Standardregeln 813 Funde, meist Importreihenfolge.
   *Empfehlung:* nur `E9,F` prüfen, `F811` in `tests/` ausnehmen (Fixtures).
7. **Branch `feat/testlauf-historie-pruefen`** (`bbe186f`) ist nicht gemergt. `main`
   hat dafür inzwischen `startklar` und `history_checked`.
   *Empfehlung:* ansehen und löschen, wenn nichts fehlt.
8. **Jahreswechsel:** Seit heute braucht die Einstufung die Jahre 2024 bis 2026. Fehlen
   Tage aus 2026, wartet der Scan eines laufenden Testlaufs mit Fehlermeldung.
   *Empfehlung:* vor dem nächsten Lauf `startklar` ausführen und die genannten Tage mit
   `historie-nachladen` laden. Nicht geprüft, weil echte Datenbanken tabu waren.
9. **E3 bis E11** der Entscheidungsvorlage (Routine-Regel, Haltedauer, Plätze,
    Reihenfolge, Börsenwert, ETF) sind weiter offen, Frist 15.01.2027. Die Vorschläge
    stehen dort. Ohne sie gibt es kein eingefrorenes Regelwerk für den Backtest.

### Neu aus der Lückenanalyse und der Sicherheitsprüfung

Gefunden von zwei lesenden Prüfern, die Codestellen sind nachgelesen. „Nachgestellt“
heißt: von den Prüfern mit ausgedachten Daten ohne Netz reproduziert.

10. **Börsenkürzel im Live-Betrieb:** Der Backtest übersetzt `BF.B`, `NYSE: ABC` und
    `ABC, ABCW` in die Yahoo-Schreibweise (`ticker_candidates`), der stündliche Lauf nicht.
    Solche Signale verfallen ohne Kurs, der Backtest handelt sie (nachgestellt, nicht gegen
    Yahoo geprüft). *Empfehlung:* vor dem ersten gewerteten Lauf angleichen. Daran hängt:
    Es ändert, was gekauft wird, und `signal_from_filing` läuft auch in der Latenz-Messung.
11. **Positionsbudget aus dem Startkapital:** Nach Verlusten fehlt Bargeld, Käufe werden
    abgelehnt und blockieren den Platz bis zum Ende der Haltedauer. Bei −10 % je Runde
    kamen in Runde 4 noch 7 von 10 Käufen zustande (nachgestellt). *Empfehlung:* Budget aus
    dem aktuellen Depotwert. Handelsregel, also mit E5 entscheiden.
12. **Verluste aus Teilverkäufen** zählen beim Daytrader erst, wenn der ganze Trade
    abgeschlossen ist (`daytrader/paper.py`, `verlust`). Die Grenzen von 100 und 500 USD
    greifen dann zu spät (nachgestellt). *Empfehlung:* verkaufte Stück sofort mitzählen.
    Sicherheitsgrenze, deshalb nicht geändert.
13. **Kürzel passt nicht zur Firma:** Das Kürzel aus der Meldung wird nie gegen die CIK des
    Emittenten geprüft. Ein Tippfehler kauft eine fremde Aktie (nachgestellt).
    *Empfehlung:* Abgleich mit der Liste der SEC vor der Order, bei Widerspruch kein Kauf.
14. **Kurs aus der Zukunft gilt als frisch,** wenn die Uhr des Rechners nachgeht
    (`daytrader/paper.py`, `broker/alpaca.py`). *Empfehlung:* auch Kurse ablehnen, die mehr
    als 5 Sekunden in der Zukunft liegen. Sicherheitsgrenze.
15. **Dashboard im Netzwerk:** Streamlit lauscht ohne `server.address` auf allen
    Schnittstellen, ohne Anmeldung. Im selben WLAN könnte jemand Einstellungen ändern, falls
    die Firewall es zulässt. *Empfehlung:* `.streamlit/config.toml` mit
    `address = "localhost"`. Sicherheitseinstellung, deshalb deine Freigabe.
16. **Latenz-Aufgabe mit Administratorrechten** startet Skripte aus dem Benutzerordner. Jedes
    Programm, das dort schreiben darf, bekäme so erhöhte Rechte. *Empfehlung:* nach der Messung nur
    `w32tm /resync` erhöht ausführen.
17. **SEC sperrt alle Abrufe (403):** Der Zeitraum rückt trotzdem vor, alle Meldungen der
    Stunde fehlen. So steht es im Docstring. *Empfehlung:* stehen bleiben, wenn mindestens
    5 Abrufe und alle davon scheitern.
18. **Unlesbare Meldungen:** Kommt eine Meldung an, lässt sich aber nicht lesen, etwa weil die
    SEC eine Fehlerseite schickt, steht sie nur als Warnung im Log. Der Lauf gilt als
    gelungen. So legt es `test_scan_abruffehler.py` fest. Ich hatte das in `179eed6`
    geändert und danach zurückgenommen. *Empfehlung:* wie einen gescheiterten Abruf melden.
19. **Aktie ohne weitere Kurse** (Delisting): Der Verkauf bleibt offen, der Wert eingefroren,
    die Rendite zu hoch. *Empfehlung:* im Bericht melden, was länger als 5 Handelstage
    offen ist. Eine Abschreibung wäre eine neue Bewertungsregel.
20. **`latency/sightings.py`** fängt bei übergroßen Zahlen weiter nur `ValueError`.
    *Empfehlung:* nach der Messung angleichen.
21. **Stichtag bei beendeten Testläufen:** Der Tab zeigt sie mit heutigen Kursen, das Ergebnis
    bewegt sich also nach dem Ende weiter. Genau zum Ende gerechnet, fehlten dagegen die
    letzten Orders, weil sie erst mit dem nächsten Kursbalken zählen. *Empfehlung:* Stichtag
    ist der erste Balken, mit dem alle Orders ausgeführt sind. Daran hängt das Endergebnis.
22. **Scan nach langer Pause:** Er holt alle Tage in einem Lauf nach. Dauert das länger als die
    30 Minuten der Aufgabenplanung, beginnt der nächste Lauf von vorn. Ob das vorkommt, ist
    nicht gemessen. Eine Begrenzung auf 7 Tage je Lauf habe ich gebaut und zurückgenommen:
    Signale wurden dadurch zu alt, und über den Jahreswechsel bekamen sie falsche Tags.
    *Empfehlung:* Nach einer Pause von mehr als einer Woche `lauf` einmal von Hand starten,
    dort gilt das Zeitlimit nicht. Die stündliche Aufgabe solange anhalten, sonst laufen
    beide gleichzeitig.
23. **„Kurse aktualisieren“ im Dashboard** lädt den ETF aus den heutigen Einstellungen, nicht den
    eingefrorenen eines Testlaufs (stand schon so auf `main`). Der stündliche Lauf lädt den
    richtigen. *Empfehlung:* angleichen, sobald beide sich unterscheiden.

## Prüfungen

Ausgangsmessung auf `fedf204`: 1920 bestanden, 1 durchgefallen, 12 abgewählt (`network`).
Durchgefallen war `test_latency_day_script.py::test_day_keeps_restarting_poll_until_end`
unter Volllast („91 s statt 128 s“). Allein wiederholt: bestanden.

Zwischenlauf auf `179eed6`: 2 durchgefallen, beide in `test_scan_abruffehler.py`, durch meine
Änderung an unlesbaren Meldungen. Zurückgenommen in `5e0f663`, siehe Frage 18.

Eine zweite Gegenprüfung fand Fehler in der 7-Tage-Grenze und im Stichtag aus `179eed6`.
Beides ist in `a085779` zurückgenommen, siehe Fragen 21 und 22.

Endlauf auf `a085779`, alle 73 Testdateien: 1935 bestanden, 3 durchgefallen, 12 abgewählt (`network`).
Durchgefallen sind Latenztests, bei hoher Last auf dem Rechner (CPU kurz danach bei 100 %):
`test_slow_answer_times_out_fast_and_next_request_reconnects` und `test_retries_once_when_asked`
in `test_latency_keepalive.py`, dazu `test_day_keeps_restarting_poll_until_end` in
`test_latency_day_script.py`. Beide Dateien allein wiederholt: 7 und 5 bestanden. Der Branch
ändert am Latenz-Code nichts. Auf `5e0f663` liefen alle 1940 Tests in einem Durchgang grün.

- ruff mit `E9,F` ohne F811 (Fixtures): sauber.
- gitleaks über alle Commits des Branches: keine Funde.
- Sicherheitsprüfung des Diffs durch einen lesenden Prüfer: kein Fund.
- Browser, mit Testdatenbank: Tabs „Testläufe“ und „Briefings“ angesehen.
- Nicht geprüft: bekannte Schwachstellen in Abhängigkeiten, echtes Yahoo und echte SEC (12 Netztests).
