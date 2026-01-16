import csv
import re
import sys

if len(sys.argv) > 1:
    filename = sys.argv[1]
else:
    filename = "aktionen_items.csv"

keywords_to_remove = ["gratis", "extrem aktion", ","]
required_keywords = ["ab", "je", "+", "pro", "inkl."]

processed_data = []
fieldnames = []

try:
    with open(filename, mode="r", encoding="utf-8", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        fieldnames = reader.fieldnames

        for row in reader:
            condition_text = row.get("condition_text", "")

            if condition_text:
                for word in keywords_to_remove:
                    condition_text = re.sub(
                        word, "", condition_text, flags=re.IGNORECASE
                    )

                condition_text = condition_text.replace("Stück", "Stk.")
                condition_text = " ".join(condition_text.split())

                condition_lower = condition_text.lower()
                has_required_keyword = any(
                    req in condition_lower for req in required_keywords
                )

                if not has_required_keyword:
                    condition_text = ""
                else:
                    condition_text = condition_text.strip()

            row["condition_text"] = condition_text

            # change price format
            price_text = row.get("new_price_text", "").strip()


            if price_text:
                if "," in price_text and "." in price_text:
                    price_text = price_text.replace(".", "")
                    row["new_price_eur"] = price_text.replace(",", ".")

            # pattern needs rework for prices like 19900 where comma is missing AND 1.111.99900 where it matches only the first part
            match = re.search(r"[0-9]+[,.][0-9]{2}", price_text)

            if match:
                price_text = match.group()

            if price_text:
                if "," not in price_text and "." not in price_text:
                    try:
                        price_value = float(price_text) / 100.0
                        row["new_price_eur"] = "{:.2f}".format(price_value)
                    except ValueError:
                        # if field is not a number
                        pass
                else:
                    row["new_price_eur"] = price_text.replace(",", ".")

            processed_data.append(row)

    # overwrite original file
    if processed_data:
        with open(filename, mode="w", encoding="utf-8", newline="") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(processed_data)
        print(f"Success: The file '{filename}' has been updated.")
    else:
        print("Warning: No data found.")

except FileNotFoundError:
    print(f"Error: File '{filename}' was not found.")
    sys.exit(1)
except Exception as e:
    print(f"ERROR: {e}")
    sys.exit(1)
