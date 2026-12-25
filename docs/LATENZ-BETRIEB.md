# Latenz-Messung: Betrieb

Misst vier Wochen lang, wie schnell Insider-Käufe aus dem Atom-Feed der SEC bei
uns ankommen und wie sich der Kurs danach bewegt. Das Urteil (WEITER,
VERWORFEN oder OFFEN) ist vorab festgelegt:
[Plan](plans/2026-12-06-latenz-messung.md).

**Automatisch:** Die Windows-Aufgabe „finance-AI Latenz-Messung“ erledigt den
ganzen Tag. Einrichten in einer PowerShell, die als Administrator läuft, mit
`scripts\register-latency-task.ps1`: Die Aufgabe läuft mit höchsten Rechten,
damit sie vor jedem `poll` die Uhr stellen kann (`w32tm /resync`). Sie startet
Montag bis Freitag um 14:00, wartet auf 09:25 ET und lässt `poll` bis 16:05 ET
laufen. Bricht `poll` ab, startet sie es nach 60 s neu, bis 16:05 ET. Danach
folgen `prices` und `owners`. Der Rechner bleibt dabei wach, muss aber
eingeschaltet, angemeldet und am Netz sein. Protokoll:
`data\logs\latency-JJJJ-MM-TT.log`. Lief `poll` nicht bis zum Ende, endet die
Aufgabe mit Ergebnis 1 (in der Aufgabenplanung als „Letztes Ergebnis“ sichtbar).
Die Aufgabe startet außerdem bei jeder Anmeldung: Nach einem Neustart am
Nachmittag läuft der Tag weiter, nach 16:05 ET laufen wenigstens `prices` und
`owners` nach. Ist der Tag schon fertig, beendet sie sich sofort. Wer die Aufgabe
vor diesem Auslöser eingerichtet hat, ruft das Skript erneut als Administrator auf.

Von Hand, an jedem Handelstag von 09:25 bis 16:05 ET (15:25–22:05 MEZ):

```powershell
.venv\Scripts\python -m finance_ai.latency poll --until 16:05
```

Nach 16:10 ET am selben Tag (Yahoo hat Minutenkurse nur für kurze Zeit):

```powershell
.venv\Scripts\python -m finance_ai.latency prices
```

Danach die Insider der Käufe nachladen (höchstens 2 Abrufe/s, stört `poll`
nicht):

```powershell
.venv\Scripts\python -m finance_ai.latency owners
```

Einmalig vor dem Bericht die Vorgeschichte der Insider aus den
Quartalsdatensätzen der SEC laden (für die Nebenauswertung nach Insider-Typ,
[Plan](plans/2026-12-06-insider-typ.md)):

```powershell
.venv\Scripts\python -m finance_ai.latency history --from 2023q1 --to 2026q3
```

Ab Januar 2027 mit `--to 2026q4` wiederholen, sobald die SEC das Quartal
veröffentlicht. Bis dahin stehen Käufe aus 2027 im Bericht unter „Daten fehlen“.

Ab dem 06.01.2027 (Messzeitraum 07.12.2026 bis 05.01.2027), schreibt
`docs/LATENZ-MESSUNG.md`. Vorher bricht `report` ab: kein früher Blick.

```powershell
.venv\Scripts\python -m finance_ai.latency report
```

Lautet das Urteil „Offen“, läuft die Messung weiter bis zum 03.02.2027. Ab dem
04.02.2027 dann `report --verlaengert`.

Rechner und Netz müssen während `poll` durchlaufen, Energiesparmodus aus.
`poll` prüft beim Start die Uhr gegen die SEC und bricht ab, wenn sie mehr als
2 s abweicht (vorher `w32tm /resync` als Administrator hilft). Zwei Threads
fragen versetzt ab, zusammen alle 0,5 s; hängende Abrufe brechen nach 2 s ab. Die Daten liegen in `data/latency.sqlite` (nicht committet).
Der Bericht zeigt je Tag die Fehlerquote der Abrufe und markiert gestörte Tage
(über 5 min blind; die Fehlerquote zählt nicht, die SEC liefert den Feed oft
erst nach Sekunden). Blind zählt nur in der Handelszeit, dort aber jede Lücke:
später Start, Absturz, Neustart, ein Tag ganz ohne Lauf. Das Urteil zählt trotzdem alle Tage;
das Urteil ohne gestörte Tage ist nur eine Nebenangabe.
