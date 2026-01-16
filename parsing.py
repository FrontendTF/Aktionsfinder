import os
import re
import time
import random
from pathlib import Path
from typing import Optional, List
from datetime import date
import fitz  # PyMuPDF
import pandas as pd
from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError

from google import genai      # gemini SDK: "gemini-2.5-flash-lite" gut für pandas und co. Tokensparsam
from google.genai import types
# Dateüberprüfung
from validity_utils import (
    compute_item_valid_dates,
    compress_dates_to_ranges,
    compute_status,
)
from token_stats import init_token_counter, add_usage, print_start, print_end
token_counter = init_token_counter()
print_start(token_counter)

# Input/Output Pfade und Parameter
LEAFLETS_DIR = Path("leaflets")
# OUTPUT_FILE = Path("aktionen_all.csv")
OUTPUT_FILE = Path("aktionen_items.csv")
OUTPUT_LEAFLETS_FILE = Path("leaflets_meta.csv")

START_FRESH = True        # True = Output am Anfang löschen; False = weiter-anhängen (Resume)
# REQUEST_DELAY_SEC = 8     # Basispause zwischen Seiten-Requests (bei Billa ggf. 10-20)
# Nur relevant bei Free API Version wegen Rate Limits(Error 429) 
RENDER_ZOOM = 2.4         # Zoom-Faktor für PDF-Seiten-Rendering (besserer Output, mehr Tokenverbrauch), wichtig für kleine Texte unter 20px wird nicht alles erkannt
JPEG_QUALITY = 70        
MODEL = "gemini-2.5-flash-lite"        


# =======================
# Daten Shemas
# =======================
# Info: 
# Optional[...] heißt: „Dieses Feld kann drinstehen – muss aber nicht.“ Wenn im Prospekt z. B. kein alter Preis steht oder der Preis nur als „2 für 3€“ angegeben ist, darf das Feld einfach leer bleiben.
# Pydantic ist eine Python-Bibliothek, mit der man Datenstrukturen als Klassen definiert: Wichtig weil sonst Gemini sehr viel raten würde und wir Geminin somit ein Formular vorgeben dass er nicht vom Prompt abweichen kann.
# Extraktion Gültigkeitszeitraum aus den ersten Seiten, eventuell für später relevant Fallback falls abgelaufen
class Validity(BaseModel):
    datum_von: Optional[str] = Field(None, description="YYYY-MM-DD oder null")
    datum_bis: Optional[str] = Field(None, description="YYYY-MM-DD oder null")

# Output Daten
class PromoItem(BaseModel):
    product_name: str = Field(description="Kurz: Produkt + Größe/Menge")
    new_price_text: Optional[str] = Field(None, description="Neuer Preis wie gedruckt")
    new_price_eur: Optional[float] = Field(None, description="Nur wenn eindeutiger Einzelpreis")
    old_price_text: Optional[str] = Field(None, description="Alter/Statt-Preis wie gedruckt, falls vorhanden")
    old_price_eur: Optional[float] = Field(None, description="Nur wenn eindeutiger Einzelpreis")
    condition_text: Optional[str] = Field(None, description="Bedingung (ab x Stück, 1+1 gratis, 2+1, 2 für 3€ etc.)")
    validity_text: Optional[str] = Field(None,description="Tageinschränkung beim Produkt (z.B. 'FR & SA', 'DO, MO-MI', 'gültig am FR, 9.1. & SA, 10.1.2026')")
    valid_days_iso: Optional[List[str]] = Field(
    None,
    description="Konkrete ISO-Daten YYYY-MM-DD als Liste (nur wenn Tageeinschränkung vorhanden)"
)

class PageResult(BaseModel):
    items: List[PromoItem]


# =======================
# CLEANUP / PARSING
# =======================
RE_CTRL = re.compile(r"(?i)<ctrl\d+>") # im Output kommen abundzu <ctrl\d+> vor zB <ctrl62>

# WICHTIG: Standard Preis Pattern: 1.23 oder 1,23
RE_SINGLE_PRICE = re.compile(r"(\d{1,3}[,.]\d{2})")

