# Aktueller Lebensmittel Aktionsfinder

## 1. Projektidee und Ziel

**Problem:** Lebensmittelketten veröffentlichen Aktionen meist als grafisch gestaltete PDF-Flugblätter. Automatisches Auslesen ist schwierig, weil Layout, Schriftgrößen und Box-Design je Händler stark variieren. In der ersten Vorlesung erwähnten Sie, dass Sie gerne mal etwas mit Lebensmittelvergleicher hätten. War notiert.

**Ziel:** Die aktuellen Aktions-PDFs Flugblätter automatisiert mit Webscrapping herunterladen und daraus Angebotsdaten extrahieren mit OCR/KI :

- Produktname
- neuer Preis (Text + optional als Zahl)
- alter Preis (falls vorhanden)
- Bedingungen (z. B. "1+1", "ab 3 Stk.")
- Gültigkeitszeitraum

**Ergebnis:** Eine CSV-Datei mit über 400 Artikeln und einer sehr geringer Fehlerquote (final: `Result.csv`).
**Weiterentwicklung:** Den größten Baustein, das Parsing könnte man weiter verfeinern, automatisierte Tests sowie logs speichern. In einem Frontend GUI Bauen und vl eine Aktionssuchmaschine daraus machen oder einen Vergleicher.

## 2. Tech-Stack Ranking

- Python 3.14
- PyMuPDF (fitz): PDF laden, Seiten rendern (Bilder) und damit überhaupt erst “KI-fähig” machen.
- Google Gemini SDK (google.genai): Extrahieren der Artikel/Preise/Texts aus den gerenderten Seiten. gemini-2.5-flash-lite
- Pydantic (pydantic) Shema für KI Ausgabe, Validation Error, 429 Rate Limit
- Pandas CSV schreiben/lesen, bereinigen, fixen....
- requests Download der http Prospekte
- python-dotenv API-Key Config über .env
- BeautifulSoup Link Scraping/Html parsen
- Playwright Link
- Subprocess als Job Runner automatischer Trigger

## 3. Projektstruktur

Wichtige Dateien im Projekt-Root:

- `pipeline.py` - Pipline die Schritte nach der Reihe durchführt
- `main.py` - Download der Prospekt-PDFs nach `./leaflets/` Ordner
- `parsing.py` - Rendern der PDF-Seiten + Gemini-Extraktion + Roh-CSV (`aktionen_items.csv`) Wichtigste und schwierigste Teil(Herzstück)
- `clean-fields.py` - Vereinheitlichung einzelner Felder (v. a. `condition_text`, Preisformat)
- `postprocessing.py` - Normalisiert Datumsfelder, versucht tageweise Gültigkeiten zu berechnen
- `fix_discounts.py` - Korrigiert Fälle wie "-0,33" im Preisfeld (Rabattbetrag)
- `fix_status_duplicates.py` - Berechnet Status neu und entfernt exakte Duplikate
- `validity_utils.py` - Hilfsfunktionen für tageweise Gültigkeiten (Wochentage/Datumsbereiche)
- `token_stats.py` - Tokenzähler für Gemini-Anfragen

Output-Dateien (Stufen):

- `leaflets_meta.csv` - pro PDF: erkannter globaler Zeitraum (`leaflet_datum_von/bis`)
- `aktionen_items.csv` - Roh-Extraktion aus Gemini Seitenweise ausgabe (pro Seite mehrere Items)
- `aktionen_items_post.csv` - nach Datums-/Text-Postprocessing
- `aktionen_items_post_fixed.csv` - nach Rabatt-Fix
- `Result.csv` - final (Status neu + Duplikate entfernt)

## 4. Ausführung / Demo

### 4.1 Setup

1. Virtuelle Umgebung:

```bash
python -m venv .venv
```

2. Aktivieren (Windows PowerShell):

```powershell
.\.venv\Scripts\Activate.ps1
```

3. Dependencies:

```bash
pip install -r requirements.txt
```

4. `.env` anlegen:

```env
GEMINI_API_KEY=...
```

### 4.2 Komplettlauf

```bash
python pipeline.py
```

## 5. Architektur und Datenfluss

**Pipeline (vereinfacht):**

