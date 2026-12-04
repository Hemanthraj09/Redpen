# Redpen

Redpen is a local web prototype for Class 10 maths students working through equations, algebraic/trigonometric expressions, right-triangle proofs, statistics, and probability. A student uploads one photo of a question and their handwritten attempt, confirms or edits the verbatim transcription, and lets SymPy check every line to locate the first step that breaks. Instead of printing the full solution, Redpen circles that line in red ink and guides the student to discover and repair the mistake themselves through a counterexample probe and a structured hint ladder.

> **Tip:** Please use headphones while watching the demo video.

- **Demo video:** [Watch demo video (Redpen.mp4)](./Redpen.mp4) _(18.88 MB, committed in repo; in the demo, Student B's replies were scripted to walk through the full hint ladder—transcription, SymPy verification, and tutor hints are live.)_

---

## What to try first

Start Redpen (`bash run.sh`), open **http://127.0.0.1:8000**, and upload any of the sample handwritten photos in `eval/Test-cases/`. _Note: the first transcription of a new photo runs locally on `qwen3.5:4b` and takes ~6–17 s; repeated uploads hit the SHA-256 cache instantaneously._

| Sample photo (`eval/Test-cases/`) | Topic | Expected outcome |
|---|---|---|
| `01_missing.jpg` | Quadratic `(x + 3)^2 = 25` (missing `6x`) | Circles **line 2** (`square_expansion`), guides via `x = 1` probe (`16` vs `10`) and R1–R5 ladder |
| `02_correct.jpg` | Quadratic `x^2 - 5x + 6 = 0` (all correct) | Verifies every line and lands on **Solved** immediately |
| `cubic2.jpg` _(tap Rotate left once)_ | Cubic `x^3 - 4x = 0` (divided by `x`) | Catches **lost root** (`x = 0`) on line 2 with a yes/no root-check probe |
| `sqrt1.jpg` | Radical equation (extraneous root `20`) | Passes forward squaring, then flags extraneous root on final substitution |
| `trig1.jpg` | Right triangle (`tan A = 4/3`, find `sin A + cos A`) | Verifies SOH-CAH-TOA + Pythagoras and lands on **Solved** |
| `prob1.jpg` _(tap Rotate left once)_ | Two dice (`6 + 6 = 12` instead of `36`) | Circles **line 1** (`counting_outcomes`), guides repair to `36` and `5/36` |
| `stat3.jpg` _(tap Rotate right once)_ | Step-deviation mean (omitted `× h`) | Circles **line 1** (`stats_formula`), guides adding `* h` to reach `47` |

---

## Setup and run locally

### Requirements
- **Python 3.11+**
- **Node.js 22.12+** and **npm**
- **Bash** (Git Bash on Windows, or Bash on macOS/Linux)
- **Ollama** running locally with `qwen3.5:4b` (no cloud API key or billing required)

### 1. Install Ollama and pull the local model
On Windows:
```bash
winget install --exact --id Ollama.Ollama --source winget
ollama pull qwen3.5:4b
```
On macOS/Linux: install from https://ollama.com/download, then run `ollama pull qwen3.5:4b` _(note: the first pull is a large multi-gigabyte model download)_.

Make sure Ollama is serving on `http://127.0.0.1:11434` (start the Ollama app or run `ollama serve`). Verify with:
```bash
ollama list
```

### 2. Run Redpen (single-server mode)
From the repository root:
```bash
bash run.sh
```
`run.sh` creates `.venv`, installs backend dependencies, builds the React frontend into `frontend/dist/`, and starts FastAPI at **http://127.0.0.1:8000** (health check at `/api/health`).

### Two-terminal development mode
Terminal 1 (backend with reload):
```bash
.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --reload   # Windows
# or .venv/bin/python -m uvicorn app.main:app --app-dir backend --reload    # macOS/Linux
```
Terminal 2 (Vite dev server with `/api` proxy):
```bash
cd frontend && npm run dev
```

### Run offline tests and CLI checks
```bash
# from the repo root, after `bash run.sh` has created .venv
source .venv/bin/activate          # Git Bash on Windows: source .venv/Scripts/activate
(cd backend && python -m pytest -q)                               # 219 offline tests
python scripts/check_ollama.py eval/Test-cases/01_missing.jpg     # live text + image check
(cd backend && python -m app.transcribe ../eval/Test-cases/01_missing.jpg)
python eval/run_eval.py                                           # smoke-test eval (requires eval/expected.json)
```

---

## Approach

### Five design principles
1. **SymPy decides correctness; the LLM never judges maths.** Every step transition, probe value, right-triangle check, and final-answer substitution is computed symbolically and deterministically. The language model is used only to transcribe handwriting, phrase hints warmly, and classify free-text replies.
2. **`uncertain` is a first-class outcome.** Unparseable syntax, unclear handwriting, `ConditionSet`, `None`, or a SymPy timeout (> 3 s) yields `uncertain`, never `broken`. Redpen asks the student what they did rather than falsely flagging valid work.
3. **Transcribe verbatim and let the student confirm.** Vision models often silently repair student errors while reading them. Redpen instructs the model to preserve mistakes verbatim, caches raw outputs by image SHA-256 hash, lets the student orient sideways photos on Upload (**Rotate left / Rotate right**), and always shows an editable Confirm screen (with live KaTeX previews and one-click **÷ Merge below** for split stacked fractions) before any verification runs.
4. **Never reveal before the last rung.** Two layers enforce this: least-knowledge prompting (R1–R4 prompts omit forbidden facts like the corrected line, missing term, constant answer, and final roots) and a deterministic post-generation leak check with one retry and templated fallbacks.
5. **The student's reply drives the next move.** Progression uses an explicit reply-state transition table rather than a fixed "N wrong tries" counter.

### Architecture

![Redpen architecture diagram](./Redpen_Architecture_diagram.png)

All model requests are isolated in `backend/app/llm.py` using Ollama's `/api/chat` structured JSON-schema endpoint (`stream: false`, `think: false`, proxies and redirects disabled so traffic stays on `127.0.0.1`).

### Why local Ollama (`qwen3.5:4b`) instead of a hosted Gemini API?
- **Local-only runtime:** Running `qwen3.5:4b` locally over Ollama keeps handwritten photos on the laptop (`127.0.0.1`), avoids daily API quotas, and requires no API key to run or review.
- **Trade-off & swap boundary:** A 4B local model reads messy handwriting less accurately than a hosted frontier model—which is why the Confirm screen, Rotate controls, and **÷ Merge below** are first-class features. Because every LLM call goes through `backend/app/llm.py`, a larger hosted model can be swapped in cleanly in one file later without changing SymPy verification, the hint ladder, or the leak checker.

---

## How the verifier works

Each confirmed line is parsed with a token-whitelisted plain-text grammar (`^` powers, implicit multiplication like `2x` and `x(x+3)`, `sqrt`/`√`, `pi`/`π`, exact degrees `30°`/`45°`/`60°`, trig functions `sin`/`cos`/`tan`/`sec`/`csc`/`cot`, `±`, unicode `× ÷ −`, stacked fractions `//`, stray LaTeX wrappers, and root statements like `x = 2 or x = 3` or `x = (5 ± 1)/2`) and verified deterministically by SymPy:

| Step kind | Example | Deterministic check |
|---|---|---|
| `EQUATION` | `x^2 - 5x + 6 = 0`, `2x^3 - 8x = 0`, `sqrt(x + 4) = x - 2`, `sin(theta) = 12/13` | Compares real solution sets of the nearest earlier parseable line and the current line via `solveset` over each side's continuous real domain (plus single-trig atomic solving and radical-squaring checks). |
| `EXPRESSION` | `(1 - cos^2 A) / sin A`, `2 tan^2 45° + cos^2 30° - sin^2 60°` | Checks symbolic equivalence with `trigsimp`/`(left - right).equals(0)`, including bare expression chains and `E = rewrite` steps. |
| `EXPRESSION chain` | `25 - 24 = 1` | Checks every `=` segment with `(left - right).equals(0)`. |
| `ROOTS` | `x = 2 or x = 3` | Compares claimed finite roots against the last accepted equation, and substitutes every root into the original equation for the final check (catching extraneous roots from squaring). |
| **Right-triangle proof** (`triangle.py`) | `tan A = 4/3`, `opp = 4k`, `adj = 3k`, `hyp = sqrt(16k^2 + 9k^2) = 5k` | Activates only when a trig ratio is given and side names (`opp`/`adj`/`hyp`/`perp`/`base`) appear; verifies SOH-CAH-TOA ratios, Pythagoras, scale factor `k` (or concrete sides), continuations, and target expression. |
| **Statistics** (`stats.py`) | Grouped mean/median/mode, step-deviation `x̄ = a + (Σfᵢuᵢ/Σfᵢ) × h`, cumulative frequency | Computes exact rational class marks, cumulative frequencies, `N/2`, median/modal class, and target mean/median/mode in SymPy; flags missing formula factors (such as `* h`) and arithmetic slips. |
| **Probability** (`probability.py`) | Dice, coins, coloured balls/marbles, 52-card deck, complement `1 - P(E)` | Enumerates exact finite sample spaces and favourable events; checks total outcomes, listed event outcomes, and exact `P(E) = favourable / total` ratios. |

Additional verifier safeguards:
- **No Python `==` for equivalence:** mathematical equivalence uses `(left - right).equals(0)` / solution-set comparison (structural checks like `expr == sp.expand(expr)` appear only in the leak checker's expanded-form test). Verified by a mutation test that fails if `==` replaces symbolic equivalence.
- **Explicit `π` approximations & word problems:** when a question explicitly states `π = 22/7` or `π = 3.14`, SymPy substitutes that rational value; word problems with prose setup lines anchor on the first single-variable equation; verified formula reminders (e.g. `sin^2 θ + cos^2 θ = 1`) pass without dropping the active equation anchor.
- **Timeouts:** every symbolic check executes inside a warm spawned worker process (`verifier/bounded.py`) behind a 3-second wall-clock deadline; timeouts or exceptions kill and recycle the worker and return `uncertain`.
- **Reason codes & probes:** proven breaks are classified deterministically (`lost_root`, `extra_root`, `square_expansion`, `bad_factorisation`, `sign_error`, `arithmetic_slip`, `trig_ratio`, `counting_outcomes`, `probability_formula`, `stats_formula`, `unclassified_break`). When one side changes, Redpen picks the first small integer from `(1, 2, -1, 3, -2, 0)` (or standard angles `45°, 30°, 60°, 0°` for variable trig expressions) where the two sides evaluate to different values—skipping values like `0` that hide a missing cross-term. When both sides change or a root is dropped/added, Redpen generates a root-check yes/no probe using an actual witness root (preferring non-negative integer/rational witnesses).

---

## How the tutor works

### Hint ladder (R1–R5)
| Rung | Goal | Facts sent to LLM | Student input |
|---|---|---|---|
| **R1 Locate** | Point to line *k* and ask whether it follows from the line above | Line numbers and student's two lines only | Corrected line (with KaTeX preview) or text reply |
| **R2 Concept** | Name the concept area from a deterministic map | + concept phrase only | Free text (or jump to corrected line) |
| **R3 Probe** | Have the student test a SymPy-chosen number or standard angle | + probe value & expressions (never computed answers) | Two number fields or two Yes/No controls |
| **R4 Reframe** | Walk through a deterministic alternate representation (2 micro-steps) | + reframe prompt only | Free text (or jump to corrected line) |
| **R5 Reveal** | Show the SymPy-verified corrected line + one-sentence reason (refused as `uncertain` if SymPy cannot verify a concrete repair) | + corrected line | Corrected line to continue from |

### Reply states and transitions
- **Deterministic checks (no LLM):** `corrected_line` and `next_line` are verified by SymPy; `probe_values` and `probe_yesno` are checked against SymPy's computed numbers/booleans. Two arithmetic slips on a numeric probe first try a smaller value, then show the computed values and ask why they differ.
- **Free-text replies (the one LLM judgement):** the reply classifier is the **only place** the LLM makes a judgement, mapping free text into `NO_IDEA` (advance one rung), `ASKS_FOR_ANSWER` (advance one rung up to R4; stall at R4), `ANSWERED` with `explained` / `unexplained` / `none`, or `OTHER` (re-ask; two stalls advance one rung). It is **advisory only**—every mathematical repair is strictly gated by SymPy. The 8 offline cases (`R01`–`R08`) use a fake LLM to test routing logic only; classifier accuracy on `qwen3.5:4b` has not been measured.
- **Leak check & templates:** every R1–R4 tutor message is checked against the corrected line, any already-expanded expression equivalent to the corrected side, the missing difference term, bare constant answers, and the final roots (while allowing quotes of the student's own lines and unexpanded product reframes like `(x+3)(x+3)`). On a leak, Redpen retries once and then falls back to a hand-written template for that rung, so the app still functions even if Ollama is unavailable.

---

## Limits and status

| Feature | Status | Notes |
|---|---|---|
| One-variable equations (quadratics, linear, cubic, `sqrt`, `π`, word-problem equations) | **Works** | Verified symbolically by SymPy, including explicit `π = 22/7` / `3.14` overrides, radical-squaring extraneous-root checks, and consecutive separate-line roots (`x = 2` then `x = 3`). Subscripted roots (`x₁ = 3`, `x₂ = 2`) stay `uncertain` (no false flag). |
| Bare algebraic & trigonometric expressions (expansion, factorisation, identities, exact degrees) | **Works** | Checked with `trigsimp`/symbolic equivalence, identity-note skipping, and standard-angle (`45°/30°/60°/0°`) probes. |
| Right-triangle SOH-CAH-TOA + Pythagoras proofs | **Works** | Isolated verifier (`triangle.py`) handles `opp`/`adj`/`hyp`/`perp`/`base` with scale factor `k` or concrete lengths. |
| Class 10 Statistics (grouped mean/median/mode, step-deviation, ungrouped) | **Partial** | Exact rational SymPy verifier (`stats.py`) checks class marks, cumulative frequencies, median/modal class, step-deviation `* h`, and arithmetic steps. _Thin live coverage: smoke-tested on 3 handwritten photos (`stat1`–`stat3`) + offline unit tests._ |
| Class 10 Probability (dice, coins, balls, 52-card deck, complement) | **Partial** | Exact finite sample-space verifier (`probability.py`) checks total outcomes, listed outcomes, and exact `P(E)` ratios. _Thin live coverage: smoke-tested on 2 handwritten photos (`prob1`–`prob2`) + offline unit tests._ |
| Continuation after repairing a line + final-answer check | **Works** | Reuses the same verifier; checks final roots/values against the original question. |
| Verbatim transcription + Confirm/Edit screen + SHA-256 cache | **Works** | Includes pre-upload **Rotate left / Rotate right**, one-click **÷ Merge below**, and instant cached repeats. |
| Hint ladder (R1–R5), counterexample probes, leak check, templated fallbacks | **Works** | Verified across 219 offline tests and live local Ollama sessions (full R1–R5 ladder works from templates even if Ollama is down). |
| Other Class 10 topics (AP, coordinate geometry, 2-variable systems, geometry) | **Not attempted (falls back to `uncertain`)** | No dedicated symbolic verifier; numeric arithmetic chains still check in SymPy, and unverified symbolic/geometric steps enter `blocked_uncertain` (clarifying questions) rather than guessing. Non-maths photos return `out_of_scope`. |
| Sideways phone photos, tall double-fractions, HEIC uploads | **Partial** | EXIF-stripped sideways photos rotate upright on Upload (**Rotate left / Rotate right**); split stacked fractions combine in one click via **÷ Merge below** on Confirm; non-JPEG/PNG uploads (such as raw iPhone HEIC) return a clean `422` message. |
| Ambiguous handwriting detection (`unclear` + `alt_readings`) | **Partial** | Local `qwen3.5:4b` tends to be over-confident on mildly ambiguous glyphs and marks them `clear`; the Confirm screen lets the student fix any misread sign before verification. |
| Local model phrasing & latency | **Partial** | `qwen3.5:4b` runs fully offline (~6–17 s first transcription, <0.05 s cached, ~2–4 s per tutor turn on laptop hardware). |
| Word-problem root rejection & rounded decimal roots | **Partial** | Dropping a physically invalid negative root (e.g. `x = 16 or x = -17` → `x = 16`, `"-18 rejected"`) currently flags `lost_root` because SymPy checks algebraic solution sets without prose domain constraints. Rounded decimals for irrational roots (e.g. `x = 2.41` for `1 + √2`) fail exact rational substitution; exact surd forms (`x = 1 ± √2`) pass. |
| Quadratic formula / discriminant step-specific detector (`formula_misuse`) | **Not attempted** | Valid discriminant arithmetic (`D = (-5)^2 - 4(1)(6) = 1`) and exact root lines (`x = (5 ± 1)/2`) pass with zero false flags; multi-variable setup lines (`D = b^2 - 4ac`, `a = 1, b = -5, c = 6`) stay `uncertain` rather than falsely flagging `broken`. |
| Multi-variable symbolic elimination proofs, geometry diagrams | **Not attempted** | Symbolic steps beyond the deterministic verifiers enter `blocked_uncertain` (clarifying questions) rather than guessing; non-maths photos return out-of-scope. |
| Accounts, database, session history, multi-question pages, photo bounding boxes | **Not attempted** | Intentionally excluded to keep the prototype focused and inspectable. |

---

## Evaluation

Redpen ships with:
1. **Offline test suite (`(cd backend && python -m pytest -q)`):** **219 passed** (~24 s total, zero network), organized across 8 test modules (exact counts verified via `pytest --collect-only -q`):
   - `tests/test_verifier.py` (**72**): core quadratic transition/report/timeout fixtures (`V01`–`V29`), probes (`PR1`–`PR4`), final checks (`F1`–`F3`), quadratic-formula discriminant chains & anchor preservation, valid-but-unusual quadratic paths, separate-line roots lookahead & `lost_root` guards, rational/surd/arrow/variable-chain cases, and `==` mutation safety.
   - `tests/test_tutor.py` (**43**): leak checks (`L01`–`L10` + punctuation regressions + fallback-template & `lost_root` leak safety), reply classification (`R01`–`R08` with a fake LLM), ladder transitions & `FakeLLM` fast/confused student paths (`T01`–`T16`), prompt-privacy assertions, Ollama-down upload/stale-session error checks, and FastAPI routes.
   - `tests/test_w1a.py` (**39**): linear, cubic, `sqrt`, `π`/`22/7`/`3.14`, radical squaring + extraneous roots, word-problem anchoring, stray LaTeX handling, and extended leak checks (`L11`–`L23`).
   - `tests/test_w1b.py` (**42**): bare algebraic/trig expressions, exact degrees, trig identities, stacked `//` fractions, single-trig equations, heights & distances word problems, constant `arithmetic_slip`, and trig leak checks (`L24`–`L30`).
   - `tests/test_triangle.py` (**11**): right-triangle SOH-CAH-TOA + Pythagoras proofs, 5 mistake types, R1–R5 repair + continuation, and non-interference with identity-only trig.
   - `tests/test_stats_prob.py` (**9**): Class 10 probability (dice, coins, balls, cards, complement, verbatim-raw protection), statistics (grouped mean/median/mode, step-deviation missing `* h`, ungrouped mean), and general `class10_maths` non-refusal.
   - `tests/test_transcribe.py` (**2**): verbatim caching, EXIF transpose, and Ollama retry/payload handling.
   - `tests/test_eval.py` (**1**): eval harness scoring and `--include-heldout` isolation.
2. **Handwritten smoke-test harness (`eval/run_eval.py`) & sample set (`eval/Test-cases/`):** The repo includes the harness (`eval/run_eval.py`, verified offline by `tests/test_eval.py`) and 21 handwritten notebook photos in `eval/Test-cases/` (quadratics, cubics, `sqrt`, `π`, trig, right-triangle proofs, statistics, and probability) that were exercised live against Ollama + SymPy during development (summarized in **What to try first** above). **What is not in the repo:** a labelled `eval/expected.json` ground-truth file, a held-out split, and a generated `eval/RESULTS.md` report have not been added yet, so no quantitative OCR/break accuracy number is claimed. Supplying an `eval/expected.json` pointing to `Test-cases/<photo>` lets `python eval/run_eval.py` compute step exact-match, first-broken-step match, false flags, and uncertain counts separately.

---

## Credits

- **Backend:** [SymPy](https://www.sympy.org/), [FastAPI](https://fastapi.tiangolo.com/), [Uvicorn](https://www.uvicorn.org/), [Pydantic](https://docs.pydantic.dev/), [Pillow](https://python-pillow.org/), [HTTPX](https://www.python-httpx.org/), [pytest](https://docs.pytest.org/), [python-dotenv](https://github.com/theskumar/python-dotenv), [python-multipart](https://multipart.fastapiexpert.com/).
- **Frontend:** [React](https://react.dev/), [TypeScript](https://www.typescriptlang.org/), [Vite](https://vite.dev/), [Tailwind CSS](https://tailwindcss.com/), [Framer Motion](https://motion.dev/), [KaTeX](https://katex.org/), [Lucide React](https://lucide.dev/), and [Fontsource](https://fontsource.org/) (`Newsreader`, `IBM Plex Sans`, `IBM Plex Mono`, `Caveat`).
- **Local model runtime:** [Ollama](https://ollama.com/) (`qwen3.5:4b`, [Ollama Chat & Vision API](https://docs.ollama.com/capabilities/vision)).
- **AI coding tools:** AI coding assistants were used during development for scaffolding, code generation, and test drafting; all architectural decisions, verification rules, and final reviews are understood and owned by the author.
