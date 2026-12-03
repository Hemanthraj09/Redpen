"""Run one real text check and one transcription against the local model."""

import argparse
import sys
from pathlib import Path
from time import perf_counter
from typing import Literal

from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.config import OLLAMA_MODEL
from app.llm import LocalModel, LocalModelError
from app.transcribe import transcribe


class Ping(BaseModel):
    status: Literal["ready"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--save-raw", type=Path)
    args = parser.parse_args()
    start = perf_counter()
    try:
        LocalModel().generate(Ping, "Language: en. Report readiness in JSON.", "Return ready.")
        print(f"{OLLAMA_MODEL} text OK {perf_counter() - start:.2f} s", flush=True)
        page = transcribe(args.image.read_bytes(), use_cache=False)
        if not page.transcription.problem.raw.strip() or not page.transcription.steps:
            raise LocalModelError("Image returned no question or working lines.")
        if args.save_raw:
            args.save_raw.parent.mkdir(parents=True, exist_ok=True)
            args.save_raw.write_bytes(page.raw.encode("utf-8"))
        print(f"{OLLAMA_MODEL} image OK {page.elapsed:.2f} s", flush=True)
    except (LocalModelError, OSError, ValueError) as exc:
        parser.exit(1, f"Check failed: {exc}\n")


if __name__ == "__main__":
    main()
