"""Samenvatten met GPT via de OpenAI-API.

OpenAI kent geen inloggen voor eigen apps; koppelen gaat met een API-sleutel. Die bewaren we in de
macOS-sleutelhanger, niet in een bestand. OPENAI_API_KEY in de omgeving gaat voor.
"""

import json
import os
import subprocess
import time
import urllib.error
import urllib.request

API = "https://api.openai.com/v1"
SERVICE = "RegelRecordings"
ACCOUNT = "openai"
# Modellen die geen tekst-chat doen, laten we uit de keuzelijst.
_NIET_CHAT = ("audio", "realtime", "tts", "transcribe", "image", "embedding", "search", "moderation", "instruct", "codex")
_cache: dict = {"tijd": 0.0, "modellen": None}


def _sleutel_uit_sleutelhanger() -> str | None:
    res = subprocess.run(["security", "find-generic-password", "-s", SERVICE, "-a", ACCOUNT, "-w"],
                         capture_output=True, text=True)
    if res.returncode != 0:
        return None
    return res.stdout.strip() or None


def sleutel() -> tuple[str | None, str | None]:
    if os.environ.get("OPENAI_API_KEY"):
        return os.environ["OPENAI_API_KEY"], "omgeving"
    key = _sleutel_uit_sleutelhanger()
    return (key, "sleutelhanger") if key else (None, None)


def _verzoek(pad: str, key: str, body: dict | None = None, timeout: int = 20):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + pad, data=data, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json",
    })
    return urllib.request.urlopen(req, timeout=timeout)


def _fout(exc: urllib.error.HTTPError) -> RuntimeError:
    try:
        bericht = json.loads(exc.read()).get("error", {}).get("message", "")
    except (ValueError, AttributeError):
        bericht = ""
    if exc.code == 401:
        return RuntimeError("OpenAI accepteert deze sleutel niet. Controleer hem op platform.openai.com.")
    if exc.code == 429:
        return RuntimeError("OpenAI: limiet of tegoed bereikt. " + bericht)
    return RuntimeError(f"OpenAI gaf een fout ({exc.code}): {bericht}")


def modellen_met(key: str) -> list[str]:
    try:
        with _verzoek("/models", key) as resp:
            ids = [m["id"] for m in json.load(resp).get("data", [])]
    except urllib.error.HTTPError as exc:
        raise _fout(exc) from None
    except urllib.error.URLError:
        raise RuntimeError("Geen verbinding met OpenAI. Ben je online?") from None
    chat = [i for i in ids if i.startswith(("gpt-", "o")) and not any(w in i for w in _NIET_CHAT)]
    return sorted(chat, reverse=True)


def modellen() -> list[str] | None:
    """Beschikbare GPT-modellen, tien minuten bewaard. None als GPT niet gekoppeld is of niet bereikbaar."""
    key, _ = sleutel()
    if not key:
        return None
    if _cache["modellen"] is None or time.time() - _cache["tijd"] > 600:
        try:
            _cache["modellen"] = modellen_met(key)
        except RuntimeError:
            return None
        _cache["tijd"] = time.time()
    return _cache["modellen"]


def status() -> dict:
    key, via = sleutel()
    return {"gekoppeld": bool(key), "via": via, "modellen": modellen() if key else None}


def koppel(key: str) -> dict:
    key = key.strip()
    if not key:
        raise RuntimeError("Vul een API-sleutel in.")
    gevonden = modellen_met(key)  # controleert meteen of de sleutel werkt
    res = subprocess.run(["security", "add-generic-password", "-U", "-s", SERVICE, "-a", ACCOUNT,
                          "-l", "RegelRecordings OpenAI", "-w", key], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError("Bewaren in de sleutelhanger mislukte: " + res.stderr.strip())
    _cache.update(tijd=time.time(), modellen=gevonden)
    return status()


def ontkoppel() -> dict:
    subprocess.run(["security", "delete-generic-password", "-s", SERVICE, "-a", ACCOUNT], capture_output=True)
    _cache.update(tijd=0.0, modellen=None)
    return status()


def samenvat(job: dict, model: str, system: str, transcript: str) -> str:
    key, _ = sleutel()
    if not key:
        raise RuntimeError("GPT is niet gekoppeld. Koppel het via Instellingen, of kies een ander model.")
    body = {
        "model": model,
        "stream": True,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": transcript}],
    }
    parts: list[str] = []
    try:
        with _verzoek("/chat/completions", key, body, timeout=600) as resp:
            for raw in resp:
                line = raw.decode().strip()
                if not line.startswith("data:") or line == "data: [DONE]":
                    continue
                choice = (json.loads(line[5:]).get("choices") or [{}])[0]
                parts.append(choice.get("delta", {}).get("content") or "")
                job["melding"] = f"{model} schrijft… {sum(map(len, parts))} tekens"
    except urllib.error.HTTPError as exc:
        raise _fout(exc) from None
    except urllib.error.URLError:
        raise RuntimeError("Geen verbinding met OpenAI. Ben je online?") from None
    return "".join(parts).strip()
