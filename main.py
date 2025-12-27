import requests
import sys
import os
import time
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
from webdriver_manager.core.os_manager import ChromeType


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
    Scraping gets blocked --> Selenium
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

    PLZ = 7471

    options = webdriver.ChromeOptions()
    options.binary_location = (
        r"C:/Program Files/BraveSoftware/Brave-Browser/Application/brave.exe"
    )

    driver_path = ChromeDriverManager(driver_version="143").install()

    # options.add_argument("--headless")
    driver = webdriver.Chrome(service=Service(driver_path), options=options)

    try:
        driver.get("https://www.adeg.at/flugblatt-aktionen/adeg-flugblatt")
        wait = WebDriverWait(driver, 10)

        # Cookie Banner Handling
        print("Accepting Cookies ...")

        accept_cookie_btn = wait.until(
            EC.element_to_be_clickable(
                (By.XPATH, "//button[contains(text(), 'Cookies erlauben')]")
            )
        )

        accept_cookie_btn.click()

        print("Cookies accepted ...")

        time.sleep(2)

        # Selecting market
        print("Selecting market ...")

        select_market_btn = wait.until(
            EC.element_to_be_clickable(
                (By.XPATH, "//a[contains(text(), 'Jetzt Markt wählen')]")
            )
        )

        print("Clicking on 'Jetzt Markt wählen'")

        select_market_btn.click()

        # Search Input Handling
        print("Search for given PLZ")

        search_input = wait.until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, "#merchant-search-term"))
        )

        search_input.clear()
        search_input.send_keys(PLZ)
        time.sleep(1)
        search_input.send_keys(Keys.ENTER)

        # Select first result

        first_market = wait.until(
            EC.element_to_be_clickable(
                (By.CSS_SELECTOR, "#merchant-selector-results > li:nth-child(1) > a")
            )
        )

        print("Clicking on first result field")

        first_market.click()

        # Save chosen market

        chosen_market = wait.until(
            EC.element_to_be_clickable(
                (
                    By.CSS_SELECTOR,
                    "#merchant-selector-detail > div:nth-child(6) > p:nth-child(1) > a",
                )
            )
        )

        chosen_market.click()

        # Get back to url

        driver.get("https://www.adeg.at/flugblatt-aktionen/adeg-flugblatt")

        # PDF Creation
        print("Downloading PDF")

        pdf_element = wait.until(
            EC.presence_of_element_located(
                (
                    By.XPATH,
                    "//a[contains(@title,'Flugblatt PDF Download') and contains(@href,'pdf')]",
                )
            )
        )

        pdf_url = pdf_element.get_attribute("href")

        print(f"PDF URL found: {pdf_url}")

        if pdf_url:
            response = requests.get(pdf_url)
            with open("./leaflets/adeg_flugblatt.pdf", "wb") as f:
                f.write(response.content)
            print("PDF Download completed")

    except Exception as e:
        print("ERROR:")
        print(e)
    finally:
        driver.quit()


def main():

    os.makedirs("leaflets", exist_ok=True)

    if len(sys.argv) > 1:
        print(f"Übergebene Argumente: {sys.argv[1:]}")

    validParameter = ["billa", "spar", "lidl", "hofer", "adeg"]

    # sparScraper()
    # billaScraper()
    adegScraper()


main()
