"""Clients for the chat and embedding APIs (OpenAI-compatible request/response format)."""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import requests

from .config import Settings
from .errors import ModelAPIError

log = logging.getLogger(__name__)

_RETRY_STATUSES = {408, 429, 500, 502, 503, 504}
_MAX_ATTEMPTS = 3
_http = requests.Session()  # keeps connections open between calls, which more than halves the time of short ones


def _post(url: str, api_key: str, payload: dict[str, Any], timeout: float, stream: bool = False) -> requests.Response:
    last_error = ""
    for attempt in range(_MAX_ATTEMPTS):
        try:
            resp = _http.post(
                url,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
                timeout=(10, timeout),
                stream=stream,
            )
        except requests.RequestException as exc:
            last_error = type(exc).__name__
        else:
            if resp.ok:
                return resp
            if resp.status_code not in _RETRY_STATUSES:
                raise ModelAPIError(f"The model API returned HTTP {resp.status_code}: {resp.text[:300]}")
            last_error = f"HTTP {resp.status_code}"
            resp.close()
        if attempt < _MAX_ATTEMPTS - 1:
            log.warning("Model API call failed (%s); retrying", last_error)
            time.sleep(2**attempt)
    raise ModelAPIError(f"The model API failed after {_MAX_ATTEMPTS} attempts: {last_error}")


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class ChatTurn:
    """Filled in while the reply streams; complete once the iterator ends."""

    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


def chat_stream(
    settings: Settings, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None, turn: ChatTurn
) -> Iterator[str]:
    """Yield text as it arrives and collect text and tool calls on `turn`."""
    payload: dict[str, Any] = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": settings.llm_temperature,
        "max_tokens": settings.llm_max_tokens,
        "stream": True,
    }
    if tools:
        payload["tools"] = tools
    if settings.llm_disable_thinking:
        # Qwen "thinking" adds seconds before the first word and isn't needed for kitchen questions.
        payload["chat_template_kwargs"] = {"enable_thinking": False}

    calls: dict[int, ToolCall] = {}
    resp = _post(f"{settings.llm_base_url}/chat/completions", settings.llm_api_key, payload, timeout=90, stream=True)
    try:
        with resp:
            for line in resp.iter_lines():
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    break
                choices = json.loads(data).get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                for part in delta.get("tool_calls") or []:
                    index = part.get("index", 0)
                    call = calls.setdefault(index, ToolCall(part.get("id") or f"call_{index}", "", ""))
                    function = part.get("function") or {}
                    call.name += function.get("name") or ""
                    call.arguments += function.get("arguments") or ""
                if delta.get("content"):
                    turn.text += delta["content"]
                    yield delta["content"]
    except (requests.RequestException, ValueError) as exc:
        raise ModelAPIError("The connection to the model was interrupted.") from exc
    turn.tool_calls = [calls[i] for i in sorted(calls)]


def embed(settings: Settings, texts: list[str]) -> list[list[float]]:
    vectors: list[list[float]] = []
    for start in range(0, len(texts), settings.embedding_batch_size):
        batch = texts[start : start + settings.embedding_batch_size]
        resp = _post(
            f"{settings.embedding_base_url}/embeddings",
            settings.embedding_api_key,
            {"model": settings.embedding_model, "input": batch},
            timeout=120,
        )
        try:
            items = sorted(resp.json()["data"], key=lambda item: item.get("index", 0))
            batch_vectors = [item["embedding"] for item in items]
        except (KeyError, TypeError, ValueError) as exc:
            raise ModelAPIError("Unexpected embeddings response shape.") from exc
        if len(batch_vectors) != len(batch):
            raise ModelAPIError(f"Embeddings API returned {len(batch_vectors)} vectors for {len(batch)} inputs.")
        if any(len(vector) != settings.embedding_dimensions for vector in batch_vectors):
            raise ModelAPIError(
                f"The embedding model's vector length doesn't match EMBEDDING_DIMENSIONS "
                f"({settings.embedding_dimensions}). Update it and use a new AZURE_SEARCH_INDEX_NAME."
            )
        vectors.extend(batch_vectors)
    return vectors


def clean_transcript(text: str) -> str:
    """Qwen3-ASR can answer "language English<asr_text>How hot?"; keep only what was said."""
    said = " ".join(text.rsplit("<asr_text>", 1)[-1].replace("</asr_text>", " ").split())
    return said if re.search(r"[A-Za-z0-9]", said) else ""  # silence can come back as a stray "嗯。"


def transcribe(settings: Settings, wav: bytes) -> str:
    """Turn a short WAV clip into text. A failure isn't retried: a late answer is worse than asking the cook to repeat it."""
    request = {
        "headers": {"Authorization": f"Bearer {settings.asr_api_key}"},
        "files": {"file": ("speech.wav", wav, "audio/wav")},
        "data": {"model": settings.asr_model, "response_format": "json"},
        "timeout": (5, 20),
    }
    url = f"{settings.asr_base_url}/audio/transcriptions"
    try:
        try:
            resp = _http.post(url, **request)
        except requests.ConnectionError:  # usually a kept-open connection that the other side closed while idle
            resp = _http.post(url, **request)
        if not resp.ok:
            raise ModelAPIError(f"The speech API returned HTTP {resp.status_code}: {resp.text[:300]}")
        return clean_transcript(resp.json()["text"])
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        raise ModelAPIError(f"The speech API failed: {type(exc).__name__}") from exc
