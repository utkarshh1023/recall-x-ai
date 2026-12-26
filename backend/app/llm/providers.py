"""Pluggable LLMs. A provider only has to stream text for a list of messages.

* ollama            - local models, nothing leaves the machine
* openai_compatible - any hosted or local server that speaks /v1/chat/completions
* extractive        - no LLM at all: answers are quoted sentences (rag/generation.py handles it)
"""
import json
from collections.abc import Iterator
from dataclasses import dataclass, field

import httpx

from app.core.config import get_settings


class LLMError(Exception):
    """Message is safe to show to the user."""


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""
    estimated: bool = False

    @property
    def cost_usd(self) -> float:
        s = get_settings()
        return (self.input_tokens * s.llm_input_cost_per_mtok
                + self.output_tokens * s.llm_output_cost_per_mtok) / 1e6


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


@dataclass
class ChatProvider:
    model: str
    base_url: str
    usage: Usage = field(default_factory=Usage)

    def _request(self, messages: list[dict], json_mode: bool) -> tuple[str, dict, dict]:
        raise NotImplementedError

    def _read(self, line: str) -> str:
        raise NotImplementedError

    def stream(self, messages: list[dict], json_mode: bool = False) -> Iterator[str]:
        url, body, headers = self._request(messages, json_mode)
        self.usage = Usage(model=self.model)
        pieces = []
        try:
            with (httpx.Client(timeout=httpx.Timeout(300, connect=10)) as client,
                  client.stream("POST", url, json=body, headers=headers) as response):
                if response.status_code >= 400:
                    raise LLMError(f"The language model answered with status {response.status_code}. "
                                   "Check the model name and API key in .env.")
                for line in response.iter_lines():
                    if line and (piece := self._read(line)):
                        pieces.append(piece)
                        yield piece
        except httpx.HTTPError:
            raise LLMError(f"The language model at {self.base_url} is not reachable") from None
        if not self.usage.output_tokens:
            self.usage.estimated = True
            self.usage.input_tokens = sum(estimate_tokens(m["content"]) for m in messages)
            self.usage.output_tokens = estimate_tokens("".join(pieces))

    def complete(self, messages: list[dict], json_mode: bool = False) -> str:
        return "".join(self.stream(messages, json_mode))


class OllamaProvider(ChatProvider):
    def _request(self, messages, json_mode):
        body = {"model": self.model, "messages": messages, "stream": True,
                "options": {"temperature": 0.1, "num_ctx": get_settings().llm_context_tokens}}
        if json_mode:
            body["format"] = "json"
        return f"{self.base_url}/api/chat", body, {}

    def _read(self, line):
        data = json.loads(line)
        if data.get("error"):
            raise LLMError("Ollama could not run the model. Is it pulled? Try: ollama pull " + self.model)
        if data.get("done"):
            self.usage.input_tokens = data.get("prompt_eval_count", 0)
            self.usage.output_tokens = data.get("eval_count", 0)
        return data.get("message", {}).get("content", "")


class OpenAICompatibleProvider(ChatProvider):
    def _request(self, messages, json_mode):
        body = {"model": self.model, "messages": messages, "stream": True, "temperature": 0.1,
                "stream_options": {"include_usage": True}}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        key = get_settings().llm_api_key
        return f"{self.base_url}/chat/completions", body, {"Authorization": f"Bearer {key}"} if key else {}

    def _read(self, line):
        if not line.startswith("data:") or line.strip() == "data: [DONE]":
            return ""
        data = json.loads(line[5:])
        if usage := data.get("usage"):
            self.usage.input_tokens = usage.get("prompt_tokens", 0)
            self.usage.output_tokens = usage.get("completion_tokens", 0)
        choices = data.get("choices") or [{}]
        return (choices[0].get("delta") or {}).get("content") or ""


PROVIDERS = {"ollama": (OllamaProvider, "http://localhost:11434"),
             "openai_compatible": (OpenAICompatibleProvider, "")}


def get_llm(provider: str | None = None, model: str | None = None) -> ChatProvider | None:
    """None means extractive mode. Users pick a model; endpoints and keys are server configuration."""
    s = get_settings()
    provider, model = provider or s.llm_provider, model or s.llm_model
    if provider == "extractive":
        return None
    cls, default_url = PROVIDERS[provider]
    # A hosted endpoint must not be used for Ollama, but an Ollama address set in .env must.
    same_kind = provider == s.llm_provider or s.llm_provider == "extractive"
    base = (s.llm_base_url if same_kind else "") or default_url
    if not model or not base:
        raise LLMError("The language model is not configured. Set LLM_MODEL and LLM_BASE_URL in .env.")
    return cls(model=model, base_url=base.rstrip("/"))


def available_providers() -> list[str]:
    s = get_settings()
    out = ["extractive", "ollama"]
    if s.llm_provider == "openai_compatible":
        out.append("openai_compatible")
    return out
