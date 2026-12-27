# Bärenmärkte, Korrekturen, Energieschocks und Bewertungs-Prognosekraft (S&P 500, 1965–2026)

Methodik der eigenen Rechnungen (gilt für alle Zahlen ohne Literaturquelle):
- **Kursdaten:** S&P 500 Kursindex (^GSPC, ohne Dividenden), **tägliche Schlusskurse** 04.01.1965–23.12.2026 von Yahoo Finance, Chart-API `https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC` (15 597 Handelstage). Der Wert vom 23.12.2026 ist ein Intraday-Stand; der 22.12.2026 fehlt im Datensatz.
- **Inflation:** CPI-U (CPIAUCSL, monatlich) von [FRED](https://fred.stlouisfed.org/series/CPIAUCSL); Tageskurs geteilt durch CPI des Monats. „Real“ heißt hier **realer Kursindex ohne Dividenden** – das überzeichnet reale Erholungszeiten in Hochinflationsphasen stark (Dividendenrendite 1970er ≈ 3–5 %). Total-Return-Erholungen sind deutlich kürzer; nicht berechnet (Shiller-Datei ließ sich mangels Excel-Parser nicht auslesen → Gap).
- **Rezessionen:** NBER-Rezessionsindikator USREC über [FRED](https://fred.stlouisfed.org/series/USREC) (Monate zwischen NBER-Peak und -Trough), Primärquelle [NBER Business Cycle Dates](https://www.nber.org/research/data/us-business-cycle-expansions-and-contractions).
- **Öl:** WTI Spot, Monatsdurchschnitt (WTISPLC) von [FRED](https://fred.stlouisfed.org/series/WTISPLC).
- **Algorithmus:** (a) Drawdown vom jeweiligen Allzeithoch (ATH) bis zum tiefsten Schluss, bevor das ATH wieder erreicht wird; (b) Zickzack mit 10 %-Umkehrschwelle, um Rückgänge *innerhalb* längerer Drawdowns (1976–78, 2010, 2011) zu finden. „Monate“ = Tage/30,44. Erholung = erster Schluss ≥ Peak-Schluss.
- **Definitionsabhängigkeit:** Mit Schlusskursen fallen 1990 (−19,9 %), 2018 (−19,8 %), 1998 (−19,3 %), 2011 (−19,4 %), 1976–78 (−19,4 %) und 2025 (−18,9 %) knapp unter die 20 %-Schwelle. Wer Intraday-Tiefs nimmt, zählt einige davon als Bärenmarkt; daher die ≥19 %-Grenze dieser Notiz.

## Wie viele Bärenmärkte seit 1965 überlappten mit einer NBER-Rezession, und wie unterschieden sich Tiefe und Erholungszeit?

### Takeaway
Von 9 Bärenmärkten mit ≥20 % (Schlusskurs, vom ATH) seit 1965 überlappten 6 mit einer NBER-Rezession. Rezessions-Bären waren im Schnitt ~42 % tief, brauchten ~18 Monate bis zum Tief und ~52 Monate (Median) bis zum nominalen Altzeithoch; Nicht-Rezessions-Bären (1966, 1987, 2022) waren ~27 % tief, ~7 Monate bis zum Tief und ~21–23 Monate bis zur Erholung – Rezession verdoppelt grob die Tiefe und verdoppelt bis verdreifacht die Erholungsdauer. 2020 ist der große Ausreißer (Rezession, aber 6 Monate Erholung).

### Cited Findings

**Haupttabelle: alle Rückgänge ≥19 % seit 1965 (eigene Berechnung, Methode oben)**

| # | Peak (Schluss) | Tief (Schluss) | Tiefe | Monate bis Tief | Monate bis nom. Erholung | Monate bis reale Erholung (Kurs, CPI) | NBER-Rezession überlappt? | Auslöser (Kategorie) | Was beendete ihn (Politik) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 09.02.1966 (94,06) | 07.10.1966 (73,20) | **−22,2 %** | 7,9 | 14,8 (Mai 1967) | 29,0 | nein | Inflation/Straffung („Credit Crunch“ 1966) | Fed-Lockerung Ende 1966 |
| 2 | 29.11.1968 (108,37) | 26.05.1970 (69,29) | **−36,1 %** | 17,8 | 39,2 (März 1972) | 288 (Dez 1992!) | ja (Dez 1969–Nov 1970) | Inflation/Straffung, Bewertung („Go-Go“/Nifty-Fifty-Vorlauf) | Fed-Lockerung 1970 |
| 3 | 11.01.1973 (120,24) | 03.10.1974 (62,28) | **−48,2 %** | 20,7 | 90,1 (Juli 1980) | 175 (Aug 1987) | ja (Nov 1973–März 1975) | Inflation + Ölschock (Embargo) + Bewertung | Fed-Lockerung Ende 1974/1975 |
| 4 | 21.09.1976 (107,83)* | 06.03.1978 (86,90) | −19,4 % | 17,4 | 34,8 | 111 | nein | Inflation/steigende Zinsen | – (Teil des langen 1973–80-Drawdowns) |
| 5 | 28.11.1980 (140,52) | 12.08.1982 (102,42) | **−27,1 %** | 20,4 | 23,2 (Nov 1982) | 28,9 | ja (Juli 1981–Nov 1982) | Inflation/Straffung (Volcker) | Fed-Lockerung ab Sommer 1982 |
| 6 | 25.08.1987 (336,77) | 04.12.1987 (223,92) | **−33,5 %** (19.10.: −33,2 %) | 3,3 | 23,0 (Juli 1989) | 52,2 | nein | Bewertung + Marktstruktur (Portfolio-Insurance), Zinsanstieg | Fed-Liquiditätszusage 20.10.1987 |
| 7 | 16.07.1990 (368,95) | 11.10.1990 (295,46) | −19,9 % | 2,9 | 7,0 | 9,0 | ja (Juli 1990–März 1991) | Exogen (Ölschock Irak/Kuwait) + Kredit (S&L) | Fed-Zinssenkungen 1990/91 |
| 8 | 17.07.1998 (1186,75) | 31.08.1998 (957,28) | −19,3 % | 1,5 | 4,2 | 5,2 | nein | Kredit/Liquidität (Russland-Default, LTCM) | 3 Fed-Zinssenkungen Herbst 1998 |
| 9 | 24.03.2000 (1527,46) | 09.10.2002 (776,76) | **−49,1 %** | 30,5 | 86,2 (Mai 2007) | 179 (Feb 2015) | ja (März–Nov 2001) | Bewertung (Dotcom) → Rezession, 9/11, Bilanzskandale | Fed-Senkungen 2001–03 (Leitzins bis 1 %) |
| 10 | 09.10.2007 (1565,15) | 09.03.2009 (676,53) | **−56,8 %** | 17,0 | 65,6 (März 2013) | 72,4 | ja (Dez 2007–Juni 2009) | Kredit (Immobilien/Subprime, Bankenkrise) | Nullzins, QE (März 2009), Stresstests, TARP |
| 11 | 29.04.2011 (1363,61)* | 03.10.2011 (1099,23) | −19,4 % | 5,2 | 9,9 | 10,5 | nein | Kredit/Staatsschulden (Euro-Krise, US-Downgrade) | Fed „Operation Twist“, EZB-Maßnahmen |
| 12 | 20.09.2018 (2930,75) | 24.12.2018 (2351,10) | −19,8 % | 3,1 | 7,1 | 9,4 | nein | Straffung (Zinsen + QT) + Handelskrieg | Fed-„Pivot“ Jan 2019 |
| 13 | 19.02.2020 (3386,15) | 23.03.2020 (2237,40) | **−33,9 %** | 1,1 | 5,9 (Aug 2020) | 5,9 | ja (Feb–Apr 2020) | Exogen (COVID-19) | Nullzins + unbegrenztes QE + Fiskalpaket (CARES) |
| 14 | 03.01.2022 (4796,56) | 12.10.2022 (3577,03) | **−25,4 %** | 9,3 | 24,5 (Jan 2024) | 28,5 | nein | Inflation/Straffung | Ende des Zinserhöhungszyklus (2023), Disinflation |
| 15 | 19.02.2025 (6144,15) | 08.04.2025 (4982,77) | −18,9 % | 1,6 | 4,2 | 4,3 | nein | Exogen-politisch (Zollschock) | 90-Tage-Zollpause (9.4.2025) |

\* kein Allzeithoch; per Zickzack (10 %-Schwelle) innerhalb eines längeren ATH-Drawdowns gefunden. Erholungszeit 4 und 11 = bis zum eigenen Peak.

**Weitere bemerkenswerte 10–19 %-Korrekturen (eigene Berechnung, Schlusskurse)**
1967/68 −10,1 % · 1971 −13,9 % · 1975 −14,1 % · 1978 −13,6 % · 1980 (Feb–März, Credit Controls) −17,1 % · 1983/84 −14,4 % · 1989/90 −10,2 % · 1997 (Asienkrise) −10,8 % · 1999 −12,1 % · 2010 (Flash Crash/Euro) −16,0 % · 2015 −12,4 % und 2015/16 −13,3 % · Feb 2018 (Volmageddon) −10,2 % · 2023 −10,3 % · **06.10.2026 (7818,93) → 15.12.2026 (6893,46): −11,8 %, noch nicht erholt** (Stand 23.12.2026: 7378,44, −5,6 % unter Peak). Kein 2026-Rückgang vor Oktober erreichte −10 %: Tief 30.03.2026 = −9,1 % unter dem Hoch vom 27.01.2026.

**Mittelwerte (eigene Berechnung aus der Tabelle, nur ≥20 %-Bären)**

| Gruppe | n | Tiefe Ø / Median | Monate bis Tief Ø / Median | Monate bis nom. Erholung Ø / Median | Monate bis reale Kurs-Erholung Ø / Median |
|---|---|---|---|---|---|
| mit NBER-Rezession (1968–70, 1973–74, 1980–82, 2000–02, 2007–09, 2020) | 6 | −41,9 % / −42,2 % | 17,9 / 19,1 | 51,7 / 52,4 | 125 / 124 |
| ohne Rezession (1966, 1987, 2022) | 3 | −27,0 % / −25,4 % | 6,8 / 7,9 | 20,8 / 23,0 | 36,6 / 29,0 |

Near-Bären (19–20 %): 6 Fälle, nur 1990 mit Rezession; alle erholten sich nominal in ≤10 Monaten (außer 1976–78 innerhalb des Inflations-Drawdowns: 35 Monate).

- NBER-Rezessionen im Zeitraum laut USREC: 1/1970–11/1970, 12/1973–3/1975, 2/1980–7/1980, 8/1981–11/1982, 8/1990–3/1991, 4/2001–11/2001, 1/2008–6/2009, 3/2020–4/2020 — [FRED USREC](https://fred.stlouisfed.org/series/USREC), [NBER](https://www.nber.org/research/data/us-business-cycle-expansions-and-contractions). Seit 2020 hat NBER keine weitere Rezession datiert (USREC = 0 bis Nov 2026, [FRED](https://fred.stlouisfed.org/series/USREC)).
- Die Rezession 1980 (Feb–Juli) fiel mit einem −17,1 %-Rückgang zusammen (13.02.–27.03.1980; eigene Berechnung), also keinem Bärenmarkt.
- 1987: Der DJIA fiel am 19.10.1987 um 22,6 %, größter Tagesverlust der Geschichte; dem Crash folgte **keine Rezession und keine Bankenkrise**; US-Märkte übertrafen ihre Vor-Crash-Hochs in weniger als zwei Jahren — [Federal Reserve History: Stock Market Crash of 1987](https://www.federalreservehistory.org/essays/stock-market-crash-of-1987). Konsistent mit eigener Rechnung (S&P-Erholung Juli 1989, 23 Monate).
- 2026: US-BIP wuchs im 3. Quartal 2026 annualisiert 4,3 %, Arbeitslosenquote 4,1 % — kein Rezessionsumfeld trotz Ölschock und Zinserhöhungen — [Reuters, Mike Dolan, 01.12.2026](https://www.reuters.com/commentary/reuters-open-interest/oil-shock-didnt-stall-2026-growth-leaving-fed-sea-2026-12-01/).

### Inferences
- „Rezession ja/nein“ ist der stärkste einzelne Trenner für die Bärenmarkt-Schwere: Ohne Rezession endeten Rückgänge typischerweise bei 20–33 % und wurden in ≤2 Jahren aufgeholt; mit Rezession lag die Median-Erholung bei über 4 Jahren. Für ein Prüfskript heißt das: Rezessionswahrscheinlichkeit (nicht der Rückgang selbst) bestimmt das erwartete Ausmaß.
- Die realen Kurs-Erholungszeiten der Inflationsära (1968: 24 Jahre, 1973: 14,6 Jahre) zeigen, dass nominale Erholung in Hochinflationsphasen Kaufkraftverlust verdeckt; mit Dividenden wäre die reale Erholung aber deutlich kürzer – nicht als „24 Jahre Verlust für Anleger“ zitieren.
- 2020 ist ein Ausreißer: Rezession, aber Erholung in 6 Monaten – die Größe der geld- und fiskalpolitischen Antwort scheint die Dauer stärker zu bestimmen als die Rezession selbst.
- Die 2026er Korrektur (−11,8 %) fällt in die Kategorie „Straffung ohne Rezession“ (wie 2018, 2022); historisch endeten solche Phasen erst mit einem Ende der Zinserhöhungen.

### Gaps
- Reale **Total-Return**-Erholungszeiten nicht berechnet (Shiller-Datei `ie_data.xls` heruntergeladen, aber kein Excel-Parser verfügbar; die geladene Fassung ist zudem von Sept. 2023).
- Intraday-Tiefs (relevant für 1990, 2018, 2025 als „offizielle“ Bärenmärkte) nicht ausgewertet; Yahoo-Daten vor 1980er enthalten nur Schlusskurse verlässlich.
- Keine eigenständige, belegte Quelle für die Auslöser 1966, 1968–70, 1976–78, 2011, 2018 und 2025 in dieser Notiz gelesen; Kategorien dort beruhen auf Standardwissen und sollten vom Report-Writer mit Quelle versehen oder als Einschätzung markiert werden.

## Welche Bärenmärkte wurden von Inflation/Straffung, Kreditkrisen oder exogenen Schocks getrieben – und Energieschocks 1973, 1979, 1990, 2008, 2022, 2026?

### Takeaway
Grobe Zählung der 15 Rückgänge ≥19 %: Inflation/Straffung 6 (1966, 1968–70, 1976–78, 1980–82, 2018, 2022, teils 1973–74), Kredit/Finanzsystem 3 (1998, 2007–09, 2011; teils 1990), Bewertung 2 (1987, 2000–02), exogen 3 (1990 Öl, 2020 COVID, 2025 Zölle). Ölschocks führten nur dann zu tiefen Bärenmärkten, wenn sie auf hohe Inflation und eine straffende Fed trafen (1973–74); 1979–80, 2022 und 2026 lagen die Aktienverluste während des Ölpreisanstiegs bei unter 15 %, 2026 sogar unter 10 %.

### Cited Findings
**Auslöser/Politik (Literatur)**
- Die „Great Inflation“ 1965–1982 prägte die Politikreaktionen der Fed in dieser Ära; die Disinflation wurde unter Volcker durch scharfe Straffung erzwungen — [Federal Reserve History: The Great Inflation](https://www.federalreservehistory.org/essays/great-inflation); [Anti-Inflation Measures](https://www.federalreservehistory.org/essays/anti-inflation-measures); [Recession of 1981–82](https://www.federalreservehistory.org/essays/recession-of-1981-82).
- 1987: Ursachen u. a. Portfolio-Insurance-Verkäufe und unterschiedliche Abwicklungsfristen zwischen Aktien, Optionen und Futures; Fed reagierte mit Liquiditätsbereitstellung — [Federal Reserve History: Stock Market Crash of 1987](https://www.federalreservehistory.org/essays/stock-market-crash-of-1987).
- 1998: Beinahe-Kollaps von LTCM nach Russland-Default; Fed organisierte private Rettung und senkte die Zinsen — [Federal Reserve History: Near Failure of LTCM](https://www.federalreservehistory.org/essays/ltcm-near-failure).
- 2007–09: Subprime-Hypothekenkrise → Bankenkrise → Große Rezession — [Federal Reserve History: Subprime Mortgage Crisis](https://www.federalreservehistory.org/essays/subprime-mortgage-crisis); [The Great Recession](https://www.federalreservehistory.org/essays/great-recession-of-200709).
- Fed-Leitzinsänderungen 1990–2008 (Senkungen 1990–92, 1998, 2001–03, 2007–08): [Federal Reserve, Open Market Operations – Historical Changes of the Target Federal Funds Rate](https://www.federalreserve.gov/monetarypolicy/openmarket.htm).
- 2026: Iran-Krieg der USA und Israels ab Ende Februar 2026 (rund neun Monate) löste einen Energieschock aus; der durchschnittliche Rohölpreis 2026 lag ~30 % über 2025; die Fed unter dem neuen Vorsitzenden Kevin Warsh erhöhte die Zinsen statt sie zu senken; die S&P-500-Gewinne wuchsen dennoch drei Quartale in Folge um ~30 % (auch ex Energie), getragen vom KI-Boom — [Reuters, Dolan, 01.12.2026](https://www.reuters.com/commentary/reuters-open-interest/oil-shock-didnt-stall-2026-growth-leaving-fed-sea-2026-12-01/).
- Herbst 2026: Fed erhöhte im September 2026 und erneut im Dezember 2026; Ausverkauf in KI-Aktien wegen Finanzierungssorgen; S&P 500 am 10.12.2026 −2,91 % auf 7046,57 — [Reuters, 10.12.2026](https://www.reuters.com/business/wall-st-futures-drop-nvidia-warning-hawkish-fed-sap-sentiment-2026-12-10/); [Reuters Global Markets, 10.12.2026](https://www.reuters.com/world/china/global-markets-wrapup-1-2026-12-10/); [Reuters, 05.11.2026](https://www.reuters.com/business/sp-500-futures-steady-after-midterm-rally-nasdaq-lags-chip-weakness-2026-11-05/) (Nasdaq größter Tagesverlust seit 19 Monaten wegen KI-Regulierungsangst; Zinserhöhung im September 2026).
- Laufend Dez. 2026: Angriffe auf Tanker/Minen im Golf und an der Straße von Hormus halten Ölpreise volatil — [Reuters, 16.12.2026](https://www.reuters.com/business/energy/oil-prices-edge-higher-us-inventory-draw-2026-12-16/); [Reuters, 01.12.2026](https://www.reuters.com/business/energy/oil-edges-higher-mideast-disruptions-counter-supply-glut-concern-2026-12-01/).

**Energieschock-Tabelle (eigene Berechnung: WTI-Monatsmittel FRED WTISPLC; S&P 500 tägliche Schlusskurse Yahoo)**

| Schock | Ölpreis (WTI, Monatsmittel) | S&P 500 im Fenster | Tiefster Stand im Fenster | Rezession? | Quelle Kontext |
|---|---|---|---|---|---|
| 1973–74 (arabisches Embargo, Okt 1973) | 4,31 $ (Sep 73) → 10,11 $ (Jan 74): **+135 %** | 16.10.1973→31.12.1974: −37,8 % | 03.10.1974: −43,5 % (ATH-Drawdown gesamt −48,2 %) | ja | [Fed History: Oil Shock 1973–74](https://www.federalreservehistory.org/essays/oil-shock-of-1973-74) |
| 1978–80 (Iranische Revolution, Iran-Irak-Krieg) | 14,85 $ (Jan 79) → 39,50 $ (Apr 80): **+166 %** | 16.01.1979→31.12.1980: **+36,5 %** | 27.02.1979: −3,3 %; dazwischen −17,1 % (Feb–März 1980, Credit Controls) | ja (kurz, 1980) | [Fed History: Oil Shock 1978–79](https://www.federalreservehistory.org/essays/oil-shock-of-1978-79) |
| 1990 (Irak besetzt Kuwait, Aug 1990) | 18,64 $ (Juli 90) → 35,92 $ (Okt 90): **+93 %** | 01.08.→31.12.1990: −7,1 % | 11.10.1990: −16,9 % (vom Juli-Hoch −19,9 %) | ja | NBER-Daten oben |
| 2007–08 (Nachfrage-/Spekulationsspitze) | 54,57 $ (Jan 07) → 133,44 $ (Juli 08): **+145 %**; danach 41,02 $ (Dez 08): −69 % | 31.12.2007→11.07.2008: −15,6 % | danach GFC-Crash (−56,8 % gesamt) – Treiber Kredit, nicht Öl | ja | [Fed History: Great Recession](https://www.federalreservehistory.org/essays/great-recession-of-200709) |
| 2022 (Russland–Ukraine-Krieg, ab 24.02.2022) | 71,71 $ (Dez 21) → 114,84 $ (Juni 22): **+60 %** (Feb→Juni: +25 %) | 23.02.→30.06.2022: −10,4 % | 16.06.2022: −13,2 % (Jahres-Bär −25,4 % durch Fed-Straffung) | nein | eigene Rechnung |
| 2026 (Iran-Krieg, ab Ende Feb 2026) | 60,04 $ (Jan 26) → 102,13 $ (Mai 26) → 102,07 $ (Okt 26) → 89,38 $ (Nov 26): **+70 % bis Mai, +49 % Jan→Nov** | 26.02.→30.06.2026: **+8,5 %**; bis 21.12.2026: +6,4 % | 30.03.2026: −8,2 % (−9,1 % vom Jan-Hoch); Herbst-Korrektur −11,8 % eher Zinsen/KI | nein (BIP Q3 +4,3 % ann.) | [Reuters, 01.12.2026](https://www.reuters.com/commentary/reuters-open-interest/oil-shock-didnt-stall-2026-growth-leaving-fed-sea-2026-12-01/) |

### Inferences
- Die Aktienreaktion auf Ölschocks ist **konditional**: entscheidend ist, ob der Schock Inflation in eine bereits hohe Inflationsrate treibt und die Notenbank straffen muss (1973–74; teilweise 2022, 2026) und ob eine Rezession folgt (1973, 1990). Reine Ölpreisspitzen ohne Rezession (1979–80 bis April, 2026) gingen mit steigenden oder nur leicht fallenden Kursen einher.
- 1979–80 zeigt, dass der Aktien-Schaden der zweiten Ölkrise erst über die Volcker-Straffung kam (Bär 1980–82), nicht im Zeitfenster des Ölpreisanstiegs – Verzögerung über den Zinskanal.
- 2026 ist bisher ein „2022-light“: Ölschock + Fed-Erhöhungen, aber starke Gewinne (KI-Boom) – die Korrektur seit Oktober passt eher zum Muster „Straffung + Bewertung/Konzentration“ als zu einem Energie-Bären.
- Bewertungsgetriebene Bären (1987, 2000–02) und Kreditkrisen (2007–09) haben die längsten realen Erholungen außerhalb der Inflationsära; exogene Schocks mit massiver Politikantwort (2020, 2025) die kürzesten.

### Gaps
- EIA-Primärdaten nicht direkt abgerufen; WTI über FRED (Quelle dort: Dow Jones/EIA-nahe Spotpreis-Reihe). Brent-Reihe (DCOILBRENTEU) wegen FRED-Timeout nicht geladen.
- 1973 WTI-Monatsmittel (staatlich regulierter US-Preis) unterzeichnet den Weltmarkt-Schock nicht zwingend korrekt; für Weltmarktpreise wäre Saudi Arabian Light/Posted Price nötig.
- Keine Quelle gelesen, die die Aktienreaktion 2026 auf den Ölschock wissenschaftlich zerlegt (Öl vs. Zinsen vs. KI).

## Welche R² / Out-of-Sample-Leistung hat CAPE (bzw. P/E10) auf kurzen vs. langen Horizonten?

### Takeaway
In-sample ist CAPE auf 10-Jahres-Sicht ein starker Prädiktor (R² ≈ 30–40 % für reale Kursänderung/Rendite), auf 1-Jahres-Sicht fast wertlos (R² < 1–5 %). Out-of-sample ist die Evidenz schwach bis negativ: Bei Prognosestart 1965 hat e10/p (inverses CAPE) ein OOS-R² von −11,5 % (jährlich) bzw. −25,7 % (5-Jahres-Horizont) gegenüber dem historischen Mittelwert – d. h. CAPE taugt zur Einordnung langfristiger Renditeerwartungen, aber nicht als Timing-Signal.

### Cited Findings
- Campbell & Shiller (Update 2001, Daten 1872–2000, NBER WP 8221): Das Kurs-Dividenden-Verhältnis erklärt **< 1 %** der jährlichen Kursvarianz („short-run noise in stock prices swamps the predictable variation“), aber auf 10 Jahre **9 %** der Kursänderung. Das Kurs-/geglättete-Gewinne-Verhältnis (P/E10 = CAPE) hat für die 10-Jahres-Kursänderung ein **R² von 30 %**; eine Regression der **10-Jahres-Realrendite auf P/E10 hat R² = 40 %**, gegenüber 16 % für das Dividenden-Kurs-Verhältnis. P/E10 sagt das künftige Gewinnwachstum kaum vorher (R² 1 % auf 1 Jahr, 5 % auf 10 Jahre) – die Mean-Reversion läuft über den Kurs — [Campbell & Shiller, NBER Working Paper 8221 (2001), „Valuation Ratios and the Long-Run Stock Market Outlook: An Update“](https://www.nber.org/system/files/working_papers/w8221/w8221.pdf). (Original: Campbell & Shiller 1998, Journal of Portfolio Management; Grundlagen Campbell & Shiller 1988 – dort Signifikanztests für feste Horizonte.)
- Im Jan. 2000 lag P/E10 bei rekordhohen 44,9; die Regression prognostizierte eine stark negative 10-Jahres-Realrendite — [Campbell & Shiller 2001](https://www.nber.org/system/files/working_papers/w8221/w8221.pdf). (Eigene Rechnung bestätigt Richtung: S&P-Kursindex real erst Feb 2015 wieder auf dem März-2000-Niveau.)
- Goyal & Welch (2008, Review of Financial Studies): Die meisten in der Literatur vorgeschlagenen Prädiktoren „have predicted poorly both in-sample and out-of-sample for 30 years now“, sind instabil und hätten einem Anleger beim Markt-Timing nicht geholfen — [Goyal & Welch 2008, RFS 21(4), doi:10.1093/rfs/hhm014](https://www.ivo-welch.org/research/journalcopy/goyal2008comprehensive.pdf).
- Goyal & Welch 2008, Tabelle 1 (jährlich, Equity Premium): d/p IS-R² 0,49 %, OOS-R² −2,06 % (Prognose ab 20 Jahre nach Datenbeginn) bzw. −3,69 % (ab 1965); e/p IS-R² 1,08 %, OOS −1,78 % bzw. −1,10 % — [Goyal & Welch 2008](https://www.ivo-welch.org/research/journalcopy/goyal2008comprehensive.pdf).
- Goyal & Welch 2008, Tabelle 4 (e10/p = inverses CAPE, Daten 1882–2005): **jährlich** IS-R² 4,89 %, OOS-R² **+2,12 %** bei Prognosestart 1902, aber **−11,45 %** bei Prognosestart 1965; **5-Jahres-Horizont** IS-R² 16,47 %, OOS-R² −2,85 % (Start 1902) bzw. **−25,65 %** (Start 1965); monatlich 1927–2005 IS 0,49 %, OOS −0,83 % — [Goyal & Welch 2008](https://www.ivo-welch.org/research/journalcopy/goyal2008comprehensive.pdf). e10/p gehört zu den in-sample signifikanten Modellen mit negativer OOS-Leistung selbst nach Campbell-Thompson-Restriktionen — [ebd.](https://www.ivo-welch.org/research/journalcopy/goyal2008comprehensive.pdf).
- Goyal, Welch & Zafirov (2024, RFS 37(11):3490–3557): Prüfung von 29 neuen Variablen aus 26 Papers nach 2008 plus der 17 ursprünglichen, Daten bis Ende 2021; mehr als ein Drittel der neuen Variablen ist selbst in-sample nicht mehr signifikant, von den übrigen hat etwa die Hälfte schlechte OOS-Leistung — [RePEc-Abstract](https://ideas.repec.org/a/oup/rfinst/v37y2024i11p3490-3557..html); [SFI](https://www.sfi.ch/en/publications/a-comprehensive-2022-look-at-the-empirical-performance-of-equity-premium-prediction); [OUP](https://academic.oup.com/rfs/article/37/11/3490/7749383).
- Asness (2003, Journal of Portfolio Management 30(1):11–24, „Fight the Fed Model“): Das „Fed-Modell“ (Gewinnrendite vs. nominale Anleiherendite) hat **keine** Prognosekraft für langfristige reale Aktienrenditen; das einfache, unbereinigte KGV allein war dagegen „very effective“ — [AQR-Zusammenfassung](https://www.aqr.com/Insights/Research/Journal-Article/Fight-the-Fed-Model?aqrPDF=1); [ProQuest-Eintrag](https://www.proquest.com/scholarly-journals/fight-fed-model/docview/195591186/se-2).

### Inferences
- Für ein Prüf-Skript: CAPE als **Regime-/Erwartungsvariable** (10-Jahres-Renditeband, Positionsgröße) einsetzen, nicht als 1-Jahres-Timing-Trigger; die Evidenz (IS-R² 1 J. ≈ 0–5 %, OOS ab 1965 negativ) spricht klar gegen kurzfristiges Timing.
- Die hohe 10-Jahres-R² ist durch überlappende Beobachtungen aufgebläht (nur ~13 unabhängige 10-Jahres-Fenster seit 1872); Campbell & Shiller weisen selbst auf Überlappung hin. Das passt zur schwachen OOS-Bilanz.
- Asness’ Ergebnis bedeutet für 2026: „Hohe Bewertungen sind durch Zinsen gerechtfertigt“ (oder umgekehrt: steigende Zinsen machen Aktien automatisch teuer) ist kein empirisch belegtes Argument für Renditeprognosen.
- Bewertungsgetriebene Bären (1987: hohe Bewertungen + Zinsanstieg; 2000: CAPE 44,9) waren tief, aber Bewertung allein bestimmte nicht den Zeitpunkt – 2000 war CAPE schon seit 1996/97 historisch hoch.

### Gaps
- Kein eigener CAPE-Regressionslauf (Shiller-Datei nicht parsebar); aktueller CAPE-Wert Dez. 2026 nicht ermittelt.
- Volltext von Goyal, Welch & Zafirov 2024 nicht gelesen: genaue OOS-R²-Werte für e10/p / CAPE bis 2021 fehlen in dieser Notiz.
- Volltext Asness 2003 nicht gelesen (nur AQR-Zusammenfassung): konkrete R²-Werte (KGV vs. Fed-Modell für 10-Jahres-Realrendite) fehlen.
- Campbell & Shiller 1988/1998-Originale nicht direkt gelesen; Zahlen stammen aus dem Update 2001 (Daten bis 2000).
