import os
import re
from datetime import date, datetime, timedelta
from typing import Optional, List, Tuple

import pandas as pd

INPUT_ITEMS = "aktionen_items.csv"
INPUT_META = "leaflets_meta.csv"
OUTPUT_ITEMS = "aktionen_items_post.csv"

# --- Date parsing helpers -----------------------------------------------------

RE_DATE = re.compile(r"(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?")  # 14.1. / 14.1.24 / 14.1.2026

DAY_MAP = {
    "MO": 0, "MONTAG": 0,
    "DI": 1, "DIENSTAG": 1,
    "MI": 2, "MITTWOCH": 2,
    "DO": 3, "DONNERSTAG": 3,
    "FR": 4, "FREITAG": 4,
    "SA": 5, "SAMSTAG": 5,
    "SO": 6, "SONNTAG": 6,
}

def parse_iso_or_dmy(s: Optional[str]) -> Optional[date]:
    if not s or (isinstance(s, float) and pd.isna(s)):
        return None
    s = str(s).strip()
    if not s:
        return None

    # ISO: YYYY-MM-DD
    try:
        return date.fromisoformat(s)
    except Exception:
        pass

    # dd.mm.yy or dd.mm.yyyy
    m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{2,4})$", s)
    if m:
        dd = int(m.group(1))
        mm = int(m.group(2))
        yy = int(m.group(3))
        if yy < 100:
            yy += 2000
        try:
            return date(yy, mm, dd)
        except ValueError:
            return None

    return None

def fmt_ddmmyy(d: Optional[date]) -> str:
    return "" if d is None else d.strftime("%d.%m.%y")

def fmt_ddmmyy_list(dates: List[date]) -> str:
    # ; getrennt
    return ";".join(fmt_ddmmyy(d) for d in dates if d is not None)

def parse_valid_dates_field(s: Optional[str]) -> List[date]:
    # akzeptiert ISO ("2026-01-14;2026-01-15") oder dd.mm.yy ("14.01.26;15.01.26")
    if not s or (isinstance(s, float) and pd.isna(s)):
        return []
    raw = str(s).strip()
    if not raw:
        return []
    out = []
    for part in raw.split(";"):
        part = part.strip()
        if not part:
            continue
        d = parse_iso_or_dmy(part)
        if d:
            out.append(d)
    # unique + sort
    return sorted(set(out))

# --- Text helpers ------

def clean_text(s: Optional[str]) -> str:
    if not s or (isinstance(s, float) and pd.isna(s)):
        return ""
    s = str(s).replace("\n", " ").strip()
    s = re.sub(r"\s{2,}", " ", s)
    return s

def upper_norm(s: str) -> str:
    s = clean_text(s).upper()
    s = s.replace("UND", "&")
    s = re.sub(r"\s+", " ", s).strip()
    return s

def is_noise_validity(vt: str) -> bool:
    # Wenn % oder € oder JE drin: sehr wahrscheinlich KEIN Datum/Tag siehe in aktionen_items.csv
    if "%" in vt or "€" in vt or "JE" in vt:
        return True
    # "BIS ZU 140" etc. -> noise, solange kein Datum drin ist
    if "BIS ZU" in vt and not RE_DATE.search(vt):
        return True

    has_weekday = any(k in vt for k in DAY_MAP.keys())
    has_date = bool(RE_DATE.search(vt))
    has_keywords = ("BIS" in vt) or ("SEIT" in vt) or vt.startswith("AB ")
    return not (has_weekday or has_date or has_keywords)

def move_validity_to_condition(row: dict) -> None:
    vt = row.get("validity_text", "")
    if not vt:
        return
    if is_noise_validity(vt):
        # wenn condition_text leer => verschieben, sonst löschen
        if not row.get("condition_text", ""):
            row["condition_text"] = vt
        row["validity_text"] = ""

# --- Date extraction from validity_text --------

