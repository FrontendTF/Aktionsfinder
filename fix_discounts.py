import re
import pandas as pd


# - "-10%" -> ignorieren weil die KI mit % besser umgehen kann, bis jetzt kein fehler Aufgrund der Vorfilterung
# - "-0,33" / "-1.00" -> new_price = old_price - rabatt

df = pd.read_csv("aktionen_items_post.csv")

for i, row in df.iterrows():
    txt = str(row.get("new_price_text", ""))

    # Prozent-Rabatte ignorieren
    if re.search(r"-\s*\d+\s*%", txt):
        continue

    # Rabattbetrag finden (z.B. "-0,33" oder "-1.00")
    m = re.search(r"-\s*(\d+(?:[.,]\d{1,2})?)", txt)
    if not m:
        continue

    rabatt = float(m.group(1).replace(",", "."))

    # Old price holen (old_price_eur bevorzugt)
    oldp = row.get("old_price_eur")
    if pd.isna(oldp):
        oldt = str(row.get("old_price_text", "")).replace(",", ".")
        m2 = re.search(r"\d+(?:\.\d{1,2})?", oldt)
        oldp = float(m2.group(0)) if m2 else None

    if oldp is None or pd.isna(oldp):
        continue

    newp = round(float(oldp) - rabatt, 2)
    df.at[i, "new_price_eur"] = newp
    df.at[i, "new_price_text"] = f"{newp:.2f}".replace(".", ",")

df.to_csv("aktionen_items_post_fixed.csv", index=False, encoding="utf-8")
print("GG -> aktionen_items_post_fixed.csv ist das finale Ergebnis")
