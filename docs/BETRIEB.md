# Betrieb eines Testlaufs

Der Testlauf läuft auf dem Laptop von A (BEREICH-A.md, Beschluss 5). Die
Windows-Aufgabenplanung ruft jede Stunde `lauf` auf. Verpasste Läufe holt
sie nach, sobald der Laptop wieder an ist.

## Einmalig

1. `.env` aus `.env.example` anlegen: `SEC_USER_AGENT` und `FINANCE_AI_BACKUP_DIR`.
   Das Backup-Ziel ist ein OneDrive-Ordner, die Datenbank selbst bleibt in `data/`.
2. Insider-Historie laden, erst die Quartale, dann die Tage seit dem letzten
   Quartal (für die Einstufung Routine/Opportunist, Beschluss 15):

   ```
   python -m finance_ai.betrieb historie-laden
   python -m finance_ai.betrieb historie-nachladen
   ```

3. Prüfen, ob alles stimmt:

   ```
   python -m finance_ai.betrieb startklar
   ```

   Jede Zeile beginnt mit `OK`, `WARNUNG` oder `FEHLT`. Bei `FEHLT` endet der
   Befehl mit Exit-Code 1, und der Testlauf wird noch nicht angelegt. Geprüft
   werden `SEC_USER_AGENT`, ob ein Wächter eingerichtet ist, dass die Datenbank nicht in OneDrive liegt, dass
   `FINANCE_AI_BACKUP_DIR` gesetzt ist und die jüngste Kopie sich zurückspielen
   lässt, ob die Insider-Historie für dieses Jahr Lücken hat und was fürs
   nächste Jahr noch fehlt, und bei laufenden Testläufen, ob die Regeln im
   Code noch dem eingefrorenen Stand entsprechen.
4. Regeln im Dashboard prüfen. Mit dem Anlegen werden sie eingefroren, zusammen
   mit den Regeln im Code (`decision/regelwerk.py`).
5. Testlauf anlegen:

   ```
   python -m finance_ai.betrieb testlauf-anlegen --id insider-91d --name "Insider, 91 Tage" --owner zaole05-stack
   ```

6. Nach dem ersten `lauf` noch einmal `startklar`: Erst dann gibt es eine
   Kopie, die sich probeweise zurückspielen lässt (Offen 8).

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
   einen Tag kommen die Tagesindizes der SEC dazu. Fehlen Tage in der
   Insider-Historie, wartet der Scan, und das Protokoll nennt die Tage und den
   Befehl zum Nachladen. Im Dezember sagt der Lauf, was vor dem 01.01. noch
   nachzuladen ist.
3. Stundenkurse der letzten 7 Tage für offene Signale, Bestände, den ETF,
   Orders der letzten 7 Tage und ältere, die noch auf ihren Ausführungskurs warten.
4. Entscheidung mit den eingefrorenen Regeln, zum Zeitpunkt „jetzt“.
5. Eine Zeile im Protokoll, auch bei Fehlern. Exit-Code 1 bei Fehler.
6. Der Schritt des Piloten, falls der Testlauf ein Konto hat ([PILOT.md](PILOT.md)).
7. Regime-Check: ordnet die Marktlage ein und speichert sie. Er beobachtet nur
   und wirkt auf keine Order. Er kommt zuletzt, damit seine Abrufe das Senden
   der Orders nicht verzögern. Die Zwischenspeicher `regime_prices.sqlite` und
   `macro.sqlite` liegen neben der Datenbank. Ohne `FRED_API_KEY` in `.env`
   rechnet er ohne Makrodaten. Scheitert ein Abruf, kommt „Regime: …“ in die
   Zeile des Laufs, die anderen Schritte bleiben unberührt.
8. Ein Lebenszeichen an den Wächter, falls eingerichtet.

Zum Regime-Check: Fällt Yahoo oder FRED dabei aus, steht im Protokoll
„FEHLER Regime: …“ und der Lauf endet mit Exit-Code 1, obwohl die Orders nicht
betroffen sind: Entscheidung und Pilot sind zu dem Zeitpunkt schon gelaufen. Ohne
`FRED_API_KEY` läuft der Check ohne Makrowerte, das ist kein Fehler.

Scheitert der Kursabruf, wird nicht entschieden. Sonst würden Signale wegen
eines Netzfehlers dauerhaft abgelehnt. Weichen die Regeln im Code vom Stand
beim Anlegen ab, verweigert die Entscheidung. Dann braucht es einen neuen
Testlauf oder die Änderung wird zurückgenommen.

Splits übernimmt nur der stündliche Lauf. „Kurse aktualisieren“ im Dashboard
lädt einen Ticker mit frischem Split nicht, er fehlt dort bis zum nächsten
Lauf. Sonst könnte ein Klick mitten in einem Lauf dessen Kauf verdoppeln.

Steht im Protokoll „Kursreihe angepasst, Faktor nicht eindeutig“, hat Yahoo die
Kurse eines Tickers stark geändert, aber nicht mit einem einheitlichen Faktor,
etwa weil die überlappenden Kurse verschieden stark abweichen. Der Ticker bekommt dann keine
neuen Kurse, und der Agent kauft ihn nicht („kein aktueller Kurs“). Die anderen
Ticker laufen weiter. Die Meldung kommt in jedem Lauf wieder, bis A den Faktor
von Hand setzt:

1. Verhältnis des Splits nachsehen, etwa in der Mitteilung der Firma. Der
   Faktor ist neuer Kurs durch alten, bei einem Split 2:1 also 0.5, bei einer
   Zusammenlegung 1:10 also 10.
2. `python -m finance_ai.betrieb kurse-faktor --ticker ABC --faktor 0.5`
   rechnet alle gespeicherten Kurse um und vermerkt den Faktor ab jetzt. Ältere
   Orders rechnen mit ihm um.
3. Im nächsten Lauf prüfen, dass die Meldung weg ist. Kommt sie wieder, passt
   der Faktor nicht. Ein falscher Faktor steckt danach in allen älteren Orders
   des Tickers, also vorher genau prüfen.

## Wächter

Ein Programm kann nicht selbst melden, dass es nicht läuft. Deshalb ruft jeder
Lauf am Ende eine Adresse bei einem Dienst außerhalb des Laptops auf. Bleibt
das 3 Stunden aus, schickt der Dienst einen Push (WEG-ZUM-ECHTEN-GELD.md,
Abschnitt 6).

Einrichten, einmalig durch A:

1. Konto bei [healthchecks.io](https://healthchecks.io) anlegen und einen
   Check erstellen: „Simple“, Period 1 Stunde, Grace Time 2 Stunden.
2. Dort unter „Integrations“ einen Push-Kanal fürs Handy verbinden.
3. Die Ping-Adresse als `FINANCE_AI_HEARTBEAT_URL` in `.env` eintragen. Wer sie
   kennt, kann selbst Lebenszeichen senden und so einen Ausfall verdecken.
   Deshalb wie ein Passwort behandeln.
4. Probe senden:

   ```
   python -m finance_ai.betrieb waechter-pruefen
   ```

   Ab dann wartet der Dienst auf das nächste Lebenszeichen. Läuft noch kein
   Testlauf, den Check dort pausieren.

Gut zu wissen:

- Das Lebenszeichen heißt nur, dass der Lauf bis zum Ende kam. Scheitern Scan
  oder Kurse, kommt es trotzdem, der Fehler steht im Protokoll. Einen Push bei
  mehreren Fehlern in Folge gibt es nur mit Pilot-Konto ([PILOT.md](PILOT.md)).
- Der Dienst kann nicht unterscheiden, ob der Laptop aus ist oder das Programm
  hängt. Ist der Laptop länger als 3 Stunden aus, kommt also auch ein Push.
- Es werden keine Daten über den Lauf gesendet, nur der Aufruf selbst.
- Kommt das Lebenszeichen nicht an, schreibt der Lauf das in seine Ausgabe.
  Am Ergebnis des Laufs ändert es nichts.
- Nach dem Ende des Testlaufs zuerst die Aufgabe in der Windows-Aufgabenplanung
  abschalten, dann den Check beim Dienst pausieren. Andersherum hebt der
  nächste Lauf die Pause wieder auf, und später kommt ein Fehlalarm.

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

- Feiertage kennt die Prüfung der Insider-Historie nicht. Ein Werktag ohne
  Tagesindex zählt erst als geladen, wenn ein späterer Tag veröffentlicht ist.
- Löscht die SEC eine Meldung, die im Tagesindex steht, lässt sie sich nicht
  nachladen. `historie-nachladen` nennt sie und wertet den Tag trotzdem als
  geladen, wenn er mindestens sieben Tage zurückliegt und höchstens drei
  Meldungen fehlen. Ihre Trades fehlen dann in der Einstufung.
- Die Auswertung (`evaluate`) gibt auch dem Kontroll-Portfolio ein Urteil. Dass
  es nicht fürs Urteil zählt, zeigt nur der Dashboard-Tab „Testläufe“ (B).
- Testläufe im Tab „Testläufe“ ansehen, nicht in der Übersicht. Der Tab
  „Einstellungen“ gilt nur für neue
  Testläufe und für die Übersicht, in der keine Testläufe mehr stehen.
- Der Börsenwert ist live und im Backtest die SEC-Aktienzahl mal Kurs. Ist die
  Aktienzahl unbekannt oder führt die SEC das Kürzel nicht bei dieser Firma,
  wird das Signal abgelehnt. Die Firmendaten liegen neben der Datenbank in
  `betrieb_firmen/` und werden nach einem Tag neu geladen.
- Scheitern in einem Scan die ersten 5 Abrufe bei der SEC und kam noch keine
  Antwort, bricht der Scan ab. Der nächste Lauf beginnt an derselben Stelle.
  Meldungen, die ankommen, sich aber nicht lesen lassen, stehen im Protokoll
  als „nicht lesbar“.
- Nach einer Pause von mehr als einer Woche `lauf` einmal von Hand starten und
  die stündliche Aufgabe solange anhalten. Der Lauf von Hand hat kein Zeitlimit.
- Das Ende des Testlaufs setzt niemand automatisch.
