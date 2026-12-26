# Abgleich 1: Widersprüche, Zahlenprüfung, Nachrechnung, Wiederkehr-Matrix

Stand 23.12.2026. Geprüft wurden die sechs Notizen in diesem Ordner und der Bericht `reports/Politische Trends und Aktien seit 1965.md` mit seinen Notizen.

Skripte (venv150, `python -I`):
- `skripte/abgleich/recompute.py`
- `skripte/abgleich/cape.py`
- `skripte/abgleich/bearlist.py`

Sie sind unabhängig von `skripte/bears.py` geschrieben und laufen auf `daten/shiller_extended_monthly.csv`. FRED-Werte kommen über den FRED-Provider von Alexandria (Firecrawl), weil `fred.stlouisfed.org` per curl hing.

## 1. Widersprüche

| # | Stelle A | Stelle B | Was gilt | Begründung |
|---|---|---|---|---|
| W1 | Bericht 1965, Überschrift: „Rezessionen **verdoppeln** Tiefe und Dauer“ (n = 9, Tagesschlusskurse, nur Kurs: −41,9 % vs. −27,0 %) | basisraten_150_jahre.md: Median −32,8 % vs. −26,7 %, Ø −36,6 % vs. −29,9 % (n = 14 / 7, Monatsdaten, rTR) | **150 Jahre gelten.** „Verdoppeln“ ist auch für die eigenen Zahlen falsch: 41,9 / 27,0 = 1,55. | Auch die Dauer verdoppelt sich nicht: Erholungsmedian 49,5 vs. 28 Monate, Faktor 1,8. Über 150 Jahre beträgt der Tiefenzuschlag etwa ein Viertel. Die Überschrift im Bericht muss geändert werden. |
| W2 | Bericht 1965: 2020 ist ein Bärenmarkt (−33,9 %) | 150-Jahres-Tabelle: 2020 kein Bär | **Beides stimmt; Unterschied liegt in der Messung.** | Auf Tagesschlusskursen −33,9 %, auf Shiller-Monatsmitteln nomP −19,1 % bzw. rTR −18,9 %. Das liegt unter der 20-%-Schwelle, also kein Bär. Die Tabellen dürfen nicht gemischt werden: Monatsdaten unterschätzen schnelle Crashs (2020, 1987, 1929-11). |
| W3 | Reale Erholung nach 1968: 288 Monate (Kurs / CPI) | 47 Monate (rTR) | **rTR verwenden.** | Kurs / CPI lässt die Dividenden weg, die 1968–82 bei 3–6 % p. a. lagen. Für Anleger zählt die Gesamtrendite. Die 288 Monate gehören nur unter das Etikett „reiner Preisindex“. |
| W4 | Muir (UCLA): S&P −83 % 1930–32 | Fed History: Dow −89 % (3.9.1929 → 8.7.1932); eigene Monatsdaten nomP −81,3 % ab 1930-04 | **Kein Widerspruch.** | Unterschiedlicher Index, Startpunkt und Datenfrequenz. Im Text immer Index und Startpunkt nennen. |
| W5 | HY-Spread 3,58 % (22.12.) | Reuters 377 bp „Ende November“, +117 bp in 3 Monaten | **Beides bestätigt; nur das Datum unterscheidet sich.** | FRED BAMLH0A0HYM2: 25.11. = 3,77, 28.08. = 2,60 (Differenz 117 bp), 22.12. = 3,58. Dezember-Hoch 3,91 am 15.12. |
| W6 | Bericht 1965: CPI November „widersprüchlich: 3,7 % oder 3,0 %“ | aktuelle_trends_regimemodelle.md: 3,7 % | **3,7 % gilt, 3,0 % ist falsch.** | CPIAUCNS 336,04 / 324,122 = **+3,68 %**. CPIAUCSL (saisonbereinigt) +3,73 %. Kern (CPILFESL) +2,93 %. Woher die 3,0 % stammen, ist unklar; vermutlich eine Verwechslung mit dem Kern oder einem Monatswert. Den Vermerk „BLS nicht geprüft“ durch FRED/BLS ersetzen. |
| W7 | Bericht 1965: EIA-Brent Nov. 96 USD, „28 unter Oktober“ als **„unstimmig“** markiert | — | **Der Unstimmigkeitsvermerk ist zurückzuziehen.** | FRED MCOILBRENTEU: Okt. 123,93, Nov. 95,66, Differenz 28,3. WTI Okt. 102,07. Der Brent-WTI-Abstand im Oktober von etwa 22 USD ist ungewöhnlich, aber echt (Hormus-Störung trifft Brent stärker). Das ist ein eigener Befund, kein Datenfehler. |
| W8 | Bericht 1965: „Brent 88,86 USD am 17.12.“ (Reuters) | EIA-Spot (DCOILBRENTEU) 17.12. = **92,59** | **Nicht bestätigt.** | Wahrscheinlich ist das der Settlement-Preis des Front-Month-Futures, nicht der Dated-Brent-Spot. Die Reuters-Seite wurde nicht geöffnet. Im Bericht kennzeichnen („Futures-Settlement laut Reuters“) oder durch den EIA-Spot ersetzen. |
| W9 | 1965-Notiz baerenmaerkte_energie_bewertung.md: CAPE-Rekord 44,9 (Jan. 2000, Campbell & Shiller 2001) | Aktuelle Shiller-Daten (ie_data): Max. **44,20 im Dez. 1999**, Jan. 2000 43,77 | **Unterschied im Datenstand, kein Rechenfehler.** | 44,9 ist der Wert im Datenstand 2001; spätere Gewinnrevisionen haben die Reihe geändert. Mit Quelle zitiert ist 44,9 korrekt. Für Vergleiche mit dem heutigen CAPE muss 44,2 verwendet werden, sonst sind die Vergleichsbasen verschieden. |
| W10 | CAPE Dez. 2026: 38,33 | ≈ 37,3 | **Beides stimmt; Unterschied ist der verwendete Preis.** | 38,33 ist Shillers Wert mit einem Einzelkurs von Anfang Dezember (7405,98). Mit dem Dezember-Mittel aus der erweiterten CSV (7214,79) ergibt sich 37,34. Die CSV behält dabei Shillers 38,33 bei, obwohl der Preis ersetzt wurde; das ist ein kleiner Bug in `daten/`. Die Angabe „35–38 unverifiziert“ im Bericht 1965 ist damit erledigt: **37,3–38,3**. |
| W11 | Konzentration: 33 % / 33,8 % / 36,5 % / 37,3 % / 37,5 % | — | **Kein Widerspruch; die Nenner sind verschieden.** | Top-10 am Gesamtmarkt (Morgan Stanley via Reuters: 33 %; Mauboussin, Sept. 2025: 33,8 %) gegenüber Top-10 am S&P 500 (GSAM, Mai 2026: 36,5 %; Juli 2025: 37,3 %) gegenüber MSCI USA (37,5 %). Nenner und Datum immer mitnennen. |
| W12 | nachkrieg_survivorship.md Z. 110: Regime „hohes Wachstum, mäßige Inflation“ der DMS-Tabelle „+11,6 % Aktien, +1,8 % Anleihen“ | Dieselbe Notiz, zitierte DMS-Tabelle: −4,7 / −8,6; +6,3 / −5,9; +15,3 / +8,5 | **Interner Widerspruch.** | 11,6 / 1,8 kommt in der zitierten Tabelle nicht vor. Entweder ist es eine andere Tabelle (andere Regimeeinteilung) oder ein Fehler. Bis zur Prüfung im UBS-/DMS-Yearbook 2026 nicht verwenden. |
| W13 | Neville et al.: 8 US-Inflationsregime seit 1926, 19 % der Zeit | 150 Jahre: 203 Monate „≥ 5 % steigend“ seit 1914 | **Kein Widerspruch; die Definitionen sind verschieden.** | Neville: Regime von ≥ 5 % yoy bis zum Inflationshoch, mindestens 6 Monate lang. 150 Jahre: einzelne Monate mit ≥ 5 % yoy und höher als 12 Monate zuvor. Die 203 Monate sind effektiv nur **etwa 11 unabhängige Episoden** (siehe 3.3). |
| W14 | faktoren_strategien_langfrist.md Z. 45: McLean & Pontiff, „82 Charakteristika (Working Paper)“, **26 % / 58 %** | WP 2013 (LSE FMG): 82 Charakteristika, **10 % / 35 %**; JF 2016: **97** Variablen, **26 % / 58 %** | **Korrigieren**: „97 Prädiktoren (JF 2016): −26 % out-of-sample, −58 % nach Publikation, 32 Prozentpunkte durch Handel nach der Publikation.“ | Die Notiz mischt beide Fassungen. Belegt durch das Wiley-Abstract https://onlinelibrary.wiley.com/doi/abs/10.1111/jofi.12365 und das WP https://www.fmg.ac.uk/sites/default/files/2020-08/Jeffrey-Pontiff.pdf. Die Lücke in Z. 60 („nur WP mit 82 abgerufen“) ist damit erledigt. |
| W15 | Greenwood et al. (40 % vs. 7 %): Autorenliste | HKS-Seite nennt nur Greenwood, Hanson, Shleifer | **Ergänzen**: Die JF-Fassung (2022) hat Sørensen als vierten Autor. | Die Zahlen stimmen auf beiden Seiten. |

