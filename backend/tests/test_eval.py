"""Offline tests for the eval/run_eval.py smoke-test harness."""

import importlib.util
import json
import sys
from pathlib import Path

from app.models import Transcription
from app.transcribe import Reading


def load_eval_module():
    path = Path(__file__).resolve().parents[2] / "eval" / "run_eval.py"
    spec = importlib.util.spec_from_file_location("run_eval", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules["run_eval"] = module
    spec.loader.exec_module(module)
    return module


def test_eval_metrics_and_heldout_isolation(tmp_path: Path) -> None:
    mod = load_eval_module()
    (tmp_path / "photos").mkdir()
    (tmp_path / "heldout").mkdir()
    for rel in ("photos/a.jpg", "photos/b.jpg", "heldout/h.jpg"):
        (tmp_path / rel).write_bytes(rel.encode())

    expected = {
        "cases": [
            {
                "photo": "photos/a.jpg",
                "split": "dev",
                "expected_steps": ["(x+3)^2 = 25", "x^2 + 9 = 25"],
                "expected_first_broken": 2,
                "expected_outcome": "broken",
            },
            {
                "photo": "photos/b.jpg",
                "split": "dev",
                "expected_steps": ["(x-2)(x-3) = 0", "x = 2 or x = 3"],
                "expected_first_broken": None,
                "expected_outcome": "ok",
            },
            {
                "photo": "heldout/h.jpg",
                "split": "heldout",
                "expected_steps": ["x^2 - 1 = 0"],
                "expected_first_broken": None,
                "expected_outcome": "ok",
            },
        ]
    }
    (tmp_path / "expected.json").write_text(json.dumps(expected), encoding="utf-8")

    fixtures = {
        b"photos/a.jpg": Transcription.model_validate({
            "problem": {"raw": "(x+3)^2=25", "normalized": "(x+3)^2=25", "topic": "quadratic_equation", "legibility": "clear"},
            "steps": [
                {"index": 1, "raw": "(x+3)^2=25", "normalized": "(x+3)^2=25", "legibility": "clear", "alt_readings": []},
                {"index": 2, "raw": "x^2+9=25", "normalized": "x^2+9=25", "legibility": "clear", "alt_readings": []},
            ],
            "final_answer": None, "notes": "",
        }),
        b"photos/b.jpg": Transcription.model_validate({
            "problem": {"raw": "x^2-5x+6=0", "normalized": "x^2-5x+6=0", "topic": "quadratic_equation", "legibility": "clear"},
            "steps": [
                {"index": 1, "raw": "(x-2)(x-3)=0", "normalized": "(x-2)(x-3)=0", "legibility": "clear", "alt_readings": []},
                {"index": 2, "raw": "x=2 or x=3", "normalized": "x=2 or x=3", "legibility": "clear", "alt_readings": []},
            ],
            "final_answer": {"raw": "x=2 or x=3", "normalized": "x=2 or x=3"}, "notes": "",
        }),
        b"heldout/h.jpg": Transcription.model_validate({
            "problem": {"raw": "x^2-1=0", "normalized": "x^2-1=0", "topic": "quadratic_equation", "legibility": "clear"},
            "steps": [
                {"index": 1, "raw": "x^2-1=0", "normalized": "x^2-1=0", "legibility": "clear", "alt_readings": []},
            ],
            "final_answer": None, "notes": "",
        }),
    }

    def fake_reader(data: bytes, *, use_cache: bool = True) -> Reading:
        tr = fixtures[data]
        return Reading(tr, tr.model_dump_json(), True, 0.01)

    outcomes, report = mod.run_eval(tmp_path, include_heldout=False, reader=fake_reader)
    assert len(outcomes) == 2
    assert all(o.first_broken_match and not o.false_flag for o in outcomes)
    assert sum(o.matched_steps for o in outcomes) == 4
    assert "heldout/h.jpg" not in report
    assert "Smoke test only" in report
    assert (tmp_path / "RESULTS.md").is_file()

    outcomes_all, report_all = mod.run_eval(tmp_path, include_heldout=True, reader=fake_reader)
    assert len(outcomes_all) == 3
    assert "heldout/h.jpg" in report_all
