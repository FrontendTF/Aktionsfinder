# Architektur - Aktionsfinder

Diese Datei beschreibt die Architektur des Projekts **Aktionsfinder** (Scripting-Projekt). Fokus: **Datenfluss**, **Komponenten**, **Schnittstellen**, **Artefakte** (Zwischendateien) und **Fehler-/Retry-Strategie**.

## Installation

### Voraussetzungen

- Python 3.x (empfohlen: die Versionen aus diesem Projekt, z. B. 3.14)
- (Optional) Playwright Browser für Adeg-Scraping

### Setup (Windows / PowerShell)

1. Projekt klonen / Ordner öffnen

2. Virtuelle Umgebung erstellen:

```powershell
python -m venv .venv

Virtuelle Umgebung aktivieren:

.\.venv\Scripts\Activate.ps1

Abhängigkeiten installieren:

pip install -r requirements.txt

.env Datei im Projektroot anlegen:

GEMINI_API_KEY=DEIN_KEY_HIER

Komplettlauf:

python pipeline.py
python main.py
python parsing.py
python clean-fields.py
python postprocessing.py
python fix_discounts.py
python fix_status_duplicates.py
```

## 1. Systemüberblick

**Ziel:** Aktions-PDFs von Lebensmittelhändlern automatisiert herunterladen und daraus strukturierte Angebotsdaten (Produkt, Preis, Zeitraum, Bedingungen) extrahieren.

**Grundidee der Architektur:** Eine **Pipeline** in mehreren klar getrennten Schritten:

1. **(Download)**: PDF-Prospekte scrapen und speichern.
2. **(Parsing)**: PDF-Seiten als Bilder rendern → an Gemini schicken → JSON extrahieren → CSV schreiben.
3. **(Cleanup & Normalisierung)**: Preise, Bedingungen, Datumsfelder bereinigen.
4. **(Fixes)**: Spezialfälle korrigieren (Rabattbeträge im Preisfeld, Statuslogik).
5. **(Final Output)**: Ergebnis als `Result.csv`.

---

## 2. Ordner- und Datei-Struktur

### Wichtige Ordner

- `leaflets/`  
  Enthält die heruntergeladenen Prospekt-PDFs, z. B.:

  - `BillaFlugblatt1.pdf`, `BillaFlugblatt2.pdf`
  - `adeg_7471.pdf`

- `docs/`  
  Dokumentation:

  - `documentation.md` (allgemeine Projektdoku)
  - `architecture.md` (diese Datei)
  - `codedetails.md` (optional: tiefe Code-Details)

- `parsing_issues/`  
  Debug-/Beispieldateien für Parsing-Probleme (z. B. Screenshot mit Edge-Case).

### Pipeline-Skripte (Root)

- `pipeline.py` – führt alle Schritte in fixer Reihenfolge aus (Job Runner via `subprocess`).
- `main.py` – Download/Scraping der PDFs (Billa via requests+BS4, Adeg via Playwright).
- `parsing.py` – Herzstück: Rendern → Gemini → CSV (inkl. Schema, Backoff, Token-Tracking).
- `clean-fields.py` – Feldbereinigung (v. a. `condition_text`, Preisformat / `new_price_eur`).
- `postprocessing.py` – Datums-/Validity-Normalisierung + Heuristiken für `valid_dates`.
- `fix_discounts.py` – Rabattbeträge wie `-0,33` korrekt auf neuen Preis umrechnen.
- `fix_status_duplicates.py` – Status neu berechnen (mit `valid_dates` bevorzugt) + Duplikate entfernen.
- `validity_utils.py` – Utility-Funktionen: Status, Validity-Parsing (Wochentage, Datumsrange), Range-Kompression.
- `token_stats.py` – Token-Zähler/Cost-Schätzung für Gemini.
- `.env` / `.env.example` – API-Key/Config.

---

## 3. Datenfluss

### CSV-Stufen

