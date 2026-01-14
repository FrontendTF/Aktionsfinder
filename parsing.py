import os
import re
import time
import random
from pathlib import Path
from typing import Optional, List
from datetime import date, timedelta
import fitz  # PyMuPDF
import pandas as pd
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from google import genai      # gemini SDK: "gemini-2.5-flash-lite" gut für pandas und co. Tokensparsam
from google.genai import types


# Input/Output Pfade und Parameter
LEAFLETS_DIR = Path("leaflets")
OUTPUT_FILE = Path("aktionen_all.csv")

START_FRESH = True        # True = Output am Anfang löschen; False = weiter-anhängen (Resume)
# REQUEST_DELAY_SEC = 8     # Basispause zwischen Seiten-Requests (bei Billa ggf. 10-20)
# Nur relevant bei Free API Version wegen Rate Limits(Error 429) 
RENDER_ZOOM = 1.8         # Zoom-Faktor für PDF-Seiten-Rendering (besserer Output, mehr Tokenverbrauch)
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


class PageResult(BaseModel):
    items: List[PromoItem]


# =======================
# CLEANUP / PARSING
# =======================
RE_CTRL = re.compile(r"(?i)<ctrl\d+>") # im Output kommen abundzu <ctrl\d+> vor zB <ctrl62>

# WICHTIG: Standard Preis Pattern: 1.23 oder 1,23
RE_SINGLE_PRICE = re.compile(r"(\d{1,3}[,.]\d{2})")
RE_EXPLICIT_DATE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})?") # Date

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

# Week


DAY_MAP = {
    "MO": 0, "MONTAG": 0,
    "DI": 1, "DIENSTAG": 1,
    "MI": 2, "MITTWOCH": 2,
    "DO": 3, "DONNERSTAG": 3,
    "FR": 4, "FREITAG": 4,
    "SA": 5, "SAMSTAG": 5,
    "SO": 6, "SONNTAG": 6,
}

def compress_dates_to_ranges(dates: list[date]) -> list[tuple[date, date]]:
    if not dates:
        return []
    dates = sorted(set(dates))
    ranges = []
    start = prev = dates[0]
    for d in dates[1:]:
        if d == prev + timedelta(days=1):
            prev = d
        else:
            ranges.append((start, prev))
            start = prev = d
    ranges.append((start, prev))
    return ranges

def _norm_validity_text(s: Optional[str]) -> Optional[str]:
    if not s:
        return None
    s = clean_text(s)
    if not s:
        return None
    s = s.upper()
    s = s.replace("UND", "&")
    s = re.sub(r"\s+", " ", s).strip()
    return s

def _daterange(d1: date, d2: date):
    cur = d1
    while cur <= d2:
        yield cur
        cur += timedelta(days=1)

def _parse_explicit_dates(validity_text: str, fallback_year: int) -> list[date]:
    found = []
    years = []
    for d, m, y in RE_EXPLICIT_DATE.findall(validity_text):
        if y:
            yy = int(y)
            if yy < 100:
                yy += 2000
            years.append(yy)
    year_to_use = years[0] if years else fallback_year

    for d, m, y in RE_EXPLICIT_DATE.findall(validity_text):
        dd = int(d)
        mm = int(m)
        if y:
            yy = int(y)
            if yy < 100:
                yy += 2000
        else:
            yy = year_to_use
        try:
            found.append(date(yy, mm, dd))
        except ValueError:
            pass

    # unique + sort
    return sorted(set(found))

def _weekdays_from_text(validity_text: str) -> set[int]:
    # Beispiele: "FR & SA", "DO, MO-MI", "SAMSTAG & SONNTAG"
    t = validity_text.replace(",", " ").replace("&", " ")
    parts = t.split()

    weekdays: set[int] = set()

    i = 0
    while i < len(parts):
        token = parts[i].strip()
        # Range wie MO-MI
        if "-" in token:
            a, b = token.split("-", 1)
            a = a.strip()
            b = b.strip()
            if a in DAY_MAP and b in DAY_MAP:
                start = DAY_MAP[a]
                end = DAY_MAP[b]
                if start <= end:
                    weekdays.update(range(start, end + 1))
                else:
                    # wrap (selten, aber safe): FR-MO
                    weekdays.update(list(range(start, 7)) + list(range(0, end + 1)))
        else:
            if token in DAY_MAP:
                weekdays.add(DAY_MAP[token])
        i += 1

    return weekdays

def compute_item_valid_dates(
    leaflet_datum_von: Optional[str],
    leaflet_datum_bis: Optional[str],
    validity_text: Optional[str]
) -> tuple[Optional[str], Optional[str]]:
    """
    Returns: (validity_text_norm, valid_dates_str)
    valid_dates_str = "YYYY-MM-DD;YYYY-MM-DD;..."
    """
    dv = parse_iso_date(leaflet_datum_von)
    db = parse_iso_date(leaflet_datum_bis)
    vt = _norm_validity_text(validity_text)

    if not dv or not db:
        return vt, None

    if not vt:
        # Keine Einschränkung => optional None lassen (bedeutet "gilt ganze Woche")
        return None, None

    # 1) Explizite Datumsangaben?
    explicit = _parse_explicit_dates(vt, fallback_year=dv.year)
    if explicit:
        dates = [d for d in explicit if dv <= d <= db]
        if not dates:
            return vt, None
        return vt, ";".join(d.isoformat() for d in dates)

    # 2) Wochentage ableiten
    wds = _weekdays_from_text(vt)
    if not wds:
        return vt, None

    dates = [d for d in _daterange(dv, db) if d.weekday() in wds]
    if not dates:
        return vt, None

    return vt, ";".join(d.isoformat() for d in dates)