1. **Download**: `main.py`
2. **KI-Parsing**: `parsing.py`
3. **Feldbereinigung**: `clean-fields.py`
4. **Datums-/Validity-Postprocessing**: `postprocessing.py`
5. **Rabatt-Korrektur**: `fix_discounts.py`
6. **Status + Duplikate**: `fix_status_duplicates.py`

**Warum Bilder statt Text-OCR?**

Deswegen:
Was man glaubt:
Boxen sehen gleich aus X
Layout hat Struktur X
Farben sind gleich X
Preis befindet sich immer links vom Produkt X
Größe ist gleich bei Preisen X
Wenn ein Datum dabei ist ist es gültig X

- PDF-Prospekte sind stark visuell und sehr komplex zu parsen da es wenig Gruppierbares gibt vorallem Händler übergreifend. Mit PyMuPDF wird jede Seite als JPEG gerendert.
  Vorteil: Weniger Token, Zoom Faktor, bessere KI Response
- Gemini erhält das Seitenbild + Prompt und liefert strukturierte JSON-Daten.
  OCR liest nur Zeichen, aber versteht das Layout schlecht:
  welcher Preis gehört zu welchem Produkt?
  ist das ein alter Preis oder der Aktionspreis?
  gilt der Preis nur “Fr–Sa” oder die ganze Woche?
  gehört “1+1 gratis” zum Artikel oder ist es ein Banner?

![X](./pictures/2.png) ![X](./pictures/3.png) ![X](./pictures/3.png) ![X](./pictures/4.png)
![X](./pictures/5.png) ![X](./pictures/6.png) ![X](./pictures/7.png) ![X](./pictures/8.png)
![X](./pictures/9.png) ![X](./pictures/10.png)

## 6. Zentrale Logik im Detail

### 6.1 `main.py` - Download

- **Billa**: HTML-Seite laden, PDF-Links über BeautifulSoup finden, als `leaflets/BillaFlugblattX.pdf` speichern.
- **Adeg**: Playwright (Headless Chromium), Markt per PLZ auswählen, PDF-Download-Link auslesen.
- **Hofer**: Playwright-Variante existiert, ist aktuell auskommentiert.

- ![Scraping Adeg](./pictures/scraping.png)

### 6.2 `parsing.py` - Extraktion

Schritte pro PDF:

1. **Globalen Prospektzeitraum** aus den ersten Seiten extrahieren (`extract_validity_from_first_pages`).
2. Für jede Seite:

   - Seite als JPEG rendern (`render_page_jpg`, Zoom 2.4, Qualität 70)
     Wieso? Weil kleinere Schriften grau auf weiß nicht erkannt werden. Zuerst ZF 1.8 dann auf 2.4.

- ![PDF Rendering](./pictures/PDFrendering.png)
  Die Funktion rendert eine bestimmte PDF-Seite mit einem Skalierungsfaktor (zoom) als Pixmap und gibt sie als JPEG-Bytes in wählbarer Qualität (quality) zurück, um Datenmenge/Token zu sparen. Der try/except ist ein Fallback, weil PyMuPDF je nach Version das Ausgabeformat als "jpeg" oder "jpg" akzeptiert.
  Ein types.Part sagt Gemini: dieser Input-Block ist ein Bild (über mime_type="image/jpeg") und enthält die Bilddaten (data=...). Dadurch behandelt Gemini den Inhalt als visuelles Material und nicht als normalen Text.

- Gemini liefert Items als JSON (Schema `PageResult`)

3. Ergebnis pro Item als CSV-Zeile schreiben.

**Qualitätssicherung durch Pydantic:**

- Gemini muss ins vorgegebene Schema passen (`Validity`, `PromoItem`, `PageResult`), ansonsten Null.
- Reduziert "Halluzinationen" und stabilisiert Parsing, in unserm Fall sehr wichtig weil wir über 50 Seiten einlesen.

![Pydantic Shema Vorgabe](./pictures/Pydantic.png)

**Rate Limits:**

- `with_backoff()` implementiert Exponential Backoff bei 429/Quota. Das sind Rate Limits die von der Google Cloud kommen. In der gratis Version ohne Anmeldung hätte man 20 Requests zur Verfügung. Wenn alles perfekt läuft könnte man es auf der free Version laufen lassen.

