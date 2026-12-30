# Umzug von Messung und Daytrader auf den alten Rechner

Stand 29.12.2026. Der alte Rechner läuft mit Windows und hängt am Kabel.

**Bedingung (Entscheidung vom 29.12.2026):** Kein gewerteter Lauf vor dem endgültigen Urteil
der Latenz-Messung. Die Termine unten gelten nur, wenn sie am 05.01. nicht OFFEN endet.

**Ziel:** Ab Montag, 11.01.2027, läuft der gewertete Daytrader-Lauf im Paper-Modus auf dem alten
Rechner. Die Latenz-Messung läuft dort weiter, weil der Daytrader seine Signale aus ihrer
Datenbank liest und die SEC nie selbst abfragt.

**Warum erst dann:** Die Messung läuft bis 05.01.2027 auf dem jetzigen Rechner. Ein Wechsel von
Rechner und Netz mitten im Lauf macht ihre Tage unvergleichbar. Der 06.01. ist im Code nur das
früheste Startdatum, ein späterer Start ist erlaubt.

## Zeitplan

| Wann | Was | Wer |
|---|---|---|
| bis 05.01. | Alter Rechner vorbereitet (Abschnitt 1 und 2), auf dem jetzigen Rechner ändert sich nichts | du |
| bis 05.01. | Code des Daytraders liegt auf `main` (Abschnitt 0) | du gibst frei, Claude pusht |
| Di 05.01., nach 22:15 Uhr | Messung endet. Noch nichts umschalten: `report` ist bis Mitternacht New Yorker Zeit gesperrt | |
| Mi 06.01., ab 06:00 Uhr | Urteil erzeugen und lesen. Bei OFFEN: Abschnitt 6, nicht umschalten | du |
| Mi 06.01., vor 14:00 Uhr | Umschalten (Abschnitt 3) | du |
| Mi 06.01. bis Fr 08.01. | Drei Probetage mit echten Paper-Orders (Abschnitt 4) | du startest, Claude liest die Protokolle |
| Wochenende 09./10.01. | Probetage auswerten, Konto leeren, Aufgabe einrichten (Abschnitt 5) | du |
| Mo 11.01. | Erster gewerteter Tag | läuft von selbst |
| Mo 08.02. | 20. Handelstag, Urteil. Bei OFFEN läuft es einmal weiter bis Di 09.03. | |

Die beiden Enddaten hat `handelstag_nach` aus dem Börsenkalender gerechnet (18.01. ist Feiertag).

## 0. Voraussetzung: Der Code muss auf `main` liegen

Der alte Rechner holt das Projekt von GitHub. Dort liegt bisher nur PR 83 (Schattenmodus, ohne
die Korrektur `f1a8687`). Alles Weitere liegt nur lokal auf `feat/daytrader`. Vor dem Umzug
müssen PR 83, PR 2 (Paper-Modus) und PR 3 (Doku) gepusht, geprüft (`/code-review`) und gemergt
sein. Jeder Push und jeder Merge braucht dein Ja.

Der Messcode (`src/finance_ai/latency`, `scripts/latency-day.ps1`,
`scripts/register-latency-task.ps1`) ist auf `main`, `docs/entscheidungsvorlage` und
`feat/daytrader` gleich (am 29.12. mit `git diff` geprüft). Die Messung läuft nach dem Umzug
also mit demselben Code weiter.

## 1. Alten Rechner einrichten (vor dem 05.01.)

- [ ] Windows-Updates einspielen, danach „Nutzungszeit“ auf 14:00 bis 23:00 Uhr stellen, damit
      Windows in dieser Zeit nicht neu startet.
- [ ] Energie: Ruhezustand und Standby bei Netzbetrieb auf „Nie“. Der Bildschirm darf ausgehen.
- [ ] Du bleibst angemeldet. Beide Aufgaben laufen nur in einer angemeldeten Sitzung
      (`LogonType Interactive`). Sperren ist in Ordnung, Abmelden nicht.
- [ ] Uhr: Zeitdienst an, `w32tm /query /status` zeigt eine Quelle und eine Abweichung unter
      einer Sekunde. Die Regeln „frisch ≤ 120 s“ und „verarbeitet ≤ 30 s“ hängen an der Uhr.
      Das Tagesskript der Messung stellt sie vor jedem Start, dafür braucht die Aufgabe
      Administratorrechte.
- [ ] Zeitzone wie auf dem jetzigen Rechner (deutsche Ortszeit). Die Aufgaben starten um
      14:00 Uhr Ortszeit und warten selbst auf 09:25 Uhr New Yorker Zeit.
- [ ] Git und Python ab 3.12 installieren. Der jetzige Rechner läuft mit 3.15; nimm dieselbe
      Fassung, damit die Tests dasselbe prüfen.

## 2. Projekt aufsetzen (vor dem 05.01., sobald `main` den Daytrader enthält)

```powershell
git clone <Adresse des Repos> C:\finance-AI
cd C:\finance-AI
py -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
```

