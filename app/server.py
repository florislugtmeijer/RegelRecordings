"""Lokale webserver: serveert de interface en een kleine JSON-API."""

import json
import mimetypes
import os
import re
import shutil
import signal
import subprocess
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import claude_auth, config, gpt, jobs, store, summarize, transcribe

STATIC = Path(__file__).resolve().parent.parent / "static"
HOST = "127.0.0.1"
PORT = int(os.environ.get("OPNAME_PORT", "8765"))
MAX_UPLOAD = 4 * 1024**3
AUDIO_TYPES = {".m4a": "audio/mp4", ".mp4": "audio/mp4", ".webm": "audio/webm", ".wav": "audio/wav", ".mp3": "audio/mpeg", ".aac": "audio/aac", ".ogg": "audio/ogg", ".flac": "audio/flac"}
TEKSTBESTANDEN = {"transcript.txt", "transcript.srt", "samenvatting.txt"}


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def start_transcription(opname_id: str, **overrides) -> dict:
    settings = config.load_settings()
    model = overrides.get("model") or settings["whisper_model"]
    taal = overrides.get("taal") or settings["taal"]
    woordenlijst = overrides.get("woordenlijst", settings["woordenlijst"])
    tegen_herhalen = overrides.get("tegen_herhalen", settings["tegen_herhalen"])
    if jobs.active_for(opname_id, "transcriberen"):
        raise ApiError(409, "Deze opname wordt al getranscribeerd.")
    titel = store.load(opname_id)["titel"]
    return jobs.start(
        "transcriberen", f"Transcriberen: {titel}",
        lambda job: transcribe.transcribe(job, opname_id, model, taal, woordenlijst, tegen_herhalen),
        opname_id,
    )