## 2. Zahlenprüfung (32 Werte)

| # | Zahl (Notiz) | Ergebnis | Primärquelle |
|---|---|---|---|
| 1 | CPI Nov. 2026 +3,7 % yoy | **bestätigt** (3,68 % NSA / 3,73 % SA) | FRED CPIAUCNS, CPIAUCSL |
| 2 | Kern-CPI 2,9 % | **bestätigt** (2,93 %) | FRED CPILFESL |
| 3 | PCE 3,8 % | **bestätigt** für November (3,75 %); den Oktober-Wert aus dem Bericht habe ich nicht separat abgerufen | FRED PCEPI |
| 4 | CPI 3,0 % | **korrigiert** → 3,7 % | wie 1 |
| 5 | Fed-Zinserhöhung 9.12.2026 auf 4,00–4,25 %, 12:0 | **bestätigt** („raise the target range … to 4 to 4-1/4 percent“) | https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm; FRED DFEDTARU (4,25 ab 10.12.) |
| 6 | Erhöhung im September auf 3,75–4,00 % | **bestätigt** (DFEDTARU 4,00 ab 17.09.) | FRED DFEDTARU |
| 7 | 10-jährige Treasury 5,02 % | **bestätigt** (21./22.12.) | FRED DGS10 |
| 8 | NFCI −0,44 | **bestätigt** (−0,438, 18.12.) | FRED NFCI |
| 9 | HY-OAS 3,58 % / 377 bp | **bestätigt**, Datumsunterschied (W5) | FRED BAMLH0A0HYM2 |
| 10 | IG-OAS 0,97 % | **bestätigt** | FRED BAMLC0A0CM |
| 11 | Brent Nov. 96, Okt. 124 | **bestätigt** (95,66 / 123,93) | FRED MCOILBRENTEU |
| 12 | WTI 60 → 102 (Mai), 89 (Nov.) | **bestätigt** (60,04 / 102,13 / 89,38); zweites Hoch 102,07 im Oktober | FRED MCOILWTICO |
| 13 | Brent 88,86 am 17.12. | **nicht bestätigt**: EIA-Spot 92,59 (W8) | FRED DCOILBRENTEU |
| 14 | CAPE Dez. 2026 38,33 / 37,3 | **bestätigt**, je nach Preis (W10) | Shiller ie_data, eigene Rechnung |
| 15 | CAPE-Max. 44,9 | **Datenstand**: aktuell 44,20 (Dez. 1999) (W9) | Shiller ie_data |
| 16 | Neville: Aktien −7 % real p. a. in Inflationsregimen vs. +10 % sonst; 8 Regime; 19 % der Zeit; 2 von 8 positiv | **bestätigt** | Neville, Draaisma, Funnell, Harvey, Van Hemert (2021), Volltext SSRN 3813202 |
| 17 | Neville: Trend +25 % in Regimen | **bestätigt** | wie 16 |
| 18 | DMS: Aktien −10,0 % / Anleihen −24,7 % real bei hoher Inflation; 5,3 % global, 6,7 % USA real | **bestätigt** | https://www.jbs.cam.ac.uk/insight/2022/equities-and-inflation/ |
| 19 | Anarkulova et al.: 12,1 % vs. 1,2 % Chance auf realen 30-Jahres-Verlust; 39 Länder | **bestätigt** | https://corpgov.law.harvard.edu/2021/12/13/stocks-for-the-long-run-evidence-from-a-broad-sample-of-developed-markets/ |
| 20 | Jorion & Goetzmann: 4,3 % vs. 0,8 % (Median, real, nur Kurs), 39 Märkte 1921–96 | **bestätigt** | https://ideas.repec.org/a/bla/jfinan/v54y1999i3p953-980.html |
| 21 | Greenwood et al.: etwa 40 % vs. 7 % Krisenwahrscheinlichkeit in 3 Jahren | **bestätigt** (Autorenliste siehe W15) | https://www.hks.harvard.edu/centers/mrcbg/programs/growthpolicy/predictable-financial-crises |
| 22 | Muir: Krisen-Rezessionen −43 % vs. −23 %; 14 Länder seit 1870 | **bestätigt** | https://anderson-review.ucla.edu/financial-crisis/ |
| 23 | Dow 381,17 → 41,22 (−89 %), Hoch wieder am 23.11.1954 | **bestätigt** | https://www.federalreservehistory.org/essays/stock-market-crash-of-1929 |
| 24 | Inflation 17,6 % (Jun. 46–Jun. 47), Bills 3/8 %, Bonds 2,5 % (Treasury-Fed Accord) | **bestätigt** | https://www.federalreservehistory.org/essays/treasury-fed-accord |
| 25 | Bessembinder: etwa 4 % der Firmen erklären die gesamte Netto-Wertschöpfung | **bestätigt**; die ASU-Seite sagt „thousand“, die genaue Zahl 1.092 steht dort nicht | https://wpcarey.asu.edu/department-finance/faculty-research/do-stocks-outperform-treasury-bills |
| 26 | Jordà et al.: Aktien real 6,88 % arithm. / 4,66 % geom.; Prämie 5,85 % / 3,77 %; nach 1950 7,42 % / 4,79 %; Anleihen 2,53 %, Bills 1,03 %, Wohnimmobilien 7,06 % | **bestätigt** (alle Werte im PDF-Text gefunden); nur die Standardabweichung 21,3 % fand ich im Text nicht | https://www.nber.org/system/files/working_papers/w24112/w24112.pdf |
| 27 | Hurst, Ooi & Pedersen: 18,0 / 11,0 / 7,3 %, Volatilität 9,7 %, Sharpe Ratio 0,76, Korrelation −0,01 / −0,03; Dekaden 0,27 / 0,34 / 0,13 / 0,56 / 1,70 / 0,61 / 0,41; positiv in 8 von 10 großen 60/40-Drawdowns; Drawdowns im Schnitt etwa 15 Monate | **bestätigt** (Exhibit 1 und Text) | https://www.aqr.com/-/media/AQR/Documents/Insights/Journal-Article/AQR-JPM-Fall-2017.pdf |
| 28 | McLean & Pontiff 82 / 26 % / 58 % | **korrigiert** (W14) | Wiley-Abstract, LSE-WP |
| 29 | Barro & Ursúa: 232 Crashs, 100 Depressionen, 71 gepaart, 41 % mit Krieg, 22 % / 3 %, 46 % / 8 %, 67 % / 83 %, Risikoaversion 3,5, Prämie 7 % | **bestätigt** (alle Werte) | https://www.nber.org/papers/w14760 |
| 30 | Reinhart & Sbrancia: Realzins etwa die Hälfte der Zeit negativ 1945–80; USA/UK 3–4 % des BIP pro Jahr | **bestätigt**; zusätzlich Australien und Italien etwa 5 % | https://www.nber.org/papers/w16893 |
| 31 | Irwin: Importe −40 %, Zoll −4–8 %, etwa ein Viertel durch den effektiven Zoll | **bestätigt**; zusätzlich: Spezifische Zölle plus Deflation brachten weitere −8–10 % | https://www.nber.org/papers/w5509 |
| 32 | Baltussen et al.: 24 Faktoren 1800–2016, 217 Jahre; 64 % / 85 % von etwa 450 Anomalien mit t < 2 / 3 (Hou et al.) | **bestätigt** | https://pure.eur.nl/files/37393580/1_s2.0_S0304405X21003007_main.pdf (S. 1–3) |
| — | Baltussen: Value-Sharpe 0,62 → 0,20; 43 Bärenjahre / 74 Rezessionsjahre; Trend 8,30 % vs. 9,66 % | **nicht prüfbar in diesem Durchgang** (steht nach S. 3 des PDFs) | wie 32 |
| — | Eichengreen & Sachs: Abwertung half den Erstabwertern, Spillover negativ, koordinierte Abwertung hätte geholfen | **bestätigt** (qualitativ) | https://www.nber.org/papers/w1498 |