- [ ] `pytest` endet ohne Fehler.
- [ ] `.env` aus `.env.example` anlegen. `SEC_USER_AGENT`, `ALPACA_API_KEY` und
      `ALPACA_SECRET_KEY` trägst du selbst ein, nicht in den Chat und nicht per Mail. Die
      Schlüssel gehören zum „Paper Only Account“ mit 5.000 USD.
- [ ] Verbindungstest gegen Alpaca: `.venv\Scripts\python -m pytest tests/test_broker_alpaca.py -m network`.
      Das läuft nur bei dir, Claude führt keine Netz-Tests aus.
- [ ] Noch keine Aufgabe einrichten.

## 3. Umschalten (Mi 06.01. zwischen 06:00 und 14:00 Uhr, oder später)

Erst das Urteil, dann der Umzug. Die Aufgabe der Messung startet um 14:00 Uhr und bei jeder
Anmeldung. Meldest du dich am Vormittag an, läuft ihr Skript schon unsichtbar und wartet auf
15:25 Uhr. Darum unten erst beenden, dann entfernen. Reicht die Zeit bis 14:00 Uhr nicht,
schalte an einem späteren Vormittag, am Abend oder am Wochenende um. Am Abend erst, wenn das
Skript fertig ist: Es lädt ab 22:12 Uhr noch Kurse und Insider-Daten, am 17.12. bis 23:09 Uhr.
Die Probetage und der Start am 11.01. verschieben sich dann mit.

Reihenfolge einhalten. Nie laufen Messung oder Daytrader auf beiden Rechnern zugleich: Zwei
Läufe gegen dasselbe Alpaca-Konto würden doppelt kaufen.

- [ ] Jetziger Rechner: Das Tagesprotokoll `data\logs\latency-2027-01-05.log` endet mit
      „Ende, poll“.
- [ ] Jetziger Rechner, ab Mi 06.01. um 06:00 Uhr: `.venv\Scripts\python -m finance_ai.latency report`
      schreibt das Urteil nach `docs\LATENZ-MESSUNG.md`. Lesen und die Datei sichern. Lautet es
      OFFEN, hier aufhören: Abschnitt 6. Nach der Verlängerung gelten Befehl und Datum aus
      Abschnitt 6.
- [ ] Nur beim Umschalten an einem Werktag nach 15:25 Uhr: Auch das Protokoll dieses Tages in
      `data\logs` enthält die Zeile „Ende, poll“. Sonst bricht der nächste Schritt das Laden ab.
- [ ] Jetziger Rechner, PowerShell als Administrator: Aufgabe beenden, dann entfernen. Entfernen
      allein beendet ein laufendes Skript nicht:

      ```powershell
      Stop-ScheduledTask -TaskName 'finance-AI Latenz-Messung'
      Unregister-ScheduledTask -TaskName 'finance-AI Latenz-Messung' -Confirm:$false
      ```

- [ ] Im selben Administratorfenster prüfen, dass nichts mehr läuft:

      ```powershell
      Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'latency-day\.ps1|finance_ai\.latency' -or ($_.Name -match '^(powershell|python|cmd)\.exe$' -and -not $_.CommandLine) } | Select-Object ProcessId, Name, CommandLine
      ```

      Erst kopieren, wenn die Ausgabe leer ist. Das gilt nur im Administratorfenster: Ein
      normales Fenster sieht die Befehlszeile der Messung nicht.
      - Zeile mit `latency-day.ps1` oder `finance_ai.latency`: mit `Stop-Process -Id <ProcessId>`
        beenden, dann neu prüfen.
      - Zeile ohne `CommandLine`: nichts beenden. Das Fenster hat keine Administratorrechte. Neu
        als Administrator öffnen und beide Schritte wiederholen.
