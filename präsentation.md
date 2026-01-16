# Aktueller Lebensmittel Aktionsfinder

**Kurzbeschreibung:** Automatischer Download von Prospekt-PDFs (Billa/Adeg) und Extraktion von Aktionsdaten via PDF-Rendering + KI (Gemini) inklusive Postprocessing zu einer finalen CSV (`Result.csv`).

---

## Inhaltsverzeichnis
1. [Projektidee und Ziel](#1-projektidee-und-ziel)  
2. [Tech-Stack](#2-tech-stack)  
3. [Projektstruktur](#3-projektstruktur)  
4. [Ausführung / Demo](#4-ausführung--demo)  
5. [Architektur und Datenfluss](#5-architektur-und-datenfluss)  
6. [Zentrale Logik im Detail](#6-zentrale-logik-im-detail)  
7. [Bekannte Probleme / Lessons Learned](#7-bekannte-probleme--lessons-learned)  
8. [Ausblick](#8-ausblick)  
9. [Fazit](#9-fazit)  
10. [KI-Anteil](#10-ki-anteil)  
11. [Team](#11-team)

---

## 1. Projektidee und Ziel

### Problem
Lebensmittelketten veröffentlichen Aktionen meist als **grafisch gestaltete PDF-Flugblätter**. Automatisches Auslesen ist schwierig, weil Layout, Schriftgrößen und Box-Design je Händler stark variieren.

### Ziel
Aktuelle Aktions-PDFs automatisiert **herunterladen** und daraus **strukturierte Angebotsdaten** extrahieren:

- Produktname  
- neuer Preis (Text + optional als Zahl)  
- alter Preis (falls vorhanden)  
- Bedingungen (z. B. „1+1“, „ab 3 Stk.“)  
- Gültigkeitszeitraum  

### Ergebnis
Finaler Output: **`Result.csv`** mit **> 400 Artikeln** und nachträglichen Fixes/Validierung für eine möglichst geringe Fehlerquote.

### Weiterentwicklung
- Parsing weiter verfeinern (Edge Cases, Händler-spezifische Regeln)
- Tests + persistente Logs
- Frontend/GUI (Suche/Filter) → Aktions-Suchmaschine bzw. Vergleicher

---

## 2. Tech-Stack

### Kern (ohne diese 3 geht es nicht)
1. **PyMuPDF (fitz)** – PDF laden, Seiten als Bilder rendern  
2. **Google Gemini SDK (`google.genai`)** – Extraktion aus Seitenbildern (Modell: `gemini-2.5-flash-lite`)  
3. **Pydantic** – Schema erzwingt strukturiertes JSON (Validierung)

### Weitere Libraries / Tools
- **Python 3.14**
- **pandas** – CSV lesen/schreiben, bereinigen, fixen, deduplizieren  
- **requests** – Download der Prospekte  
- **python-dotenv** – API-Key-Konfiguration über `.env`  
- **BeautifulSoup (bs4)** – HTML parsen (Billa-Link-Scraping)  
- **Playwright** – dynamische Seiten (Adeg)  
- **subprocess** – Pipeline als Job Runner (Skripte automatisch nacheinander)

---

## 3. Projektstruktur

### Wichtige Dateien im Projekt-Root
- `pipeline.py` – führt die Schritte in Reihenfolge aus  
- `main.py` – Download der Prospekt-PDFs nach `./leaflets/`  
- `parsing.py` – **Herzstück**: PDF rendern + Gemini-Extraktion + Roh-CSV (`aktionen_items.csv`)  
- `clean-fields.py` – Vereinheitlichung einzelner Felder (v. a. `condition_text`, Preisformat)  
- `postprocessing.py` – normalisiert Datumsfelder, versucht tageweise Gültigkeiten zu berechnen  
- `fix_discounts.py` – korrigiert Fälle wie `-0,33` im Preisfeld (Rabattbetrag)  
- `fix_status_duplicates.py` – berechnet Status neu und entfernt exakte Duplikate  
- `validity_utils.py` – Hilfsfunktionen für tageweise Gültigkeiten (Wochentage/Datumsbereiche)  
- `token_stats.py` – Tokenzähler für Gemini-Anfragen  

### Output-Dateien (Stufen)
- `leaflets_meta.csv` – pro PDF: erkannter globaler Zeitraum (`leaflet_datum_von/bis`)  
- `aktionen_items.csv` – Roh-Extraktion aus Gemini (seitenweise, pro Seite mehrere Items)  
- `aktionen_items_post.csv` – nach Datums-/Text-Postprocessing  
- `aktionen_items_post_fixed.csv` – nach Rabatt-Fix  
- `Result.csv` – final (Status neu + Duplikate entfernt)  

---

## 4. Ausführung / Demo

### 4.1 Setup

1) Virtuelle Umgebung erstellen:
```bash
python -m venv .venv

Aktivieren (Windows PowerShell):

.\.venv\Scripts\Activate.ps1


Dependencies:

pip install -r requirements.txt


.env anlegen:

GEMINI_API_KEY=...

4.2 Komplettlauf
python pipeline.py

5. Architektur und Datenfluss
Pipeline (vereinfacht)

Download: main.py

KI-Parsing: parsing.py

Feldbereinigung: clean-fields.py

Datums-/Validity-Postprocessing: postprocessing.py

Rabatt-Korrektur: fix_discounts.py

Status + Duplikate: fix_status_duplicates.py

Warum Bilder statt Text-OCR?

Was man bei Prospekt-PDFs oft fälschlich erwartet (stimmt nicht zuverlässig):

Boxen sehen überall gleich aus

Layout ist klar strukturiert

Farben/Design sind konsistent

Preis steht immer links vom Produkt

Schriftgrößen sind einheitlich

Wenn ein Datum dabei ist, gilt es eindeutig für den Artikel

Warum der Bild-Ansatz besser funktioniert:

Prospekte sind stark visuell (Boxen, Farben, Icons, Bild/Text-Mix).

Mit PyMuPDF wird jede Seite als JPEG gerendert → Zoom/Qualität steuerbar, stabiler Input.

Gemini erhält Seitenbild + Prompt und kann Layout-Kontext besser interpretieren als reine OCR.

OCR-Problem (ohne Layout-Verständnis):

Welcher Preis gehört zu welchem Produkt?

Ist das ein alter Preis oder der Aktionspreis?

Gilt der Preis nur „FR–SA“ oder die ganze Woche?

Gehört „1+1 gratis“ zum Artikel oder ist es ein Banner?

6. Zentrale Logik im Detail
6.1 main.py – Download

Billa: HTML laden → PDF-Links via BeautifulSoup finden → speichern als leaflets/BillaFlugblattX.pdf

Adeg: Playwright (Headless Chromium) → Markt per PLZ → PDF-Link auslesen → Download

Hofer: vorhanden, aktuell auskommentiert

6.2 parsing.py – Extraktion
Ablauf pro PDF

Globalen Prospektzeitraum aus den ersten Seiten extrahieren (extract_validity_from_first_pages).

Pro Seite:

Seite als JPEG rendern (render_page_jpg, Zoom 2.4, Qualität 70)

Grund: kleine, graue Schriften (auf weiß) werden bei geringerem Zoom schlechter erkannt.

Gemini liefert Items als JSON (Schema PageResult).

Items werden als CSV-Zeilen geschrieben.

Qualitätssicherung durch Pydantic

Gemini muss ins Schema passen (Validity, PromoItem, PageResult), sonst wird verworfen/neu versucht.

Reduziert Halluzinationen und stabilisiert Parsing über viele Seiten.

Rate Limits

with_backoff() implementiert Exponential Backoff bei 429/Quota (Google Cloud).

Besonders relevant bei vielen Seiten / vielen Requests.

6.3 Gültigkeit pro Produkt (optional)

Zwei Ebenen:

Prospekt-weit: leaflet_datum_von/bis

Produkt-spezifisch (wenn angegeben):

Gemini kann valid_days_iso liefern

Fallback: validity_utils.compute_item_valid_dates() berechnet konkrete Tage aus validity_text
(z. B. FR & SA, MO-MI, Datumsbereiche wie 14.1. BIS 28.2.)

6.4 Postprocessing und Fixes
clean-fields.py

filtert/normalisiert condition_text (nur behalten bei Keywords wie ab, je, +, etc.)

versucht Preise konsistent als new_price_eur zu speichern

postprocessing.py

normalisiert Datumsformate (ISO oder dd.mm.yy)

versucht aus validity_text Datumsbereiche/Wochentage abzuleiten → valid_dates

fix_discounts.py

ignoriert negative Prozentangaben (-10%)

interpretiert negative Beträge (-0,33, -1.00) als Rabattbetrag → new_price = old_price - rabatt

fix_status_duplicates.py

Status neu berechnen:

wenn valid_dates vorhanden: Status über einzelne Tage (mit Clipping auf leaflet_datum_von/bis)

sonst: Status anhand datum_von/bis

danach exakte Duplikate entfernen (drop_duplicates)

7. Bekannte Probleme / Lessons Learned
Beispiel: Preis-Varianten nach Tagen (ein Artikel, mehrere Preise)
leaflet_file,page,product_name,new_price_text,new_price_eur,old_price_text,old_price_eur,condition_text,aktion,datum_von,datum_bis,status,validity_text,valid_dates
BillaFlugblatt1.pdf,1,Dallmayr Prodomo div. Sorten 500 g,"11,99",11.99,,,,False,2026-01-19,2026-01-21,demnächst,"DO, MO-MI",2026-01-15;2026-01-19;2026-01-20;2026-01-21
BillaFlugblatt1.pdf,1,Dallmayr Prodomo div. Sorten 500 g,"8,99",8.99,,,,False,2026-01-16,2026-01-17,laufend,FR & SA,2026-01-16;2026-01-17


Weitere Learnings:

Layout-Unterschiede zwischen Händlern → unterschiedliche Erkennungsqualität

Tokenverbrauch vs. Genauigkeit (Render-Zoom) ist ein Tradeoff

Mehrdeutige Preise (2 für 3€, Stückpreis, Grundpreis) brauchen klare Prompt-Regeln + Fixes

Heuristiken sind fragil → Tests sind wichtig

8. Ausblick

Hofer-Downloader wieder aktivieren und robust machen (Cookies/Selectors)

Validity-Logik vereinheitlichen (Doppel-Logik reduzieren)

Verbesserte Preis-/Einheiten-Erkennung (Regex + Nähe-Regeln)

Frontend-MVP: Suche/Filter nach Produkt, Händler, Datum, aktion=true

9. Fazit

Das Projekt ist weniger “klassisches Coding” und mehr eine robuste Pipeline aus Parsing + Debugging + Fixes, bis am Ende ein brauchbares, reproduzierbares Ergebnis entsteht.

10. KI-Anteil

Ohne Gemini wäre das Parsing in dieser Form nicht möglich gewesen. Details unter: Code-Details

11. Team

Thomas Feyerl

Rossmann Markus

Gemini (als Tool)