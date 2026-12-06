"""Will Groundwork run well on this computer? Ollama, installed models, memory, and which model to use.

The only network call goes to the local Ollama."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from typing import Any

import httpx

from groundwork.models import Settings

logger = logging.getLogger(__name__)

RECOMMENDED = [
    {"name": "gpt-oss:20b", "min_ram_gb": 16, "note": "Best results. Reads postings and writes documents well."},
    {"name": "gemma3:12b", "min_ram_gb": 12, "note": "Good on 16 GB machines that are also running Chrome."},
    {"name": "llama3.1:8b", "min_ram_gb": 8, "note": "Runs on 8 GB machines; fit checks are rougher."},
]


def machine_ram_gb() -> float | None:
    """Return the machine's RAM in GB, rounded to 1 decimal, or None on error."""
    try:
        if sys.platform == "darwin":
            out = subprocess.run(
                ["sysctl", "-n", "hw.memsize"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if out.returncode != 0:
                return None
            return round(int(out.stdout.strip()) / 1024**3, 1)
        else:
            page_size = os.sysconf("SC_PAGE_SIZE")
            pages = os.sysconf("SC_PHYS_PAGES")
            return round(page_size * pages / 1024**3, 1)
    except Exception:
        return None


def installed_models(base_url: str) -> tuple[bool, list[dict[str, Any]]]:
    """Return (True, list of models) if Ollama is reachable, else (False, [])."""
    url = f"{base_url.rstrip('/')}/api/tags"
    try:
        resp = httpx.get(url, timeout=3.0)
        resp.raise_for_status()
        models = []
        for m in resp.json().get("models", []):
            models.append(
                {
                    "name": m["name"],
                    "size_gb": round(m.get("size", 0) / 1024**3, 1),
                }
            )
        return True, models
    except Exception:
        return False, []


def check(
    settings: Settings,
    ram_gb: float | None = None,
    reachable_models: tuple[bool, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Return a dict summarizing setup health and recommendations."""
    if ram_gb is None:
        ram_gb = machine_ram_gb()
    if reachable_models is None:
        reachable_models = installed_models(settings.ollama_url)

    reachable, models = reachable_models
    model_map = {m["name"]: m for m in models}

    roles = {}
    for role in ("parser", "writer"):
        model = getattr(settings, f"{role}_model")
        roles[role] = {
            "model": model,
            "installed": model in model_map,
            "fits": None if ram_gb is None else (model_map.get(model, {}).get("size_gb", 0) <= ram_gb * 0.6),
        }

    recommended = []
    for rec in RECOMMENDED:
        if ram_gb is None or ram_gb >= rec["min_ram_gb"]:
            recommended.append(
                {
                    **rec,
                    "installed": rec["name"] in model_map,
                }
            )

    messages: list[dict[str, str]] = []
    if not reachable:
        messages.append(
            {
                "level": "bad",
                "text": f"Ollama isn't answering at {settings.ollama_url}. Open the Ollama app, then check again.",
            }
        )
    else:
        missing = {r["model"] for r in roles.values() if not r["installed"]}
        for m in sorted(missing):
            messages.append(
                {
                    "level": "bad",
                    "text": f"{m} isn't installed. In Terminal run: ollama pull {m}",
                }
            )
        if ram_gb is not None:
            warned: set[str] = set()
            for role in ("parser", "writer"):
                r = roles[role]
                if r["installed"] and not r["fits"] and r["model"] not in warned:
                    warned.add(r["model"])
                    size = model_map[r["model"]]["size_gb"]
                    recs = [x for x in recommended if x["installed"] and x["name"] != r["model"] and x["min_ram_gb"] <= ram_gb]
                    alt = recs[0]["name"] if recs else None
                    messages.append(
                        {
                            "level": "warn",
                            "text": f"{r['model']} needs about {size} GB, which is a lot for this computer's {ram_gb} GB. Fit checks may be slow or stall; consider {alt}." if alt else f"{r['model']} needs about {size} GB, which is a lot for this computer's {ram_gb} GB. Fit checks may be slow or stall.",
                        }
                    )
            if ram_gb < 12:
                messages.append(
                    {
                        "level": "warn",
                        "text": "Under 12 GB of memory: use a small model and keep other apps closed while Groundwork works.",
                    }
                )

    if not messages:
        messages.append(
            {
                "level": "ok",
                "text": "Everything Groundwork needs is in place.",
            }
        )

    return {
        "ollama_ok": reachable,
        "ram_gb": ram_gb,
        "models": [{"fits": m.get("size_gb", 0) <= ram_gb * 0.6 if ram_gb is not None else True, **m} for m in models],
        "roles": roles,
        "recommended": recommended,
        "messages": messages,
        "ready": not any(m["level"] == "bad" for m in messages),
    }