- [ ] `data\latency.sqlite` und `data\prices_daily.sqlite` auf den alten Rechner nach
      `C:\finance-AI\data\` kopieren (USB-Stick oder Netzfreigabe). `data\logs` mitnehmen,
      damit die Protokolle der Messung beisammen bleiben. `.env` wird nicht kopiert.
- [ ] Alter Rechner: Größe der kopierten Dateien stimmt mit dem Original überein.
- [ ] Alter Rechner, PowerShell als Administrator: `scripts\register-latency-task.ps1`
- [ ] Die alte `latency.sqlite` auf dem jetzigen Rechner bleibt als Sicherung liegen und wird
      nicht mehr beschrieben.

Erst wenn der Hauptordner auf dem jetzigen Rechner nicht mehr misst, darf er auf `main`
wechseln. Vorher die uneingecheckten Kopien dort wegräumen (`docs/daytrader.html`, die zwei
Plandateien), sonst scheitert `git switch main`.

## 4. Probetage (Mi 06.01. bis Fr 08.01.)

Zweck: Der Alpaca-Adapter hat das echte Paper-Konto noch nie berührt. Die Probetage zeigen, ob
Kauf, Verkauf nach 30 Minuten, Räumen vor Börsenschluss und der Bestandsabgleich dort
funktionieren, bevor ein Tag zählt.

Jeden Probetag vor 15:25 Uhr von Hand starten, in einem eigenen Fenster, das offen bleibt:

```powershell
.venv\Scripts\python -m finance_ai.daytrader lauf --probe --modus paper --db data\daytrader-probe.sqlite --latenz-db data\latency.sqlite
```

- Die Probe schreibt in eine eigene Datenbank. Die gewertete `data\daytrader.sqlite` entsteht
  erst am 11.01.
- Die Messdatenbank wird nur lesend geöffnet. Der Entwurf verlangt für Proben eine Kopie, um
  die laufende Messung zu schützen. Nach ihrem Ende am 05.01. entfällt dieser Grund. **Das
  weicht vom Wortlaut des Entwurfs ab und braucht dein Ja.**
- Nach Börsenschluss: `bewerten` und `status`, beide mit `--db data\daytrader-probe.sqlite`.

Bestanden, wenn an den drei Tagen zusammen:

- [ ] mindestens ein Kauf und sein Verkauf ausgeführt und mit Erlös gebucht wurden,
- [ ] abends bei Alpaca kein Bestand übrig ist,
- [ ] kein Halt „Bestand weicht ab“ oder „Notverkauf prüfen“ ohne erkennbare Ursache stand,
- [ ] im Protokoll kein HTTP 429 (Abfragegrenze von Alpaca) steht,
- [ ] `status` zeigt, wie oft `kurs_zu_alt` einen Kauf verhindert hat.

Kommt in drei Tagen kein einziges Signal durch, ist nichts bewiesen. Dann eine weitere
Probewoche und Start am 18.01. fällt aus (Feiertag), also Di 19.01.

## 5. Gewerteter Start (Wochenende 09./10.01.)

- [ ] Alpaca-Dashboard: Haben die Probetage den Kontostand verändert, ein neues Paper-Konto mit
      5.000 USD anlegen. Zurücksetzen lässt sich ein Konto nicht mehr.
- [ ] Ein neues Konto hat neue Schlüssel: `ALPACA_API_KEY` und `ALPACA_SECRET_KEY` in der `.env`
      ersetzen, sonst handelt der Lauf auf dem alten Konto oder gar nicht.
- [ ] Verbindungstest aus Abschnitt 2 wiederholen, mit den Schlüsseln, die jetzt in der `.env` stehen.
- [ ] Auf diesem Konto: 5.000 USD, kein Bestand, keine offene Order.
- [ ] `data\daytrader.sqlite` gibt es noch nicht.
- [ ] `.venv\Scripts\python -m finance_ai.daytrader startfreigabe --urteil … --bestaetigen` mit dem
      endgültigen Urteil der Messung. Ohne Freigabe endet jeder gewertete Lauf sofort.
- [ ] PowerShell (ohne Administrator): `scripts\register-daytrader-task.ps1 -Modus paper`
- [ ] Ab jetzt `scripts\daytrader-day.ps1` nie von Hand starten: Jeder Start ohne `--probe` ist
      ein gewerteter Lauf.
- [ ] Mo 11.01. nach 22:15 Uhr: `status` zeigt den Tag im Paper-Modus.

## 6. Wenn die Messung am 05.01. OFFEN endet

Dann läuft sie bis 03.02.2027 auf dem jetzigen Rechner weiter, und der Daytrader wartet
(Entscheidung vom 29.12.2026). Kein Umzug vor dem Ende der Verlängerung. Danach gelten die
Abschnitte 3 bis 5 mit neuen Terminen. Das kostet vier Wochen, dafür misst die ganze Messung
auf demselben Gerät.

In Abschnitt 3 ändern sich dann zwei Punkte:

- Das Tagesprotokoll ist `data\logs\latency-2027-02-03.log`.
- Das endgültige Urteil schreibt ab Do 04.02.2027 um 06:00 Uhr
  `.venv\Scripts\python -m finance_ai.latency report --verlaengert`. Ohne `--verlaengert` wertet
  der Befehl nur bis 05.01. aus und meldet wieder OFFEN. Dieses Urteil ist endgültig, eine
  zweite Verlängerung gibt es nicht. Ein erneutes OFFEN hält den Umzug dann nicht mehr auf.

## Risiken

- **Rechner fällt aus, während Positionen offen sind.** Sie bleiben bei Alpaca liegen. Beim
  nächsten Start verkauft der Lauf sie („Bestand über Nacht“). Dauert der Ausfall länger:
  `notverkauf` von Hand, siehe `docs/BROKER.md`.
- **Alte Festplatte.** `data\daytrader.sqlite` und `data\latency.sqlite` einmal pro Woche am
  Wochenende sichern, wenn nichts läuft.
- **Niemand sieht den Rechner.** Der Halt steht nur im `status` und im Tagesprotokoll. Bis es
  eine Meldung per Mail gibt, jeden Abend `status` lesen.
