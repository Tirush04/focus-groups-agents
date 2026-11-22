# CLAUDE.md — Focus Groups Agents

> Sections 1–4 are adapted from [multica-ai/andrej-karpathy-skills](https://github.com/multica-ai/andrej-karpathy-skills) (MIT).

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.

---

## 5. Project rules — Focus Groups Agents

A synthetic focus-group app: brief → persona panel → moderated multi-round discussion → report → 1:1 persona interviews.
Inspired by MiroFish (666ghj/MiroFish, AGPL-3.0) — **ideas only; never copy its code.**

- **Stack:** `backend/` FastAPI + `anthropic` (AsyncAnthropic) + SQLModel/SQLite + SSE · `frontend/` Vite + React + TS + Tailwind.
- **Providers:** `PROVIDER=anthropic|gemini`. `app/llm.py` has `LLM` (Claude) and `GeminiLLM` (Gemini free tier, via
  google-genai's Interactions API) with the same `parse`/`stream_text` interface — keep them interchangeable.
- **Model:** one `MODEL` setting (default `claude-opus-5-5`; `gemini-3.5-flash-lite` for Gemini). Effort per call site: persona `low`, moderator `medium`, report `high`.
  Never send `thinking` (always on), assistant prefill, or forced `tool_choice` — all 400 on Opus 5.5.
- **Structured output** via `client.messages.parse(output_format=...)`; streaming via `client.messages.stream()`.
- **Always check `stop_reason`** before reading content. Every LLM call goes through `app/llm.py` (cost tracking + budget cap).
- **Tests never hit the real API** — use the fake client in `tests/conftest.py`. Live runs cost money: ask the user first.
- **Size budget:** backend ≲1,200 lines, frontend ≲1,000 lines (excluding tests). If a change grows past it, simplify.
- **Per-step loop:** failing test → minimal code → green → review (`requesting-code-review` skill) → verify (`verification-before-completion`) → commit.
- **Commands** (from `backend/`): `.venv/Scripts/python -m pytest -q` · `.venv/Scripts/python -m ruff check .`
  (from `frontend/`): `npm test` · `npm run build` · `npx playwright test`
