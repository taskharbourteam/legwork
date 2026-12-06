import time

from fastapi.testclient import TestClient

from groundwork.api import create_app
from groundwork.store import Store

from conftest import POSTING_TEXT, FakeLLM


def _wait(fn, until, timeout=10):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = fn()
        if until(r):
            return r
        time.sleep(0.05)
    raise AssertionError(f"timed out: {r}")


def test_full_flow(tmp_path):
    store = Store(tmp_path)
    fake = FakeLLM()
    client = TestClient(create_app(store, llm_factory=lambda s, role: fake))
    assert client.get("/").status_code == 200
    assert client.get("/api/health").json()["ollama"]["ok"] is True

    job = client.post("/api/evidence/import", data={"text": "notes " * 50, "mode": "replace"}).json()["job"]
    _wait(lambda: client.get(f"/api/jobs/{job}").json(), lambda j: j["state"] == "done")
    ev = client.get("/api/evidence").json()["evidence"]
    ids = [r["id"] for r in ev["roles"]] + [b["id"] for r in ev["roles"] for b in r["bullets"]]
    ids += [s["id"] for s in ev["skills"]] + [c["id"] for c in ev["credentials"]]
    stats = client.post("/api/evidence/status", json={"ids": ids, "status": "confirmed"}).json()["stats"]
    assert stats["needs-check"] == 1  # only the award is left
    assert client.post("/api/evidence/status", json={"ids": ["nope"], "status": "confirmed"}).status_code == 404

    assert client.post("/api/applications", json={"posting_text": "too short"}).status_code == 400
    app_id = client.post("/api/applications", json={"posting_text": POSTING_TEXT * 2}).json()["id"]
    app = _wait(lambda: client.get(f"/api/applications/{app_id}").json(), lambda a: a["pipeline"] in ("analyzed", "error"))
    assert app["pipeline"] == "analyzed", app["error"]
    assert app["verdict"]["grade"]

    started = client.post(f"/api/applications/{app_id}/draft", json={"why_note": "I like fixing queues."}).json()
    assert started["pipeline"] in ("drafting", "ready")   # never the stale "analyzed": the screen would stall
    app = _wait(lambda: client.get(f"/api/applications/{app_id}").json(), lambda a: a["pipeline"] in ("ready", "error"))
    assert app["pipeline"] == "ready", app["error"]
    assert app["resume"]["name"] == "Jordan Rivera" and app["letter"] and app["checks"]
    r = client.get(f"/api/applications/{app_id}/files/resume_pdf")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"

    edited = client.put(f"/api/applications/{app_id}/documents", json={"letter": "Short and plain. I cut repeat calls 30%."}).json()
    assert edited["letter"].startswith("Short and plain")

    app = client.patch(f"/api/applications/{app_id}", json={"status": "applied"}).json()
    assert app["status"] == "applied" and app["applied_on"] and app["history"][-1]["status"] == "applied"
    s = client.get("/api/stats").json()
    assert s["by_status"]["applied"] == 1 and s["applied_or_later"] == 1
    assert client.get("/api/applications").json()[0]["title"] == "Support Team Lead"
    assert client.get("/api/evidence/export?format=jsonresume").json()["basics"]["name"] == "Jordan Rivera"
    assert client.delete(f"/api/applications/{app_id}").json() == {"ok": True}


def test_work_interrupted_by_a_restart_is_marked_for_retry(tmp_path):
    from groundwork.models import Application
    store = Store(tmp_path)
    store.save_application(Application(id="a1", created="2026-12-01T09:00:00", updated="2026-12-01T09:00:00",
                                       posting_text="x" * 300, pipeline="drafting", stage="Writing your cover letter"))
    create_app(store, llm_factory=lambda s, role: FakeLLM())
    a = store.get_application("a1")
    assert a.pipeline == "error" and a.stage == "" and "Try again" in a.error


def test_shutdown_endpoint_and_no_cache_header(tmp_path, monkeypatch):
    import groundwork.api as api_mod
    calls = []
    monkeypatch.setattr(api_mod.threading, "Timer", lambda delay, fn: type("T", (), {"start": lambda self: calls.append(delay)})())
    client = TestClient(create_app(Store(tmp_path), llm_factory=lambda s, role: FakeLLM()))
    assert client.get("/ui/styles.css").headers.get("cache-control") == "no-cache"
    assert client.post("/api/shutdown").json() == {"ok": True} and calls