#Zeilenumbrüche, Mehrfachspace, control Artifakte entfernen
def clean_text(s: Optional[str]) -> Optional[str]:
    if s is None or (isinstance(s, float) and pd.isna(s)):
        return None
    s = str(s).replace("\n", " ")
    s = re.sub(r"\s{2,}", " ", s).strip()
    if not s:
        return None
    if RE_CTRL.search(s):
        return None
    return s

# Aus Text Einheitspresis extrahieren und als float einheitlich ausgeben für DB/File Speicherung. Siehe aktionen_all.csv
def parse_single_price_eur(s: Optional[str]) -> Optional[float]:
    if not s:
        return None
    m = RE_SINGLE_PRICE.search(str(s))
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", "."))
    except:
        return None

# Aktionsfeld True wenn alter UND neuer Preis als Zahl vorhanden sind
def compute_aktion(old_eur: Optional[float], new_eur: Optional[float]) -> bool:
    return old_eur is not None and new_eur is not None

# =======================
# GEMINI / PDF HELPERS
# =======================
# Bilddatei/bildbytes wrappen als Gemini Part
def to_part_jpg(jpg_bytes: bytes) -> types.Part: 
    return types.Part.from_bytes(data=jpg_bytes, mime_type="image/jpeg")

# Rendert einer PDF Seite als JPEG Bytes, weil JPEG kleiner ist und weniger Token braucht bei höherer Dateimenge 
def render_page_jpg(doc: fitz.Document, page_index: int, zoom: float, quality: int) -> bytes:
    page = doc.load_page(page_index)
    mat = fitz.Matrix(zoom, zoom)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    # PyMuPDF akzeptiert "jpeg" oder "jpg" je nach Version
    try:
        return pix.tobytes("jpeg", jpg_quality=quality)
    except Exception:
        return pix.tobytes("jpg", jpg_quality=quality)

# Info aber nicht relevant für uns Maggus 8=>
# Retry Logik bei 429/Quota Errors. Sinn: Man könnte mit Free-Tiers nur einen Lebensmittelhändler aber kostenlos tracken. Tageslimit 20 Anfragen(20 seiten)
def with_backoff(fn, max_tries=30, min_sleep_on_429=60, base_sleep=2, max_sleep=180):
    for attempt in range(1, max_tries + 1):
        try:
            return fn()
        except Exception as e:
            msg = str(e)
            is_429 = ("429" in msg) or ("RESOURCE_EXHAUSTED" in msg) or ("quota" in msg.lower())
            if not is_429:
                raise
            exp = base_sleep * (2 ** (attempt - 1))
            sleep_s = max(min_sleep_on_429, exp)
            sleep_s = min(sleep_s, max_sleep)
            sleep_s += random.uniform(0, 3)
            print(f"429/Quota. Warte {sleep_s:.1f}s (Attempt {attempt}/{max_tries})")
            time.sleep(sleep_s)
    raise RuntimeError("Max retries reached (429/Quota).")

