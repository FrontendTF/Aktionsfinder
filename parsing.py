from google import genai
import os
from dotenv import load_dotenv

# Variablen/token aus .env laden
load_dotenv()

client = genai.Client()

try:
    # Flash (stabiler in der Free Version)
    response = client.models.generate_content(
        model="models/gemini-flash-latest", 
        contents="Explain how AI works in a few words",
    )
    
    print(response.text)

except Exception as e:
    print(f"Ein Fehler ist aufgetreten: {e}")
    # Listet alle verfügbaren Modelle auf
    for model in client.models.list():
        print(f"Verfügbares Modell: {model.name}")