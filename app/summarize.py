"""Samenvatten met Claude (via Claude Code), GPT, of een lokaal model via Ollama."""

import json
import subprocess
import urllib.error
import urllib.request

from . import claude_auth, gpt, jobs, store
from .config import OLLAMA_URL

# Lokale modellen om samen te vatten, met de grootte zoals ollama.com die opgeeft (december 2026).
# "geheugen" is wat de Mac minstens nodig heeft: het model plus ruimte voor een lang transcript.
OLLAMA_CATALOGUS = [
    {"model": "gemma4:12b", "naam": "Gemma 4 12B", "maker": "Google", "grootte": "7,7 GB", "geheugen": 16,
     "uitleg": "Aanrader voor 16 GB: groot genoeg voor een goede samenvatting, en het past."},
    {"model": "qwen3.5:9b", "naam": "Qwen 3.5 9B", "maker": "Alibaba", "grootte": "6,6 GB", "geheugen": 16,
     "uitleg": "Alternatief van vergelijkbare grootte; handig om naast Gemma te vergelijken."},
    {"model": "gemma4:e4b", "naam": "Gemma 4 E4B", "maker": "Google", "grootte": "6,6 GB", "geheugen": 8,
     "uitleg": "Kleiner en sneller, voor kortere gesprekken."},
    {"model": "qwen3.5:4b", "naam": "Qwen 3.5 4B", "maker": "Alibaba", "grootte": "3,3 GB", "geheugen": 8,
     "uitleg": "Om snel te proberen; mist eerder details."},
    {"model": "gpt-oss:20b", "naam": "gpt-oss 20B", "maker": "OpenAI", "grootte": "14 GB", "geheugen": 32,
     "uitleg": "Open model van OpenAI dat lokaal draait."},
    {"model": "gemma4:26b", "naam": "Gemma 4 26B", "maker": "Google", "grootte": "16 GB", "geheugen": 32,
     "uitleg": "De grotere Gemma: beter, maar zwaarder."},
    {"model": "qwen3.8:27b", "naam": "Qwen 3.8 27B", "maker": "Alibaba", "grootte": "18 GB", "geheugen": 32,
     "uitleg": "Het nieuwste grote Qwen-model."},
]


def geheugen_gb() -> int:
    try:
        out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout
        return round(int(out) / 1024**3)
    except (ValueError, OSError):
        return 0


def ollama_catalogus(geinstalleerd: list[str] | None) -> list[dict]:
    geheugen = geheugen_gb()
    namen = set(geinstalleerd or [])
    return [
        {**m, "past": geheugen >= m["geheugen"], "geinstalleerd": m["model"] in namen}
        for m in OLLAMA_CATALOGUS
    ]


def ollama_modellen() -> list[str] | None:
    """Namen van de lokaal geïnstalleerde Ollama-modellen, of None als Ollama niet draait."""
    try:
        with urllib.request.urlopen(OLLAMA_URL + "/api/tags", timeout=3) as resp:
            return sorted(m["name"] for m in json.load(resp).get("models", []))
    except (urllib.error.URLError, OSError, ValueError):
        return None


def system_prompt(instructie: str, woordenlijst: str) -> str:
    system = instructie.strip()
    if woordenlijst.strip():
        system += "\n\nNamen en vaktermen die in het gesprek kunnen voorkomen: " + woordenlijst.strip()
    return system


def _ollama(job: dict, model: str, system: str, transcript: str) -> str:
    # Ollama kapt invoer stilletjes af bij een te klein contextvenster; daarom zetten we het ruim.
    nodig = (len(transcript) + len(system)) // 3 + 4000
    num_ctx = 8192
    while num_ctx < nodig and num_ctx < 131072:
        num_ctx *= 2
    body = {
        "model": model,
        "stream": True,
        # Niet eerst laten "nadenken": voor samenvatten levert dat weinig op en het kost minuten.
        "think": False,
        "options": {"num_ctx": num_ctx},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": transcript}],
    }
    job["melding"] = "Wacht op een andere taak…"
    with jobs.heavy:
        try:
            text = _ollama_stream(job, model, body)
        except _GeenDenkOptie:
            del body["think"]  # model kent de optie niet; dan zonder
            text = _ollama_stream(job, model, body)
    # Sommige lokale modellen schrijven toch hun redenering tussen <think>-tags.
    if "</think>" in text:
        text = text.split("</think>", 1)[1]
    return text.strip()


class _GeenDenkOptie(Exception):
    pass


def _ollama_stream(job: dict, model: str, body: dict) -> str:
    request = urllib.request.Request(OLLAMA_URL + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    parts: list[str] = []
    job["melding"] = "Transcript inlezen… (lokaal kan dat een paar minuten duren)"
    try:
        with urllib.request.urlopen(request, timeout=3600) as resp:
            for line in resp:
                data = json.loads(line)
                if data.get("error"):
                    if "think" in data["error"] and "think" in body:
                        raise _GeenDenkOptie
                    raise RuntimeError("Ollama: " + data["error"])
                message = data.get("message", {})
                if message.get("thinking") and not parts:
                    job["melding"] = f"{model} denkt na…"
                if message.get("content"):
                    parts.append(message["content"])
                    job["melding"] = f"{model} schrijft… {sum(map(len, parts))} tekens"
    except urllib.error.HTTPError as exc:
        fout = exc.read().decode(errors="replace")
        if "think" in fout and "think" in body:
            raise _GeenDenkOptie from None
        raise RuntimeError(f"Ollama gaf een fout ({exc.code}): {fout[:300]}") from None
    except urllib.error.URLError:
        raise RuntimeError("Ollama draait niet. Start de Ollama-app.") from None
    return "".join(parts)


def summarize(job: dict, opname_id: str, aanbieder: str, model: str, instructie: str, woordenlijst: str) -> None:
    transcript = store.read_text(opname_id, store.TRANSCRIPT)
    if not transcript or not transcript.strip():
        raise ValueError("Er is nog geen transcript om samen te vatten.")
    system = system_prompt(instructie, woordenlijst)
    if aanbieder == "claude":
        text = claude_auth.samenvat(job, model, system, transcript)
    elif aanbieder == "ollama":
        text = _ollama(job, model, system, transcript)
    elif aanbieder == "gpt":
        text = gpt.samenvat(job, model, system, transcript)
    else:
        raise ValueError(f"Onbekende aanbieder: {aanbieder}")
    store.write_text(opname_id, store.SAMENVATTING, text + "\n")
    store.update(opname_id, samenvatting={
        "aanbieder": aanbieder, "model": model, "gemaakt": store.now(), "prompt": system,
    })
    job["melding"] = "Klaar"


def ollama_pull(job: dict, model: str) -> None:
    body = json.dumps({"model": model, "stream": True}).encode()
    request = urllib.request.Request(OLLAMA_URL + "/api/pull", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=3600) as resp:
            for line in resp:
                data = json.loads(line)
                if data.get("error"):
                    raise RuntimeError("Ollama: " + data["error"])
                job["melding"] = data.get("status", "")
                if data.get("total"):
                    job["voortgang"] = round(data.get("completed", 0) * 100 / data["total"])
    except urllib.error.URLError:
        raise RuntimeError("Ollama draait niet. Start de Ollama-app.") from None