## 3. Nachrechnung

### 3.1 Bären (rTR, 20-%-Zickzack auf Monatsdaten)

Alle **21 Bären** stimmen exakt mit basisraten_150_jahre.md überein: Peak, Tief, Tiefe, Monate und CAPE. Stichproben:

| Peak → Tief | rTR | nomP | Erholung rTR / nomP (Monate) | CAPE am Peak |
|---|---|---|---|---|
| 1929-09 → 1929-11 | −33,8 % | −34,2 % | 86 / 300 | 32,6 |
| 1930-04 → 1932-06 | −72,6 % | −81,3 % | 71 / 272 | 25,8 |
| 1973-01 → 1974-12 | −50,1 % | −43,4 % | 144 / 90 | 18,7 |
| 2000-08 → 2003-02 | −44,8 % | −43,7 % | 153 / 81 | 42,9 |
| 2007-10 → 2009-03 | −49,9 % | −50,8 % | 65 / 65 | 27,3 |
| 2021-11 → 2022-10 | −24,5 % | −20,2 % | 28 / 25 | 38,6 |

Gruppen:

| Gruppe | n | Ø Tiefe | Median Tiefe | Median Erholung |
|---|---|---|---|---|
| Mit NBER-Rezession | 14 | −36,6 % | −32,8 % | 49,5 Monate |
| Ohne NBER-Rezession | 7 | −29,9 % | −26,7 % | 28 Monate |