# Datum Konv.
def parse_iso_date(s: Optional[str]) -> Optional[date]:
    if not s:
        return None
    try:
        return date.fromisoformat(str(s).strip())
    except:
        return None

# Status berechnen Gültigkeit 
def compute_status(datum_von: Optional[str], datum_bis: Optional[str], today: date) -> str:
    dv = parse_iso_date(datum_von)
    db = parse_iso_date(datum_bis)
    if dv is None or db is None:
        return "unknown"
    if today < dv:
        return "zukünftig"
    if today > db:
        return "abgelaufen"
    return "laufend"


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

    prompt = (
        "Extrahiere NUR den allgemeinen Prospektzeitraum aus der Kopfzeile, der mit "
        "'VON ... BIS ...' oder 'GÜLTIG VON ... BIS ...' angegeben ist "
        "(z.B. 'VON DONNERSTAG, 8.1. BIS MITTWOCH, 14.1.2026'). "
        "Ignoriere Aktionshinweise wie 'gültig am FR...' oder 'Freitag und Samstag'. "
        "Gib JSON zurück: {\"datum_von\":\"YYYY-MM-DD\"|null,\"datum_bis\":\"YYYY-MM-DD\"|null}. "
        "Wenn beim Startdatum kein Jahr steht, nimm das Jahr vom Enddatum. Nicht raten."
    )

    def _call():
        resp = client.models.generate_content(
            model=MODEL,
            contents=[*parts, prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=Validity,
            ),
        )
        return Validity.model_validate_json(resp.text)

    return with_backoff(_call)

# Prompt für Extrahierung
def extract_page_promos(client: genai.Client, page_jpg: bytes, page_no: int) -> List[PromoItem]:
    prompt = f"""
Extrahiere ALLE Produkte mit Angebot/Preis auf dieser Prospekt-Seite (Seite {page_no}).

Gib JSON im Schema PageResult zurück.

Regeln:
- product_name kurz halten (Produkt + Menge/Größe), KEINE Bedingungen (kein 'ab 2 Stück', kein '1+1', etc.) in product_name.
- new_price_*: der zu zahlende Preis (Text + ggf. eur, wenn eindeutiger Einzelpreis).
- old_price_*: nur wenn alter Preis sichtbar (z.B. 'Statt', durchgestrichen).
- KEINE Ersparnis-/%-Infos extrahieren.
- condition_text: wenn Bedingungen sichtbar sind (ab x Stück, 1+1 gratis, 2+1, 2 für 3€, Mit Karte, ...), MUSS condition_text gesetzt sein. - NICHT die Tageinschränkung
- Wenn Preis nicht eindeutig Einzelpreis ist (2 für 3€, €/kg, ab 2 Stück...), dann *_eur = null, aber *_text setzen.
- validity_text: wenn beim Produkt eine Tage-/Datums-Einschränkung sichtbar ist (FR & SA, SA+SO, DO, MO-MI, 'gültig am ...'), extrahiere sie exakt.
- Keine Vermutungen.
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
    if START_FRESH and OUTPUT_FILE.exists():
        OUTPUT_FILE.unlink()

    processed = load_processed_pairs(OUTPUT_FILE)
    write_header = not OUTPUT_FILE.exists()

    pdf_files = sorted([p for p in LEAFLETS_DIR.glob("*.pdf")])
    print(f"Gefundene Dateien: {[p.name for p in pdf_files]}")
    today = date.today()

    for pdf_path in pdf_files:
        print(f"\n--- Starte Verarbeitung: {pdf_path.name} ---")
        doc = fitz.open(pdf_path)

        validity = extract_validity_from_first_pages(client, doc)
        status = compute_status(validity.datum_von, validity.datum_bis, today)
        print(f"Gültigkeit: {validity.model_dump()} | status={status}")

        for i in range(doc.page_count):
            page_no = i + 1
            key = (pdf_path.name, page_no)

            # Resume: Seite überspringen, wenn bereits vorhanden
            if key in processed:
                continue

            page_jpg = render_page_jpg(doc, i, RENDER_ZOOM, JPEG_QUALITY)
            items = extract_page_promos(client, page_jpg, page_no=page_no)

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
                vt_norm, valid_dates = compute_item_valid_dates(validity.datum_von, validity.datum_bis, it.validity_text)

                # Wenn keine Einschränkung: gilt ganze Woche (globaler Zeitraum)
                if not valid_dates:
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

                        # global
                        "leaflet_datum_von": validity.datum_von,
                        "leaflet_datum_bis": validity.datum_bis,

                        # item = global
                        "datum_von": validity.datum_von,
                        "datum_bis": validity.datum_bis,

                        "status": status,
                        "validity_text": vt_norm,
                        "valid_dates": None,
                    })
                else:
                    dates = [date.fromisoformat(x) for x in valid_dates.split(";")]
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

                            "leaflet_datum_von": validity.datum_von,
                            "leaflet_datum_bis": validity.datum_bis,

                            # item-spezifisch!
                            "datum_von": d_from.isoformat(),
                            "datum_bis": d_to.isoformat(),

                            "status": item_status,
                            "validity_text": vt_norm,
                            "valid_dates": valid_dates,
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


if __name__ == "__main__":
    main()