1. **`leaflets_meta.csv`**  
   Pro PDF: globaler Prospektzeitraum

   - `leaflet_file`, `leaflet_datum_von`, `leaflet_datum_bis`

2. **`aktionen_items.csv`** (Roh-Extraktion, Ergebnis vom Prompt)  
   Ausgabe aus `parsing.py` (Seite → mehrere Items), inklusive Status & optional `valid_dates`.

3. **`aktionen_items_post.csv`** (Postprocessing)  
   Normalisierung von Datumsfeldern (dd.mm.yy), Verschieben/Filtern von `validity_text`.

4. **`aktionen_items_post_fixed.csv`** (Rabattfix)  
   Korrektur von Fällen wie `new_price_text="-0,33"`.

5. **`Result.csv`** (Final)  
   Statusberechnung mit Österreich-Zeitzone + Duplikate entfernen.

---

## 4. Komponenten & Verantwortlichkeiten

### 4.1 `pipeline.py` (Orchestrierung)

**Aufgabe:** Führt die Pipeline als lineare Abfolge aus:

1. `main.py`
2. `parsing.py`
3. `clean-fields.py`
4. `postprocessing.py`
5. `fix_discounts.py`
6. `fix_status_duplicates.py`

**Wichtig:** `pipeline.py` nutzt `sys.executable` + `subprocess.run(check=True)`.  
=> Wenn ein Step fehlschlägt, stoppt die Pipeline mit Error (gewollt für Debug) und spätere Unit Tests falls sie hinzugefügt werden.

---

### 4.2 `main.py` (Download/Scraping)

**Billa:**

- `requests.get()` auf die Flugblatt-Seite
- `BeautifulSoup` extrahiert alle `<a>`-Links
- alle `.pdf`-URLs werden heruntergeladen und als `leaflets/BillaFlugblatt{i}.pdf` gespeichert

**Adeg:**

- `playwright.sync_api`
- Markt-Auswahl über PLZ (fix: `PLZ="7471"`)
- danach PDF-Link (Download) auslesen und speichern als `leaflets/adeg_{PLZ}.pdf`

**Hofer:**

- ist vorhanden, aber aktuell auskommentiert (Playwright-Logik vorhanden), Funktioniert auch aber über 40 Seiten zu rendern

**Schnittstelle:** Output sind PDFs in `leaflets/`.

---

### 4.3 `parsing.py` (PDF → Bild → Gemini → CSV)

Das ist die Kernkomponente und hat mehrere Steps:

#### (A) Konfiguration / Inputs

- `LEAFLETS_DIR = Path("leaflets")`
- `OUTPUT_FILE = "aktionen_items.csv"`
- `OUTPUT_LEAFLETS_FILE = "leaflets_meta.csv"`
- `MODEL = "gemini-2.5-flash-lite"`
- `RENDER_ZOOM = 2.4` (Qualität vs. Token/Byte-Size)
- `JPEG_QUALITY = 70`
- `.env`: `GEMINI_API_KEY`

#### (B) Datenmodelle (Pydantic Schema)

- `Validity(datum_von, datum_bis)`
- `PromoItem(...)` u. a.:
  - `product_name`
  - `new_price_text`, `new_price_eur`
  - `old_price_text`, `old_price_eur`
  - `condition_text`
  - `validity_text`
  - `valid_days_iso` (optional: Liste konkreter Tage)
- `PageResult(items: List[PromoItem])`

**Warum wichtig:** Das Schema zwingt Gemini zu strukturiertem JSON und reduziert Formatfehler/Halluzinationen.

#### (C) Rendern (PDF → JPEG Bytes)

- `fitz.open(pdf)`
- pro Seite: `page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)`
- export als JPEG Bytes (Fallback `"jpeg"` vs `"jpg"` je nach PyMuPDF-Version)

**Schnittstelle an Gemini:**  
JPEG Bytes werden als `types.Part.from_bytes(..., mime_type="image/jpeg")` “gewrappt” – dadurch weiß Gemini: _das ist Bildinput_.

