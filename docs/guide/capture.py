"""Take the quickstart guide's screenshots from the real app, using a made-up person and a fake model.

Run from the repository root:   uv run --with playwright python docs/guide/capture.py
Nothing here touches your real data folder or Ollama: it uses a temporary data folder, the test suite's
fake model and its made-up person (Jordan Rivera), so the guide never shows real data or an out-of-date screen.
It needs Google Chrome (set CHROME_PATH if it is not in the usual place).
"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import httpx  # noqa: E402
import uvicorn  # noqa: E402
from conftest import POSTING_TEXT, FakeLLM  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from groundwork import setupcheck  # noqa: E402
from groundwork.api import create_app  # noqa: E402
from groundwork.store import Store  # noqa: E402

OUT = Path(__file__).resolve().parent / "shots"
PORT = 8791
BASE = f"http://127.0.0.1:{PORT}"
CHROME = os.environ.get("CHROME_PATH") or next(
    (p for p in ("/usr/bin/google-chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome") if os.path.exists(p)), None)


class DemoLLM(FakeLLM):
    """The test suite's fake model, with sensible notes on how each requirement lines up (for the screenshots)."""

    def health(self):
        return {"ok": True, "models": ["gpt-oss:20b"]}

    def _match(self, v):
        lines = [ln.split(" | ", 1) for ln in v["evidence"].splitlines() if " | " in ln]

        def ids(word):
            return [i for i, t in lines if word.lower() in t.lower()]

        picks = {"leading": (ids("Operations Manager") + ids("Team Lead"), "Two team-leading roles, both confirmed."),
                 "zendesk": (ids("Zendesk"), "Zendesk is a confirmed skill."),
                 "coaching": (ids("Coached"), "Coached a team of 18 agents through weekly 1:1s.")}
        out = []
        for ln in v["requirements"].splitlines():
            rid, _, text = ln.split(" | ", 2)
            key = next((k for k in picks if k in text.lower()), None)
            found, note = picks[key] if key else ([], "")
            out.append({"requirement_id": rid, "evidence_ids": found, "note": note})
        return {"matches": out}


def wait(fn, ok, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        r = fn()
        if ok(r):
            return r
        time.sleep(0.1)
    raise SystemExit(f"timed out: {r}")


def main() -> None:
    setupcheck.machine_ram_gb = lambda: 24.0
    setupcheck.installed_models = lambda url: (True, [{"name": "gpt-oss:20b", "size_gb": 13.0}])
    data = Path(tempfile.mkdtemp(prefix="gw-guide-"))
    llm = DemoLLM()
    app = create_app(Store(data), llm_factory=lambda s, role: llm)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    wait(lambda: httpx.get(BASE + "/api/health", timeout=2).status_code, lambda c: c == 200)
    api = httpx.Client(base_url=BASE, timeout=30)

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=2)
        page = ctx.new_page()

        def shot(name: str, route: str, full: bool = False, scroll: int = 0, before=None) -> None:
            page.goto("about:blank")   # a fresh load, so a route shown before is drawn again
            page.goto(f"{BASE}/#/{route}")
            page.wait_for_timeout(900)
            if before:
                before()
                page.wait_for_timeout(300)
            if scroll:
                page.evaluate(f"document.querySelector('#view').scrollTo(0,{scroll}); window.scrollTo(0,{scroll})")
                page.wait_for_timeout(300)
            page.screenshot(path=str(OUT / f"{name}.png"), full_page=full)
            print("saved", name)

        shot("settings", "settings")
        shot("evidence-empty", "evidence")

        job = api.post("/api/evidence/import", data={"text": "notes " * 50, "mode": "replace"}).json()["job"]
        wait(lambda: api.get(f"/api/jobs/{job}").json(), lambda j: j["state"] == "done")
        shot("evidence-review", "evidence")
        ev = api.get("/api/evidence").json()["evidence"]
        ids = [r["id"] for r in ev["roles"]] + [b["id"] for r in ev["roles"] for b in r["bullets"]]
        ids += [s["id"] for s in ev["skills"]] + [c["id"] for c in ev["credentials"]]
        api.post("/api/evidence/status", json={"ids": ids, "status": "confirmed"})
        shot("evidence-confirmed", "evidence")

        shot("new-application", "new", before=lambda: page.fill("textarea", POSTING_TEXT * 2))
        app_id = api.post("/api/applications", json={"posting_text": POSTING_TEXT * 2}).json()["id"]
        wait(lambda: api.get(f"/api/applications/{app_id}").json(), lambda a: a["pipeline"] in ("analyzed", "error"))
        shot("fit-check", f"app/{app_id}")
        api.post(f"/api/applications/{app_id}/draft", json={"why_note": "I like fixing queues."})
        wait(lambda: api.get(f"/api/applications/{app_id}").json(), lambda a: a["pipeline"] in ("ready", "error"))
        shot("drafts", f"app/{app_id}", full=True)
        shot("drafts-top", f"app/{app_id}")
        shot("pre-send-checks", f"app/{app_id}", scroll=1500)
        api.patch(f"/api/applications/{app_id}", json={"status": "applied"})
        shot("tracker", "tracker")
        shot("home", "home")
        browser.close()
    server.should_exit = True


if __name__ == "__main__":
    main()
