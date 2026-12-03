# AGENTS.md: Redpen (maths tutor prototype)

You are the builder. The owner (Hemanth) and a supervisor review every phase.

**Before doing anything, read:** `docs/HANDOFF.md` (spec), `docs/PLAYBOOK.md` (phases, amendments, fixtures; **its amendments override the handoff**), `docs/LLM_PROMPTS.md` (prompt drafts). If any is missing, stop and say so. Do not guess the spec.

## What this is
A web prototype for Class 10 students. A student uploads one photo (a quadratic-equation question plus their handwritten attempt). The app transcribes the attempt verbatim, verifies each line with SymPy, finds the first broken line, and guides the student to fix it with a counterexample probe and a hint ladder. It never gives the answer before the last rung.

## Hard rules
1. **Scope is frozen** (HANDOFF §2). Do not add features. List ideas under `PROPOSED ADDITIONS` in your report and do not build them.
2. **One phase at a time.** Do only the phase you were asked to do. Stop at its acceptance criteria and report.
3. **Minimal diffs.** Change only what the task needs. No drive-by refactors, renames or reformatting. No whole-file rewrites unless asked. Summarise each change by file.
4. **Correctness comes from SymPy only.** The LLM never decides whether a line is right. Never use Python `==` to test mathematical equivalence.
5. **All Gemini calls live in `backend/app/llm.py`.** Nowhere else imports the SDK.
6. **Least-knowledge prompting.** At each hint rung the LLM receives only the facts allowed at that rung (PLAYBOOK A3). Never send it the corrected line, the cross-term/difference or the final roots before R5.
7. **Secrets.** The key lives in `.env` only. Never print, log, echo, commit or paste it. Never read `.env` into your output.
8. **Do not run `git commit` or `git push`.** Hemanth does. Tell him what changed and suggest a commit message.
9. **Approved dependencies only.** Backend: fastapi, uvicorn, pydantic, sympy, google-genai, python-dotenv, pillow, python-multipart, pytest, httpx. Frontend: react, react-dom, typescript, vite, tailwindcss, framer-motion, katex, lucide-react, @fontsource packages. Anything else: ask first.
10. **Verify external APIs in current docs before coding** (Gemini model names and SDK call style change often). Put the doc URL in a code comment where a call shape is not obvious.
11. **Readability beats cleverness.** Small modules, short functions, a one-line "why" comment on every non-obvious decision. Hemanth must explain every line in an interview.
12. **No hard-coding to demo inputs.** Source files (outside `tests/`) must not special-case any sample problem, number or photo.
13. **Never present mocks as real.** Mark an item ✅ only when you ran it and saw it work. Paste the command and output as evidence.

## Layout (see HANDOFF §4.2)
`backend/app/{main,llm,models,transcribe}.py`, `backend/app/verifier/`, `backend/app/tutor/`, `backend/tests/`, `frontend/`, `eval/`, `scripts/`, `run.sh`.

## Commands (keep this section current)
- Install and run: `./run.sh`
- Backend tests: `cd backend && pytest -q` (must stay offline; no network in tests)
- Local model check: `python scripts/check_ollama.py <image>` (Ollama, `qwen3.5:4b`, localhost only).
- Transcribe one image: `cd backend && python -m app.transcribe <image> [--no-cache]`
- Smoke-test eval (after authoring `eval/expected.json`): `python eval/run_eval.py [--include-heldout] [--no-cache]`

## Conventions
- Python 3.11+, type hints everywhere, Pydantic models in `models.py` mirror HANDOFF §4.3 exactly.
- LLM output is always schema-validated; one retry on invalid JSON; then fall back to the templated message for that rung.
- Every SymPy call that can hang is bounded by a timeout (about 3 s). Timeout, `None`, `ConditionSet` or any exception means `uncertain`, never `broken`.
- Frontend: TypeScript strict, Tailwind utilities, Framer Motion for animation, KaTeX only for rendering maths.
- Tests: table-driven, fixtures in `backend/tests/fixtures/`. Use a `FakeLLM` for tutor tests.

## Report format (after every phase)
```
PHASE: <name>
| Item | Status | Evidence |
| ...  | ✅ / 🟡 / ❌ | command + output, test name, screenshot path |
✅ demonstrated. 🟡 written, not demonstrated. ❌ not working or not started.
FILES CHANGED: ...
DEVIATIONS from the spec: ...
RISKS / UNSURE: ...
PROPOSED ADDITIONS (not built): ...
SUGGESTED COMMIT MESSAGE: ...
NEXT (wait for instruction): ...
```
Also end every phase with a 10-line plain-English walkthrough of what you built and why, written for someone who must explain it to an interviewer.
