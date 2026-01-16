# Code-Details – KI-Unterstützung

In diesem Projekt wurde KI (ChatGPT, Geminin) als Unterstützung beim Entwurf/Brainstorming, bei Formulierungen und bei einzelnen Implementierungsdetails verwendet. Auf Youtube oder ähnlichem findet man zum Parsen von komplexen Dateien so gut wie gar nichts. Architekturentscheidungen, Ablauf, Integration und Testing entschied das Team.

## Ohne oder nur minimale KI-Unterstützung (hauptsächlich selbst umgesetzt)

- **`pipeline.py`** – Orchestrierung der Schritte (Subprocess-Runner)
- **`main.py` / Scraping** – Download/Scraping der Prospekte (Requests/BS4, Playwright)
- **`clean-fields.py`** – Feldbereinigung und Normalisierung (Conditions/Preise)
- **`token_stats.py`** – Token-Tracking / Logging der Gemini-Nutzung Einbindung in parsing vor der response
- **`fix_discounts.py`** – Rabattbetrag-Logik (`-0,33` etc.) und Preis-Fix
- **`fix_status_duplicates.py`** – Statusberechnung + Entfernen exakter Duplikate

## Mit starker KI-Unterstützung (Konzept, Heuristiken, Implementierungs-Iterationen)

- **`parsing.py`** – Kernlogik: PDF-Rendering, Gemini-Aufrufe, Pydantic-Schema, Backoff
- **`postprocessing.py`** – Normalisierung und heuristische Ableitung von Gültigkeiten/Datumsfeldern
- **`validity_utils.py`** – Validity-Parsing (Wochentage, Datumsranges, Range-Kompression)

## Art der KI-Unterstützung (kurz)

- Vorschläge für **Architektur/Workflow** (Pipeline-Aufteilung, Zwischenartefakte)
- Erstellung und Anpassung von **Prompts** und **Schemas** (Pydantic `response_schema`) Sehr Zeitintensiv
- Hilfe bei (Gültigkeiten, Preisformate, Rabatt-Interpretation) wie zB MO,MI-FR
- Refactoring-Vorschläge zur **Lesbarkeit/Robustheit** (Retry/Backoff, Parsing-Fallbacks)

## Was die KI nicht übernommen hat

- Keine automatische Ausführung oder reale Datentests auf dem System
- Keine eigenständige Entscheidung über Projektumfang oder finale Anforderungen
- Debugging/Integration in die lokale Umgebung und finale Abgabe erfolgte durch das Team

### Ehrliche Meinung/ Fazit

KI hat vor allem beim schnellen Erstellen von Prompts/Schemas und beim Durchspielen von Heuristiken geholfen. Die Modell-Ausgaben waren jedoch oft inkonsistent oder falsch, daher waren strikte Validierung (Pydantic) und mehrere Postprocessing-Fixes nötig, damit am Ende überhaupt stabile und brauchbare Daten herauskommen.
Ohne KI-Unterstützung wäre das Projekt in der verfügbaren Zeit praktisch nicht umsetzbar gewesen (sowohl vom Aufwand als auch von der technischen Komplexität).
