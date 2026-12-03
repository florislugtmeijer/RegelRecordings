"""Achtergrondtaken (transcriberen, samenvatten, modellen downloaden) met voortgang."""

import threading
import time
import traceback
import uuid

_jobs: dict[str, dict] = {}
_lock = threading.Lock()
# Zware taken (whisper, lokale taalmodellen) één tegelijk, zodat de Mac niet vastloopt.
heavy = threading.Lock()
# Lopende subprocessen, zodat ze stoppen als de server stopt.
_processes: set = set()


def track(proc) -> None:
    _processes.add(proc)


def untrack(proc) -> None:
    _processes.discard(proc)


def shutdown() -> None:
    for proc in list(_processes):
        if proc.poll() is None:
            proc.terminate()


def start(soort: str, omschrijving: str, fn, opname_id: str | None = None) -> dict:
    job = {
        "id": uuid.uuid4().hex[:8],
        "soort": soort,
        "omschrijving": omschrijving,
        "opname": opname_id,
        "status": "wacht",
        "voortgang": None,
        "melding": "",
        "fout": None,
        "gestart": time.time(),
        "klaar": None,
    }
    with _lock:
        _jobs[job["id"]] = job

    def run():
        job["status"] = "bezig"
        try:
            fn(job)
            job["status"] = "klaar"
        except Exception as exc:  # noqa: BLE001 - elke fout moet in de interface zichtbaar worden
            job["status"] = "mislukt"
            job["fout"] = str(exc) or exc.__class__.__name__
            traceback.print_exc()
        finally:
            job["klaar"] = time.time()

    threading.Thread(target=run, daemon=True).start()
    return job


def active_for(opname_id: str, soort: str) -> bool:
    return any(j["opname"] == opname_id and j["soort"] == soort and j["status"] in ("wacht", "bezig") for j in _jobs.values())


def listing() -> list[dict]:
    cutoff = time.time() - 600
    with _lock:
        for job_id in [k for k, j in _jobs.items() if j["klaar"] and j["klaar"] < cutoff]:
            del _jobs[job_id]
        return sorted(_jobs.values(), key=lambda j: j["gestart"], reverse=True)
