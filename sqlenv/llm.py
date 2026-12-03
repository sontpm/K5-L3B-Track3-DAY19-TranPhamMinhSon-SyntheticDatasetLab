"""Minimal .env loader and OpenAI-compatible chat completion client (stdlib only)."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LLMConfig:
    api_key: str
    base_url: str
    model: str


def load_dotenv(path: str | Path = ".env") -> dict[str, str]:
    """Parse KEY=VALUE pairs from a .env file without overwriting os.environ."""
    p = Path(path)
    if not p.is_file():
        return {}

    parsed: dict[str, str] = {}
    for raw_line in p.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        if key:
            parsed[key] = val
    return parsed


def resolve_llm_config(env_path: str | Path = ".env") -> LLMConfig:
    """Resolve API key, base URL, and model from environment or .env file."""
    file_vars = load_dotenv(env_path)

    def get(name: str) -> str:
        return (os.environ.get(name) or file_vars.get(name) or "").strip()

    if key := get("LLM_API_KEY"):
        base = get("LLM_BASE_URL") or "https://generativelanguage.googleapis.com/v1beta/openai"
        model = get("LLM_MODEL") or "gemini-2.0-flash-lite"
        return LLMConfig(api_key=key, base_url=base.rstrip("/"), model=model)

    if key := get("GEMINI_API_KEY"):
        base = get("LLM_BASE_URL") or "https://generativelanguage.googleapis.com/v1beta/openai"
        model = get("LLM_MODEL") or "gemini-2.0-flash-lite"
        return LLMConfig(api_key=key, base_url=base.rstrip("/"), model=model)

    if key := get("GROQ_API_KEY"):
        base = get("LLM_BASE_URL") or "https://api.groq.com/openai/v1"
        model = get("LLM_MODEL") or "llama-3.1-8b-instant"
        return LLMConfig(api_key=key, base_url=base.rstrip("/"), model=model)

    if key := get("OPENAI_API_KEY"):
        base = get("LLM_BASE_URL") or "https://api.openai.com/v1"
        model = get("LLM_MODEL") or "gpt-4o-mini"
        return LLMConfig(api_key=key, base_url=base.rstrip("/"), model=model)

    raise RuntimeError(
        "No API key found. Set LLM_API_KEY (or GEMINI_API_KEY / GROQ_API_KEY / OPENAI_API_KEY) in .env"
    )


def chat_completion(
    config: LLMConfig,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.8,
    max_tokens: int = 512,
    max_retries: int = 5,
    timeout_sec: float = 45.0,
) -> str:
    """Call an OpenAI-compatible /chat/completions endpoint with exponential backoff."""
    url = f"{config.base_url}/chat/completions"
    payload = {
        "model": config.model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {config.api_key}",
        "User-Agent": "lab19-sqlenv/1.0",
    }

    last_err: Exception | None = None
    for attempt in range(max_retries):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            choices = data.get("choices") or []
            if not choices:
                raise RuntimeError(f"Empty choices in API response: {data}")
            message = choices[0].get("message") or {}
            return message.get("content") or ""
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            last_err = RuntimeError(f"HTTP {exc.code}: {err_body}")
            if exc.code in (429, 500, 502, 503, 504) and attempt + 1 < max_retries:
                wait = min(30.0, (2.0 ** attempt) * 1.5)
                time.sleep(wait)
                continue
            raise last_err from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_err = exc
            if attempt + 1 < max_retries:
                wait = min(30.0, (2.0 ** attempt) * 1.5)
                time.sleep(wait)
                continue
            raise RuntimeError(f"Request failed after {max_retries} attempts: {exc}") from exc

    raise RuntimeError(f"Request failed: {last_err}")
