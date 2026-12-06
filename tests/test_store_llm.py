import json

import httpx

from groundwork.llm import LLM, LLMError, fill, load_prompt
from groundwork.models import Application, Settings
from groundwork.store import Store


def test_store_roundtrip(tmp_path, ev):
    s = Store(tmp_path)
    assert s.load_evidence().roles == []
    s.save_evidence(ev)
    s.save_evidence(ev)
    assert (tmp_path / "evidence.bak.json").exists()
    assert s.load_evidence() == ev
    a = Application(id=s.new_id(), created="2026-12-03T10:00:00", updated="", posting_text="hi")
    s.save_application(a)
    assert s.get_application(a.id).posting_text == "hi" and s.list_applications()[0].id == a.id
    assert s.delete_application(a.id) and s.get_application(a.id) is None
    s.save_settings(Settings(writer_model="x:1b"))
    assert s.get_settings().writer_model == "x:1b"
    s.log_model_call({"prompt": "match", "ok": True})


def test_prompt_files_load():
    for name in ["import_skeleton", "import_bullets", "parse_posting", "match", "tailor", "letter"]:
        system, user, version = load_prompt(name)
        assert system.strip() and user.strip() and len(version) == 10
    assert fill("Hi {{name}} {{other}}", {"name": "Jordan"}) == "Hi Jordan {{other}}"


def test_chat_json_retries_then_fails(monkeypatch):
    from pydantic import BaseModel

    class Out(BaseModel):
        title: str

    replies = iter(['not json', '{"title": "Lead"}'])
    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(200, json={"message": {"content": next(replies)}})

    transport = httpx.MockTransport(handler)
    real_client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda *a, **k: real_client(transport=transport))
    logs = []
    llm = LLM(model="gpt-oss:20b", logger=logs.append)
    out = llm.chat_json("parse_posting", {"posting": "Lead"}, Out)
    assert out.title == "Lead" and len(seen) == 2
    assert seen[0]["think"] == "low" and seen[0]["format"]["type"] == "object"
    assert "previous reply was invalid" in seen[1]["messages"][-1]["content"]
    assert len(logs) == 2

    monkeypatch.setattr(httpx, "Client", lambda *a, **k: real_client(transport=httpx.MockTransport(
        lambda r: (_ for _ in ()).throw(httpx.ConnectError("down")))))
    try:
        LLM(model="devstral-small-2:24b").chat_json("match", {}, Out)
        raise AssertionError("should raise")
    except LLMError as e:
        assert "Ollama" in str(e)
    assert LLM().health()["ok"] is False
