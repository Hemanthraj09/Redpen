"""Schema-validated requests to the local Ollama server."""

import base64
from time import sleep
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from .config import OLLAMA_CHAT_URL, OLLAMA_MODEL

T = TypeVar("T", bound=BaseModel)


class LocalModelError(RuntimeError):
    """A provider error that can be shown without logging the request."""


class LocalModel:
    def generate(self, schema: type[T], system: str, prompt: str, *,
                 image: bytes | None = None, temperature: float = 0) -> tuple[T, str]:
        user = {"role": "user", "content": prompt}
        if image is not None:
            user["images"] = [base64.b64encode(image).decode("ascii")]
        # https://docs.ollama.com/api/chat accepts image bytes and JSON Schema in one request.
        body = {"model": OLLAMA_MODEL, "messages": [{"role": "system", "content": system}, user],
                "format": schema.model_json_schema(), "stream": False, "think": False,
                "options": {"temperature": temperature, "num_ctx": 8192}}
        # Disable environment proxies and redirects so both attempts stay on the laptop.
        with httpx.Client(trust_env=False, follow_redirects=False,
                          timeout=httpx.Timeout(120.0, connect=3.0)) as client:
            for attempt in range(2):
                try:
                    response = client.post(OLLAMA_CHAT_URL, json=body)
                    response.raise_for_status()
                    envelope = response.json()
                    if envelope.get("model") != OLLAMA_MODEL or not envelope.get("done"):
                        raise ValueError("Unexpected model or incomplete response")
                    raw = envelope["message"]["content"]
                    return schema.model_validate_json(raw, strict=True), raw
                except httpx.ConnectError:
                    raise LocalModelError("Local Ollama is unreachable. Start ollama serve.") from None
                except httpx.HTTPStatusError as exc:
                    status = exc.response.status_code
                    if status == 404:
                        raise LocalModelError(f"Local model unavailable. Run ollama pull {OLLAMA_MODEL}.") from None
                    if attempt or (status != 429 and status < 500):
                        raise LocalModelError(f"Local Ollama returned HTTP {status}. Check ollama ps.") from None
                    sleep(1)
                except httpx.RequestError:
                    if attempt:
                        raise LocalModelError("Local Ollama timed out or disconnected twice.") from None
                except (ValidationError, ValueError, TypeError, KeyError, AttributeError):
                    if attempt:
                        raise LocalModelError("Local model returned invalid JSON after one retry.") from None
        raise LocalModelError("Local generation failed.")