# Gültigkeitszeitraum aus den ersten 1-2 Seiten extrahieren
def extract_validity_from_first_pages(client: genai.Client, doc: fitz.Document) -> Validity:
    page_indices = [0] + ([1] if doc.page_count > 1 else [])
    parts = [to_part_jpg(render_page_jpg(doc, i, RENDER_ZOOM, JPEG_QUALITY)) for i in page_indices]
    today_iso = date.today().isoformat()

    prompt = (
        "Extrahiere NUR den Zeitraum aus der Kopfzeile/Oberen Bereich auf der ersten Seite, der meistens"
        "'VON ... BIS ...' oder 'gültig ab ... bis ...' angegeben ist. Vorallem wenn Flugblatt und ein Datum nebeneinander steht, kommt bei Hofer oft vor.  Bei Billa steht auch öfters zB. VON DONNERSTAG, 15. 1. BIS MITTWOCH, 21. 1. 20261. Den 1er zum Schluss kannst ignorieren. Denke Logisch nach und überprüfe ob der Zeitraum Sinn macht. Wir scrappen ja immer aktuelle Prospekte. "
        f"Heute ist {today_iso}. "
        "Wenn beim Startdatum kein Jahr steht, nimm das aktuelle Jahr. "
        "Wenn bei BEIDEN kein Jahr steht, nimm das aktuelle Jahr. "
        "Falls das Enddatum (Monat/Tag) vor dem Startdatum liegt, dann ist das Endjahr = Startjahr + 1. "
        "Gib JSON zurück: {\"datum_von\":\"YYYY-MM-DD\"|null,\"datum_bis\":\"YYYY-MM-DD\"|null}. "
        "Wenn es nicht eindeutig ist: null/null. Nicht raten."
    )

    def _call():
        resp = client.models.generate_content(
            model=MODEL,
            contents=[*parts, prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=Validity,
                max_output_tokens=8192,
                #temperature=0.1, # für weniger Randomness (default 0.0 wäre keine Abweichung zulassen)
            ),
        )
        add_usage(token_counter, resp.usage_metadata) # Token Counter aktualisieren
        return Validity.model_validate_json(resp.text)

    return with_backoff(_call)
# Pydantic Fehler abfangen
def parse_page_result_or_none(text: str):
    try:
        return PageResult.model_validate_json(text)
    except (ValidationError, ValueError):
        return None

# Prompt für Extrahierung
def extract_page_promos(
    client: genai.Client,
    page_jpg: bytes,
    page_no: int,
    leaflet_datum_von: Optional[str],
    leaflet_datum_bis: Optional[str],
) -> List[PromoItem]:

    prompt = f"""
Allgemeiner Prospektzeitraum (ISO):
leaflet_datum_von={leaflet_datum_von}
leaflet_datum_bis={leaflet_datum_bis}

Extrahiere ALLE Produkte mit Angebot/Preis auf dieser Prospekt-Seite (Seite {page_no}).
Gib JSON im Schema PageResult zurück.

Regeln:
- product_name kurz halten (Produkt + Menge/Größe), KEINE Bedingungen in product_name.
- new_price_*: der zu zahlende Aktionspreis, es darf kein Minus enthalten sein zB. -1.00. Der new_price muss <= old_price sein. Wenn du nichts findest außer old_price rechne new_price - (zB -1.00 falls vorhanden). Wenn nicht lasse es einfach leer.
- old_price_*: nur wenn klar als Vergleichspreis erkennbar (z.B. "Statt", durchgestrichen, Referenzpreis).
- condition_text: Bedingungen wie (ab x Stück, 1+1 gratis, 2+1, 2 für 3€, Mit Karte, Extremaktion ...). NICHT die Tageinschränkung.
- Wenn Preis nicht eindeutiger Einzelpreis ist (2 für 3€, €/kg, ab 2 Stück...), dann *_eur = null, aber *_text setzen.
- validity_text: wenn beim Produkt eine Tage-/Datums-Einschränkung sichtbar ist (z.B. "FR & SA", "MO-MI", "DO, MO-MI", "gültig am 9.1. & 10.1.", "MI. 14.1. BIS SA. 28.2."), extrahiere sie exakt wie gedruckt.
- valid_days_iso: OPTIONAL. Nur wenn validity_text vorhanden ist UND leaflet_datum_von/bis gesetzt ist:
  Berechne die konkreten Tage als ISO-Datenliste ["YYYY-MM-DD", ...], sortiert, ohne Duplikate.
  Regeln:
  - "FR & SA" = alle Freitage und Samstage innerhalb [leaflet_datum_von .. leaflet_datum_bis]
  - "MO-MI" = alle Montage, Dienstage, Mittwoche innerhalb des Zeitraums
  - "DO, MO-MI" = Donnerstage + (MO-MI) innerhalb des Zeitraums
  - Konkrete Datumsangaben (z.B. 9.1. oder 9.1.2026) => genau diese Tage (innerhalb des Zeitraums)
  - "BIS" oder "-" zwischen ZWEI Datumsangaben (z.B. "14.1. BIS 28.2.") => zusammenhängender Datumsbereich inkl. aller Tage dazwischen
  - Ignoriere "bis zu 140" (kein Datum)
  - Wenn nicht eindeutig: valid_days_iso = null (nicht raten)

WICHTIG (BILLA/Hofer): Manche Produkte haben verschiedene Aktionspreise je Tagesgruppe (z.B. "FR & SA" und "DO, MO-MI").
- Dann MUSST du pro Tagesgruppe ein eigenes Item ausgeben:
  -> product_name identisch
  -> validity_text = genau diese Tagesgruppe
  -> valid_days_iso passend nur zu dieser Tagesgruppe (nicht gemischt)
  -> new_price_* passend zur Tagesgruppe (nach räumlicher Nähe/Box/Farbe)
  -> condition_text identisch, falls identisch
- Wenn zwei Preise sichtbar sind und einer enthält "€" oder Text wie "1 Dose €", der andere nicht:
  -> meist ist der ohne "€" der Aktionspreis (new_price_*)
  -> den "€"-Preis nur als old_price_* übernehmen, wenn er eindeutig Vergleichspreis ist
- Wenn etwas nicht eindeutig zuordenbar ist: weglassen (nicht raten).
- Gib nur Felder aus dem Schema zurück (keine zusätzlichen Felder).
"""

    part = to_part_jpg(page_jpg)

    def _call():
        resp = client.models.generate_content(
            model=MODEL,
            contents=[part, prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=PageResult,
            ),
        )
        # print(resp.usage_metadata) so könnte man jedes Details einer Anfrage sehen und loggen
        add_usage(token_counter, resp.usage_metadata)
        return PageResult.model_validate_json(resp.text)

    result = with_backoff(_call)
    return result.items


