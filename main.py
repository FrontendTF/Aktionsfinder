import requests, sys, os
from bs4 import BeautifulSoup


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

            pdf = open("BillaFlugblatt" + str(i) + ".pdf", "wb")
            pdf.write(res.content)
            pdf.close()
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


def main():

    # download ordner für pdfs erstellen (os)

    if len(sys.argv) > 1:
        print(f"Übergebene Argumente: {sys.argv[1:]}")

    validParameter = ["billa", "spar", "lidl", "hofer"]
    billaScraper()
    sparScraper()


main()
