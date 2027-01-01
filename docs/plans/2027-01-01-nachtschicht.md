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
4. **Stichtag bei beendeten Testläufen:** Der Tab bewertet immer zum heutigen Kurs.
   *Empfehlung:* bei beendeten Läufen das Ende als Stichtag nehmen.
5. **Ende eines Testlaufs** setzt nur `testlauf-beenden`, nie die Zeit.
   *Empfehlung:* so lassen, bis feststeht, wofür der Papiertest noch da ist.
6. **Kursabrufe E1 und E2** (nur neue Balken laden, WAL): nicht umgesetzt. Nach einem
   Aktiensplit stünden alte, nicht bereinigte neben neuen Kursen. *Empfehlung:* nur
   umsetzen, wenn die Laufzeit stört, dann mit Neuladen nach jedem Split.
7. **ruff in der CI:** Mit Standardregeln 813 Funde, meist Importreihenfolge.
   *Empfehlung:* nur `E9,F` prüfen, `F811` in `tests/` ausnehmen (Fixtures).
8. **Branch `feat/testlauf-historie-pruefen`** (`bbe186f`) ist nicht gemergt. `main`
   hat dafür inzwischen `startklar` und `history_checked`.
   *Empfehlung:* ansehen und löschen, wenn nichts fehlt.
9. **Jahreswechsel:** Seit heute braucht die Einstufung die Jahre 2024 bis 2026. Fehlen
   Tage aus 2026, wartet der Scan eines laufenden Testlaufs mit Fehlermeldung.
   *Empfehlung:* vor dem nächsten Lauf `startklar` ausführen und die genannten Tage mit
   `historie-nachladen` laden. Nicht geprüft, weil echte Datenbanken tabu waren.
10. **E3 bis E11** der Entscheidungsvorlage (Routine-Regel, Haltedauer, Plätze,
    Reihenfolge, Börsenwert, ETF) sind weiter offen, Frist 15.01.2027. Die Vorschläge
    stehen dort. Ohne sie gibt es kein eingefrorenes Regelwerk für den Backtest.

## Prüfungen

Ausgangsmessung auf `fedf204`: 1920 bestanden, 1 durchgefallen, 12 abgewählt (`network`).
Durchgefallen war `test_latency_day_script.py::test_day_keeps_restarting_poll_until_end`
unter Volllast („91 s statt 128 s“). Allein wiederholt: bestanden.
