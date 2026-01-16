import re
from datetime import date, timedelta
from typing import Optional

RE_EXPLICIT_DATE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})?")
RANGE_MARKERS = [" BIS ", " - ", "-", " – ", "–", "—"]  # Hofer

DAY_MAP = {
    "MO": 0, "MONTAG": 0,
    "DI": 1, "DIENSTAG": 1,
    "MI": 2, "MITTWOCH": 2,
    "DO": 3, "DONNERSTAG": 3,
    "FR": 4, "FREITAG": 4,
    "SA": 5, "SAMSTAG": 5,
    "SO": 6, "SONNTAG": 6,
}


def parse_iso_date(s: Optional[str]) -> Optional[date]:
    if not s:
        return None
    try:
        return date.fromisoformat(str(s).strip())
    except Exception:
        return None


def compute_status(datum_von: Optional[str], datum_bis: Optional[str], today: date) -> str:
    dv = parse_iso_date(datum_von)
    db = parse_iso_date(datum_bis)
    if dv is None or db is None:
        return "unknown"
    if today < dv:
        return "demnächst"  # statt "zukünftig"
    if today > db:
        return "abgelaufen"
    return "laufend"


def compress_dates_to_ranges(dates: list[date]) -> list[tuple[date, date]]:
    if not dates:
        return []
    dates = sorted(set(dates))
    ranges: list[tuple[date, date]] = []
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
    s = str(s).replace("\n", " ").strip()
    s = re.sub(r"\s{2,}", " ", s)
    if not s:
        return None
    s = s.upper()
    s = s.replace("UND", "&")

    # Dashes normalisieren
    s = s.replace("–", "-").replace("—", "-")

    s = re.sub(r"\s+", " ", s).strip()
    return s


def _daterange(d1: date, d2: date):
    cur = d1
    while cur <= d2:
        yield cur
        cur += timedelta(days=1)


def _looks_like_date_range(vt: str) -> bool:
    # nur als Range werten, wenn mindestens 2 echte Datumsangaben drin sind
    matches = list(RE_EXPLICIT_DATE.finditer(vt))
    if len(matches) < 2:
        return False
    return any(m in vt for m in RANGE_MARKERS) or (" BIS " in vt)


def _parse_explicit_dates_with_yearinfo(validity_text: str, fallback_year: int) -> list[tuple[date, bool]]:
    matches = list(RE_EXPLICIT_DATE.finditer(validity_text))

    # wenn irgendwo ein Jahr vorkommt, das als Default nehmen
    explicit_years: list[int] = []
    for m in matches:
        y = m.group(3)
        if y:
            yy = int(y)
            if yy < 100:
                yy += 2000
            explicit_years.append(yy)
    year_default = explicit_years[0] if explicit_years else fallback_year

    out: list[tuple[date, bool]] = []
    for m in matches:
        d = int(m.group(1))
        mo = int(m.group(2))
        y = m.group(3)

        has_year = False
        if y:
            yy = int(y)
            if yy < 100:
                yy += 2000
            has_year = True
        else:
            yy = year_default

        try:
            out.append((date(yy, mo, d), has_year))
        except ValueError:
            pass

    # Reihenfolge behalten, Duplikate raus
    dedup: list[tuple[date, bool]] = []
    seen = set()
    for dt, has_year in out:
        if dt not in seen:
            dedup.append((dt, has_year))
            seen.add(dt)
    return dedup


def _weekday_range_set(a: int, b: int) -> tuple[set[int], int]:
    # return (set, expected_len)
    if a <= b:
        s = set(range(a, b + 1))
        return s, (b - a + 1)
    s = set(list(range(a, 7)) + list(range(0, b + 1)))
    return s, (7 - a + b + 1)


def _groups_consecutive(dates: list[date]) -> list[list[date]]:
    if not dates:
        return []
    dates = sorted(dates)
    groups: list[list[date]] = [[dates[0]]]
    for d in dates[1:]:
        if d == groups[-1][-1] + timedelta(days=1):
            groups[-1].append(d)
        else:
            groups.append([d])
    return groups


