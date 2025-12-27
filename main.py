import requests
import sys
import os
import playwright
import time
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from urllib.parse import urlparse


def billaScraper():
    url = "https://www.billa.at/unsere-aktionen%2Fflugblatt?tab=billa-flugblatt"

    res = requests.get(url)

    soup = BeautifulSoup(res.content, "html.parser")

    links = soup.find_all("a")

    i = 0

    for link in links:
        if ".pdf" in link.get("href", []):
            i += 1
            print("Downloading Billa PDF: " + str(i))

            res = requests.get(link.get("href"))

            with open("./leaflets/BillaFlugblatt" + str(i) + ".pdf", "wb") as pdf:
                pdf.write(res.content)

            print("Billa PDF", i, "downloaded")


def sparScraper():
    """
    Scraping gets blocked --> Playwright
    """

    url = "https://www.spar.at/aktionen/steiermark"

    res = requests.get(url)

    soup = BeautifulSoup(res.content, "html.parser")

    with open("spar_debug.html", "w") as f:
        f.write(soup.prettify())

    links = soup.find_all("a")

    print(len(links))

    for link in links:
        # if ".pdf" in link.get("href", []):
        print(link)


def adegScraper():

    PLZ = "7471"

    with sync_playwright() as p:
        user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

        browser = p.chromium.launch(
            headless=True, args=["--disable-blink-features=AutomationControlled"]
        )

        context = browser.new_context(
            user_agent=user_agent, viewport={"width": 520, "height": 680}
        )

        page = context.new_page()

        try:
            print("Getting Adeg PDF")

            page.goto("https://www.adeg.at/flugblatt-aktionen/adeg-flugblatt")
            page.get_by_role("button", name="Cookies erlauben").click()
            page.get_by_role("link", name="Jetzt Markt wählen").nth(1).click()
            page.get_by_role(
                "combobox", name="PLZ, Ort oder Namen eingeben"
            ).press_sequentially(PLZ, delay=150)

            city_suggestions = page.locator("#merchant-search-term__option--0")
            city_suggestions.click()

            market_suggestions = page.locator(
                "#merchant-selector-results > li:nth-child(1) > a"
            )
            market_suggestions.click()

            page.get_by_role("link", name="Auswahl speichern").click()
            page.goto("https://www.adeg.at/flugblatt-aktionen/adeg-flugblatt")

            print("Downloading Adeg PDF")
            pdf_url = page.get_by_role(
                "link", name="FLUGBLATT DOWNLOADEN (PDF)"
            ).evaluate("x => x.href")

            with open(f"./leaflets/adeg_{PLZ}.pdf", "wb") as f:
                f.write(page.request.get(pdf_url).body())

        except Exception as e:
            print(e)
        finally:
            context.close()
            browser.close()
            print("Downloaded Adeg PDF")


if __name__ == "__main__":

    os.makedirs("./leaflets", exist_ok=True)

    if len(sys.argv) > 1:
        print(f"Übergebene Argumente: {sys.argv[1:]}")

    validParameter = ["billa", "spar", "lidl", "hofer", "adeg"]

    # sparScraper()
    billaScraper()
    adegScraper()
