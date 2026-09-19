import os
import sys
import subprocess
import time
import urllib.request
from typing import NoReturn

def check_ollama() -> bool:
    """Prüft, ob Ollama lokal erreichbar ist."""
    try:
        req = urllib.request.urlopen("http://localhost:11434/", timeout=2)
        return req.status == 200
    except Exception:
        return False

def main():
    print("🚀 Starte Visual Agent Forge...")

    # 1. Ollama-Check (Sanity Check für den User)
    if not check_ollama():
        print("⚠️  WARNUNG: Ollama ist scheinbar nicht erreichbar unter http://localhost:11434")
        print("   Bitte stelle sicher, dass Ollama gestartet ist.\n")

    # 2. Pfad zum FastAPI-Einstiegspunkt ermitteln
    # Wir nutzen das aktuelle Python-Executable aus der isolierten uv-Umgebung
    cmd = [
        sys.executable,
        "-m", "uvicorn",
        "visual_agent_forge.frontend.main:app",  # Import-Pfad zu deiner FastAPI-App
        "--host", "::",
        "--port", "8000",
    ]

    # Optional: Reload nur aktivieren, wenn im Dev-Modus
    if os.environ.get("VAF_ENV") == "development":
        cmd.append("--reload")

    try:
        # Startet Uvicorn blockierend als Hauptprozess
        subprocess.run(cmd, check=True)
    except KeyboardInterrupt:
        print("\n👋 Visual Agent Forge beendet.")
        sys.exit(0)

if __name__ == "__main__":
    main()