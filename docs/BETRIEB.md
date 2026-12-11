# Betrieb eines Testlaufs

Der Testlauf läuft auf dem Laptop von A (BEREICH-A.md, Beschluss 5). Die
Windows-Aufgabenplanung ruft jede Stunde `lauf` auf. Verpasste Läufe holt
sie nach, sobald der Laptop wieder an ist.

## Einmalig

1. `.env` aus `.env.example` anlegen: `SEC_USER_AGENT` und `FINANCE_AI_BACKUP_DIR`.
   Das Backup-Ziel ist ein OneDrive-Ordner, die Datenbank selbst bleibt in `data/`.
2. Regeln im Dashboard prüfen. Mit dem Anlegen werden sie eingefroren, zusammen
   mit den Regeln im Code (`decision/regelwerk.py`).
3. Testlauf anlegen:

   ```
   python -m finance_ai.betrieb testlauf-anlegen --id insider-91d --name "Insider, 91 Tage" --owner zaole05-stack
   ```

## Aufgabenplanung

In PowerShell, im Projektordner:

```powershell
$repo = (Get-Location).Path
$action = New-ScheduledTaskAction -Execute "$repo\.venv\Scripts\python.exe" -Argument "-m finance_ai.betrieb lauf --testlauf insider-91d" -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Hours 1)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
Register-ScheduledTask -TaskName "finance-ai Testlauf" -Action $action -Trigger $trigger -Settings $settings
```

- `-StartWhenAvailable` holt einen verpassten Start nach.
- `-MultipleInstances IgnoreNew` verhindert zwei Läufe gleichzeitig.
- Die Aufgabe läuft nur, wenn A angemeldet ist. Läufe ohne Anmeldung brauchen
  ein gespeichertes Passwort in der Aufgabenplanung. Das richtet A selbst ein.

## Was ein Lauf tut

1. Tägliches Backup, falls fällig. Danach werden alte Tageskopien gelöscht:
   Die letzten 7 Tage bleiben vollständig, davor bleibt je Kalenderwoche die
   jüngste Kopie. Kopien `vor_migration` werden nie gelöscht.
2. Scan der Form-4-Meldungen seit dem letzten gelungenen Scan. Für Lücken über
   einen Tag kommen die Tagesindizes der SEC dazu.
3. Stundenkurse der letzten 7 Tage für offene Signale, Bestände und den ETF.
4. Entscheidung mit den eingefrorenen Regeln, zum Zeitpunkt „jetzt“.
5. Eine Zeile im Protokoll, auch bei Fehlern. Exit-Code 1 bei Fehler.

Scheitert der Kursabruf, wird nicht entschieden. Sonst würden Signale wegen
eines Netzfehlers dauerhaft abgelehnt. Weichen die Regeln im Code vom Stand
beim Anlegen ab, verweigert die Entscheidung. Dann braucht es einen neuen
Testlauf oder die Änderung wird zurückgenommen.

## Kontrolle

```
python -m finance_ai.betrieb protokoll --testlauf insider-91d
```

Zeigt die letzten Läufe und alle Bug-Fixes des Testlaufs.

## Bug-Fix am laufenden Test

Tut der Code nicht, was die Regel sagt, darf er korrigiert werden (BEREICH-A.md,
Beschluss 2). Jede Korrektur kommt ins Protokoll:

```
python -m finance_ai.betrieb bugfix --testlauf insider-91d --regel Insider.Mindestbetrag --grund "Meldung in EUR als USD gerechnet" --commit 1a2b3c4
```

Einträge lassen sich nicht ändern oder löschen. Ein Eintrag hebt die Sperre bei
geänderten Regeln im Code **nicht** auf: Wer die Regel selbst ändert, braucht
einen neuen Testlauf.

## Backup prüfen

```
python -m finance_ai.betrieb backup-pruefen
```

Spielt die jüngste Kopie aus `FINANCE_AI_BACKUP_DIR` in einen Wegwerf-Ordner
zurück und prüft sie. Die laufende Datenbank wird nicht berührt. Einmal vor dem
Teststart mit der OneDrive-Kopie ausführen (BEREICH-A.md, Offen 8).

## Testlauf beenden

```
python -m finance_ai.betrieb testlauf-beenden --testlauf insider-91d --bestaetigen
```

Endgültig. Danach gibt es keine Entscheidungen mehr. Die Aufgabe in der
Windows-Aufgabenplanung muss A selbst abschalten.

## Bekannte Lücken

- Routine-Ausschluss wirkt noch nicht: Kein Signal bekommt einen Tag zum
  Handelsmuster, und `insider_trades` ist leer. Es fehlen ein Befehl zum
  Vorab-Laden der Historie (A), die Owner-CIK in `data/form4.py` (B) und die
  Einstufung im Lauf (BEREICH-A.md, Offen 10). Bis dahin lässt der Tag-Filter
  alle Signale durch, und das Kontroll-Portfolio bleibt leer.
- Die Auswertung rechnet noch alle Portfolios eines Testlaufs gleich. Dass das
  Kontroll-Portfolio nicht fürs Urteil zählt, steht in `run_portfolios`, wird
  aber noch nicht gelesen (B).
- Das Dashboard zeigt keine Testläufe. Der Tab „Einstellungen“ ändert nicht die
  Entscheidungen eines laufenden Testlaufs, wohl aber die Übersicht: Sie rechnet
  mit den aktuellen Einstellungen (ETF, Startkapital, Kosten, Teststart), nicht
  mit den eingefrorenen (BEREICH-A.md, Offen 7).
- Der Börsenwert kommt live aktuell von Yahoo, im Backtest aus SEC-Aktienzahl
  mal Kurs. Das ist nicht dieselbe Regel.
- Das Ende des Testlaufs setzt niemand automatisch.
