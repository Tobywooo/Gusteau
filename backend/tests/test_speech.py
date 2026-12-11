import types

import pytest
import requests

from gusteau import model_api
from gusteau.errors import ModelAPIError

SETTINGS = types.SimpleNamespace(asr_base_url="https://models.example/v1", asr_api_key="k", asr_model="asr")


@pytest.mark.parametrize("raw, said", [
    ("language English<asr_text>How hot should it be?", "How hot should it be?"),
    ("  Next.\n", "Next."),
    ("language None<asr_text>", ""),
    ("嗯。", ""),
])
def test_clean_transcript(raw, said):
    assert model_api.clean_transcript(raw) == said


def test_transcribe_sends_the_clip_and_key(monkeypatch):
    sent = {}

    def post(url, **kwargs):
        sent.update(url=url, **kwargs)
        return types.SimpleNamespace(ok=True, json=lambda: {"text": "Go back"})

    monkeypatch.setattr(model_api._http, "post", post)
    assert model_api.transcribe(SETTINGS, b"RIFF") == "Go back"
    assert sent["url"].endswith("/v1/audio/transcriptions") and sent["headers"]["Authorization"] == "Bearer k"
    assert sent["files"]["file"][1] == b"RIFF" and sent["data"]["model"] == "asr"


@pytest.mark.parametrize("response", [
    types.SimpleNamespace(ok=False, status_code=404, text="Not Found"),
    types.SimpleNamespace(ok=True, json=lambda: {"unexpected": 1}),
])
def test_transcribe_failures_are_model_errors(monkeypatch, response):
    monkeypatch.setattr(model_api._http, "post", lambda *a, **k: response)
    with pytest.raises(ModelAPIError):
        model_api.transcribe(SETTINGS, b"RIFF")


def test_transcribe_reconnects_once(monkeypatch):
    replies = [requests.ConnectionError("closed while idle"), types.SimpleNamespace(ok=True, json=lambda: {"text": "Next."})]

    def post(*args, **kwargs):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(model_api._http, "post", post)
    assert model_api.transcribe(SETTINGS, b"RIFF") == "Next."
