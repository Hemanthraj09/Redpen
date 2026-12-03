# Redpen

Redpen is a local web prototype for Class 10 students working through one-variable quadratic equations. A student uploads a single photo of a question and their handwritten attempt, confirms or edits the verbatim transcription, and lets SymPy check every step to find the first line that breaks. Instead of printing the full solution, Redpen circles that line and guides the student to discover and repair the mistake themselves through a counterexample probe and a structured hint ladder.

- **Demo video:** _[Add link to ≤ 5 minute demo video before submission]_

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
cd backend && pytest -q                                   # 98 offline unit & integration tests
python scripts/check_ollama.py eval/photos/01_missing.jpg # Live text + image smoke check
cd backend && python -m app.transcribe ../eval/photos/01_missing.jpg
python eval/run_eval.py                                   # Runs smoke-test eval against eval/expected.json
```

---

## Approach

### Five design principles
1. **SymPy decides correctness; the LLM never judges maths.** Every step transition, probe number, and final-root check is computed symbolically and deterministically. The language model is used only to transcribe handwriting, phrase hints warmly, and classify free-text replies.
2. **`uncertain` is a first-class outcome.** Unparseable syntax, unclear handwriting, `ConditionSet`, `None`, or a SymPy timeout (> 3 s) yields `uncertain`, never `broken`. Redpen asks the student what they did rather than falsely flagging valid work.
3. **Transcribe verbatim and let the student confirm.** Vision models often silently repair student errors while reading them. Redpen instructs the model to preserve mistakes verbatim, caches raw outputs by image SHA-256 hash, and always shows an editable Confirm screen before any verification runs.
4. **Never reveal before the last rung.** Two layers enforce this: least-knowledge prompting (R1–R4 prompts omit forbidden facts like the corrected line, missing term, and final roots) and a deterministic post-generation leak check with one retry and templated fallbacks.
5. **The student's reply drives the next move.** Progression uses an explicit reply-state transition table rather than a fixed "N wrong tries" counter.

### Architecture
```text
Browser (React + TypeScript + Tailwind + Framer Motion + KaTeX)
  Upload photo ─► Confirm / edit lines ─► Tutor workspace ─► Solved / Out-of-scope
       │  REST / JSON
FastAPI backend (Python 3.11+, in-memory sessions, serves frontend/dist)
  POST /api/transcribe         ─► transcribe.py ─► llm.py (local Ollama qwen3.5:4b) + SHA-256 cache
  POST /api/session            ─► verifier/ (SymPy in a 3s-bounded worker; zero LLM calls)
  POST /api/session/{id}/reply ─► tutor/ (R1–R5 ladder, reply classifier, leak check, templates)
  GET  /api/health
