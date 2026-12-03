"""Offline checks on image transport, retry behavior and untouched cached text."""

import json
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from PIL import Image

from app import llm
from app import transcribe as reader
from app.models import Transcription

RAW = """{ "problem": {"raw":"p","normalized":"y² = 4","topic":"quadratic_equation","legibility":"clear"},
"steps":[{"index":1,"raw":"y = 4","normalized":"y = 4","legibility":"unclear","alt_readings":["y = 9"]}],
"notes":"", "final_answer":null }"""


def test_cache_is_verbatim(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reader, "CACHE", tmp_path)
    calls = []

    class FakeLLM:
        def generate(self, schema, system, prompt, *, image):
            calls.append((system, prompt))
            with Image.open(BytesIO(image)) as im:
                assert max(im.size) == 1600
                assert not im.getexif()
            return schema.model_validate_json(RAW), RAW

    buffer = BytesIO()
    Image.new("RGB", (2500, 700), "white").save(buffer, "JPEG")
    data = buffer.getvalue()
    one = reader.transcribe(data, model=FakeLLM())
    two = reader.transcribe(data, model=FakeLLM())
    assert not one.cached and two.cached and one.raw == two.raw == RAW and len(calls) == 1
    assert list(tmp_path.rglob("*.json"))[0].read_bytes() == RAW.encode()


def test_local_retry_and_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    requests = []
    client_class = httpx.Client

    def handle(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        requests.append(payload)
        assert str(request.url) == "http://127.0.0.1:11434/api/chat"
        assert payload["model"] == "qwen3.5:4b"
        assert payload["messages"][-1]["images"] == ["YWJj"]
        assert set(payload["messages"][-1]) == {"role", "content", "images"}
        text = "bad json" if len(requests) == 1 else RAW
        return httpx.Response(200, json={"model": "qwen3.5:4b", "done": True, "message": {"content": text}})

    monkeypatch.setattr(llm.httpx, "Client", lambda **kwargs: client_class(
        transport=httpx.MockTransport(handle), **kwargs))
    data, raw = llm.LocalModel().generate(Transcription, reader.SYSTEM, reader.PROMPT, image=b"abc")
    assert len(requests) == 2 and data.steps[0].raw == "y = 4" and raw == RAW
