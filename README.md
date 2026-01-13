# Aktionsfinder Lebensmittel

Diese `README.md` dokumentiert die **Zielsetzung und Ausgangslage vor Projektstart** und wird **nicht nachträglich angepasst**.
Aktuelle Dokumentation
Siehe im Ordner: [docs/](docs/documentation.md)

## Technische Anforderungen


```
# Python Version
Python 3.14

# Virtuelle Umgebung erstellen
python -m venv .venv

# Virtuelle Umgebung starten (je nach Betriebssystem unterschiedlich)
bash: source ./.venv/Scripts/activate

# Requirements installieren
pip install -r requirements.txt
```

## Projektbeschreibung

Im Rahmen der Lehrveranstaltung _Scripting_ wurde in der ersten Vorlesung ein Lebensmittel-Preisvergleich als mögliches Projekt vorgeschlagen. Wir setzen es um.

Der Aktionsfinder lädt wöchentlich automatisiert die Aktions-PDFs (z. B. von Billa oder Spar) herunter. Mithilfe von OCR und Python-Skripten werden die PDFs in Text umgewandelt. Aus diesen Textinformationen extrahieren wir Angebotsdaten wie:

- Produktname
- Menge / Einheit
- Preis
- Aktionszeitraum

Bei unklaren oder schlecht lesbaren Stellen setzen wir zusätzlich eine KI-gestützte Plausibilitätsprüfung ein, um sicherzustellen, dass erkannte Daten realistisch und logisch sind.

Optionale Erweiterung: Die erkannten Angebote können übersichtlich in einer Weboberfläche visualisiert und gefiltert dargestellt werden.

## Kernlogik (Scripting)

- Automatischer Download der Aktions-PDFs
- OCR-Verarbeitung und Parsing der Inhalte
- Extraktion und Validierung der Angebotsdaten
- Speichern der Daten (Datei oder Datenbank)
- Zeitgesteuerte Ausführung via Cronjob
- Optional: Webhook zur Anbindung weiterer Systeme (z. B. Web-Frontend)

## Programmiersprachen und Tools

- Python (inkl. OCR-Bibliotheken)
- HTML, CSS, JavaScript für ein simples MVP GUI / Webfrontend
- ChatGPT zur Unterstützung bei Entwicklung/Parsing-Logik
- Optional: n8n (z. B. für Automatisierung, Monitoring, Logging)

## Größte Herausforderung

Lebensmittelketten stellen ihre Angebote in der Regel nur als PDF zum Download bereit, um automatisiertes Auslesen zu erschweren. Zusätzlich sind die PDFs grafisch stark unterschiedlich gestaltet (Farben, Layout, Schriftgrößen, Positionen), was konventionelles Scraping erheblich erschwert.

Unser Ansatz kombiniert OCR, reguläre Auswertungslogik und eine KI-gestützte Plausibilitätsprüfung, um trotz dieser Variation verlässliche Angebotsdaten zu extrahieren, zu prüfen und erst danach zu speichern.

## Team

- Thomas Feyerl
- Markus Rossmann
