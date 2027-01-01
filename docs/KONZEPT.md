# finance-AI – Konzept

Stand: 2026-11-26 · Ergebnis von drei Grill-Sessions (21., 25. und 26.11.2026)

## Idee

Spezialisierte KI-Agenten recherchieren Quellen, für die eine einzelne Person
keine Zeit hat: Insider-Käufe, Fonds-Positionen, Trades von Politikern und Posts
einflussreicher Personen. Ein Entscheidungs-Agent führt die Infos zusammen und
handelt auf **einem** Portfolio. Ein Dashboard zeigt Briefings, Vorschläge und
Kennzahlen.

Der Fokus liegt auf **risikoreichen Investments mit hohem Potenzial**, also jungen
Unternehmen und Nischenwerten.

## Festgelegt

### Umfang

- Der sichere Bereich (Sparplan, Rebalancing) ist **nicht** Teil des Projekts.
  Ein Sparplan läuft beim Broker ohne Software.
- Volle Konzentration auf den riskanten Bereich.

### Agenten

| Agent | Aufgabe |
|---|---|
| Insider-Experte | Käufe von Vorständen, Aufsichtsräten und Großaktionären über 10 % (SEC Form 4, Directors' Dealings) |
| Nachrichten-Experte: Firmen | Wertet Nachrichten und Reden aus, die eine Firma ausdrücklich nennen. Quellen: GDELT und offizielle Mitschriften (whitehouse.gov). Erzeugt Kauf- und Verkaufssignale. |
| Nachrichten-Experte: Themen | Schließt von einem Thema einer Nachricht (z. B. Kernkraft-Förderung) auf passende kleine Firmen. Wählt **nur** aus der SEC-Firmenliste (Branchencode SIC) und belegt jede Wahl mit einer Stelle aus dem 10-K. |
| Fonds-Experte | Positionen großer Fonds (SEC 13F). Die Daten kommen bis zu 45 Tage verzögert. **Zurückgestellt** bis nach dem Firmen-Agenten. |
| Politik-Experte | Trades von US-Kongressmitgliedern (STOCK Act). Die Daten kommen bis zu 45 Tage verzögert. |
| Social-Media-Experte | Posts einflussreicher Personen. Aufgeteilt in einen **Signal-Agenten** (handelt) und einen **Kontext-Agenten** (liefert nur Briefings). |
| Devisen-Experte | Währungshandel (Bereich D). Läuft getrennt vom Aktien-Testlauf, mit eigenem Vergleichsmaßstab. Umfang noch offen. |
| Day-Trading-Modus | Eigener Gewinnbereich, getrennt vom Haupt-Portfolio: eigenes Portfolio, eigene Schatten-Bewertung, eigenes Budget und eigene Grenze für das Abschalten. Zuständig ist A. Wird in Stufen verfolgt, jede mit vorab festgelegtem Urteil; derzeit hängt alles Weitere an Stufe 0 (Latenz-Messung) und an der Wiedervorlage der zurückgestellten Stufe N (Nachrichten und Social Media). Siehe [WEG-ZUM-ECHTEN-GELD.md](WEG-ZUM-ECHTEN-GELD.md), Abschnitt 8. |
| Entscheidungs-Agent | Führt alle Experten-Infos zusammen und handelt auf dem Haupt-Portfolio |

### Befugnisse

| Phase | Was die Agenten dürfen |
|---|---|
| Technischer Test | Sie handeln **automatisch** auf dem Paper-Konto des Brokers. |
| Echtes Geld | Sie handeln **automatisch** innerhalb fester Regeln, auf einem eigenen Cash-Konto ohne Margin. |

Geändert am 25.12.2026: Eine Phase mit Freigabe jeder Order gibt es nicht mehr
([WEG-ZUM-ECHTEN-GELD.md](WEG-ZUM-ECHTEN-GELD.md), Abschnitt 4).

### Messung

- **Ein Haupt-Portfolio:** Der Entscheidungs-Agent handelt auf kombinierten
  Signalen.
- **Schatten-Bewertung pro Experte:** Jedes Signal wird protokolliert und so
  bewertet, als hätte man nur darauf gehandelt. Daran zeigt sich, ob die
  Kombination besser ist als jeder Experte allein und welcher Experte nur
  Rauschen liefert.
- **Doppelte Bewertung jeder Order** (sofort und mit 1 Stunde Verzögerung):
  zählt nicht mehr fürs Urteil, weil es keine Freigabe mehr gibt.
- **Vergleichsmaßstab:** ein Small-Cap-ETF.
- **Rendite:** Ziel ist die Gesamtrendite, also Dividenden so gezählt, als
  wären sie wieder angelegt, für Aktien und ETF gleich. **Stand 23.12.2026
  misst das System nur die Kursrendite.** Yahoo bereinigt Stundenkurse nicht um
  Dividenden, nur um Splits. Geprüft an IWM mit der Ausschüttung vom 15.12.2026:
  Stündlich sind bereinigte und unbereinigte Kurse gleich, täglich liegen sie
  vor dem Stichtag 0,4 % auseinander. Damit fehlen vor allem die Ausschüttungen
  des ETF, und die Strategie sieht im Vergleich besser aus, als sie ist. Offen
  für B: Dividenden aus Yahoos `actions` in `evaluation/` einrechnen.
  Quellensteuer auf Dividenden wird nicht abgezogen. Anpassungen bis 0,1 %
  rechnet die Kursreihe nicht auf ältere Kurse um.

### Regeln

Beschlossen am 25.12.2026, ersetzt das Paper Trading über 6 Monate.
Einzelheiten: [WEG-ZUM-ECHTEN-GELD.md](WEG-ZUM-ECHTEN-GELD.md), Abschnitte 1 bis 5.

- **Gleiche Regel für jeden Experten und für das Haupt-Portfolio.** Was im
  Backtest keinen Vorteil gegenüber dem ETF bringt, wird nicht gehandelt.
- **Die Leistung misst nur der Backtest,** nach Gebühren und Slippage:

| Prüfung | Konsequenz |
|---|---|
| 2011-07 bis 2022-12 „bestanden“ | weiter zum zurückgehaltenen Zeitraum |
| 2011-07 bis 2022-12 „knapp“ oder „durchgefallen“ | weiterentwickeln, nicht investieren |
| 2023–2026, genau einmal ausgewertet, im Mittel vor dem ETF | technischer Test auf dem Paper-Konto |
| 2023–2026 nicht vor dem ETF | Strategie einstellen, nicht nachbessern |

- **Technischer Test** auf dem Paper-Konto, mindestens 10 Handelstage. Er prüft
  die Technik, nicht die Rendite.
- **Abschalten bei 25 % unter der Einzahlung,** gemessen am Kontowert, den der
  Broker meldet. Das ersetzt die Grenze von 20 %.
- **Broker:** Interactive Brokers.

### Nachrichten-Experten (Absprache vom 26.11.2026)

Im Team mündlich abgesprochen, hier schriftlich festgehalten:

- Bereich C baut zuerst den **Firmen-Agenten**, danach den **Themen-Agenten**.
  Der Fonds-Experte (13F) kommt danach.
- Quellen: **GDELT** (kostenlos, offizielle API, alle 15 Minuten aktualisiert)
  und **offizielle Mitschriften** (whitehouse.gov, Behörden, per RSS).
  X und Truth Social bleiben eine Idee für später, solange der Datenzugang
  nicht geklärt ist.
- Ein günstiger Vorfilter ohne LLM (Firmenname aus der SEC-Liste oder feste
  Themenliste) entscheidet, welche Artikel das LLM überhaupt liest.
- Jeder LLM-Aufruf läuft über eine Stelle mit einstellbarer Kostengrenze. In
  Tests gibt das LLM feste Antworten.
- Verkaufssignale werden erzeugt, aber vorerst nur protokolliert, weil der
  Entscheidungs-Agent nur Käufe handelt.
- **Prüfung Firmen-Agent:** Ein echter vergangener GDELT-Artikel, der eine
  kleine US-Firma nennt, ergibt als Fixture genau das erwartete Signal mit
  Quellenlink. Ein Artikel ohne passende Firma ergibt kein Signal.

### Datenzugang

- **Zunächst keine kostenpflichtigen Daten-APIs.** Es werden nur frei zugängliche
  Quellen genutzt (siehe [PLAN.md](PLAN.md)).

## Kritische Punkte aus der Diskussion

- **Kein Geschwindigkeitsvorteil bei großen Werten.** Trump-Posts und ähnliche
  Nachrichten werden von Algorithmen in Sekunden eingepreist. Die doppelte
  Bewertung soll zeigen, ob davon nach einer Stunde noch etwas übrig ist.
- **Falsche Zielgruppe bei Social Media.** Posts von Politikern bewegen vor allem
  Indizes, Sektoren und Großkonzerne, selten junge Unternehmen.
- **Insider-Käufe sind die am besten belegte Quelle.** Sie sagen Renditen voraus,
  besonders bei kleinen Firmen (Lakonishok & Lee 2001, *Review of Financial
  Studies*). Verkäufe sagen wenig aus.
- **Fonds- und Politiker-Daten sind veraltet,** wenn sie öffentlich werden. Die
  Belege zu Politikern sind widersprüchlich (Ziobrowski et al. 2004; Eggers &
  Hainmueller 2013, *Journal of Politics*).
- **Mehr Experten heißt weniger Aussagekraft pro Experte.** In 6 Monaten gibt es
  nur begrenzt viele Trades.
- **LLMs können Quellen falsch verstehen oder Fakten erfinden.** Jedes Signal
  braucht deshalb einen Quellenlink.
- **Survivorship Bias.** Die meisten jungen Unternehmen steigen nicht stark.

## Offen

### Pflicht vor dem ersten echten Euro

- [ ] Wie viel Kapital insgesamt eingesetzt wird
- [ ] Harte Obergrenze pro Position und für das Gesamtrisiko
- [ ] Notgroschen separat angelegt, außerhalb des Systems
- [ ] Verlustgrenze relativ fassen? Vorschlag: Abbruch bei 20 % *mehr* Verlust
      als der ETF im selben Zeitraum. Noch nicht bestätigt.

### Noch zu klären

- [ ] Monatliches Kostenbudget für LLM-Aufrufe. Das ist die einzige API, die sich
      nicht vermeiden lässt, wenn die Agenten KI-gestützt arbeiten sollen.
      Die Nachrichten-Experten brauchen es als Erste.
- [ ] Themen-Agent: Ist die SEC-Firmenliste (SIC und 10-K) die richtige Quelle
      für die Zuordnung Thema → Firma? Noch einmal überdenken.
- [ ] Zwei neue Nachrichten-Experten heißen weniger Trades pro Experte. Reicht
      das in 6 Monaten für eine belastbare Messung?
- [ ] Beobachtungsliste für Social Media: Wer kommt drauf, und mit welcher
      Begründung? Marktrelevanz von Barron Trump ist unbelegt.
- [ ] Zugang zu Social Media ohne API (X und Truth Social)
- [x] Vergleichsmaßstab ist der Small-Cap-ETF IWM (entschieden am 01.01.2027)
- [ ] Devisen-Experte (D): Welche Paare, welche freie Kursquelle, welcher
      Vergleichsmaßstab und welche Kosten? Ohne Maßstab lässt sich nicht
      sagen, ob er etwas bringt.
- [x] Standardwerte des Entscheidungs-Agenten (entschieden am 01.01.2027):
      15 Plätze, 30 Tage Haltedauer, Börsenwert bis 2 Mrd. USD, nur
      opportunistische Insider (siehe PLAN.md, M3)
- [x] Abbruchregel: Abgeschaltet wird bei 25 % unter der Einzahlung im Konto
      beim Broker. Testläufe ohne Broker-Konto haben seit dem 01.01.2027 keine
      Warnung mehr, die alte Grenze von 20 % ist überholt.
