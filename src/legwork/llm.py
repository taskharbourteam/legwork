import json
import logging
import re
from pathlib import Path
from datetime import datetime
from hashlib import sha1
from typing import TypeVar, Type, Callable, Any

import httpx
from pydantic import BaseModel, ValidationError

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
THINKING_MODELS = ("gpt-oss", "qwen3", "deepseek-r1", "magistral")

T = TypeVar("T", bound=BaseModel)


_PLAIN = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u00a0": " ", "\u202f": " ",
                        "\u2009": " ", "\u200b": ""})


def _require_all(schema: dict) -> dict:
    """Mark every property as required so structured output always carries each field (defaults still apply in
    Pydantic). Without this, local models tend to drop optional keys such as a role's employer."""
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object" and isinstance(node.get("properties"), dict):
                node["required"] = list(node["properties"].keys())
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
        return node
    return walk(schema)


class LLMError(Exception):
    """Raised for any LLM related error."""


def load_prompt(name: str) -> tuple[str, str, str]:
    """Read prompts/<name>.md. Returns (system, user_template, version)."""
    path = PROMPTS_DIR / f"{name}.md"
    if not path.exists():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    content = path.read_text(encoding="utf-8")
    version = sha1(content.encode("utf-8")).hexdigest()[:10]
    parts = content.split("=== USER ===", maxsplit=1)
    if len(parts) != 2:
        raise ValueError("Prompt file must contain '=== USER ===' separator")
    return parts[0].strip(), parts[1].strip(), version


def fill(template: str, variables: dict[str, str]) -> str:
    """Replace every {{key}} with str(value). Unknown placeholders are left as-is."""
    pattern = re.compile(r"\{\{\s*(\w+)\s*\}\}")

    def replacer(match: re.Match) -> str:
        key = match.group(1)
        return str(variables.get(key, f"{{{{{key}}}}}"))

    return pattern.sub(replacer, template)


class LLM:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        model: str = "gpt-oss:20b",
        timeout: float = 600.0,
        logger: Callable[[dict], None] | None = None,
        num_ctx: int = 24576,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.logger = logger
        self.num_ctx = num_ctx
        self._log = logging.getLogger(__name__)

    def _post(self, client: httpx.Client, payload: dict) -> str:
        resp = client.post(
            f"{self.base_url}/api/chat",
            json=payload,
            headers={"Content-Type": "application/json"},
        )
        if resp.status_code >= 400:
            try:
                detail = resp.json().get("error", resp.text)
            except Exception:
                detail = resp.text
            raise LLMError(f"Ollama couldn't run {self.model}: {detail}")
        data = resp.json()
        # Local models like typographic hyphens and odd spaces; resumes, PDF fonts and ATS parsers want plain ones.
        return (data["message"]["content"] or "").translate(_PLAIN)

    def _log_call(
        self,
        prompt_name: str,
        version: str,
        model: str,
        input_sha1: str,
        start: datetime,
        ok: bool,
        output: str,
    ) -> None:
        seconds = (datetime.now() - start).total_seconds()
        record = {
            "ts": datetime.now().isoformat(),
            "prompt": prompt_name,
            "prompt_version": version,
            "model": model,
            "input_sha1": input_sha1,
            "seconds": seconds,
            "ok": ok,
            "output": output[:20000],
        }
        if self.logger:
            try:
                self.logger(record)
            except Exception as e:
                self._log.warning("Logger failed: %s", e)

    def chat_json(
        self,
        prompt_name: str,
        variables: dict[str, str],
        schema: Type[T],
        *,
        temperature: float = 0.1,
    ) -> T:
        system, user_template, version = load_prompt(prompt_name)
        filled_system = fill(system, variables)
        filled_user = fill(user_template, variables)
        user_sha1 = sha1(filled_user.encode("utf-8")).hexdigest()

        messages = [
            {"role": "system", "content": filled_system},
            {"role": "user", "content": filled_user},
        ]

        # num_predict caps a runaway reply: gpt-oss can repeat itself until the context is full (minutes of
        # silence). Every reply here is a small JSON object; 4096 tokens leaves room for the reasoning too.
        options = {"temperature": temperature, "seed": 7, "num_ctx": self.num_ctx, "num_predict": 4096}
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": options,
            "keep_alive": "15m",
            "format": _require_all(schema.model_json_schema()),
        }
        if any(m in self.model for m in THINKING_MODELS):
            payload["think"] = "low"

        start = datetime.now()
        client = httpx.Client(timeout=self.timeout)
        try:
            # First attempt
            content = self._post(client, payload)
            try:
                parsed = json.loads(content)
                result = schema.model_validate(parsed)
                self._log_call(prompt_name, version, self.model, user_sha1, start, True, content)
                return result
            except (json.JSONDecodeError, ValidationError, ValueError) as e:
                self._log_call(prompt_name, version, self.model, user_sha1, start, False, str(e))
                # Retry
                messages[1]["content"] += (
                    f"\n\nYour previous reply was invalid: {str(e)[:300]}. Reply again with valid JSON only."
                )
                payload["messages"] = messages
                # A different seed and a little more temperature: the same seed would replay the same loop.
                payload["options"] = {**options, "seed": 11, "temperature": min(1.0, temperature + 0.3)}
                content = self._post(client, payload)
                try:
                    parsed = json.loads(content)
                    result = schema.model_validate(parsed)
                    self._log_call(prompt_name, version, self.model, user_sha1, start, True, content)
                    return result
                except (json.JSONDecodeError, ValidationError, ValueError) as e2:
                    self._log_call(prompt_name, version, self.model, user_sha1, start, False, str(e2))
                    raise LLMError(f"The model's reply could not be read: {e2}") from e2
        except httpx.HTTPError as e:
            raise LLMError(f"Can't reach Ollama at {self.base_url}. Is the Ollama app running?") from e
        finally:
            client.close()

    def chat_text(
        self,
        prompt_name: str,
        variables: dict[str, str],
        *,
        temperature: float = 0.4,
    ) -> str:
        system, user_template, version = load_prompt(prompt_name)
        filled_system = fill(system, variables)
        filled_user = fill(user_template, variables)
        user_sha1 = sha1(filled_user.encode("utf-8")).hexdigest()

        messages = [
            {"role": "system", "content": filled_system},
            {"role": "user", "content": filled_user},
        ]

        # num_predict caps a runaway reply: gpt-oss can repeat itself until the context is full (minutes of
        # silence). Every reply here is a small JSON object; 4096 tokens leaves room for the reasoning too.
        options = {"temperature": temperature, "seed": 7, "num_ctx": self.num_ctx, "num_predict": 4096}
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": options,
            "keep_alive": "15m",
        }
        if any(m in self.model for m in THINKING_MODELS):
            payload["think"] = "low"

        start = datetime.now()
        client = httpx.Client(timeout=self.timeout)
        try:
            content = self._post(client, payload).strip()
            self._log_call(prompt_name, version, self.model, user_sha1, start, True, content)
            return content
        except httpx.HTTPError as e:
            raise LLMError(f"Can't reach Ollama at {self.base_url}. Is the Ollama app running?") from e
        finally:
            client.close()

    def health(self) -> dict:
        client = httpx.Client(timeout=3.0)
        try:
            resp = client.get(f"{self.base_url}/api/tags")
            resp.raise_for_status()
            data = resp.json()
            models = [m["name"] for m in data.get("models", [])]
            return {"ok": True, "models": models}
        except Exception:
            return {
                "ok": False,
                "models": [],
                "error": f"Can't reach Ollama at {self.base_url}. Is the Ollama app running?",
            }
        finally:
            client.close()
