"""Claude koppelen via Claude Code, met je Claude-abonnement (geen API-sleutel, geen betalen per token).

De tool roept de `claude`-CLI aan in print-modus. Die gebruikt de login van Claude Code; samenvattingen
tellen mee in de gebruikslimieten van je abonnement (Pro of Max).
"""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

INSTALL = "curl -fsSL https://claude.ai/install.sh | bash"
MODELLEN = [
    {"id": "opus", "naam": "Claude Opus", "uitleg": "Beste kwaliteit."},
    {"id": "sonnet", "naam": "Claude Sonnet", "uitleg": "Sneller, bijna even goed."},
    {"id": "haiku", "naam": "Claude Haiku", "uitleg": "Snelst; telt het minst mee in je limiet."},
]


def claude_bin() -> str | None:
    found = shutil.which("claude")
    if found:
        return found
    fallback = Path("~/.local/bin/claude").expanduser()
    return str(fallback) if fallback.exists() else None


def _env() -> dict:
    """Zonder API-sleutels in de omgeving, zodat Claude Code de abonnementslogin gebruikt."""
    env = dict(os.environ)
    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        env.pop(key, None)
    return env


def status() -> dict:
    cli = claude_bin()
    result = {"cli": bool(cli), "ingelogd": False, "abonnement": False, "installeren": INSTALL}
    if not cli:
        return result
    try:
        out = subprocess.run([cli, "auth", "status"], capture_output=True, text=True, timeout=15, env=_env())
        data = json.loads(out.stdout)
    except (subprocess.SubprocessError, ValueError, OSError):
        return result
    result["ingelogd"] = bool(data.get("loggedIn"))
    result["abonnement"] = data.get("authMethod") == "claude.ai"
    return result


def login(job: dict) -> None:
    cli = claude_bin()
    if not cli:
        raise RuntimeError(f"Claude Code ontbreekt. Installeer het met: {INSTALL}")
    job["melding"] = "Rond het inloggen af in je browser…"
    proc = subprocess.run([cli, "auth", "login", "--claudeai"], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=600, env=_env())
    if proc.returncode != 0 or not status()["ingelogd"]:
        raise RuntimeError("Inloggen mislukt: " + (proc.stderr or proc.stdout).strip()[-300:])
    job["melding"] = "Ingelogd"


def samenvat(job: dict, model: str, system: str, transcript: str) -> str:
    cli = claude_bin()
    if not cli:
        raise RuntimeError(f"Claude Code ontbreekt. Installeer het met: {INSTALL}")
    st = status()
    if not st["ingelogd"]:
        raise RuntimeError("Claude Code is niet ingelogd. Log in via Instellingen.")
    if not st["abonnement"]:
        raise RuntimeError("Claude Code is ingelogd met een API-account, niet met je Claude-abonnement. Log opnieuw in via Instellingen.")
    job["melding"] = f"Claude {model} schrijft…"
    cmd = [cli, "-p", "--model", model, "--system-prompt", system,
           "--tools", "", "--strict-mcp-config", "--no-session-persistence", "--output-format", "json"]
    # In een lege map, zodat Claude Code geen CLAUDE.md van een project oppikt.
    with tempfile.TemporaryDirectory(prefix="regelrecordings-") as leeg:
        proc = subprocess.run(cmd, input=transcript, capture_output=True, text=True,
                              timeout=1800, cwd=leeg, env=_env())
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        raise RuntimeError("Claude Code gaf geen bruikbaar antwoord: " + (proc.stderr or proc.stdout).strip()[-300:]) from None
    if data.get("is_error") or proc.returncode != 0:
        raise RuntimeError("Claude Code: " + str(data.get("result") or data.get("subtype") or "onbekende fout")[:300])
    return (data.get("result") or "").strip()