```

All model requests are isolated in `backend/app/llm.py` using Ollama's `/api/chat` structured JSON-schema endpoint (`stream: false`, `think: false`, proxies and redirects disabled so traffic stays on `127.0.0.1`).

---

## How the verifier works

Each confirmed line is parsed with a restricted plain-text grammar (`^` powers, implicit multiplication like `2x` and `x(x+3)`, `sqrt`/`√`, `±`, unicode `× ÷ −`, and root statements like `x = 2 or x = 3` or `x = (5 ± 1)/2`) and classified into one of three kinds:

| Step kind | Example | Deterministic check |
|---|---|---|
| `EQUATION` | `x^2 - 5x + 6 = 0` | Compares real solution sets of the previous parseable line and the current line via `solveset` over each side's continuous real domain. |
| `EXPRESSION chain` | `25 - 24 = 1` | Checks every `=` segment with `(left - right).equals(0)`. |
| `ROOTS` | `x = 2 or x = 3` | Compares claimed finite roots against the last accepted equation, and substitutes into the original equation for the final check. |

- **No Python `==` for equivalence:** verified by a mutation check that temporarily replaces `(left - right).equals(0)` with `left == right` and confirms fixtures fail.
- **Timeouts:** every symbolic check executes inside a warm spawned worker process behind a 3-second wall-clock deadline; timeouts or exceptions kill and recycle the worker and return `uncertain`.
- **Reason codes & probes:** proven breaks are classified deterministically (`lost_root`, `extra_root`, `square_expansion`, `bad_factorisation`, `sign_error`, `arithmetic_slip`, `unclassified_break`). When one side of an equation changed, Redpen picks the first small integer from `(1, 2, -1, 3, -2, 0)` where the two sides evaluate to different values (skipping values like `0` that hide a missing cross-term). When both sides changed or a root was dropped/added, Redpen generates a root-check yes/no probe using an actual witness root.

---

## How the tutor works

### Hint ladder (R1–R5)
| Rung | Goal | Facts sent to LLM | Student input |
|---|---|---|---|
| **R1 Locate** | Point to line *k* and ask whether it follows from the line above | Line numbers and student's two lines only | Corrected line (with KaTeX preview) or text reply |
| **R2 Concept** | Name the concept area from a deterministic map | + concept phrase only | Free text (or jump to corrected line) |
| **R3 Probe** | Have the student test a SymPy-chosen number | + probe value & expressions (never computed answers) | Two number fields or two Yes/No controls |
| **R4 Reframe** | Walk through a deterministic alternate representation (2 micro-steps) | + reframe prompt only | Free text (or jump to corrected line) |
| **R5 Reveal** | Show the SymPy-verified corrected line + one-sentence reason | + corrected line | Corrected line to continue from |

### Reply states and transitions
- **Deterministic checks (no LLM):** `corrected_line` and `next_line` are verified by SymPy; `probe_values` and `probe_yesno` are checked against SymPy's computed numbers/booleans. Two arithmetic slips on a probe first try a smaller value, then show the computed values and ask why they differ.
- **Free-text replies:** classified into `NO_IDEA` (advance one rung), `ASKS_FOR_ANSWER` (advance one rung up to R4; stall at R4), `ANSWERED` with `explained` / `unexplained` / `none` (advisory only—repair is always gated by SymPy), or `OTHER` (re-ask; two stalls advance one rung).
- **Leak check & templates:** every R1–R4 tutor message is checked against the corrected line, any already-expanded polynomial equivalent to the corrected side, the missing difference term, and the final roots (while allowing product-form reframes like `(x+3)(x+3)`). On a leak, Redpen retries once and then falls back to a hand-written template for that rung, so the app still functions even if Ollama is unavailable.

---

## Limits and status

| Feature | Status | Notes |
|---|---|---|
| One-variable quadratics (factorisation, expansion, rearrangement, root-taking) | **Works** | Verified symbolically by SymPy across 53 verifier tests. |
| Continuation after repairing a line + final-root substitution check | **Works** | Reuses the same verifier; checks final roots against the original equation. |
| Verbatim transcription + Confirm/Edit screen + SHA-256 cache | **Works** | Cache avoids re-running inference on repeated photos. |
| Hint ladder (R1–R5), counterexample probes, leak check, templated fallbacks | **Works** | 44 tutor/transcribe/eval offline tests + live Ollama verification. |
| Ambiguous handwriting detection (`unclear` + `alt_readings`) | **Partial** | Local `qwen3.5:4b` tends to be over-confident on mildly ambiguous glyphs and marks them `clear`; the Confirm screen lets the student fix any misread line before verification. |
| Local model phrasing & latency | **Partial** | `qwen3.5:4b` runs fully offline (~6–17 s first transcription, 0.00 s cached, ~2–4 s per tutor turn on CPU/laptop GPU). |
| Quadratic formula / discriminant step-specific detector (`formula_misuse`) | **Not attempted** | Out of current cut; formula steps still pass/fail through general solution-set checks (`unclassified_break` if wrong). |
| Non-quadratic topics (linear pairs, trig, geometry, word-problem setup) | **Not attempted** | Explicitly refused with an out-of-scope message rather than guessing. |
| Accounts, database, history, multi-question pages, photo bounding boxes | **Not attempted** | Intentionally excluded to keep the prototype focused and inspectable. |

---

## Evaluation

Redpen ships with:
1. **Offline test suite (`cd backend && pytest -q`):** 98 fast tests (~8 s total, zero network) covering 29 verifier transition/report/timeout fixtures (`V01`–`V29`), 4 probe fixtures (`PR1`–`PR4`), 3 final-check fixtures (`F1`–`F3`), parser cases, 10 leak-check cases (`L01`–`L10` + punctuation regressions), 8 reply-classification cases (`R01`–`R08`), 16 transition & integration scenarios (`T01`–`T16`), prompt-privacy assertions, and eval harness tests.
2. **Handwritten smoke-test harness (`eval/run_eval.py`):** reads owner-authored labels in `eval/expected.json`, runs transcription + SymPy verification on `eval/photos/*` (and `eval/heldout/*` only when `--include-heldout` is passed), and writes `eval/RESULTS.md` reporting step-level transcription match, first-broken-step match, false flags, and uncertain counts separately. **This is a small smoke test (n=3 + 1 held-out), not an accuracy claim.**

---

## Credits

- **Backend:** [SymPy](https://www.sympy.org/), [FastAPI](https://fastapi.tiangolo.com/), [Uvicorn](https://www.uvicorn.org/), [Pydantic](https://docs.pydantic.dev/), [Pillow](https://python-pillow.org/), [HTTPX](https://www.python-httpx.org/), [pytest](https://docs.pytest.org/), [python-dotenv](https://github.com/theskumar/python-dotenv), [python-multipart](https://multipart.fastapiexpert.com/).
- **Frontend:** [React](https://react.dev/), [TypeScript](https://www.typescriptlang.org/), [Vite](https://vite.dev/), [Tailwind CSS](https://tailwindcss.com/), [Framer Motion](https://motion.dev/), [KaTeX](https://katex.org/), [Lucide React](https://lucide.dev/), and [Fontsource](https://fontsource.org/) (`Newsreader`, `IBM Plex Sans`, `IBM Plex Mono`, `Caveat`).
- **Local model runtime:** [Ollama](https://ollama.com/) (`qwen3.5:4b`, [Ollama Chat & Vision API](https://docs.ollama.com/capabilities/vision)).
- **AI coding tools:** AI coding assistants were used during development for scaffolding, code generation, and test drafting; all architectural decisions, verification rules, and final reviews are understood and owned by the author.