def compute_item_valid_dates(
    leaflet_datum_von: Optional[str],
    leaflet_datum_bis: Optional[str],
    validity_text: Optional[str],
) -> tuple[Optional[str], Optional[str]]:
    dv = parse_iso_date(leaflet_datum_von)
    db = parse_iso_date(leaflet_datum_bis)
    vt = _norm_validity_text(validity_text)

    if not dv or not db:
        return vt, None

    if not vt:
        return None, None

    # 1) Datumsbereich wie "14.1. BIS 28.2." => echtes von-bis (auch wenn über Prospekt hinausgeht)
    if _looks_like_date_range(vt):
        toks = _parse_explicit_dates_with_yearinfo(vt, fallback_year=dv.year)
        if len(toks) >= 2:
            (start_dt, start_has_year), (end_dt, end_has_year) = toks[0], toks[1]

            # wenn nur das Ende ein Jahr hat -> Startjahr übernehmen
            if (not start_has_year) and end_has_year:
                start_dt = start_dt.replace(year=end_dt.year)
            # wenn nur der Start ein Jahr hat -> Endjahr übernehmen
            if start_has_year and (not end_has_year):
                end_dt = end_dt.replace(year=start_dt.year)

            # wenn Ende vor Start: meist Jahreswechsel oder fehlendes Endjahr
            if end_dt < start_dt:
                if not end_has_year:
                    end_dt = end_dt.replace(year=end_dt.year + 1)
                elif not start_has_year:
                    start_dt = start_dt.replace(year=start_dt.year - 1)

            days = list(_daterange(start_dt, end_dt))
            return vt, ";".join(d.isoformat() for d in days)

    # 2) Explizite einzelne Daten (ohne Range) => innerhalb Prospekt clippen
    explicit = _parse_explicit_dates_with_yearinfo(vt, fallback_year=dv.year)
    if explicit:
        days = [d for (d, _) in explicit if dv <= d <= db]
        if days:
            return vt, ";".join(sorted(set(d.isoformat() for d in days)))
        return vt, None

    # 3) Wochentage / Bereiche (MO-MI etc.)
    # Tokenisieren, Punkte bei "MI." entfernen
    raw = vt.replace(",", " ").replace("&", " ")
    parts = [p.strip().strip(".") for p in raw.split() if p.strip()]

    range_tokens: list[tuple[int, int]] = []
    single_tokens: list[int] = []

    for tok in parts:
        if "-" in tok:
            a, b = tok.split("-", 1)
            a = a.strip().strip(".")
            b = b.strip().strip(".")
            if a in DAY_MAP and b in DAY_MAP:
                range_tokens.append((DAY_MAP[a], DAY_MAP[b]))
        else:
            if tok in DAY_MAP:
                single_tokens.append(DAY_MAP[tok])

    selected: set[date] = set()

    # Range-Tokens: nur volle Blöcke nehmen, wenn es volle gibt (MO-MI => genau 3 Tage)
    for a, b in range_tokens:
        wset, expected_len = _weekday_range_set(a, b)
        candidates = [d for d in _daterange(dv, db) if d.weekday() in wset]
        groups = _groups_consecutive(candidates)

        full_groups = [g for g in groups if len(g) == expected_len]
        use = full_groups if full_groups else groups

        for g in use:
            for d in g:
                selected.add(d)

    # Single-Tokens:
    # Wenn es Range-Tokens gibt (z.B. "DO, MO-MI"), dann pro Single-Tag nur den ERSTEN Treffer nehmen
    has_range = len(range_tokens) > 0
    for wd in sorted(set(single_tokens)):
        occurrences = [d for d in _daterange(dv, db) if d.weekday() == wd and d not in selected]
        if not occurrences:
            continue
        if has_range:
            selected.add(occurrences[0])
        else:
            selected.update(occurrences)

    if not selected:
        return vt, None

    days_sorted = sorted(selected)
    return vt, ";".join(d.isoformat() for d in days_sorted)
