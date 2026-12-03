"""Transcriberen met whisper.cpp en het beheren van whisper-modellen."""

import os
import re
import subprocess
import urllib.request

from . import jobs, store
from .config import FFMPEG_BIN, MODELS_DIR, WHISPER_BIN

CATALOGUS = [
    {"bestand": "ggml-large-v3-turbo.bin", "naam": "Large v3 turbo", "uitleg": "1,6 GB. Snel en goed; de standaard."},
    {"bestand": "ggml-large-v3.bin", "naam": "Large v3", "uitleg": "3,1 GB. Iets nauwkeuriger, een paar keer langzamer."},
    {"bestand": "ggml-medium.bin", "naam": "Medium", "uitleg": "1,5 GB. Ouder en minder goed dan turbo."},
    {"bestand": "ggml-small.bin", "naam": "Small", "uitleg": "0,5 GB. Snel, voor proberen; veel fouten."},
]
BASE_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/"
PROGRESS_RE = re.compile(r"progress\s*=\s*(\d+)%")
TEMP_WAV = "_16k.wav"


def models() -> list[dict]:
    installed = {p.name: p.stat().st_size for p in MODELS_DIR.glob("ggml-*.bin")} if MODELS_DIR.exists() else {}
    result = [{**item, "geinstalleerd": item["bestand"] in installed} for item in CATALOGUS]
    for name, size in sorted(installed.items()):
        if name not in {c["bestand"] for c in CATALOGUS}:
            result.append({"bestand": name, "naam": name, "uitleg": f"{size / 1e9:.1f} GB, zelf toegevoegd.", "geinstalleerd": True})
    return result


def download(job: dict, bestand: str) -> None:
    if bestand not in {c["bestand"] for c in CATALOGUS}:
        raise ValueError(f"Onbekend model: {bestand}")
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    target = MODELS_DIR / bestand
    part = target.with_suffix(".part")
    try:
        _fetch(job, BASE_URL + bestand, part)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    part.replace(target)


def _fetch(job: dict, url: str, part) -> None:
    with urllib.request.urlopen(url, timeout=60) as resp, open(part, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while chunk := resp.read(1 << 20):
            out.write(chunk)
            done += len(chunk)
            if total:
                job["voortgang"] = round(done * 100 / total)
            job["melding"] = f"{done / 1e9:.2f} GB"


def transcribe(job: dict, opname_id: str, model: str, taal: str, woordenlijst: str, tegen_herhalen: bool) -> None:
    meta = store.load(opname_id)
    if not meta.get("audio"):
        raise ValueError("Deze opname heeft geen audio.")
    model_path = MODELS_DIR / model
    if not model_path.exists():
        raise ValueError(f"Model {model} is niet geïnstalleerd.")
    folder = store.folder(opname_id)
    wav = folder / TEMP_WAV
    job["melding"] = "Wacht op een andere taak…"
    with jobs.heavy:
        try:
            job["melding"] = "Audio omzetten…"
            subprocess.run(
                [FFMPEG_BIN, "-y", "-loglevel", "error", "-i", str(folder / meta["audio"]),
                 "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
                check=True, capture_output=True,
            )
            cmd = [WHISPER_BIN, "-m", str(model_path), "-l", taal or "nl", "-t", str(min(8, os.cpu_count() or 4)),
                   "-pp", "-otxt", "-osrt", "-of", str(folder / "transcript")]
            # -mc 0 schakelt de woordenlijst (--prompt) uit; daarom sluiten ze elkaar uit.
            if woordenlijst.strip():
                cmd += ["--prompt", woordenlijst.strip()]
            elif tegen_herhalen:
                cmd += ["-mc", "0"]
            cmd.append(str(wav))
            job["melding"] = "Transcriberen…"
            job["voortgang"] = 0
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
            jobs.track(proc)
            tail: list[str] = []
            for line in proc.stdout:
                if m := PROGRESS_RE.search(line):
                    job["voortgang"] = int(m.group(1))
                tail = (tail + [line.strip()])[-5:]
            code = proc.wait()
            jobs.untrack(proc)
            if code != 0:
                raise RuntimeError("whisper stopte met een fout: " + " | ".join(tail))
        finally:
            wav.unlink(missing_ok=True)
    store.update(opname_id, transcript={
        "bron": "whisper", "model": model, "taal": taal,
        "woordenlijst": bool(woordenlijst.strip()), "gemaakt": store.now(),
    })
    job["voortgang"] = 100
    job["melding"] = "Klaar"
