"""Paden, standaardinstellingen en het lezen en schrijven van instellingen."""

import json
import os
import shutil
from pathlib import Path

DATA_DIR = Path(os.environ.get("OPNAME_DATA", "~/Opnames")).expanduser()
MODELS_DIR = Path(os.environ.get("WHISPER_MODELS", "~/.whisper-models")).expanduser()
SETTINGS_FILE = Path("~/.config/regelrecordings/instellingen.json").expanduser()

_ollama = os.environ.get("OLLAMA_HOST", "127.0.0.1:11434")
OLLAMA_URL = _ollama if _ollama.startswith("http") else f"http://{_ollama}"


def _bin(name: str) -> str:
    return shutil.which(name) or f"/opt/homebrew/bin/{name}"


WHISPER_BIN = _bin("whisper-cli")
FFMPEG_BIN = _bin("ffmpeg")
FFPROBE_BIN = _bin("ffprobe")


DEFAULT_INSTRUCTIE = """Vat dit gesprek samen in het Nederlands, als platte tekst zonder opmaaktekens.

Opbouw:
1. Aanleiding: waarom dit gesprek plaatsvond.
2. Besproken: de onderwerpen, met per onderwerp de standpunten en open punten.
3. Afspraken en acties: wie doet wat.

Gebruik alleen wat in het transcript staat. Het transcript is automatisch gemaakt en bevat fouten: herstel duidelijke verhaspelingen van namen en vaktermen, en zet [?] bij wat onzeker blijft. Schrijf kort en zakelijk."""

DEFAULT_SETTINGS = {
    "taal": "nl",
    "whisper_model": "ggml-large-v3-turbo.bin",
    "woordenlijst": "",
    "tegen_herhalen": False,
    "auto_transcriberen": True,
    "samenvat_aanbieder": "claude",
    "samenvat_model": "opus",
    "samenvat_instructie": DEFAULT_INSTRUCTIE,
    "welkom_gezien": False,
}


def load_settings() -> dict:
    settings = dict(DEFAULT_SETTINGS)
    if SETTINGS_FILE.exists():
        try:
            settings.update(json.loads(SETTINGS_FILE.read_text()))
        except json.JSONDecodeError:
            pass
    # Van vóór de koppeling via Claude Code: "claude-opus-5-5" wordt "opus".
    if settings["samenvat_aanbieder"] == "claude" and settings["samenvat_model"].startswith("claude-"):
        settings["samenvat_model"] = next((m for m in ("opus", "sonnet", "haiku") if m in settings["samenvat_model"]), "opus")
    return settings


def save_settings(changes: dict) -> dict:
    settings = load_settings()
    settings.update({k: v for k, v in changes.items() if k in DEFAULT_SETTINGS})
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(settings, indent=2, ensure_ascii=False))
    return settings
