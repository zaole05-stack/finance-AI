# EDGAR-Nachlauf: Signalmenge April bis September 2026

Stand: 2026-12-11 · Bereich A (@zaole05-stack) · Branch `feat/nachlauf-signalmenge`

Reine Zählung. Keine Rendite, kein Kurserfolg, kein Vergleich mit einem ETF.

**Einordnung.** `docs/BEREICH-A.md` (Offen 4, Stand 2026-12-10) sagt, der
Datencheck von B ersetze die Zählung und ein eigener Nachlauf entfalle. Diese
Zählung war da schon gebaut. Sie liefert, was dort als „noch nicht abgezogen“
steht: die Aufteilung in Routine, opportunistisch und nicht einstufbar. Ob
der Befehl im Projekt bleibt, entscheidet A: Er bleibt (14.12.2026, Nachtrag in
BEREICH-A.md, Offen 4).

## Befehl

```
python -m finance_ai.betrieb --db data/nachlauf.sqlite historie-laden --von 2023q1 --bis 2026q3
python -m finance_ai.nachlauf --von 2026q2 --bis 2026q3 --historie data/nachlauf.sqlite --ausgabe data/nachlauf-2026q2-q3.md
```

Die Historie liegt in einer eigenen Datenbank, nicht in der des Testlaufs.
Die Zählung öffnet sie nur lesend.

## Was die Zählung zeigt

1. **Die Menge reicht in jeder Woche.** Das Haupt-Portfolio bekommt im Median
   46 Signale pro Woche (Mittel 50,6) aus im Median 34 verschiedenen Aktien
   (Mittel 36,8). Die schwächste Woche (ab 13.07.) hat 13 Signale aus
   11 Aktien. Keine Woche ist leer. Daraus schließe ich, dass 10 Plätze sich
   schnell füllen. Gemessen ist das nicht: Die Zählung bildet den Zustand des
   Portfolios nicht ab (siehe Grenzen).
2. **Die Menge schwankt um den Faktor 9.** 13 Signale in der Woche vom
   13.07., 116 in der Woche vom 18.05. Die Spitzen liegen Mitte Mai und
   Mitte August. Vermutlich sind das die offenen Handelsfenster nach den
   Quartalszahlen. Geprüft habe ich das nicht.
3. **Der Routine-Ausschluss nimmt 4 % weg.** Von 1.369 Signalen im Segment
   sind 59 Routine, 123 opportunistisch und 1.187 nicht einstufbar (87 %).
   Das Haupt-Portfolio kauft also fast alles. Opportunistische Käufe gibt es
   knapp 5 pro Woche.
4. **Bei 21 % der Signale ist der Börsenwert unbekannt.** 536 von 2.580. Nach
   dem Code des Backtests fehlt dann fast immer die Aktienzahl in den
   SEC-Daten. Im Betrieb fragt die Entscheidung Yahoo. Die beiden Wege
   behandeln diese Signale verschieden.

## Grenzen

- Der Börsenwert ist gerechnet wie im Backtest (Aktienzahl der SEC mal
  damaliger Kurs), nicht wie im Betrieb (Yahoo).
- Das Höchstalter von 3 Tagen und fehlende Stundenkurse sind nicht abgezogen.
  Im Betrieb fallen dadurch weitere Signale weg.
- Bei Meldungen mehrerer Insider gilt: opportunistisch vor Routine vor nicht
  einstufbar. Das ist eine Festlegung aus dem Plan zur Latenz-Messung, kein
  Teambeschluss.
- Die Historie enthält Käufe und Verkäufe am Markt (Codes P und S) aus
  2023q1 bis 2026q3. Für Signale aus 2026 liest die Einstufung die Jahre
  2023 bis 2025.
- Eine Korrektur (4/A) wiederholt Trades in der Historie. Berichtigt sie das
  Handelsdatum in einen anderen Monat, bleiben beide Monate stehen. Die Person
  wirkt dann eher wie ein Routine-Händler. Wie oft das vorkommt, ist nicht
  gezählt.
- Zwei Läufe. Im ersten scheiterten Kursabrufe für zwei Signale, weil eine
  Leseabfrage von mir den Kursspeicher 17 Sekunden sperrte. Der zweite Lauf hatte keinen
  gescheiterten Abruf. Die Zahlen unten stammen aus dem zweiten Lauf. Sie
  unterscheiden sich vom ersten nur in einer Zeile (116 statt 118 Signale mit
  Börsenwert aus dem gemeldeten Kaufpreis).

## Ausgabe des Befehls

Reine Zählung nach docs/BEREICH-A.md, offener Punkt 4. Keine Rendite, kein Kurserfolg.

### Weg der Meldungen durch die Filter

| Stufe | Anzahl |
|---|---:|
| Form 4 im Zeitraum | 83353 |
| erfüllen die Regeln des Insider-Experten (ohne Branche) | 2905 |
| davon ohne Firmendaten der SEC | 0 |
| Signale (Branche zulässig) | 2580 |
| davon Börsenwert unbekannt | 536 |
| davon Börsenwert über 2 Mrd. USD | 675 |
| davon Börsenwert bis 2 Mrd. USD | 1369 |
| … Routine (im Haupt-Portfolio ausgeschlossen) | 59 |
| … opportunistisch | 123 |
| … nicht einstufbar | 1187 |

Börsenwert aus dem gemeldeten Kaufpreis statt aus dem Schlusskurs: 116 Signale.

### Signale pro Woche

Nur ganze Kalenderwochen. „Aktien“ sind verschiedene Kürzel je Woche.

| Gruppe | Wochen | Summe | Mittel | Median | Min. | Max. | Wochen ohne Signal | Aktien im Mittel | Aktien Min. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| alle Signale | 25 | 2501 | 100.0 | 93.0 | 25 | 219 | 0 | 68.5 | 20 |
| Börsenwert bis Grenze | 25 | 1323 | 52.9 | 48.0 | 15 | 118 | 0 | 38.7 | 13 |
| Haupt-Portfolio | 25 | 1265 | 50.6 | 46.0 | 13 | 116 | 0 | 36.8 | 11 |

### Je Woche

| Montag | alle Signale | Börsenwert bis Grenze | Haupt-Portfolio |
|---|---:|---:|---:|
| 06.04.2026 | 46 | 23 | 22 |
| 13.04.2026 | 37 | 20 | 18 |
| 20.04.2026 | 47 | 19 | 19 |
| 27.04.2026 | 84 | 59 | 55 |
| 04.05.2026 | 102 | 30 | 27 |
| 11.05.2026 | 219 | 101 | 96 |
| 18.05.2026 | 209 | 118 | 116 |
| 25.05.2026 | 110 | 59 | 59 |
| 01.06.2026 | 135 | 61 | 57 |
| 08.06.2026 | 144 | 69 | 65 |
| 15.06.2026 | 124 | 67 | 62 |
| 22.06.2026 | 85 | 33 | 33 |
| 29.06.2026 | 41 | 16 | 16 |
| 06.07.2026 | 32 | 20 | 19 |
| 13.07.2026 | 25 | 15 | 13 |
| 20.07.2026 | 49 | 40 | 40 |
| 27.07.2026 | 44 | 29 | 26 |
| 03.08.2026 | 93 | 45 | 44 |
| 10.08.2026 | 173 | 81 | 77 |
| 17.08.2026 | 158 | 99 | 97 |
| 24.08.2026 | 127 | 77 | 75 |
| 31.08.2026 | 115 | 67 | 64 |
| 07.09.2026 | 84 | 48 | 46 |
| 14.09.2026 | 127 | 82 | 78 |
| 21.09.2026 | 91 | 45 | 41 |