class Handler(BaseHTTPRequestHandler):
    server_version = "RegelRecordings"

    # ---------- hulpfuncties ----------
    def log_request(self, code="-", size="-"):  # stillere log: alleen fouten
        if str(getattr(code, "value", code)).startswith(("4", "5")):
            super().log_request(code, size)

    def _send(self, status: int, body: bytes, content_type: str, extra: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data, status: int = 200):
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_UPLOAD:
            raise ApiError(413, "Bestand is te groot.")
        chunks, remaining = [], length
        while remaining:
            chunk = self.rfile.read(min(remaining, 1 << 20))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def _json_body(self) -> dict:
        try:
            return json.loads(self._body() or b"{}")
        except json.JSONDecodeError:
            raise ApiError(400, "Ongeldige JSON.") from None

    def _check_origin(self):
        host = self.headers.get("Host", "")
        if host not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            raise ApiError(403, "Alleen bereikbaar via localhost.")
        if self.command not in ("GET", "HEAD") and self.headers.get("X-Opname") != "1":
            raise ApiError(403, "Verzoek zonder X-Opname-header geweigerd.")

    def _route(self):
        try:
            self._check_origin()
            parsed = urllib.parse.urlparse(self.path)
            query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
            parts = [urllib.parse.unquote(p) for p in parsed.path.strip("/").split("/") if p]
            if not parts or parts[0] != "api":
                return self._static(parsed.path)
            return self._api(parts[1:], query)
        except (BrokenPipeError, ConnectionResetError):
            pass  # de browser brak de verbinding af, bijvoorbeeld bij het doorspoelen van audio
        except store.NotFound:
            self._json({"fout": "Opname niet gevonden."}, 404)
        except ApiError as exc:
            self._json({"fout": str(exc)}, exc.status)
        except Exception as exc:  # noqa: BLE001
            self.log_error("Fout: %r", exc)
            self._json({"fout": f"Interne fout: {exc}"}, 500)

    do_GET = do_HEAD = do_POST = do_PATCH = do_DELETE = lambda self: self._route()

    # ---------- statische bestanden ----------
    def _static(self, path: str):
        name = "index.html" if path in ("", "/") else path.lstrip("/")
        target = (STATIC / name).resolve()
        if STATIC not in target.parents or not target.is_file():
            raise ApiError(404, "Niet gevonden.")
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)

    def _audio(self, opname_id: str):
        meta = store.load(opname_id)
        if not meta.get("audio"):
            raise ApiError(404, "Geen audio.")
        path = store.folder(opname_id) / meta["audio"]
        size = path.stat().st_size
        ctype = AUDIO_TYPES.get(path.suffix, "application/octet-stream")
        start, end = 0, size - 1
        status = 200
        if m := re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "")):
            if m.group(1):
                start = int(m.group(1))
                # open einde: stuur hooguit 8 MB, de browser vraagt zelf het vervolg
                end = int(m.group(2)) if m.group(2) else min(size - 1, start + 8 * 1024**2)
            elif m.group(2):
                start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as f:
            f.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = f.read(min(remaining, 1 << 20))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def _bestand(self, opname_id: str, naam: str) -> tuple[Path, dict]:
        for item in store.bestanden(store.load(opname_id)):
            if item["bestand"] == naam:
                return store.folder(opname_id) / naam, item
        raise ApiError(404, "Bestand bestaat niet.")

    def _download(self, opname_id: str, naam: str):
        path, item = self._bestand(opname_id, naam)
        ctype = "text/plain; charset=utf-8" if naam in TEKSTBESTANDEN else AUDIO_TYPES.get(path.suffix, "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(path.stat().st_size))
        self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(item["naam"]))
        self.end_headers()
        with open(path, "rb") as f:
            shutil.copyfileobj(f, self.wfile, 1 << 20)

    def _bewaar_in(self, opname_id: str, namen: list[str]) -> dict:
        """Laat met het macOS-venster een map kiezen en kopieer de bestanden daarheen."""
        items = [self._bestand(opname_id, n) for n in namen]
        if not items:
            raise ApiError(400, "Geen bestanden gekozen.")
        keuze = subprocess.run(
            ["osascript", "-e", "activate", "-e", 'POSIX path of (choose folder with prompt "Bewaar de bestanden in:")'],
            capture_output=True, text=True,
        )
        if keuze.returncode != 0:
            return {"geannuleerd": True}
        doelmap = Path(keuze.stdout.strip())
        gekopieerd = []
        for path, item in items:
            doel = doelmap / item["naam"]
            teller = 2
            while doel.exists():
                doel = doelmap / f"{Path(item['naam']).stem} ({teller}){Path(item['naam']).suffix}"
                teller += 1
            shutil.copy2(path, doel)
            gekopieerd.append(str(doel))
        subprocess.run(["open", "-R", gekopieerd[0]], check=False)  # toon in de Finder
        return {"map": str(doelmap), "bestanden": gekopieerd}

    # ---------- API ----------
    def _api(self, parts: list[str], query: dict):
        method = self.command

        if parts == ["status"] and method == "GET":
            ollama = summarize.ollama_modellen()
            return self._json({
                "instellingen": config.load_settings(),
                "whisper_modellen": transcribe.models(),
                "claude_modellen": claude_auth.MODELLEN,
                "claude": claude_auth.status(),
                "gpt": gpt.status(),
                "whisper_cli": Path(config.WHISPER_BIN).exists() and Path(config.FFMPEG_BIN).exists(),
                "ollama_modellen": ollama,
                "ollama_catalogus": summarize.ollama_catalogus(ollama),
                "geheugen": summarize.geheugen_gb(),
                "labels": store.all_labels(),
                "datamap": str(config.DATA_DIR),
            })

        if parts == ["taken"] and method == "GET":
            return self._json(jobs.listing())

        if parts == ["instellingen"] and method == "POST":
            return self._json(config.save_settings(self._json_body()))

        if parts == ["claude", "inloggen"] and method == "POST":
            if any(j["soort"] == "inloggen" and j["status"] in ("wacht", "bezig") for j in jobs.listing()):
                raise ApiError(409, "Er loopt al een inlogpoging. Kijk in je browser.")
            return self._json(jobs.start("inloggen", "Inloggen bij Claude", claude_auth.login), 202)

        if parts == ["gpt", "koppelen"] and method == "POST":
            try:
                return self._json(gpt.koppel(self._json_body().get("sleutel", "")))
            except RuntimeError as exc:
                raise ApiError(400, str(exc)) from None

        if parts == ["gpt", "ontkoppelen"] and method == "POST":
            return self._json(gpt.ontkoppel())

        if parts == ["modellen", "whisper"] and method == "POST":
            bestand = self._json_body().get("bestand", "")
            job = jobs.start("download", f"Downloaden: {bestand}", lambda j: transcribe.download(j, bestand))
            return self._json(job, 202)

        if parts == ["modellen", "ollama"] and method == "POST":
            model = self._json_body().get("model", "").strip()
            if not re.match(r"^[\w.:/-]+$", model):
                raise ApiError(400, "Ongeldige modelnaam.")
            job = jobs.start("download", f"Ollama ophalen: {model}", lambda j: summarize.ollama_pull(j, model))
            return self._json(job, 202)

        if parts == ["opnames"] and method == "GET":
            return self._json(store.list_all(query.get("zoek", ""), query.get("label", "")))

        if parts == ["opnames"] and method == "POST":
            ext = query.get("ext", "").lower()
            data = self._body()
            if not data:
                raise ApiError(400, "Lege opname.")
            meta = store.create(query.get("titel", ""), audio_bytes=data, extensie=ext)
            settings = config.load_settings()
            if settings["auto_transcriberen"] and (config.MODELS_DIR / settings["whisper_model"]).exists():
                start_transcription(meta["id"])
            return self._json(meta, 201)

        if parts == ["opnames", "tekst"] and method == "POST":
            body = self._json_body()
            if not body.get("tekst", "").strip():
                raise ApiError(400, "Lege tekst.")
            return self._json(store.create(body.get("titel", ""), transcript=body["tekst"]), 201)

        if len(parts) >= 2 and parts[0] == "opnames":
            opname_id = parts[1]
            rest = parts[2:]
            if not rest and method == "GET":
                return self._json(store.detail(opname_id))
            if not rest and method == "PATCH":
                body = self._json_body()
                changes = {k: body[k] for k in ("titel", "labels") if k in body}
                for veld, bestand, sleutel in (("transcript_tekst", store.TRANSCRIPT, "transcript"),
                                               ("samenvatting_tekst", store.SAMENVATTING, "samenvatting")):
                    if veld not in body:
                        continue
                    store.write_text(opname_id, bestand, body[veld])
                    if body.get("geimporteerd"):
                        changes[sleutel] = {"bron": "geïmporteerd", "gemaakt": store.now()}
                    else:
                        changes[sleutel] = {**(store.load(opname_id).get(sleutel) or {}), "bewerkt": store.now()}
                if changes:
                    store.update(opname_id, **changes)
                return self._json(store.detail(opname_id))
            if not rest and method == "DELETE":
                store.trash(opname_id)
                return self._json({"ok": True})
            if rest == ["audio"] and method in ("GET", "HEAD"):
                return self._audio(opname_id)
            if len(rest) == 2 and rest[0] == "bestand" and method == "GET":
                return self._download(opname_id, rest[1])
            if rest == ["bewaar-in"] and method == "POST":
                return self._json(self._bewaar_in(opname_id, self._json_body().get("bestanden") or []))
            if rest == ["map"] and method == "POST":
                subprocess.run(["open", str(store.folder(opname_id))], check=False)
                return self._json({"ok": True})
            if len(rest) == 2 and rest[0] == "openen" and rest[1] in TEKSTBESTANDEN and method == "POST":
                path = store.folder(opname_id) / rest[1]
                if not path.exists():
                    raise ApiError(404, "Bestand bestaat niet.")
                subprocess.run(["open", "-t", str(path)], check=False)  # -t: in de standaard teksteditor
                return self._json({"ok": True})
            if rest == ["transcriberen"] and method == "POST":
                body = self._json_body()
                return self._json(start_transcription(opname_id, **body), 202)
            if rest == ["samenvatten"] and method == "POST":
                body = self._json_body()
                settings = config.load_settings()
                aanbieder = body.get("aanbieder") or settings["samenvat_aanbieder"]
                model = body.get("model") or settings["samenvat_model"]
                instructie = body.get("instructie") or settings["samenvat_instructie"]
                if jobs.active_for(opname_id, "samenvatten"):
                    raise ApiError(409, "Er loopt al een samenvatting voor deze opname.")
                titel = store.load(opname_id)["titel"]
                job = jobs.start(
                    "samenvatten", f"Samenvatten ({model}): {titel}",
                    lambda j: summarize.summarize(j, opname_id, aanbieder, model, instructie, settings["woordenlijst"]),
                    opname_id,
                )
                return self._json(job, 202)

        raise ApiError(404, "Onbekende route.")


def _opruimen_bij_start() -> None:
    """Haal resten weg van een eerdere sessie die onverwacht stopte, en zet oude .webm-opnames om."""
    store.zet_webm_om()
    for leftover in config.DATA_DIR.glob(f"*/{transcribe.TEMP_WAV}"):
        leftover.unlink(missing_ok=True)
    if config.MODELS_DIR.exists():
        for part in config.MODELS_DIR.glob("*.part"):
            part.unlink(missing_ok=True)


def _stop(*_):
    raise KeyboardInterrupt


def main():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    _opruimen_bij_start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    signal.signal(signal.SIGTERM, _stop)
    url = f"http://localhost:{PORT}"
    print(f"RegelRecordings draait op {url}  (opnames in {config.DATA_DIR})  Stoppen: Ctrl+C", flush=True)
    if os.environ.get("OPNAME_GEEN_BROWSER") != "1":
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        jobs.shutdown()
        server.server_close()
        print("Gestopt.", flush=True)