def parse_date_with_fallback(d_str: str, leaflet_year: int) -> Optional[date]:
    m = RE_DATE.search(d_str)
    if not m:
        return None
    dd = int(m.group(1))
    mm = int(m.group(2))
    yy_raw = m.group(3)
    if yy_raw:
        yy = int(yy_raw)
        if yy < 100:
            yy += 2000
    else:
        yy = leaflet_year
    try:
        return date(yy, mm, dd)
    except ValueError:
        return None

def extract_two_dates_in_order(vt: str, leaflet_year: int) -> List[date]:
    found = []
    for m in RE_DATE.finditer(vt):
        d = int(m.group(1)); mo = int(m.group(2)); y = m.group(3)
        if y:
            yy = int(y)
            if yy < 100:
                yy += 2000
        else:
            yy = leaflet_year
        try:
            found.append(date(yy, mo, d))
        except ValueError:
            pass

    # order behalten, duplicates entfernen
    out = []
    seen = set()
    for dt in found:
        if dt not in seen:
            out.append(dt); seen.add(dt)
    return out

def daterange(dv: date, db: date) -> List[date]:
    cur = dv
    out = []
    while cur <= db:
        out.append(cur)
        cur += timedelta(days=1)
    return out

def weekdays_from_text(vt: str) -> set:
    # z.B. "FR & SA", "DO, MO-MI"
    t = vt.replace(",", " ").replace("&", " ")
    parts = t.split()

    out = set()
    for token in parts:
        token = token.strip()
        if "-" in token:
            a, b = token.split("-", 1)
            a = a.strip()
            b = b.strip()
            if a in DAY_MAP and b in DAY_MAP:
                s = DAY_MAP[a]; e = DAY_MAP[b]
                if s <= e:
                    out.update(range(s, e + 1))
                else:
                    out.update(list(range(s, 7)) + list(range(0, e + 1)))
        else:
            if token in DAY_MAP:
                out.add(DAY_MAP[token])
    return out

# --- MAIN LOGIC ---------------------------------------------------------------

