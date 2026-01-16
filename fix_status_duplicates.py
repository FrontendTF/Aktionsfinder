import sys
import pandas as pd
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

TZ = ZoneInfo("Europe/Vienna")


def parse_date(s: str):
    s = (s or "").strip()
    if not s:
        return None
    for fmt in ("%d.%m.%y", "%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def parse_valid_dates(s: str):
    s = (s or "").strip()
    if not s:
        return []
    out = []
    for part in s.split(";"):
        d = parse_date(part)
        if d:
            out.append(d)
    return out


def to_ddmmyy(d):
    return d.strftime("%d.%m.%y") if d else ""


def main(input_csv: Path, output_csv: Path):
    today = datetime.now(TZ).date()
    df = pd.read_csv(input_csv, dtype=str).fillna("")

    def compute_row(row):
        leaf_von = parse_date(row.get("leaflet_datum_von", ""))
        leaf_bis = parse_date(row.get("leaflet_datum_bis", ""))
        von = parse_date(row.get("datum_von", ""))
        bis = parse_date(row.get("datum_bis", ""))

        vd_raw = row.get("valid_dates", "").strip()
        if vd_raw:
            dates = parse_valid_dates(vd_raw)

            # valid_dates nur verwenden, wenn in den Leaflet-Zeitraum fallen
            if leaf_von and leaf_bis:
                dates = [d for d in dates if leaf_von <= d <= leaf_bis]

            if dates:
                # datum_von/bis ans Item anpassen
                von = min(dates)
                bis = max(dates)
                row["datum_von"] = to_ddmmyy(von)
                row["datum_bis"] = to_ddmmyy(bis)

                if today in dates:
                    row["status"] = "laufend"
                elif any(d > today for d in dates):
                    row["status"] = "demnächst"
                else:
                    row["status"] = "abgelaufen"
                return row

        # fallback: normaler Zeitraum datum_von/datum_bis
        if von and today < von:
            row["status"] = "demnächst"
        elif bis and today > bis:
            row["status"] = "abgelaufen"
        else:
            row["status"] = "laufend"

        return row

    df = df.apply(compute_row, axis=1)

    # Duplikate entfernen (alle Spalten exakt gleich)
    df = df.drop_duplicates(keep="first")

    df.to_csv(output_csv, index=False)
    print(f"wrote: {output_csv} (rows={len(df)})")


if __name__ == "__main__":
   
    script_dir = Path(__file__).resolve().parent
    input_csv = Path(sys.argv[1]) if len(sys.argv) > 1 else script_dir / "aktionen_items_post_fixed.csv"
    output_csv = Path(sys.argv[2]) if len(sys.argv) > 2 else script_dir / "Result.csv"
    main(input_csv, output_csv)
