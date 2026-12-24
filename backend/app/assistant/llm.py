"""Model layer: a small chat interface with tool calling over any OpenAI-compatible API.

Ported from github.com/ARDEV04/ticket-resolution-agent and tuned for a web request
(fewer retries, shorter timeout). Set LLM_API_KEY and LLM_MODEL to use it.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol


class ModelError(RuntimeError):
    """The model could not be reached or gave an unusable answer."""


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    parse_error: str | None = None
    raw: dict[str, Any] | None = None  # as the provider sent it; some need it echoed back unchanged


@dataclass
class ModelResponse:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)


class ChatModel(Protocol):
    name: str

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelResponse: ...


class OpenAICompatibleChat:
    RETRY_STATUS = frozenset({408, 429, 500, 502, 503, 504})

    def __init__(self, model: str, base_url: str, api_key: str, max_retries: int = 2,
                 timeout: float = 30.0, sleep=time.sleep):
        self.name, self.base_url, self.api_key = model, base_url.rstrip("/"), api_key
        self.max_retries, self.timeout, self._sleep = max_retries, timeout, sleep

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(
                f"{self.base_url}/chat/completions",
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}",
                         "User-Agent": "supportdesk-assistant/1.0"},
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310 - operator-set URL
                    return json.loads(resp.read())
            except urllib.error.HTTPError as exc:
                if exc.code not in self.RETRY_STATUS or attempt == self.max_retries:
                    raise ModelError(f"model API returned HTTP {exc.code}") from exc
            except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
                if attempt == self.max_retries:
                    raise ModelError("could not reach the model API") from exc
            self._sleep(min(8.0, 2.0**attempt))
        raise ModelError("retries exhausted")  # pragma: no cover

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelResponse:
        data = self._post({
            "model": self.name,
            # "name" on tool messages is only for command mode; not every provider accepts it.
            "messages": [{k: v for k, v in m.items() if not (m["role"] == "tool" and k == "name")} for m in messages],
            "tools": [{"type": "function", "function": t} for t in tools], "tool_choice": "auto",
        })
        try:
            msg = data["choices"][0]["message"]
            calls = []
            for i, tc in enumerate(msg.get("tool_calls") or []):
                try:
                    args = json.loads(tc["function"].get("arguments") or "{}")
                    err = None if isinstance(args, dict) else "arguments must be a JSON object"
                except json.JSONDecodeError:
                    args, err = {}, "arguments are not valid JSON"
                calls.append(ToolCall(tc.get("id") or f"call_{i}", tc["function"]["name"],
                                      args if isinstance(args, dict) else {}, err, None if err else tc))
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelError("unexpected response from the model API") from exc
        return ModelResponse(msg.get("content"), calls)