Die Notiz nennt im Median −32,7 %; das ist eine Rundungsdifferenz.

Zusatzauswertung (eigene Rechnung, anekdotisch):
- CAPE am Peak ≥ 25: n = 5 (1929, 1930, 2000, 2007, 2021). Ø −45,1 % gegenüber −31,0 % bei den übrigen 16. 1929 und 1930 sind dabei eine einzige Episode.
- Inflation am Peak ≥ 5 %: n = 4 (1916, 1919, 1980, 2021).

### 3.2 CPI-Regime, Forward-Renditen (rTR)

| Regime (Monat t) | n (1 J.) | 1 J. Ø | 10 J. p. a. |
|---|---|---|---|
| < 0 % | 172 | +17,1 % | — |
| 0–3 % | 594 | +11,0 % | +6,3 % |
| 3–5 % | 275 | +7,6 % | — |
| ≥ 5 % fallend | 100 | +7,1 % | +11,2 % |
| **≥ 5 % steigend (1914–2026)** | **203** | **−0,8 %** (Median −0,1 %, 51 % negativ) | **+9,3 %** (n = 185) |
| ≥ 5 % steigend (1872–2026, mit WPI) | 304 | +1,4 % (48 % negativ) | +7,6 % |

Alle Werte stimmen mit der Notiz überein.

