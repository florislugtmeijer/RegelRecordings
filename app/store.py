"""Opslag van opnames: één map per opname met audio, transcript, samenvatting en meta.json."""

import json
import re
import secrets
import shutil
import subprocess
import threading
from datetime import datetime
from pathlib import Path

from .config import DATA_DIR, FFMPEG_BIN, FFPROBE_BIN

ID_RE = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{4}$")
TRANSCRIPT = "transcript.txt"
SRT = "transcript.srt"
SAMENVATTING = "samenvatting.txt"
_lock = threading.Lock()


class NotFound(Exception):
    pass


def _dir(opname_id: str) -> Path:
    if not ID_RE.match(opname_id or ""):
        raise NotFound(opname_id)
    path = DATA_DIR / opname_id
    if not (path / "meta.json").exists():
        raise NotFound(opname_id)
    return path


def folder(opname_id: str) -> Path:
    return _dir(opname_id)


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def clean_labels(labels) -> list[str]:
    seen, result = set(), []
    for label in labels or []:
        label = str(label).strip()
        if label and label.lower() not in seen:
            seen.add(label.lower())
            result.append(label)
    return result


def create(titel: str, audio_bytes: bytes | None = None, extensie: str = "", transcript: str | None = None) -> dict:
    opname_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)
    path = DATA_DIR / opname_id
    path.mkdir(parents=True)
    meta = {
        "id": opname_id,
        "titel": titel.strip() or "Opname " + datetime.now().strftime("%d-%m-%Y %H:%M"),
        "gemaakt": now(),
        "labels": [],
        "audio": None,
        "duur": None,
        "transcript": None,
        "samenvatting": None,
    }
    if audio_bytes is not None:
        name = "audio" + (extensie if re.match(r"^\.[a-z0-9]{2,5}$", extensie) else ".bin")
        (path / name).write_bytes(audio_bytes)
        meta["audio"] = naar_m4a(path / name)
        meta["duur"] = probe_duration(path / meta["audio"])
    if transcript is not None:
        (path / TRANSCRIPT).write_text(transcript)
        meta["transcript"] = {"bron": "geïmporteerd", "gemaakt": now()}
    _write_meta(path, meta)
    return meta


def naar_m4a(audio: Path) -> str:
    """Zet een browseropname (.webm) om naar .m4a: speelt af in QuickTime en heeft een lengte.
    Lukt het niet, dan blijft het origineel staan."""
    if audio.suffix != ".webm":
        return audio.name
    doel = audio.with_suffix(".m4a")
    result = subprocess.run(
        [FFMPEG_BIN, "-y", "-loglevel", "error", "-i", str(audio), "-c:a", "aac", "-b:a", "96k", str(doel)],
        capture_output=True,
    )
    if result.returncode != 0 or not doel.exists():
        doel.unlink(missing_ok=True)
        return audio.name
    audio.unlink()
    return doel.name


def zet_webm_om() -> None:
    """Eenmalig voor opnames van vóór de omzetting."""
    for meta_file in DATA_DIR.glob("*/meta.json"):
        meta = json.loads(meta_file.read_text())
        if (meta.get("audio") or "").endswith(".webm"):
            nieuw = naar_m4a(meta_file.parent / meta["audio"])
            if nieuw != meta["audio"]:
                update(meta["id"], audio=nieuw, duur=probe_duration(meta_file.parent / nieuw))


def probe_duration(audio: Path) -> float | None:
    try:
        out = subprocess.run(
            [FFPROBE_BIN, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(audio)],
            capture_output=True, text=True, timeout=30,
        ).stdout.strip()
        return round(float(out), 1)
    except (ValueError, subprocess.SubprocessError, OSError):
        return None


def _write_meta(path: Path, meta: dict) -> None:
    tmp = path / "meta.json.tmp"
    tmp.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    tmp.replace(path / "meta.json")


def load(opname_id: str) -> dict:
    return json.loads((_dir(opname_id) / "meta.json").read_text())


def update(opname_id: str, **changes) -> dict:
    with _lock:
        meta = load(opname_id)
        meta.update(changes)
        if "labels" in changes:
            meta["labels"] = clean_labels(meta["labels"])
        _write_meta(_dir(opname_id), meta)
        return meta


def read_text(opname_id: str, name: str) -> str | None:
    path = _dir(opname_id) / name
    return path.read_text() if path.exists() else None


def write_text(opname_id: str, name: str, text: str) -> None:
    (_dir(opname_id) / name).write_text(text)


def bestanden(meta: dict) -> list[dict]:
    """De bestanden van een opname, met een leesbare naam voor buiten de tool."""
    path = DATA_DIR / meta["id"]
    titel = re.sub(r'[/:\\"<>|?*]', "-", meta["titel"]).strip() or meta["id"]
    kandidaten = []
    if meta.get("audio"):
        kandidaten.append(("audio", meta["audio"], titel + Path(meta["audio"]).suffix))
    kandidaten += [
        ("transcript", TRANSCRIPT, f"{titel} - transcript.txt"),
        ("ondertitels", SRT, f"{titel} - transcript.srt"),
        ("samenvatting", SAMENVATTING, f"{titel} - samenvatting.txt"),
    ]
    return [
        {"soort": soort, "bestand": bestand, "naam": naam, "grootte": (path / bestand).stat().st_size}
        for soort, bestand, naam in kandidaten
        if (path / bestand).exists()
    ]


def detail(opname_id: str) -> dict:
    meta = load(opname_id)
    meta["transcript_tekst"] = read_text(opname_id, TRANSCRIPT)
    meta["samenvatting_tekst"] = read_text(opname_id, SAMENVATTING)
    meta["bestanden"] = bestanden(meta)
    return meta


def list_all(zoek: str = "", label: str = "") -> list[dict]:
    if not DATA_DIR.exists():
        return []
    zoek = zoek.lower().strip()
    result = []
    for meta_file in DATA_DIR.glob("*/meta.json"):
        try:
            meta = json.loads(meta_file.read_text())
        except (json.JSONDecodeError, OSError):
            continue
        if label and label.lower() not in [l.lower() for l in meta.get("labels", [])]:
            continue
        if zoek:
            haystack = " ".join([meta.get("titel", ""), " ".join(meta.get("labels", []))]).lower()
            if zoek not in haystack:
                for name in (TRANSCRIPT, SAMENVATTING):
                    f = meta_file.parent / name
                    if f.exists() and zoek in f.read_text().lower():
                        break
                else:
                    continue
        result.append(meta)
    return sorted(result, key=lambda m: m["gemaakt"], reverse=True)


def all_labels() -> list[dict]:
    counts: dict[str, int] = {}
    for meta in list_all():
        for label in meta.get("labels", []):
            counts[label] = counts.get(label, 0) + 1
    return [{"label": k, "aantal": v} for k, v in sorted(counts.items(), key=lambda kv: kv[0].lower())]


def trash(opname_id: str) -> None:
    path = _dir(opname_id)
    bin_dir = DATA_DIR / ".prullenbak"
    bin_dir.mkdir(exist_ok=True)
    shutil.move(str(path), str(bin_dir / opname_id))