### 6.3 Gültigkeit pro Produkt (optional)

Es gibt zwei Ebenen:

- **Prospekt-weit**: `leaflet_datum_von/bis`
- **Produkt-spezifisch** (wenn angegeben):
  - Gemini kann `valid_days_iso` liefern.
  - Fallback: `validity_utils.compute_item_valid_dates()` versucht aus `validity_text` konkrete Tage zu berechnen (z. B. `FR & SA`, `MO-MI`, Datumsbereiche wie `14.1. BIS 28.2.`).

### 6.4 Postprocessing und Fixes

- `clean-fields.py`

  - filtert/normalisiert `condition_text` (nur behalten wenn Keywords wie `ab`, `je`, `+` etc. vorkommen)
  - versucht Preise konsistent als `new_price_eur` zu speichern

- `postprocessing.py`

  - normalisiert Datumsformate (ISO oder `dd.mm.yy`)
  - versucht aus `validity_text` Datumsbereich/Wochentage abzuleiten und `valid_dates` zu setzen

- `fix_discounts.py`

  - ignoriert negative Prozentangaben (`-10%`) Wieso? Weil Gemini mit Prozenten es immer automatisch ausrechnet
  - interpretiert negative Beträge (`-0,33`, `-1.00`) als Rabatt und setzt `new_price = old_price - rabatt`

- `fix_status_duplicates.py`
  - Status neu berechnen:
    - wenn `valid_dates` vorhanden: Status anhand der einzelnen Tage (und Clipping auf `leaflet_datum_von/bis`)
    - sonst: Status anhand `datum_von/bis`
  - danach **exakte Duplikate** entfernen (`drop_duplicates`)

## 7. Bekannte Probleme / Lessons Learned

- Ein Beispiel wieso es ohne KI nicht möglich ist:
  Output:

```csv
leaflet_file,page,product_name,new_price_text,new_price_eur,old_price_text,old_price_eur,condition_text,aktion,datum_von,datum_bis,status,validity_text,valid_dates
BillaFlugblatt1.pdf,1,Dallmayr Prodomo div. Sorten 500 g,"11,99",11.99,,,,False,2026-01-19,2026-01-21,demnächst,"DO, MO-MI",2026-01-15;2026-01-19;2026-01-20;2026-01-21
BillaFlugblatt1.pdf,1,Dallmayr Prodomo div. Sorten 500 g,"8,99",8.99,,,,False,2026-01-16,2026-01-17,laufend,FR & SA,2026-01-16;2026-01-17
```

![Aller Erste Seite](./pictures/notpossible.png)

- **Layout-Unterschiede** (Billa/Adeg/Hofer): Boxen, Farben, kleine Schrift -> unterschiedliche Erkennungsqualität.
- **Tokenverbrauch vs. Genauigkeit**: höherer Render-Zoom verbessert kleine Texte, kostet aber mehr Tokens.
- **Mehrdeutige Preise**: „2 für 3€“ / Stückpreis / Vergleichspreise in Nähe -> braucht klare Prompt-Regeln + Postprocessing.
- **Bug-Risiko in Heuristiken:** Ein Fehler kann alles versauen. Deswegen Test.

## 8. Ausblick

- Hofer-Downloader wieder aktivieren und robust machen (Cookies/Selectors) über 40 Seiten pro Katalog.
- Validity-Parsing verbessern: entweder nur `validity_utils` oder nur `postprocessing` (Doppel-Logik reduzieren).
- Verbesserte Preis-/Einheiten-Erkennung (z. B. strikt über Regex + Nähe-Regeln)
- Frontend-MVP: Suche/Filter nach Produkt, Händler, Datum, "Aktion=true"

## 9 Fazit

Es fühlt sich weniger wie ein Coding Projekt an sondern wie eine Programmierte Debuging Pipeline Step by Step bis man zum Ergebnis kommt.

## KI Anteil

Ohne Gemini wäre es nicht möglich gewesen sei es im Code oder beim Parsen. Details unter [Code-Details](codedetails.md)

## Team

Thomas Feyerl

Rossmann Markus

Gemini