Neu und für den Bericht wichtig: Nach Monaten mit ≥ 5 % steigender Inflation liegt die **10-Jahres-Rendite höher als nach 0–3 %** (9,3 % gegenüber 6,3 %). Der Schaden ist kurzfristig (1 Jahr), danach kehren die Renditen zum Mittel zurück. Ein Check-Skript darf aus dem Regime deshalb nur ein **taktisches** Signal für 12 Monate ableiten, kein strategisches Untergewicht.

### 3.3 Effektive Stichprobe des Inflationsregimes

Die 203 Monate bilden 20 zusammenhängende Läufe. Davon sind **11 mindestens 6 Monate lang**:

| Nr. | Zeitraum |
|---|---|
| 1 | 1916-03 – 1918-03 |
| 2 | 1920-02 – 1920-07 |
| 3 | 1941-07 – 1942-09 |
| 4 | 1946-07 – 1947-07 |
| 5 | 1950-12 – 1951-12 |
| 6 | 1969-03 – 1970-07 |
| 7 | 1973-04 – 1975-02 |
| 8 | 1977-03 – 1978-03 |
| 9 | 1978-05 – 1980-11 |
| 10 | 1990-08 – 1991-02 |
| 11 | 2021-06 – 2022-11 |

Die 12-Monats-Fenster überlappen sich. Das effektive n liegt deshalb bei **etwa 11, nicht 203**. Konfidenzintervalle auf Monatsbasis wären stark überzeichnet.

