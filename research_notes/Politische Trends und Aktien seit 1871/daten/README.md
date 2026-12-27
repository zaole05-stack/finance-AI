# Daten zu den Basisraten 1871–2026

Hier liegen nur die eigenen Auswertungen. Auf sie stützt sich
`src/finance_ai/regime/basisraten.csv`:

- `bears_realTR_zigzag20.csv`, `bears_nominalprice_zigzag20.csv`: Bärenmärkte (≥ 20 % Rückgang)
- `baserates_bears_by_split.csv`, `baserates_cape_quintiles.csv`,
  `baserates_cape_quintiles_expanding.csv`, `baserates_cpi_regime_forward.csv`: Basisraten

## Was fehlt und warum

Das Repo ist öffentlich. Rohdaten ohne klare Lizenz werden deshalb nicht mitverteilt.
Wer nachrechnen will, legt sie in einen Ordner `D` und startet
`python skripte/bears.py D` und danach `python skripte/base.py D`.

| Datei in `D` | Quelle |
|---|---|
| `ie_data_new.xls` | Robert J. Shiller, `ie_data.xls` von [shillerdata.com](https://shillerdata.com/). Keine ausdrückliche Lizenz. |
| `cpi.csv` | FRED, Reihe [CPIAUCNS](https://fred.stlouisfed.org/series/CPIAUCNS), CSV-Download |
| `usrec.csv` | FRED, Reihe [USREC](https://fred.stlouisfed.org/series/USREC), CSV-Download |
| `gspc.json` | Yahoo-Chart-API für `^GSPC`, Tageswerte, für den laufenden Monat |

Die Skripte bilden nur den Stand vom Dezember 2026 nach: `ie_data.xls` bis einschließlich
Dezember 2026, `cpi.csv` mit dem Novemberwert 2026, `gspc.json` mit den Tageskursen vom
1. bis 23. Dezember 2026. Die Korrekturen der letzten Monate sind fest auf diese Monate
geschrieben. Mit neueren Dateien bricht `bears.py` ab, statt echte Werte zu überschreiben.

`skripte/bears.py` schreibt daraus `shiller_extended_monthly.csv`, die verlängerte
Monatsreihe. Mit ihr arbeiten `skripte/base.py` und die Gegenrechnungen in
`skripte/abgleich/`. Wie die Monatsreihe verlängert wird, steht in
`../basisraten_150_jahre.md`. Den Stand der Daten vom Dezember 2026 gibt dieselbe
Notiz wieder.