#### (D) Gemini Calls

1. **Globaler Prospektzeitraum** (`extract_validity_from_first_pages`)

   - nimmt Seite 1 (+ optional Seite 2)
   - Prompt extrahiert nur `datum_von/datum_bis`
   - Response muss `Validity` Schema erfüllen

2. **Seiten-Extraktion** (`extract_page_promos`)
   - Prompt enthält `leaflet_datum_von/bis` als Kontext
   - Regeln zur Zuordnung (mehrere Preise, Tagesgruppen, 2-für-3€, etc.)
   - Response muss `PageResult` Schema erfüllen

#### (E) Retry/Resilience: `with_backoff()`

Bei 429/Quota (RAte Limit):

- bekommt man in der Free Version wenn man keinen Google Cloud Account hat nach 20 Requests die man täglich zur Verfügung hat
- exponentielles Backoff + Mindestwartezeit (z. B. ≥60s)
- bis zu `max_tries=30` falls loop eintreten sollte

#### (F) Resume-Mechanik (Crash-resistent)

`load_processed_pairs()` lädt aus bereits bestehendem `aktionen_items.csv`:

- (leaflet_file, page) Paare
- bereits verarbeitete Seiten werden übersprungen

#### (G) Item-Aufbereitung + Validity-Logik

Pro Item:

- `clean_text()` entfernt Control-Artefakte (`<ctrl...>`) sind öfters mal vorgekommen und normalisiert Spaces
- `parse_single_price_eur()` versucht Preis aus Text zu extrahieren
- `aktion = (old_price_eur != None && new_price_eur != None)`

**Gültigkeit pro Produkt:**

1. Wenn Gemini `valid_days_iso` liefert → verwenden
2. Sonst Fallback: `validity_utils.compute_item_valid_dates(leaflet_von, leaflet_bis, validity_text)`
3. Wenn keine Einschränkung -> Produkt gilt für globalen Prospektzeitraum

**Wenn `valid_days` existieren:**  
`compress_dates_to_ranges()` fasst zusammenhängende Tage zu `datum_von/datum_bis` zusammen, Status wird pro Range berechnet.

---

### 4.4 `clean-fields.py` (Feldbereinigung)

**Ziel:** CSV “glätten”, bevor Datum-/Fix-Logik läuft.

- `condition_text`:

  - entfernt Wörter: `gratis`, `extrem aktion`, `,`
  - ersetzt `Stück` → `Stk.`
  - wenn keine “relevanten Keywords” (`ab`, `je`, `+`, `pro`, `inkl.`) → Bedingung wird geleert

- `new_price_eur`:
  - versucht robuste Normalisierung aus `new_price_text`:
    - `1.299,00` → `1299.00`
    - `19900` → `/100` → `199.00` (heuristisch)

**Output:** überschreibt standardmäßig die Eingabedatei (typisch `aktionen_items.csv`).

---

### 4.5 `postprocessing.py` (Datum/Validity Normalisierung)

**Ziel:** Datumsfelder konsistent machen und `valid_dates` rekonstruieren, wenn möglich.

- liest `aktionen_items.csv` + optional `leaflets_meta.csv`
- normalisiert:
  - `leaflet_datum_von/bis`
  - `datum_von/bis`
  - `valid_dates` (Liste → `dd.mm.yy;dd.mm.yy;...`)
- Heuristik:
  - `validity_text` kann “Noise” sein → wird ggf. nach `condition_text` verschoben
  - erkennt Datumsrange: `"14.1. BIS 28.2."`
  - erkennt Wochentage: `"FR & SA"`, `"MO-MI"`, `"DO, MO-MI"` → erzeugt konkrete `valid_dates` innerhalb des Leaflet-Zeitraums
  - setzt dann `datum_von/bis` ggf. leer, wenn `valid_dates` aktiv ist