### 3.4 Aktueller Stand

| Größe | Wert | Einordnung |
|---|---|---|
| CPI yoy Nov. 2026 | 3,68 % (Vorjahr 2,68 %) | Regime **3–5 % steigend**, nicht ≥ 5 % |
| CAPE | 37,3–38,3 | Liegt seit 1871 nur 2000 und 2021 höher. Die Zelle CAPE ≥ 35 mit 10 Jahren hat n = 34 Monate aus im Wesentlichen 2 Episoden und ist damit anekdotisch. |

## 4. Wiederkehr-Matrix 1871–2026

„Robust“ heißt: mindestens 10 unabhängige Episoden **oder** ein Panel über mehrere Länder mit Primärquelle. „Anekdotisch“ heißt: weniger als 5 Episoden, nur USA, Ursache nicht isoliert.

| Faktor | Episoden (Auswahl) | Aktienergebnis | n | Urteil |
|---|---|---|---|---|
| **Kreditboom → Krise** | USA 1873, 1893, 1907, 1930, 1984 (S&L), 2007 (JST); Panel 14–18 Länder | Krisen-Bären (JST): n = 4, Median −43,3 % rTR. Muir: −43 % vs. −23 %. Greenwood et al.: 40 % vs. 7 % Krisenwahrscheinlichkeit in 3 Jahren | USA 6; Panel 67 Krisen / 209 Rezessionen (Muir) | **robust** (Panel). Zeitpunkt unscharf: Das Signal gilt für 3 Jahre und eignet sich nicht für Market-Timing. |
| **Bankaktien-Crash** | Baron, Verner & Xiong: 46 Länder, 1870–2016 | Große Rückgänge bei Bankaktien gehen Kreditkontraktion und Paniken voraus | Panel | **robust** (qualitativ). Die Schwelle von 30 % und die Effektgrößen sind **nicht verifiziert**. |
| **Inflation ≥ 5 % und steigend** | 11 US-Episoden seit 1914 (3.3); Neville 8 Regime; DMS 35 Länder | 1 J. Ø −0,8 % (US); Neville −7 % real p. a.; DMS −10 % real. 10 J. danach **überdurchschnittlich** (+9,3 %) | 11 (US), Panel | **robust** für 1 Jahr negativ, **robust** für Mittelwert-Rückkehr nach 10 Jahren. Anleihen leiden stärker (DMS −24,7 %). |
| **Verfrühte Straffung** | 1936–37 (Reservesätze verdoppelt) → Bär 1937-02 −41,8 %; 1928–29 (Fed-Erhöhungen) → 1929; 1920 (Diskontsatz 7 %) → Bär 1919-07 −29,7 % | Tiefe Bären, jeweils mit Rezession | 3 | **anekdotisch**. Ursache nicht isoliert (1929: Bewertung und Kredit; 1920: Nachkriegsdeflation). 1937 ist der sauberste Fall; der Dow-Rückgang ist im Fed-Essay nicht beziffert. |
| **Goldbindung vs. Abwertung** | 1873, 1893, 1907, 1914, 1931 mit Goldabflüssen; Abwertung UK 9/1931, USA 4/1933 | Erstabwerter erholten sich schneller (Eichengreen & Sachs; Bernanke & James, 24 Länder); USA: Erholung 1933–37 durch Gold-Zuflüsse (Romer) | Panel 1930er | **robust** für die Realwirtschaft. Für Aktien **nicht direkt belegt**: Kursreaktionen beim Goldausstieg habe ich nicht in einer Primärquelle gefunden. |
| **Schuldenfinanzierter Tech-Capex-Boom** | Kanäle 1790er/1830er, Railway UK 1844–47, US-Eisenbahnen 1873/1893, Elektrifizierung 1920er, Dotcom/Telekom 2000, KI 2023– | Die Technik setzte sich durch, die Kapitalgeber verloren: Railway-Aktien etwa −⅔ bis 1850; Bär 2000-08 −44,8 % rTR mit 153 Monaten Erholung | etwa 5–6 | **mittel**. Das Muster ist konsistent (Quinn & Turner, BIS), aber n ist klein und Blasen werden im Nachhinein ausgewählt. Railway 7 % des BIP und BIS 4,5x sind sekundär. |
| **Marktkonzentration** | Eisenbahnen 1900 (63 % Sektoranteil); Top-10 2026 bei 33–37 % (Nenner, siehe W11) | Kein sauberer Vorlauf auf Index-Renditen belegt. Bessembinder: Gewinne konzentrieren sich strukturell immer | 1–2 Höchststände | **anekdotisch** als Timing-Signal, **robust** als Strukturbefund (Bessembinder). |
| **Zölle / Handelskrieg** | Smoot-Hawley 1930; (McKinley-Zoll 1890, nicht geprüft); 2018–19; 2025–26 | Smoot-Hawley: Importe −40 %, davon durch den Zoll nur 4–8 % (Irwin). Für Aktien **zweitrangig gegenüber Geldpolitik und Deflation** | 1 sauber belegt | **anekdotisch**. Keine Primärquelle beziffert die Aktienreaktion. |
| **Krieg / Geopolitik** | 1914 (NYSE 31.7.–12.12. geschlossen), 1916-11 Bär −39,4 %, 1939-10 bis 1942-04 −37,7 %, 1946 −35,4 % (Nachkriegsinflation), Iran 2026 | Barro & Ursúa: 41 % der gepaarten Crash-Depressionsfälle mit Krieg. Verliererländer: Italien 1945 −72,9 % real, Deutschland, Japan. USA: Krieg plus Inflation schadet; allein ist der Effekt mäßig | Panel (Barro & Ursúa); USA 4 | **robust**, dass Krieg auf Länderebene das größte Totalverlustrisiko ist (Survivorship). Für US-Indizes allein **anekdotisch**. |
| **Finanzrepression** | 1942–51 (Zinsdeckel, Accord), 1945–80 Industrieländer, 2010er | Anleihen real negativ (USA/UK 3–4 % des BIP pro Jahr liquidiert). Aktien relativ besser, solange das Wachstum hoch war | Panel (Reinhart & Sbrancia) | **robust** für „Anleihen verlieren“, **mittel** für „Aktien gewinnen relativ“ (abhängig vom Wachstum). |
| **Politischer Druck auf die Notenbank** | Peg 1942–51 bis zum Accord; Burns / Nixon 1971–72; 2025–26 | Inflation 17,6 % 1946–47 unter dem Peg. 1973–74 −50,1 % rTR nach der Burns-Phase | 2–3 | **anekdotisch**. Der Druck ist schwer zu messen; in den Notizen gibt es keinen Panel-Index zur Notenbank-Unabhängigkeit gegen Aktienrenditen. |
| **Bewertungsextrem (CAPE ≥ 30–35)** | 1929, 1999–2000, 2021, 2025–26 | 10 J. p. a. nach CAPE ≥ 35: Ø −2,6 % real. Bären mit CAPE ≥ 25 am Peak im Ø −45 % | 57 Monate (≥ 30) bzw. 34 Monate (≥ 35) aus 2–3 Episoden | **Richtung robust** (Campbell & Shiller; Regression über 150 Jahre), **Zellen-Basisrate anekdotisch**. Der Zeitpunkt ist nicht ableitbar: 2000 war der CAPE schon seit 1996/97 hoch. |