def main():
    if not os.path.exists(INPUT_ITEMS):
        raise FileNotFoundError(f"Input fehlt: {INPUT_ITEMS}")

    df = pd.read_csv(INPUT_ITEMS, encoding="utf-8")

    # Meta laden (leaflet_file -> (von,bis))
    meta_map = {}
    if os.path.exists(INPUT_META):
        mdf = pd.read_csv(INPUT_META, encoding="utf-8")
        for _, r in mdf.iterrows():
            lf = str(r.get("leaflet_file", "")).strip()
            dv = parse_iso_or_dmy(r.get("leaflet_datum_von"))
            db = parse_iso_or_dmy(r.get("leaflet_datum_bis"))
            if lf and dv and db:
                meta_map[lf] = (dv, db)

    # Spalten sicherstellen
    for col in ["leaflet_datum_von", "leaflet_datum_bis", "datum_von", "datum_bis", "validity_text", "valid_dates", "condition_text"]:
        if col not in df.columns:
            df[col] = ""

    # -------------------------------------------------------------------------
    # 0) ALS ERSTER SCHRITT: Datum-Normalisierung (dd.mm.yy) vorbereiten
    #    rechnen mit date-Objekten, aber am Ende wird dd.mm.yy gespeichert.)
    # -------------------------------------------------------------------------

    rows_out = []
    for _, r in df.iterrows():
        row = dict(r)

        leaflet_file = str(row.get("leaflet_file", "")).strip()
        vt_raw = upper_norm(row.get("validity_text", ""))

        # leaflet range aus meta (oder aus csv, falls vorhanden)
        meta_dv, meta_db = meta_map.get(leaflet_file, (None, None))
        leaflet_dv = meta_dv or parse_iso_or_dmy(row.get("leaflet_datum_von"))
        leaflet_db = meta_db or parse_iso_or_dmy(row.get("leaflet_datum_bis"))

        # falls leaflet range fehlt -> row unverändert speichern, aber Datum formatieren soweit möglich
        if not leaflet_dv or not leaflet_db:
            row["leaflet_datum_von"] = fmt_ddmmyy(parse_iso_or_dmy(row.get("leaflet_datum_von")))
            row["leaflet_datum_bis"] = fmt_ddmmyy(parse_iso_or_dmy(row.get("leaflet_datum_bis")))
            row["datum_von"] = fmt_ddmmyy(parse_iso_or_dmy(row.get("datum_von")))
            row["datum_bis"] = fmt_ddmmyy(parse_iso_or_dmy(row.get("datum_bis")))
            row["valid_dates"] = fmt_ddmmyy_list(parse_valid_dates_field(row.get("valid_dates")))
            row["validity_text"] = clean_text(row.get("validity_text"))
            row["condition_text"] = clean_text(row.get("condition_text"))
            rows_out.append(row)
            continue

        # Speichere leaflet dates in row
        row["leaflet_datum_von"] = fmt_ddmmyy(leaflet_dv)
        row["leaflet_datum_bis"] = fmt_ddmmyy(leaflet_db)

        # 1) Default: item datum_von/bis = leaflet range
        item_dv = leaflet_dv
        item_db = leaflet_db

        # existing valid_dates einlesen (falls vorhanden)
        valid_dates_list = parse_valid_dates_field(row.get("valid_dates"))

        # 2) validity_text "noise" verschieben/löschen
        row["validity_text"] = vt_raw
        row["condition_text"] = clean_text(row.get("condition_text"))
        move_validity_to_condition(row)
        vt = row.get("validity_text", "")

        # 3) Wenn validity_text Datumsbereich enthält: "14.1. BIS 28.2." => datum_von/bis setzen
        if vt and (" BIS " in vt or " - " in vt or " – " in vt or "—" in vt):
            dates = extract_two_dates_in_order(vt, leaflet_year=leaflet_dv.year)
            if len(dates) >= 2:
                a, b = dates[0], dates[1]
                # wenn Enddatum "vor" Startdatum liegt => nächstes Jahr (Jahreswechsel)
                if b < a:
                    b = date(a.year + 1, b.month, b.day)
                item_dv, item_db = a, b
                valid_dates_list = []  # range hat Vorrang

        # 4) "SEIT ..." oder "AB ..." => nur datum_von setzen, bis bleibt leaflet ende
        if vt and (vt.startswith("SEIT ") or vt.startswith("AB ")):
            dlist = extract_two_dates_in_order(vt, leaflet_year=leaflet_dv.year)
            if len(dlist) >= 1:
                item_dv = dlist[0]
                item_db = leaflet_db
                valid_dates_list = []

        # 5) Wochentage => valid_dates berechnen (innerhalb leaflet range)
        #    (z.B. FR & SA, MO-MI, DO, MO-MI)
        if vt:
            wds = weekdays_from_text(vt)
            if wds:
                all_days = daterange(leaflet_dv, leaflet_db)
                valid_dates_list = [d for d in all_days if d.weekday() in wds]
                # Wenn valid_dates gesetzt => datum_von/bis leer 
                item_dv = None
                item_db = None

        # 6) Datumsformat final speichern (dd.mm.yy)
        row["datum_von"] = fmt_ddmmyy(item_dv)
        row["datum_bis"] = fmt_ddmmyy(item_db)
        row["valid_dates"] = fmt_ddmmyy_list(valid_dates_list)
        row["validity_text"] = clean_text(row.get("validity_text"))
        row["condition_text"] = clean_text(row.get("condition_text"))

        rows_out.append(row)

    out_df = pd.DataFrame(rows_out)
    out_df.to_csv(OUTPUT_ITEMS, index=False, encoding="utf-8")
    print("postprocess: fertig ->", OUTPUT_ITEMS)

if __name__ == "__main__":
    main()
