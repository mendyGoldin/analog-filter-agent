# Agent Rules: analog-filter-agent

- Follow `.github/agents/filter-designer.agent.md`, `.github/skills/filter-rules/SKILL.md`, `.github/skills/e12-verify/SKILL.md`, and `GLOSSARY.md`.
- Treat `docs/spec.md` and `spec.json` as the source of truth for filter and verification criteria.
- Never edit, delete, rename, or skip any committed test under `tests/`.
- Keep `score.py` offline with zero LLM calls and enforce `RUN_BUDGET` (default `12`).
- Append one dated line per week to `docs/disclosure.md`.
