"""LlmClient interface + two adapters: OpenAIClient (hosted, streaming) and StubLlmClient.

The stub is a deterministic extractive stand-in used only for dry runs without an
API key. It never leaves the laptop and its numbers are not reported as LLM results.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

from .. import config


@dataclass
class Draft:
    text: str
    ttft_ms: float
    latency_ms: float
    model: str
    error: str | None = None


class LlmClient:
    """Interface implemented by every provider adapter."""
    name: str = "base"
    model: str = ""

    def generate(self, system: str, user: str) -> Draft:  # pragma: no cover - interface
        raise NotImplementedError


# --------------------------------------------------------------------------- OpenAI
class OpenAIClient(LlmClient):
    name = "openai"

    def __init__(self, api_key: str | None = None, model: str | None = None,
                 base_url: str | None = None):
        self.api_key = api_key or config.LLM_API_KEY
        self.model = model or config.LLM_MODEL
        self.base_url = (base_url or config.OPENAI_BASE_URL).rstrip("/")

    def _stream(self, payload: dict) -> tuple[str, float, float]:
        import httpx

        url = f"{self.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        t0 = time.perf_counter()
        first = None
        parts: list[str] = []
        timeout = httpx.Timeout(120.0, connect=20.0)
        with httpx.stream("POST", url, headers=headers, json=payload, timeout=timeout) as resp:
            if resp.status_code != 200:
                body = resp.read().decode("utf-8", "ignore")[:400]
                raise RuntimeError(f"LLM HTTP {resp.status_code}: {body}")
            for line in resp.iter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                if not data:
                    continue
                obj = json.loads(data)
                choices = obj.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                content = delta.get("content")
                if content:
                    if first is None:
                        first = time.perf_counter()
                    parts.append(content)
        t_end = time.perf_counter()
        text = "".join(parts)
        ttft_ms = ((first if first is not None else t_end) - t0) * 1000.0
        return text, ttft_ms, (t_end - t0) * 1000.0

    def generate(self, system: str, user: str) -> Draft:
        base = {
            "model": self.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "temperature": 0,
            "stream": True,
        }
        try:
            try:
                text, ttft, lat = self._stream({**base, "response_format": {"type": "json_object"}})
            except RuntimeError as exc:
                if "HTTP 400" in str(exc) and "response_format" in str(exc):
                    text, ttft, lat = self._stream(base)      # model without JSON mode
                else:
                    raise
            return Draft(text=text, ttft_ms=ttft, latency_ms=lat, model=self.model)
        except Exception as exc:  # provider unavailable, timeout, bad key ...
            return Draft(text="", ttft_ms=0.0, latency_ms=0.0, model=self.model,
                         error=f"{type(exc).__name__}: {str(exc)[:300]}")


# --------------------------------------------------------------------------- Stub
_PASSAGE_RE = re.compile(
    r'<passage chunk_id="(\d+)" page="\d+" document="[^"]*">\n(.*?)\n</passage>', re.S
)
_QUESTION_RE = re.compile(r"<question>\n(.*?)\n</question>", re.S)


class StubLlmClient(LlmClient):
    """Dry-run stand-in: copies the first two sentences of the top-ranked passage."""
    name = "stub"
    model = "stub-extractive"

    def generate(self, system: str, user: str) -> Draft:
        t0 = time.perf_counter()
        passages = _PASSAGE_RE.findall(user)
        if not passages:
            payload = {"abstain": True, "answer": "", "citations": []}
        else:
            cid, text = passages[0]
            flat = " ".join(text.split())
            sentences = re.split(r"(?<=[.!?])\s+", flat)
            snippet = " ".join(sentences[:2])[:420].strip()
            payload = {"abstain": False, "answer": snippet, "citations": [int(cid)]}
        text = json.dumps(payload, ensure_ascii=True)
        lat = (time.perf_counter() - t0) * 1000.0
        return Draft(text=text, ttft_ms=lat, latency_ms=lat, model=self.model)


def get_client() -> LlmClient:
    if config.LLM_PROVIDER == "openai":
        return OpenAIClient()
    return StubLlmClient()


def provider_info() -> dict:
    client = get_client()
    return {
        "provider": client.name,
        "model": client.model,
        "dry_run": client.name == "stub",
    }