Zusammenhänge, die sich wiederholen (aus der Matrix abgeleitet, eigene Synthese):
1. **Am tiefsten werden Bären, wenn mehrere Faktoren zusammenkommen**: Bewertung plus Kredit plus Straffung oder Goldbindung (1929–32, 2000–03 ohne Kredit, 2007–09 ohne Bewertungsextrem). Ein einzelner Faktor erzeugt im Mittel Bären um −25 bis −30 %.
2. **Inflation schadet kurzfristig und Anleihen mehr als Aktien.** Über 10 Jahre gleicht sich das wieder aus.
3. **Politik beendet Krisen über die Geldpolitik** (Abwertung, Kreditgeber letzter Instanz, QE). Handels- und Fiskalpolitik wirken zweitrangig.
4. **Langfristrisiko ist ein Länderrisiko** (Krieg, Enteignung, Repression): Die Chance auf einen realen 30-Jahres-Verlust liegt bei 12 % statt 1 %. Das spricht für Länderdiversifikation statt Timing.

## 5. Lücken, die ein Bericht als unverifiziert kennzeichnen muss

| Thema | Status |
|---|---|
| **Baltussen et al.**: Value-Sharpe 0,62 → 0,20; Werte in guten und schlechten Zuständen (43 / 74 Jahre, 8,30 % / 9,66 %) | nur S. 1–3 gelesen |
| **Baron, Verner & Xiong**: 30-%-Schwelle, Effektgrößen | NBER w26908 nicht gelesen |
| **Kursreaktion beim Goldausstieg** (1931 UK, 1933 USA) | keine Primärquelle |
| **Dow-Rückgang 1937–38** | Fed-Essay ohne Zahl; nur eigene Shiller-Rechnung −41,8 % rTR |
| **DMS-Regimetabelle** (W12, 11,6 / 1,8) | Yearbook 2026 nicht geöffnet |
| **Konzentration**: GSAM 36,5 %, Bloomberg Intelligence 48 % (sekundär), 24/7 Wall St „Top-3 > 21 %“ (keine zulässige Quelle, streichen oder ersetzen) | nicht primär geprüft |
| **KI-Capex**: BIS 4,5x, Railway 7 % des BIP, US-Eisenbahnen 1871 4,3 %, Hyperscaler-Anleihen (GS etwa 250 Mrd. vs. DB etwa 320 Mrd., widersprüchlich) | sekundär bzw. widersprüchlich |
| **EZB-Leitzins 2,75 %, HICP 3,7 %** | EZB-Seite nicht geöffnet |
| **Korrektur −11,8 %** (aktueller Stand) | nicht geprüft |
| **Brent 88,86** (W8) | Reuters nicht geöffnet |
| **Herndon, Ash & Pollin** (Reinhart-Rogoff-Kritik), **Goyal & Welch** (OOS-R² −11,45 / −25,65 nur in einer 1965-Notiz geprüft) | in diesem Durchgang nicht geprüft |
| **Jordà**: Standardabweichung 21,3 % | im PDF-Text nicht gefunden |
| **Bessembinder** „1.092 Firmen“ | genaue Zahl nicht auf der ASU-Seite |
| **Pástor & Veronesi 2009** | aus dem Gedächtnis (Notiz sagt das selbst) |
| **Methodisch**: Daten vor 1913 nutzen den Warren-Pearson-Großhandelsindex statt CPI; Dividenden vor 1926 sind von Cowles interpoliert; Monatsmittel glätten Crashs (W2). Das CPI-Regime hat ein effektives n von etwa 11. Alle US-Befunde sind survivorship-belastet (Jorion & Goetzmann). | dauerhaft im Bericht nennen |
| **Daten-Bug**: In `daten/shiller_extended_monthly.csv` ist für Dez. 2026 der Preis ersetzt, der CAPE von 38,33 aber nicht neu berechnet | vor Skript-Nutzung korrigieren (37,34) |
