# Spec: src/groundwork/llm.py — the only door to the local model

Uses `httpx` (sync client) to talk to Ollama's `/api/chat` and `/api/tags`.

```python
PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
THINKING_MODELS = ("gpt-oss", "qwen3", "deepseek-r1", "magistral")

class LLMError(Exception): ...

def load_prompt(name: str) -> tuple[str, str, str]:
    """Read prompts/<name>.md. The file has a system part, then a line that is exactly
    '=== USER ===', then the user template. Returns (system, user_template, version)
    where version is the first 10 hex chars of sha1 of the whole file."""

def fill(template: str, variables: dict[str, str]) -> str:
    """Replace every {{key}} with str(value). Unknown placeholders are left as-is."""

class LLM:
    def __init__(self, base_url: str = "http://127.0.0.1:11434", model: str = "gpt-oss:20b",
                 timeout: float = 600.0, logger: Callable[[dict], None] | None = None,
                 num_ctx: int = 24576): ...

    def chat_json(self, prompt_name: str, variables: dict[str, str], schema: type[T],
                  *, temperature: float = 0.1) -> T:
        """Load the prompt and fill BOTH the system part and the user template with `variables`, POST to /api/chat with stream=False,
        format=schema.model_json_schema(), options={"temperature": temperature, "seed": 7,
        "num_ctx": self.num_ctx}, keep_alive="15m". Add "think": "low" only when the model
        name contains one of THINKING_MODELS. Messages: [{role: system, content: filled system}, {role: user, content: filled user}]. Parse message.content as JSON and validate with
        schema.model_validate. If parsing or validation fails, retry ONCE, appending to the user
        message: "\n\nYour previous reply was invalid: <error>. Reply again with valid JSON only."
        If it still fails raise LLMError. Connection errors raise LLMError with a plain-English
        message: "Can't reach Ollama at <url>. Is the Ollama app running?"""

    def chat_text(self, prompt_name: str, variables: dict[str, str], *, temperature: float = 0.4) -> str:
        """Same as chat_json but no format; returns the stripped content."""

    def health(self) -> dict:
        """GET /api/tags with a 3 second timeout. Returns {"ok": True, "models": [names]} or
        {"ok": False, "models": [], "error": "<plain English>"}. Never raises."""
```

Logging: after every chat call (success or failure) call `self.logger(record)` if a logger
is set, where record = {"ts": ISO timestamp, "prompt": prompt_name, "prompt_version": version,
"model": model, "input_sha1": sha1 of the filled user message, "seconds": float,
"ok": bool, "output": content or error text (first 20000 chars)}. A logger exception must
never break the call (wrap it in try/except and log a warning).

`T = TypeVar("T", bound=BaseModel)`. Use a fresh `httpx.Client(timeout=self.timeout)` per call.