# =======================
# MAIN
# =======================
# Api key laden
def load_processed_pairs(out_file: Path) -> set[tuple[str, int]]:
    if not out_file.exists():
        return set()
    try:
        df = pd.read_csv(out_file, usecols=["leaflet_file", "page"])
        return set((str(a), int(b)) for a, b in zip(df["leaflet_file"], df["page"]))
    except Exception:
        return set()


def main():
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY fehlt in .env")

    client = genai.Client(api_key=api_key)

    # Output initialisieren
    if START_FRESH:
        if OUTPUT_FILE.exists():
            OUTPUT_FILE.unlink()
        if OUTPUT_LEAFLETS_FILE.exists():
            OUTPUT_LEAFLETS_FILE.unlink()

    processed = load_processed_pairs(OUTPUT_FILE)
    write_header = not OUTPUT_FILE.exists()
    write_leaflets_header = not OUTPUT_LEAFLETS_FILE.exists()

    pdf_files = sorted([p for p in LEAFLETS_DIR.glob("*.pdf")])
    print(f"Gefundene Dateien: {[p.name for p in pdf_files]}")
    today = date.today()

    for pdf_path in pdf_files:
        print(f"\n--- Starte Verarbeitung: {pdf_path.name} ---")
        doc = fitz.open(pdf_path)

        validity = extract_validity_from_first_pages(client, doc)
        pd.DataFrame([{
            "leaflet_file": pdf_path.name,
            "leaflet_datum_von": validity.datum_von,
            "leaflet_datum_bis": validity.datum_bis,
            }]).to_csv(
                OUTPUT_LEAFLETS_FILE,
                mode="a",
                header=write_leaflets_header,
                index=False,
                encoding="utf-8",
            )
        write_leaflets_header = False


        status = compute_status(validity.datum_von, validity.datum_bis, today)
        print(f"Gültigkeit: {validity.model_dump()} | status={status}")

        for i in range(doc.page_count):
            page_no = i + 1
            key = (pdf_path.name, page_no)

            # Resume: Seite überspringen, wenn bereits vorhanden
            if key in processed:
                continue

            page_jpg = render_page_jpg(doc, i, RENDER_ZOOM, JPEG_QUALITY)
            items = extract_page_promos(
                client,
                page_jpg,
                page_no,
                validity.datum_von,
                validity.datum_bis,
            )

            page_rows = []
            for it in items:
                it.product_name = clean_text(it.product_name) or ""
                it.new_price_text = clean_text(it.new_price_text)
                it.old_price_text = clean_text(it.old_price_text)
                it.condition_text = clean_text(it.condition_text)

                # Skip komplett leere / kaputte Items
                if not it.product_name:
                    continue

                # eur ggf. aus Text ableiten
                if it.new_price_eur is None:
                    it.new_price_eur = parse_single_price_eur(it.new_price_text)
                if it.old_price_eur is None:
                    it.old_price_eur = parse_single_price_eur(it.old_price_text)

                aktion = compute_aktion(it.old_price_eur, it.new_price_eur)

                # Optional: Items ohne JEGLICHE Preisinfo und ohne Bedingung ignorieren
                if (it.new_price_text is None and it.new_price_eur is None and
                    it.old_price_text is None and it.old_price_eur is None and
                    it.condition_text is None):
                    continue

                it.validity_text = clean_text(getattr(it, "validity_text", None))

                # 1) Wenn KI valid_days_iso liefert -> verwenden
                ai_days = getattr(it, "valid_days_iso", None)
                valid_days_str: Optional[str] = None

                if ai_days:
                    norm = []
                    for x in ai_days:
                        try:
                            norm.append(date.fromisoformat(str(x).strip()).isoformat())
                        except Exception:
                            pass
                    norm = sorted(set(norm))
                    if norm:
                        valid_days_str = ";".join(norm)

                # 2) Fallback: lokale Berechnung
                if not valid_days_str:
                    vt_norm, valid_days_str = compute_item_valid_dates(
                        validity.datum_von, validity.datum_bis, it.validity_text
                    )
                else:
                    vt_norm = it.validity_text  # oder optional nochmal normalisieren

                # Wenn keine Einschränkung: gilt ganze Woche (globaler Zeitraum)
                if not valid_days_str:
                    page_rows.append({
                        "leaflet_file": pdf_path.name,
                        "page": page_no,
                        "product_name": it.product_name,
                        "new_price_text": it.new_price_text,
                        "new_price_eur": it.new_price_eur,
                        "old_price_text": it.old_price_text,
                        "old_price_eur": it.old_price_eur,
                        "condition_text": it.condition_text,
                        "aktion": aktion,
                        "datum_von": validity.datum_von,
                        "datum_bis": validity.datum_bis,
                        "status": status,
                        "validity_text": vt_norm,
                       "valid_dates": None,
                    })
                else:
                    dates = [date.fromisoformat(x) for x in valid_days_str.split(";")]
                    for d_from, d_to in compress_dates_to_ranges(dates):
                        item_status = compute_status(d_from.isoformat(), d_to.isoformat(), today)
                        page_rows.append({
                            "leaflet_file": pdf_path.name,
                            "page": page_no,
                            "product_name": it.product_name,
                            "new_price_text": it.new_price_text,
                            "new_price_eur": it.new_price_eur,
                            "old_price_text": it.old_price_text,
                            "old_price_eur": it.old_price_eur,
                            "condition_text": it.condition_text,
                            "aktion": aktion,
                            "datum_von": d_from.isoformat(),
                            "datum_bis": d_to.isoformat(),
                            "status": item_status,
                            "validity_text": vt_norm,
                            "valid_dates": valid_days_str,
                        })
            # Alles in eine Output Datei und nur beim ersten Header schreiben
            if page_rows:
                pd.DataFrame(page_rows).to_csv(
                    OUTPUT_FILE,
                    mode="a",
                    header=write_header,
                    index=False,
                    encoding="utf-8",
                )
                write_header = False

            processed.add(key)
            # time.sleep(REQUEST_DELAY_SEC) nur relevant für FREE API Version wegen Rate Limits durchschnitt 20-100 bei ca. 100 pdf Seiten

        doc.close()
    
    print(f"\nFertig: {OUTPUT_FILE.resolve()}")
    print("Die Gesamttoken dieser Parsingsession: ")
    print_end(token_counter)

if __name__ == "__main__":
    main()
