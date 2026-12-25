# Betriebsprobe 24.12.2026 bis 08.01.2027

Stand: 23.12.2026. Verantwortlich: A (@zaole05-stack).

## Zweck

Die Probe prüft den Betrieb, nicht die Strategie. Sie zeigt, ob der stündliche
Lauf über Feiertage, Jahreswechsel und Standby hinweg ohne Lücke und ohne
doppelte Orders arbeitet. Ob die Strategie Geld verdient, zeigt allein der
Backtest nach dem Einfrieren der Regeln (Entscheidungsvorlage, E3 bis E11).

**Die Probe ist keine Messung.** Dezember 2026 liegt im zurückgehaltenen
Zeitraum 2023 bis 2026. Deshalb gilt:

- Renditen, Trefferquoten und Vergleiche mit dem ETF werden nicht ausgewertet,
  nicht berichtet und nicht nach Tags aufgeschlüsselt.
- Das Dashboard wird nicht auf die Probe-Datenbank gerichtet.
- Kein Vorschlag aus der Entscheidungsvorlage wird mit Verweis auf die Probe
  geändert.
- Die Probe zählt für kein Kriterium aus WEG-ZUM-ECHTEN-GELD.md, Abschnitt 3.
  Sie prüft keinen Broker. Niemand verbucht sie später als „getestet“ für den
  Piloten.

## Aufbau

| Punkt | Wert |
|---|---|
| Code | Branch `test/alle-offenen-8`, Commit `866c818` (main mit #40 und #67, dazu #39, #44, #47, #55, #57, #58, #64, #65, #66, #68) |
| Prüfung des Codes | `pytest` vollständig: 1023 bestanden |
| Regel-Fingerabdruck | `efa03f4b8cf9…` |
| Ordner | eigener Worktree `finance-AI-probe` |
| Datenbank | eigene Datei, gesetzt über `FINANCE_AI_DB` |
| Backups | eigener Unterordner `probe/` in `FINANCE_AI_BACKUP_DIR` |
| Testlauf | ID `probe-2026-12`, Name „Betriebsprobe, keine Messung“ |
| Haltedauer | 2 Tage (`holding_days`, vor `testlauf-anlegen` gesetzt) |
| Ende | 08.01.2027 mit `testlauf-beenden` |

Getestet wird der Integrations-Branch, nicht main. Die späteren
Konfliktauflösungen auf main können abweichen. Der Commit bleibt deshalb für
die ganze Probe fest. Ändert ein Update den Regel-Fingerabdruck, verweigert
der Lauf die Entscheidung, und die Probe endet.

## Ablauf vor dem Start

1. Worktree auf Commit `866c818`, `.env` mit `SEC_USER_AGENT`,
   `FINANCE_AI_DB` und dem Backup-Unterordner.
2. `historie-laden --daten` auf die schon vorhandenen Quartalsdateien,
   danach `historie-nachladen` für die Tage seit dem letzten Quartal. Große
   Abrufe bei der SEC nur außerhalb des Fensters der Latenz-Messung
   (15:25 bis 22:15 deutscher Zeit an Handelstagen).
3. `holding_days=2` setzen, `startklar` ohne FEHLT.
4. `testlauf-anlegen`, ein `lauf` von Hand, `protokoll`, `backup-pruefen`.
5. Eigene Windows-Aufgabe „finance-ai Betriebsprobe“, stündlich, mit Nachholen
   nach Standby.

## Checkliste

Am Ende hakt A jeden Punkt mit Beleg aus `protokoll` oder der Datenbank ab.

- [ ] Jede Stunde mit offener Börse hat einen Lauf. Lücken sind erklärt.
- [ ] Nach Standby holt die Aufgabe den Lauf nach.
- [ ] 24.12. (Börse bis 19:00 deutscher Zeit), 25.12. und 01.01. (Börse zu):
      kein Fehler, keine Order zu einem alten Kurs.
- [ ] Jahreswechsel: Der Lauf nennt fehlende Tage der Historie und wartet, statt
      falsch einzustufen. Nach `historie-nachladen` geht er weiter.
- [ ] Keine Order doppelt, auch wenn zwei Läufe sich überschneiden.
- [ ] Verkäufe nach 2 Tagen werden zum nächsten Kurs ausgeführt, auch beim
      verzögerten Depot.
- [ ] Kursanpassungen (Split) werden übernommen oder sperren den Ticker mit
      klarer Meldung.
- [ ] Backups entstehen täglich, `backup-pruefen` spielt die jüngste zurück.
- [ ] Der Wächter meldet einen ausgefallenen Lauf (sobald eingerichtet).

Kommen über die Feiertage weniger als 5 Käufe zustande, wird das so
festgehalten. Die Regeln werden dafür nicht gelockert.

## Abbruch

- Ein Fehler im Code: mit `bugfix` protokollieren, beheben, weiterlaufen. Ändert
  die Behebung den Regel-Fingerabdruck, endet die Probe.
- Die Latenz-Messung meldet Drosselung durch SEC oder Yahoo: Probe anhalten.
  Probe und Messung teilen sich `SEC_USER_AGENT` und die IP-Adresse, und die
  Messung hat Vorrang.
- Die Probe-Datenbank landet im Backup-Ordner des echten Testlaufs: anhalten und
  die Kopien verschieben. Der Ordner ist die Lesekopie des Teams.

## Danach

Ein kurzer Bericht nur zur Technik: Checkliste, Lücken, Fehler, Behebungen.
Keine Zahlen zu Gewinn oder Verlust.