**Output:** `aktionen_items_post.csv`.

### 4.6 `fix_discounts.py` (Rabatt-Spezialfall)

**Problem:** Gemini kann `new_price_text="-0,33"` liefern (Rabattbetrag statt Endpreis).

Logik:

- `-10%` wird ignoriert (Prozent-Rabatte sollen nicht als Betrag verrechnet werden)
- bei `-0,33`:
  - `rabatt = 0.33`
  - `old_price` aus `old_price_eur` oder aus `old_price_text`
  - `new_price = old_price - rabatt`
  - überschreibt `new_price_eur` und `new_price_text`

**Output:** `aktionen_items_post_fixed.csv`.

---

### 4.7 `fix_status_duplicates.py` (Finalisierung)

**Ziel:** Status korrekt (mit Zeitzone) und Duplikate raus.

- Zeitzone: `ZoneInfo("Europe/Vienna")`
- Statuslogik:

  1. Wenn `valid_dates` vorhanden:
     - nur Tage verwenden, die in `[leaflet_datum_von .. leaflet_datum_bis]` liegen
     - `status`:
       - `laufend`, wenn `today` in valid_dates
       - `demnächst`, wenn irgendein valid_date in Zukunft liegt
       - `abgelaufen`, sonst
     - setzt `datum_von/bis = min/max(valid_dates)`
  2. Sonst Fallback über `datum_von/bis`

- Danach: `drop_duplicates(keep="first")` über **alle Spalten** (exakte Duplikate).

**Output:** `Result.csv`.

---

## 5. Architekturentscheidungen (Warum so?)

### Warum PDF → Bild statt “Text-OCR direkt”?

Prospekte sind visuell organisiert (Boxen, Farben, Schriftgrößen, Preis-Layout).  
Reiner Text-OCR verliert Kontext: _welcher Preis gehört zu welchem Produkt?_  
Mit **Bild + multimodalem Modell** kann das Layout (räumliche Nähe) besser interpretiert werden.

### Warum mehrere Postprocessing-Schritte?

Gemini liefert “best effort”, aber Retail-PDFs haben Edge Cases:

- 2 Preise je Tagesgruppe (DO/MO-MI vs FR/SA)
- Rabattbeträge im Preisfeld
- Datums-/Wochentag-Formate in zig Varianten
  Daher ist die Architektur bewusst als **robuste Debug-/Fix-Pipeline** aufgebaut.

---

## 6. Konfiguration & Laufzeitumgebung

### Environment

- `.env`: `GEMINI_API_KEY=...`
- Python: im Projekt dokumentiert als 3.14

### Run

- Komplettlauf:
  - `python pipeline.py`
- Einzelsteps:
  - `python main.py`
  - `python parsing.py`
  - etc.

---

## 7. Fehlerbehandlung & Stabilität

- **Quota/429:** `with_backoff()` in `parsing.py`
- **Schema-Validation:** Pydantic verhindert “kaputte JSON-Strukturen” keine Garantie aber eine Validation Error als Rückgabe
- **Fail-fast:** `pipeline.py` stoppt sofort, wenn ein Step fehlschlägt (einfaches Debugging)

---

## 8. Erweiterbarkeit (Next Steps)

- Einheitliches Date-/Validity-System (Duplizierung zwischen `validity_utils.py` und `postprocessing.py` reduzieren)
- Tests:
  - Unit Tests für Validity-Parsing (Wochentage, Datumsrange, Noise)
  - Regression-Tests mit echten Seitenbildern
- Optional: UI/Frontend + Suche/Filter (Result.csv als Datenquelle)

---

## Autor

Diese Dokumentation sowie Teile der Implementierung wurden mit starker Unterstützung von KI erstellt. Die Inhalte basieren auf der Projektidee und den Entscheidungen des Teams; KI wurde als Hilfswerkzeug für Strukturierung, Überprüfung und einzelne technische Details genutzt.
