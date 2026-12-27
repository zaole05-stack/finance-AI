# US-Bärenmärkte und Regime-Basisraten 1871–2026 (Shiller-Monatsdaten, real Total Return) + freie Langfrist-Datensätze für einen Prüf-Agenten

Methodik (gilt für **alle** Zahlen ohne Literaturquelle = eigene Berechnung, Stand 23.12.2026):
- **Primärdaten:** Robert J. Shiller, `ie_data.xls`, aktuelle Fassung von [shillerdata.com](https://shillerdata.com/) (verlinkt von [Yale, Shiller-Datenseite](http://www.econ.yale.edu/~shiller/data.htm); die direkt unter `econ.yale.edu/~shiller/data/ie_data.xls` liegende Datei ist veraltet, zuletzt gespeichert 17.09.2023). Die verwendete Datei wurde am 04.12.2026 gespeichert und reicht von **Jan 1871 bis Dez 2026** (1 872 Monate). Shiller-Fußnoten in der Datei: „Dec price is Dec 3rd close“, „Nov/Dec CPI estimated“, „Dec GS10 is Dec 3rd value“; Dividenden und Gewinne enden im Sep 2026.
- **Kurs = Monatsdurchschnitt der täglichen Schlusskurse** (S&P Composite; vor 1926 Cowles-Rekonstruktion), **kein** Monatsend- oder Intraday-Wert. Real = deflationiert mit Shillers CPI. **Real Total Return (rTR)** = Shillers Spalte „Real Total Return Price“ (Dividende D/12 monatlich reinvestiert). Nominaler TR = rTR × CPI. Langfristzins = Shillers GS10-Spalte.
- **Wichtige Datenqualitäts-Hinweise (Shiller selbst):** Dividenden und Gewinne vor 1926 stammen von Cowles and Associates (*Common Stock Indexes*, 1939), **aus Jahresdaten interpoliert**; ab 1926 S&P-Vierquartalssummen, linear auf Monate interpoliert. CPI-U (BLS) erst ab 1913; **davor Warren-Pearson-Preisindex (Großhandelspreise)**, angekettet im Jan 1913 — [Shiller, Yale-Datenseite](http://www.econ.yale.edu/~shiller/data.htm); [shillerdata.com](https://shillerdata.com/). Folge: „CPI-Inflation“ vor 1913 ist Großhandelsinflation (deutlich volatiler), monatliche TR-Werte vor 1926 sind geglättet.
- **Verlängerung/Korrektur der letzten Monate (exakt):** (1) Nov 2026 CPI: Shillers Schätzwert 337,797 ersetzt durch den veröffentlichten BLS-Wert **336,040** (CPIAUCNS, unbereinigt wie bei Shiller, [FRED](https://fred.stlouisfed.org/series/CPIAUCNS)); (2) Dez 2026 CPI (noch nicht veröffentlicht) = Nov-Wert fortgeschrieben; (3) Dez 2026 Kurs: Shillers „3.-Dezember-Schluss“ (7 405,98) ersetzt durch den **Mittelwert der Yahoo-^GSPC-Tagesschlüsse 01.–23.12.2026 = 7 214,79** (16 Handelstage; 22.12. fehlt bei Yahoo, 23.12. ist Intraday-Stand), Quelle `https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC`; Yahoo-Monatsmittel Okt/Nov 2026 stimmen mit Shiller exakt überein (7 726,69 / 7 390,20); (4) Dividenden Okt–Dez 2026: letzte Shiller-Monatsdividende (Sep 81,99) mit dem letzten Monatszuwachs (+0,32) fortgeschrieben; (5) rTR ab Okt 2026 mit Shillers Formel neu verkettet: rTR_t = rTR_{t−1} · (P_t + D_t/12)/P_{t−1} · CPI_{t−1}/CPI_t. CAPE für Dez bleibt Shillers Wert (38,33, auf Basis 3.12.); mit Dez-Durchschnittskurs ≈ **37,3**.
- **NBER-Rezessionen:** USREC ([FRED](https://fred.stlouisfed.org/series/USREC)), monatlich ab Dez 1854, abgeleitet aus der [NBER-Chronologie](https://www.nber.org/research/data/us-business-cycle-expansions-and-contractions). „Überlappung“ = mindestens ein Rezessionsmonat zwischen Peak- und Tiefmonat (inklusive).
- **Bankenkrise:** Variable `crisisJST` aus dem [Jordà-Schularick-Taylor Macrohistory Database R6](https://www.macrohistory.net/database/); US-Krisenjahre dort: **1873, 1893, 1907, 1930, 1984, 2007**. Flag „ja“, wenn ein Krisenjahr zwischen Peak- und Tiefjahr liegt.
- **Bärenmarkt-Algorithmus:** Zickzack mit symmetrischer 20 %-Schwelle auf der jeweiligen Monatsreihe (Peak → Rückgang ≥ 20 % → Tief bestätigt, sobald ≥ 20 % Erholung vom Tief). Damit werden auch Bären *innerhalb* eines langen Drawdowns erfasst (z. B. 1929 und 1930–32 getrennt, weil die Monatsmittel Nov 1929 → Apr 1930 um > 20 % stiegen). **Erholung** = Monate vom Peak-Monat bis zum ersten Monat, in dem die Reihe wieder ≥ Peak-Niveau liegt (bei Nicht-ATH-Peaks: zurück zum eigenen Peak, nicht zum Allzeithoch). „Monate bis Tief“ = Kalendermonate Peak → Tief.
- Skripte: `skripte/bears.py`, `skripte/base.py`. CSV-Ausgaben (in `daten/`; die verlängerte Monatsreihe und die Rohdaten liegen nicht im Repo, siehe `daten/README.md`): `bears_realTR_zigzag20.csv`, `bears_nominalprice_zigzag20.csv`, `baserates_bears_by_split.csv`, `baserates_cape_quintiles.csv`, `baserates_cape_quintiles_expanding.csv`, `baserates_cpi_regime_forward.csv`, `shiller_extended_monthly.csv` (verlängerte Monatsreihe).

## (1) Alle US-Aktienrückgänge ≥ 20 % 1871–2026 (real Total Return und nominaler Kurs), mit Bewertung, Inflation, Rezession, Auslöser

### Takeaway
In Shillers Monatsdaten gibt es **21 Bärenmärkte ≥ 20 % im realen Total Return** und **23 im nominalen Kurs** seit 1871. 17 Episoden haben in beiden Listen (nahezu) dieselben Peak-Monate, 3 überlappen mit verschobenen Daten (nominal 1872/real 1876, 1892, nominal 1909/real 1911). Nur real: 1980–82. Nur nominal: 1881–85, 1887–90, 1932–33. In der Deflationsära vor 1900 gab es viele nominale Bären mit kaum realem Verlust (1872–77: −47 % nominal, real TR am Tief −1 %); in Inflationsphasen (1916–17, 1946–48, 1973–74, 1980–82, 2021–22) war der reale TR-Verlust **tiefer** als der nominale Kursverlust. 14 von 21 realen Bären überlappten mit einer NBER-Rezession, 4 mit einer JST-Bankenkrise. Monatsmittel glätten: 2020 (−19,1 %), 1990 (−16,1 %), 1966 (−18,1 %) und 1998/2011/2018/2025 (−11 bis −12 %) zählen hier **nicht** als Bären.

### Cited Findings

**Tabelle A – Bärenmärkte im realen Total Return (Zickzack 20 %, Monatsmittel, eigene Berechnung)**

| # | Peak | Tief | Tiefe rTR | Tiefe nom. Kurs (gleiche Monate) | Monate bis Tief | Monate bis Erholung nom. Kurs | Monate bis Erholung rTR | CAPE am Peak | CPI yoy Peak → Tief | NBER-Rezession | JST-Bankenkrise | Auslöser-Kategorie (Quelle/Einordnung) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1876-06 | 1877-06 | −28,5 % | −34,2 % | 12 | 39 | 21 | n/a (CAPE ab 1881) | −9,4 % → 0,0 % (WPI) | ja | nein (Krise 1873 davor) | Deflation/Depression (Nachwirkung Panik 1873) – eigene Einordnung |
| 2 | 1892-05 | 1893-07 | −23,0 % | −25,0 % | 14 | 79 | 38 | 19,9 | −11,9 % → 0,0 % (WPI) | ja | ja (1893) | Kredit-/Bankenkrise (Panik 1893), Deflation |
| 3 | 1902-08 | 1903-10 | −26,2 % | −29,1 % | 14 | 31 | 29 | 23,2 | +4,9 % → −6,5 % (WPI) | ja | nein | Bewertung (Fusionswelle 1901) / Liquidität – eigene Einordnung |
| 4 | 1906-09 | 1907-11 | −36,7 % | −37,7 % | 14 | 35 | 32 | 19,2 | +3,4 % → +1,1 % (WPI) | ja | ja (1907) | Kredit-/Bankenkrise — [Fed History: Panic of 1907](https://www.federalreservehistory.org/essays/panic-of-1907) |
| 5 | 1911-06 | 1914-12 | −20,5 % | −24,0 % | 42 | 63 | 52 | 15,3 | −11,5 % → +1,0 % | ja | nein | Krieg (Ausbruch 1. Weltkrieg 1914) + Rezession 1913–14 – eigene Einordnung |
| 6 | 1916-11 | 1917-12 | **−39,4 %** | −33,4 % | 13 | 98 | 93 | 12,1 | +11,7 % → +18,1 % | nein | nein | Krieg + Inflation (US-Kriegseintritt 1917) – eigene Einordnung |
| 7 | 1919-07 | 1920-12 | −29,7 % | −28,4 % | 17 | 64 | 32 | 7,1 | +15,2 % → +2,6 % | ja | nein | Inflation/Straffung → Deflation 1920–21 – eigene Einordnung |
| 8 | 1929-09 | 1929-11 | −33,8 % | −34,2 % | 2 | 300 | 86 | 32,6 | 0,0 % → +0,6 % | ja | nein | Bewertungsblase + Straffung — [Fed History: Stock Market Crash of 1929](https://www.federalreservehistory.org/essays/stock-market-crash-of-1929) |
| 9 | 1930-04 | 1932-06 | **−72,6 %** | **−81,3 %** | 26 | 272 | 71 | 25,8 | +0,6 % → −9,9 % | ja | ja (1930) | Deflation/Depression + Bankenkrise — [Fed History: Great Depression](https://www.federalreservehistory.org/essays/great-depression); [Banking Panics of 1930–31](https://www.federalreservehistory.org/essays/banking-panics-1930-31) |
| 10 | 1934-02 | 1935-03 | −24,1 % | −25,7 % | 13 | 18 | 18 | 13,9 | +4,7 % → +3,0 % | nein | nein | unklar/politisch (New-Deal-Unsicherheit) – eigene Einordnung, nicht belegt |
| 11 | 1937-02 | 1938-04 | −41,8 % | −45,4 % | 14 | 110 | 98 | 22,2 | +2,2 % → −0,7 % | ja | nein | Straffung (Geld- und Fiskalpolitik) ohne hohe Inflation — [Fed History: Recession of 1937–38](https://www.federalreservehistory.org/essays/recession-of-1937-38) |
| 12 | 1939-10 | 1942-04 | −37,7 % | −39,2 % | 30 | 57 | 56 | 16,8 | 0,0 % → +12,6 % | nein | nein | Krieg (2. Weltkrieg) – eigene Einordnung |
| 13 | 1946-04 | 1948-02 | −35,4 % | −24,4 % | 22 | 50 | 54 | 16,0 | +3,4 % → +9,3 % | nein* | nein | Nachkriegsinflation (Ende Preiskontrollen; Zinsbindung bis zum [Treasury-Fed Accord 1951](https://www.federalreservehistory.org/essays/treasury-fed-accord)) – eigene Einordnung |
| 14 | 1961-12 | 1962-06 | −21,8 % | −22,5 % | 6 | 21 | 17 | 22,0 | +0,7 % → +1,3 % | nein | nein | Bewertung („Kennedy Slide“) – eigene Einordnung |
| 15 | 1968-12 | 1970-06 | −31,7 % | −29,0 % | 18 | 39 | 47 | 22,3 | +4,7 % → +6,0 % | ja | nein | Inflation/Straffung — [Fed History: Great Inflation](https://www.federalreservehistory.org/essays/great-inflation) |
| 16 | 1973-01 | 1974-12 | **−50,1 %** | −43,4 % | 23 | 90 | **144** | 18,7 | +3,6 % → +12,3 % | ja | nein | Inflation + Ölschock + Straffung — [Fed History: Oil Shock of 1973–74](https://www.federalreservehistory.org/essays/oil-shock-of-1973-74) |
| 17 | 1980-11 | 1982-07 | −22,8 % | −19,4 % (kein nom. Bär) | 20 | 24 | 25 | 9,7 | +12,6 % → +6,4 % | ja | nein | Inflation/Straffung (Volcker) — [Fed History: Great Inflation](https://www.federalreservehistory.org/essays/great-inflation) |
| 18 | 1987-08 | 1987-12 | −26,7 % | −26,8 % | 4 | 23 | 24 | 18,3 | +4,3 % → +4,4 % | nein | nein | Bewertung + Marktstruktur — [Fed History: Crash of 1987](https://www.federalreservehistory.org/essays/stock-market-crash-of-1987) |
| 19 | 2000-08 | 2003-02 | −44,8 % | −43,7 % | 30 | 81 | **153** | **42,9** | +3,4 % → +3,0 % | ja | nein | Bewertung/Tech-Blase – eigene Einordnung |
| 20 | 2007-10 | 2009-03 | −49,9 % | −50,8 % | 17 | 65 | 65 | 27,3 | +3,5 % → −0,4 % | ja | ja (2007) | Kredit-/Bankenkrise — [Fed History: Subprime Mortgage Crisis](https://www.federalreservehistory.org/essays/subprime-mortgage-crisis) |
| 21 | 2021-11 | 2022-10 | −24,5 % | −20,2 % | 11 | 25 | 28 | 38,6 | +6,8 % → +7,7 % | nein | nein | Inflation/Straffung (+ hohe Bewertung) – eigene Einordnung |

\* NBER-Rezession Nov 1948–Okt 1949 begann erst nach dem rTR-Tief (Feb 1948); der nominale Kurs fiel bis Jun 1949 weiter (siehe Tabelle B).
Ausgewählte Erholungsdaten: 1916-Peak rTR erst Aug 1924; 1929-Peak rTR Nov 1936, nominaler Kurs Sep 1954 (300 Monate); 1973-Peak rTR Jan 1985; 2000-Peak rTR Mai 2013; 2007-Peak rTR Mär 2013. Als reiner Allzeithoch-Drawdown (ohne Zickzack-Trennung) war 2000-08 → 2009-03 ein einziger rTR-Drawdown von −51,8 %, erholt Mai 2013; 1929-09 → 1932-06: −76,8 %, erholt Nov 1936; 1916-11 → 1920-12: −47,1 %, erholt Aug 1924; 1937-02 → 1942-04: −48,3 %, erholt Apr 1945.

**Tabelle B – zusätzliche Bären nur im nominalen Kurs (nicht oder anders in Tabelle A)**

| Peak | Tief | Tiefe nom. Kurs | rTR im selben Fenster (Ende / Max.-Drawdown) | Monate bis Tief | Erholung nom. Kurs (Monate) | NBER | JST | Lesart |
|---|---|---|---|---|---|---|---|---|
| 1872-04 | 1877-06 | **−47,3 %** | −1,3 % / −5,2 % | 62 | 94 | ja | ja (1873) | Panik 1873 + starke Deflation: nominal tief, real kaum Verlust (rTR-Bär nur 1876–77) |
| 1881-06 | 1885-01 | −35,6 % | −8,6 % / −18,0 % | 43 | 234 | ja | nein | Deflation (Panik 1884 bei JST nicht als Krise geführt) |
| 1887-05 | 1890-12 | −22,0 % | −6,7 % / −12,6 % | 43 | 140 | ja | nein | Deflation, Baring-Krise 1890 – eigene Einordnung |
| 1892-08 | 1896-08 | −32,2 % | −4,2 % / −21,4 % | 48 | 76 | ja | ja | Panik 1893 + Silber-/Goldstandardkrise 1896 – eigene Einordnung |
| 1909-12 | 1914-12 | −28,6 % | −8,3 % / −12,9 % | 60 | 181 | ja | nein | wie A5 |
| 1932-09 | 1933-03 | −24,6 % | −16,7 % / −17,6 % | 6 | 8 | ja | nein | Bankenkrise/Bank Holiday 1933 — [Fed History: Bank Holiday of 1933](https://www.federalreservehistory.org/essays/bank-holiday-of-1933) (JST datiert die US-Krise nur auf 1930) |
| 1938-11 | 1942-04 | −40,0 % | −35,9 % | 41 | 73 | nein | nein | entspricht A12 |
| 1946-05 | 1949-06 | −25,3 % | −31,8 % / −35,4 % | 37 | 49 | ja | nein | entspricht A13, nominales Tief später |
| 1919-07 | 1921-08 | −32,2 % | −23,5 % / −29,7 % | 25 | 64 | ja | nein | entspricht A7, nominales Tief in der Deflation 1921 |

Der nominale Bär 2021-12 → 2022-10 (−20,3 %) ist knapp; ohne die Dezember-Verlängerung und mit Monatsmitteln ist das Ergebnis schwellennah.

**Knappe Nicht-Bären in Monatsmitteln (Peak-Monat → Tief-Monat, rTR):** 1966-01 → 1966-10 −18,1 %; 1976-09 → 1978-03 −18,2 %; 1980-02 → 1980-04 −12,2 %; 1990-06 → 1990-10 −16,1 %; 1998-07 → 1998-09 −11,7 %; 2011-05 → 2011-09 −12,1 %; 2018-09 → 2018-12 −10,7 %; **2020-01 → 2020-03 −18,9 %** (nom. −19,1 %); 2025-02 → 2025-04 −11,4 %; **2026-10 → 2026-12 −6,0 %** (nom. −6,6 %; Dez = Monatsmittel bis 23.12.).

**NBER-Kontext:** Durchschnittliche Kontraktionsdauer 17,0 Monate (1854–2020), 21,6 (1854–1919), 18,2 (1919–1945), 10,3 (1945–2020) — [NBER Business Cycle Dating](https://www.nber.org/research/data/us-business-cycle-expansions-and-contractions). USREC = 0 seit Mai 2020 bis Nov 2026 — [FRED USREC](https://fred.stlouisfed.org/series/USREC).

### Inferences
- **Nominal vs. real entscheidet über die Geschichte:** Vor 1900 überschätzen nominale Kurse das Risiko (Deflation hält reale Total Returns stabil); in Inflationsphasen unterschätzen sie es. Ein Prüf-Agent sollte Drawdowns daher immer in rTR messen, sonst sind 1870er- und 1970er-Basisraten nicht vergleichbar.
- **Tiefste rTR-Bären** kombinieren eine Bankenkrise mit Deflation (1930–32: −72,6 %) oder Inflation mit Ölschock (1973–74: −50,1 %) oder entstehen nach einer Bewertungsextremlage mit anschließender Bankenkrise (2000–03 + 2007–09).
- **Längste rTR-Erholungen** (≥ 90 Monate): 1916 (Krieg + Inflation, 93), 1929 (86 bzw. 1930 71), 1937 (98), 1973 (144), 2000 (153). Gemeinsamer Nenner sind entweder Inflationsschübe nach dem Peak oder extrem hohe Start-CAPE (1929: 32,6; 2000: 42,9), nicht die Rezession allein.
- **Kategorienzählung (eigene Einordnung, 21 rTR-Bären):** Inflation/Straffung 6 (1919, 1937, 1968, 1973, 1980, 2021), Kredit-/Bankenkrise 3 (1892, 1906, 2007), Deflation/Depression 2 (1876, 1930), Krieg 3 (1911–14, 1916, 1939), Bewertung 4 (1902, 1929, 1961, 2000), Bewertung + Marktstruktur 1 (1987), Nachkriegsinflation 1 (1946), unklar 1 (1934). Mehrfachursachen sind die Regel; diese Zuordnung ist Interpretation.

### Gaps
- Auslöser für 1876, 1902, 1911–14, 1916–17, 1919–20, 1934–35, 1939–42, 1946–48, 1961–62, 2000–02 und 2021–22 sind eigene Einordnungen ohne in dieser Notiz gelesene Primärquelle. Federal-Reserve-History-Essays zu 1873, 1893, 1920–21 und zum 1. Weltkrieg existieren unter den naheliegenden URLs nicht („Content Not Found“).
- Monatsdurchschnitte unterzeichnen kurze Crashs systematisch (2020, 1987, 1990). Für Tagesgenauigkeit vor 1926 gibt es keine frei zugängliche S&P-kompatible Reihe (Cowles-Rekonstruktion = Monatswerte).
- Die JST-Krisendatierung ist sparsam (kein 1884, 1890, 1914, 1933). Mit Reinhart-Rogoff-Daten wäre die Gruppe „Bankenkrise“ größer; nicht heruntergeladen.
- Dezember-2026-CPI ist geschätzt (= Nov). Die Dezember-Werte sind vorläufig.

## (2) Basisraten: Tiefe und Erholung nach Rezession, Bankenkrise, Inflationsregime; CAPE-Quintile → reale 1- und 10-Jahres-Renditen

### Takeaway
Über 150 Jahre trennt „Rezession ja/nein“ die Bären weniger scharf als 1965–2026: Mit Rezession lag die mittlere Tiefe bei −33 % (Median), ohne Rezession bei −27 %, die Median-Erholung im rTR bei 50 vs. 28 Monaten. Bankenkrisen-Bären sind deutlich tiefer (Median −43 % vs. −30 %). Den stärksten Unterschied in den Monatsdaten zeigt das **Inflationsregime**: Bei CPI ≥ 5 % und steigend war der reale Total Return der folgenden 12 Monate seit 1914 im Mittel −0,8 % (51 % negativ), bei 0–3 % +11,0 %. CAPE ordnet 10-Jahres-Renditen monoton (Q1 10,8 % p. a. → Q5 3,9 % p. a.), auf 1 Jahr kaum. Die Stichprobe mit CAPE ≥ 30 besteht praktisch nur aus 1929 und 1997–2002, und die Starts 2017–2021 mit CAPE ≥ 30 liefen bislang **+8 bis +11 % p. a. real**.

### Cited Findings
Alle Werte: eigene Berechnung, Shiller rTR (Monatsmittel, real, inkl. Dividenden), Bären aus Tabelle A (n = 21). Erholung = Monate vom Peak bis rTR bzw. nominaler Kurs ≥ Peak.

**2a – Bären nach Rezession, Bankenkrise, Inflationsregime am Peak**

| Gruppe | n | Tiefe rTR Ø / Median (Spanne) | Monate bis Tief Ø / Median | Erholung rTR Ø / Median (Spanne) | Erholung nom. Kurs Ø / Median | Fälle (Peak-Jahr) |
|---|---|---|---|---|---|---|
| alle | 21 | −34,4 % / −31,7 % (−72,6 … −20,5) | 17,2 / 14 | 56,3 / 47 (17–153) | 75,4 / 57 | – |
| mit NBER-Rezession | 14 | −36,6 % / −32,7 % (−72,6 … −20,5) | 18,8 / 17 | 63,8 / 49,5 (21–153) | 92,3 / 64,5 | 1876 1892 1902 1906 1911 1919 1929 1930 1937 1968 1973 1980 2000 2007 |
| ohne Rezession | 7 | −29,9 % / −26,7 % (−39,4 … −21,8) | 14,1 / 13 | 41,4 / 28 (17–93) | 41,7 / 25 | 1916 1934 1939 1946 1961 1987 2021 |
| mit JST-Bankenkrise | 4 | −45,6 % / −43,3 % (−72,6 … −23,0) | 17,8 / 15,5 | 51,5 / 51,5 (32–71) | 112,8 / 72 | 1892 1906 1930 2007 |
| ohne Bankenkrise | 17 | −31,7 % / −29,7 % (−50,1 … −20,5) | 17,1 / 14 | 57,5 / 47 (17–153) | 66,6 / 50 | Rest |
| CPI yoy am Peak < 0 | 3 | −24,0 % / −23,0 % | 22,7 / 14 | 37,0 / 38 | 60,3 / 63 | 1876 1892 1911 |
| 0–3 % | 5 | −41,5 % / −37,7 % | 15,6 / 14 | 65,6 / 71 | 152 / 110 | 1929 1930 1937 1939 1961 |
| 3–5 % | 9 | −36,2 % / −35,4 % | 17,2 / 17 | 62,9 / 47 | 48,0 / 39 | 1902 1906 1934 1946 1968 1973 1987 2000 2007 |
| ≥ 5 % und steigend (yoy > yoy vor 12 M.) | 3 | −28,9 % / −24,5 % | 14,7 / 13 | 48,7 / 28 | 49,0 / 25 | 1916 1980 2021 |
| ≥ 5 % fallend | 1 | −29,7 % | 17 | 32 | 64 | 1919 |
| vor 1946 | 12 | −34,5 % / −31,8 % | 17,6 / 14 | 52,2 / 45 | 97,2 / 63,5 | – |
| ab 1946 | 9 | −34,2 % / −31,7 % | 16,8 / 18 | 61,9 / 47 | 46,4 / 39 | – |

**2b – Startmonat-CAPE-Quintil → folgende reale Total Returns** (alle Monate 1881-01 bis 2026-12 mit CAPE; Quintilgrenzen über die Gesamtstichprobe = Look-ahead: 4,78 / 11,34 / 15,06 / 18,15 / 23,07 / 44,20; 10-J.-Werte annualisiert; „unabh. Fenster“ = n/12 bzw. n/120 als Obergrenze nicht überlappender Beobachtungen)

| Horizont | Bucket (CAPE) | n Monate | ≈ unabh. Fenster | Mittel | Median | Std.-Abw. | P10 | P90 | Min | Max | Anteil < 0 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 J. | Q1 (4,8–11,3) | 351 | 29 | +15,4 % | +14,8 % | 22,1 | −9,2 % | +38,3 % | −31,9 % | +151 % | 23 % |
| 1 J. | Q2 (11,3–15,1) | 350 | 29 | +10,7 % | +10,0 % | 19,5 | −14,8 % | +36,2 % | −36,9 % | +52,7 % | 34 % |
| 1 J. | Q3 (15,1–18,1) | 350 | 29 | +6,1 % | +7,5 % | 18,1 | −12,4 % | +29,6 % | −58,1 % | +55,2 % | 35 % |
| 1 J. | Q4 (18,1–23,1) | 350 | 29 | +3,9 % | +5,4 % | 17,6 | −18,2 % | +23,7 % | −43,3 % | +55,8 % | 38 % |
| 1 J. | Q5 (23,1–44,2) | 339 | 28 | +6,1 % | +8,9 % | 16,5 | −18,8 % | +24,4 % | −39,3 % | +46,4 % | 28 % |
| 1 J. | CAPE ≥ 30 | 128 | 11 | +4,1 % | +7,7 % | 16,2 | −20,2 % | +23,6 % | −29,8 % | +31,2 % | 34 % |
| 1 J. | CAPE ≥ 35 | 62 | 5 | +0,6 % | +4,7 % | 15,4 | −20,1 % | +18,7 % | −29,8 % | +23,8 % | 44 % |
| 10 J. p. a. | Q1 | 351 | 2,9 | +10,8 % | +10,6 % | 4,1 | +5,4 % | +16,7 % | +1,2 % | +20,0 % | 0 % |
| 10 J. p. a. | Q2 | 350 | 2,9 | +6,8 % | +6,8 % | 5,4 | −0,9 % | +14,2 % | −4,2 % | +15,8 % | 13 % |
| 10 J. p. a. | Q3 | 350 | 2,9 | +6,4 % | +6,4 % | 4,3 | +0,3 % | +11,9 % | −4,6 % | +16,1 % | 10 % |
| 10 J. p. a. | Q4 | 350 | 2,9 | +4,9 % | +4,9 % | 4,3 | −1,7 % | +10,4 % | −4,0 % | +14,3 % | 17 % |
| 10 J. p. a. | Q5 | 231 | 1,9 | +3,9 % | +5,0 % | 4,6 | −2,8 % | +10,0 % | −5,9 % | +12,3 % | 23 % |
| 10 J. p. a. | CAPE ≥ 30 | 57 | 0,5 | −1,0 % | −1,1 % | 2,7 | −4,4 % | +3,3 % | −5,9 % | +4,5 % | 60 % |
| 10 J. p. a. | CAPE ≥ 35 | 34 | 0,3 | −2,6 % | −3,0 % | 1,9 | −4,6 % | +0,5 % | −5,9 % | +1,1 % | 85 % |

- Zusammensetzung der 57 CAPE-≥-30-Startmonate mit vollständigem 10-J.-Fenster: 1929 (2), 1997 (7), 1998–2000 (je 12), 2001 (10), 2002 (2). **83 weitere CAPE-≥-30-Monate nach 2016** haben noch kein 10-J.-Ergebnis. Bisherige reale TR bis Dez 2026: Start Jan 2018 (CAPE 33,3) **+9,2 % p. a.**, Jan 2020 (31,0) +9,4 % p. a., Jan 2021 (34,5) +8,3 % p. a., Jan 2017 (28,1) +10,5 % p. a.
- **Echtzeit-Variante ohne Look-ahead** (Perzentil des CAPE nur gegen die eigene Historie seit 1881, erst ab 1901): 10-J. p. a. Q1 +8,2 % (n 397), Q2 +9,2 % (212), Q3 +8,5 % (130), Q4 +6,2 % (171), Q5 +4,1 % (482); 1-J. Q1 +11,7 %, Q2 +13,4 %, Q3 +10,0 %, Q4 +3,3 %, Q5 +5,8 %. In Echtzeit trennt nur noch „oberstes Quintil gegen den Rest“; Q1–Q3 sind ununterscheidbar (`baserates_cape_quintiles_expanding.csv`).
- Literatur dazu: P/E10-Regression auf 10-J.-Realrendite R² ≈ 40 % in-sample (1872–2000), auf 1 Jahr < 1–5 % — [Campbell & Shiller, NBER WP 8221](https://www.nber.org/system/files/working_papers/w8221/w8221.pdf); e10/p out-of-sample ab 1965 negativ (jährlich −11,45 %, 5-J. −25,65 %) — [Goyal & Welch 2008, RFS](https://www.ivo-welch.org/research/journalcopy/goyal2008comprehensive.pdf) (beide Werte bereits in der Notiz zu 1965–2026 belegt).

**2c – Inflationsregime (alle Monate) → folgende reale Total Returns** (CPI yoy im Startmonat; „steigend“ = yoy höher als 12 Monate zuvor)

| Zeitraum | Regime | n | 1 J. Mittel / Median | 1 J. Std. / Anteil < 0 | 10 J. p. a. Mittel / Median | 10 J. Anteil < 0 |
|---|---|---|---|---|---|---|
| 1914–2026 (BLS-CPI) | < 0 % | 172 | +17,1 % / +20,2 % | 30,7 / 29 % | +7,2 % / +6,2 % | 3 % |
| 1914–2026 | 0–3 % | 594 | +11,0 % / +12,1 % | 16,2 / 22 % | +6,3 % / +6,3 % | 13 % |
| 1914–2026 | 3–5 % | 275 | +7,6 % / +9,7 % | 19,5 / 29 % | +6,9 % / +8,3 % | 21 % |
| 1914–2026 | **≥ 5 % steigend** | 203 | **−0,8 % / −0,1 %** | 18,1 / **51 %** | +9,3 % / +9,8 % | 8 % |
| 1914–2026 | ≥ 5 % fallend | 100 | +7,1 % / +8,2 % | 17,0 / 32 % | +11,2 % / +11,7 % | 2 % |
| 1872–2026 (vor 1913 WPI) | ≥ 5 % steigend | 304 | +1,4 % / +0,4 % | 18,4 / 48 % | +7,6 % / +8,1 % | 12 % |
| 1872–2026 | 0–3 % | 697 | +10,6 % / +11,3 % | 16,2 / 24 % | +6,2 % / +6,1 % | 11 % |

**Aktueller Stand (Dez 2026, verlängerte Reihe):** CAPE 38,3 (Shiller, 3.12.) bzw. ≈ 37,3 (Dez-Mittel) = 97,8. Perzentil seit 1881 (Maximum 44,2 im Dez 1999); CPI yoy Nov 2026 **+3,68 %** (336,040 / 324,122, [FRED CPIAUCNS](https://fred.stlouisfed.org/series/CPIAUCNS)), vor 12 Monaten ≈ 2,7 % → Regime „3–5 %, steigend“. rTR −6,4 % unter dem rTR-Allzeithoch (Monatsmittel 2026), nominaler Kurs −6,6 % unter dem Okt-2026-Monatsmittel; USREC = 0.

### Inferences
- **Rezession bleibt ein Verstärker, aber kein Schalter.** Die Lücke ist über 150 Jahre kleiner als 1965–2026 (früher −42 % vs. −27 %), weil Kriegs- und Inflationsbären ohne Rezession (1916, 1939, 1946) real sehr tief waren. Ein Prüf-Agent sollte „Rezessionswahrscheinlichkeit“ mit „Inflationsregime“ kombinieren statt sie allein zu nutzen.
- **Inflation ≥ 5 % und steigend ist die schärfste Kurzfrist-Warnung** in diesen Daten (1-J.-Median ≈ 0, Münzwurf auf Verlust). Danach ist die 10-J.-Rendite überdurchschnittlich (Erholung nach Disinflation). Für ein Signal heißt das: kurzfristig defensiv, langfristig kein Grund zum Verkaufen. Die Beobachtungen ballen sich in wenigen Episoden (1916–20, 1941–47, 1973–81, 2021–22), effektiv also etwa 5–6 unabhängige Fälle.
- **CAPE ist ein 10-Jahres-Regime-Indikator, kein Timing-Signal:** 1-J.-Renditen von Q5 (+6,1 %) liegen über Q4 (+3,9 %). Die Aussage „CAPE ≥ 30 → negative 10-J.-Realrendite“ beruht auf rund 1,5 Episoden (1929, 1997–2002) und wird von den bisherigen Ergebnissen der Starts 2017–2021 (+8–11 % p. a.) widersprochen. Die Basisrate ist also nicht stabil genug, um mehr als eine Erwartungsdämpfung daraus abzuleiten.
- **Bankenkrise ist der beste Tiefe-Prädiktor** (Median −43 %), allerdings bei n = 4. In der Gruppe ohne Bankenkrise stecken 1929 (Krise erst 1930 datiert) und 1973 (−50 %). Das Signal ist also unscharf.
- Heute (CAPE ~37–38, CPI 3–5 % steigend, keine Rezession, keine Bankenkrise) entspricht das Muster am ehesten 1968, 2000 und 2021 (Bewertung hoch, Inflation 3–7 %). Deren rTR-Bären lagen bei −24 bis −45 %, die Erholung bei 28–153 Monaten. Das ist eine Analogie, keine Prognose.

### Gaps
- Bei n = 1–5 pro Inflations-Bucket sind Mittelwertunterschiede statistisch nicht belastbar; keine Signifikanztests oder Block-Bootstrap gerechnet.
- 10-J.-Renditen überlappen stark (Autokorrelation); Konfidenzintervalle fehlen.
- Kein Out-of-Sample-Test der Inflationsregel; Literaturbeleg zur Inflation-Aktien-Beziehung (z. B. Fama 1981) nicht gelesen.
- Look-ahead in den Gesamtstichproben-Quintilen; die Echtzeit-Variante beginnt erst 1901.

## (3) Freie Langfrist-Datensätze für einen Python-Prüf-Agenten

### Takeaway
Ein vollständiges 150-Jahres-Regime-Panel lässt sich kostenfrei bauen. Das Rückgrat: Shiller (monatlich ab 1871), NBER/USREC (ab 1854), JST (jährlich 1870–2020, 18 Länder, Krisendaten), GPR und EPU (Zeitungsindizes ab 1900), FRED/ALFRED für aktuelle Werte und Vintages. Zwei Fallen sind dabei kritisch: Publikationsverzögerung (NBER datiert Rezessionen Monate später) und Revisionen (Shillers letzte Monate sind Schätzungen; EPU revidiert die letzten zwei Monate). Echtzeit-Backtests brauchen deshalb ALFRED-Vintages oder eigene Snapshots.

### Cited Findings

| Datensatz | URL | Abdeckung / Frequenz | Lizenz / Nutzung | Verzögerung | Revisionen |
|---|---|---|---|---|---|
| Shiller, *U.S. Stock Markets 1871–Present and CAPE* (`ie_data.xls`) | [shillerdata.com](https://shillerdata.com/) (verlinkt von [Yale](http://www.econ.yale.edu/~shiller/data.htm)) | monatlich ab Jan 1871: Kurs (Monatsmittel), D, E, CPI, GS10, real TR, CAPE, TR-CAPE | Disclaimer-Blatt in der Datei: keine Gewähr, keine Anlageberatung; keine explizite Lizenz (Annahme: Zitierpflicht, bei kommerzieller Nutzung nachfragen) | laufender Monat als Teilwert (z. B. „Dec price is Dec 3rd close“); D/E ≈ 3 Monate hinterher (letzter Wert Sep 2026) | letzte Monate von CPI, D und E sind Schätzungen und werden überschrieben; vor 1926 Cowles-Werte aus Jahresdaten interpoliert, vor 1913 Warren-Pearson-WPI — [Yale](http://www.econ.yale.edu/~shiller/data.htm). Die alte Yale-Datei ist eingefroren (Stand 09/2023) → Agent muss den shillerdata.com-Link nutzen |
| Jordà-Schularick-Taylor Macrohistory Database (R6) | [macrohistory.net/database](https://www.macrohistory.net/database/) | jährlich 1870–2020, 18 Länder (AUS BEL CAN CHE DEU DNK ESP FIN FRA GBR IRL ITA JPN NLD NOR PRT SWE USA), 59 Variablen u. a. `crisisJST`, `eq_tr`, `bond_tr`, `housing_tr`, `tloans`, `ltrate`, `cpi` (eigene Prüfung der xlsx) | „no-cost open access under a license“; Terms verbieten ausdrücklich, dass kommerzielle Datenanbieter den Datensatz integrieren oder verkaufen; Zitierpflicht — [macrohistory.net](https://www.macrohistory.net/database/) | Release-basiert, letzter Datenpunkt 2020 (≈ 6 Jahre Lücke) | neue Releases (R1…R6) revidieren ganze Reihen; Spalte `crisisJST_old` zeigt frühere Krisendatierung → Release fixieren |
| NBER Business Cycle Dates | [nber.org](https://www.nber.org/research/data/us-business-cycle-expansions-and-contractions); monatlich als [FRED USREC](https://fred.stlouisfed.org/series/USREC) | Peaks/Troughs ab 1854; USREC monatlich ab Dez 1854 | „Permission to copy is granted“ (NBER-Seite) | Datierung erfolgt erst nachträglich durch das Dating Committee, oft Monate bis über ein Jahr nach dem Wendepunkt | USREC wird rückwirkend gesetzt → **nicht** als Echtzeit-Signal im Backtest verwenden |
| NBER Macrohistory Database | [nber.org/…/nber-macrohistory-database](https://www.nber.org/research/data/nber-macrohistory-database) | Vorkriegs- und Zwischenkriegszeit: Produktion, Bau, Beschäftigung, Geld, Preise, Vermögensmärkte, Außenhandel u. a. (laut Seite) | NBER Public Use Data Archive | historisch abgeschlossen | keine (Archiv) |
| Goyal-Welch-Prädiktoren | [Amit Goyal, Website](https://sites.google.com/view/agoyal145) | Monats-, Quartals- und Jahresdaten der Equity-Premium-Prädiktoren (d/p, e/p, b/m, ntis, tbl, lty, infl, svar …); Methodik [Goyal & Welch 2008](https://www.ivo-welch.org/research/journalcopy/goyal2008comprehensive.pdf), Update [Goyal, Welch & Zafirov 2024](https://academic.oup.com/rfs/article/37/11/3490/7749383) | akademisch frei, Zitierung | jährliche Updates (genaue Abdeckung nicht verifiziert, Google-Sites-Seite nicht maschinenlesbar) | Updates ersetzen Reihen |
| Kenneth R. French Data Library | [Dartmouth Tuck](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) | US-Faktorrenditen (Markt, SMB, HML, Momentum, Branchen), monatlich und täglich; Beginn 1926 laut verbreiteter Nutzung, hier nicht verifiziert | frei, Zitierung; Terms nicht gelesen | monatlich aktualisiert (nicht verifiziert) | CRSP-basierte Neuberechnungen verändern Historie leicht (nicht verifiziert) |
| FRED / ALFRED | [FRED](https://fred.stlouisfed.org/), [ALFRED](https://alfred.stlouisfed.org/) | z. B. CPIAUCNS (monatlich ab 1913), CPIAUCSL, GS10, USREC, WTISPLC | FRED-Terms nicht geladen (Timeout); einzelne Reihen tragen Copyright-Hinweise der Quelle | CPI ≈ 2 Wochen nach Monatsende; **Okt 2025 fehlt in CPIAUCNS** (leerer Wert in der Download-Datei, eigene Prüfung) | ALFRED speichert Vintages → Echtzeit-Backtests möglich |
| Caldara-Iacoviello Geopolitical Risk (GPR) | [matteoiacoviello.com/gpr.htm](https://www.matteoiacoviello.com/gpr.htm) | Zeitungsbasierter Index „since 1900“; spikes um beide Weltkriege, Koreakrieg, Kubakrise, 9/11; höheres GPR geht niedrigeren Investitionen, Aktienkursen und Beschäftigung voraus (laut Seite) | akademisch frei, Zitierung (Terms nicht gelesen) | monatliche Updates (Detail nicht verifiziert) | nicht verifiziert |
| Baker-Bloom-Davis EPU (US monatlich, historisch) | [policyuncertainty.com/us_monthly.html](https://www.policyuncertainty.com/us_monthly.html) | US-Monatsindex 1900–heute; moderner Teil ab 1985 aus 10 Zeitungen, normiert auf 101,8 (1985–2009) | frei, Zitierung | monatlich | „data from the preceding two months may be revised slightly“ (laut Seite) |
| BIS Credit-to-GDP Gaps | [data.bis.org/topics/CREDIT_GAPS](https://data.bis.org/topics/CREDIT_GAPS); Nutzungsbedingungen [bis.org/terms_conditions](https://www.bis.org/terms_conditions.htm) | 44 Volkswirtschaften, frühestens ab 1961, Kredit an den privaten Nichtfinanzsektor; gedacht als Frühwarnindikator für Bankenkrisen (laut Seite); quartalsweise (nicht verifiziert) | BIS-Terms (Inhalt nicht gelesen) | mehrere Quartale (nicht verifiziert) | Gap wird mit einseitigem HP-Filter berechnet und ändert sich mit neuen Daten (nicht verifiziert) |

### Inferences
- **Architektur-Empfehlung für den Agenten:** (1) Monatliches Rückgrat aus Shiller (rTR, CAPE, CPI, GS10) plus USREC, jährliche JST-Krisenflags, GPR/EPU monatlich. (2) Jeden Download als Datei mit Datum ablegen (Snapshot), weil Shiller und EPU rückwirkend überschreiben und JST ganze Releases ersetzt. (3) Für Signale nur Variablen nutzen, die zum Zeitpunkt bekannt waren: USREC und JST-Krisen ausschließlich als Label im Backtest, nicht als Echtzeit-Feature. (4) Prüfregeln aus Abschnitt 2 als bedingte Basisraten mit n und Streuung ausgeben, nicht als Punktprognose.
- Konkrete Regime-Checks, die direkt aus den Tabellen folgen: `cpi_yoy ≥ 5 % und steigend` → 1-J.-Risikowarnung; `CAPE-Perzentil (Echtzeit) ≥ 80` → 10-J.-Erwartung um ~4 Prozentpunkte p. a. senken; `Bankenkrisen-Indikator` (BIS-Gap, JST-Kreditwachstum) → Szenario „Tiefe ≥ 40 %“; Rezessionsfrühindikator statt USREC.
- Lizenzen: JST verbietet die Weitergabe in kommerzielle Datenprodukte. Für ein privates Prüfskript unkritisch, beim Veröffentlichen von Ausgaben die Rohdaten nicht mitverteilen.

### Gaps
- Nicht geladen bzw. nicht gelesen: FRED Legal/Terms und ALFRED-Startseite (Timeout), Inhalt der BIS-Terms, Kenneth-French-Terms, Goyal-Seite (JavaScript-Google-Site), GPR-Update-Rhythmus und Lizenz. Die Zellen mit „nicht verifiziert“ beruhen auf allgemeinem Wissen und sollten vor Einbau geprüft werden.
- Reinhart-Rogoff-Krisendaten (Alternative zu JST) nicht aufgenommen.

## (4) Abgleich mit der Tagesdaten-Notiz 1965–2026 (^GSPC, nur Kurs)

### Takeaway
Die Unterschiede zur Notiz `research_notes/Politische Trends und Aktien seit 1965/baerenmaerkte_energie_bewertung.md` haben drei Ursachen: (a) Monatsmittel statt Tagesschluss, das macht alle Rückgänge flacher; (b) Total Return statt reinem Kurs, das verkürzt die realen Erholungen in der Inflationsära drastisch; (c) andere Peak- und Tief-Monate. 1966, 1990, 2020 (und alle Fälle mit 19 %) sind in Monatsdaten keine Bären; 1980–82 ist nur real einer.

### Cited Findings
Vergleich: Tagesdaten-Notiz (Tagesschluss, Kurs, real = Kurs/CPI) vs. hier (Monatsmittel; rTR inkl. Dividenden). Eigene Berechnungen beider Seiten.

| Episode | Tiefe Tagesschluss (alt) | Tiefe hier: nom. Kurs / rTR (Monatsmittel) | Reale Erholung alt (Kurs/CPI, ohne Dividenden) | Reale Erholung hier (rTR) | Hauptgrund |
|---|---|---|---|---|---|
| 1966 | −22,2 % | −17,3 % / −18,1 % → kein Bär | 29,0 M. | – | Monatsmittel glätten Oktober-Tief |
| 1968–70 | −36,1 % | −29,0 % / −31,7 % | **288 M.** (Dez 1992) | **47 M.** (Nov 1972) | Dividenden 3–4 % p. a. fehlen in alter Rechnung |
| 1973–74 | −48,2 % | −43,4 % / −50,1 % | 175 M. (Aug 1987) | 144 M. (Jan 1985) | Dividenden; real TR-Tiefe > Kurstiefe wegen 12 % Inflation |
| 1980–82 | −27,1 % | −19,4 % (kein nom. Bär) / −22,8 % | 28,9 M. | 25 M. | Monatsmittel; Peak Nov 1980 |
| 1987 | −33,5 % | −26,8 % / −26,7 % | 52,2 M. | 24 M. | Crash-Tag in Monatsmittel verwässert; Dividenden |
| 1990 | −19,9 % | −14,8 % / −16,1 % | 9,0 M. | – | Glättung |
| 2000–02 | −49,1 % (Peak 24.03.2000) | −43,7 % / −44,8 % (Peak Aug 2000, Tief Feb 2003) | 179 M. (Feb 2015) | 153 M. (Mai 2013) | Monatsmittel-Peak später; Dividenden |
| 2007–09 | −56,8 % | −50,8 % / −49,9 % | 72,4 M. | 65 M. (Mär 2013) | Glättung des März-2009-Tiefs |
| 2020 | −33,9 % | −19,1 % / −18,9 % → kein Bär | 5,9 M. | – | 1-Monats-Crash fast vollständig weggemittelt |
| 2022 | −25,4 % (Peak 03.01.2022) | −20,3 % / −24,5 % (rTR-Peak Nov 2021) | 28,5 M. | 28 M. (Mär 2024) | Inflation 7–8 %: real tiefer als nominal |
| 1998, 2011, 2018, 2025 | −18,9 … −19,8 % | −11 … −12 % | 4–10 M. | – | Glättung |
| 2026 (Okt–Dez) | −11,8 % (Schluss 15.12.) | −6,6 % / −6,0 % (Dez-Mittel bis 23.12.) | – | – | Glättung |

- Gruppenmittel alt (1965–2026, Tagesschluss, n = 9): mit Rezession −41,9 %, ohne −27,0 %; hier (1871–2026, rTR-Monatsmittel, n = 21): mit Rezession −36,6 % (Median −32,7 %), ohne −29,9 % (Median −26,7 %).
- Bestätigt wird die Vermutung der alten Notiz (Gap dort: „mit Dividenden wäre die reale Erholung deutlich kürzer“): 1968 47 statt 288 Monate, 1987 24 statt 52 Monate.

### Inferences
- Für das Projekt: Daily-Kurs-Drawdowns (Risikomanagement, Stop-Regeln) und Monats-rTR-Basisraten (Erwartungswerte, 150 Jahre) messen Verschiedenes. Ein Prüf-Agent sollte beide Definitionen kennzeichnen und niemals mischen. Die „20 %-Bär“-Zählung hängt stark von der Glättung ab (2020: −34 % täglich vs. −19 % monatlich).
- Die alte Aussage „Rezession verdoppelt die Tiefe“ ist ein Artefakt des Zeitraums 1965–2026. Über 150 Jahre beträgt der Unterschied etwa ein Viertel (Median −33 % vs. −27 %).

### Gaps
- Kein Tages-Total-Return-Index vor 1988 (^SP500TR) frei verfügbar. Ein exakter Tagesvergleich mit Dividenden für 1966–1987 ist daher nicht gerechnet.
