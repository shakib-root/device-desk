# DeviceDesk

A desk and Meeting Room booking app, built by agents run from `scripts/drive.py`. Read only what your task needs:

- What to build: the spec, `gh issue view 1`. The plan: `devicedesk-plan.md`. Vocabulary: `GLOSSARY.md`. Decisions: `docs/adr/`.
- Check everything with `uv run python scripts/check.py` (ruff, pyright strict, import-linter, semgrep, no-comments, pytest). CI runs the same command.
- Code layout: one package per feature under `src/devicedesk/<feature>/`. A feature's public interface is its `__init__.py`; everything else in it is a `_private.py` module. Other features import only the public interface.
- No comments and no suppressions in code (`type: ignore`, `noqa`, `nosemgrep`, `pyright: ignore`). Say it in a name, a type or a test.
- Evidence for every pull request: `docs/process/evidence.md`.
- Verification and the Feature Map: `.claude/skills/verify-devicedesk/SKILL.md` (from ticket 01b on). That folder is a symlink to `verification/verify-devicedesk/`, because Claude Code refuses writes under `.claude/`. Read it through either path. Create and edit its files only at `verification/verify-devicedesk/`.
- How the driver runs, and how to stop it: `docs/process/driver.md`.
- How the agentic framework works, for learners: `learning.md`. When you change the framework (the driver, its prompts or model routing, the workflows, the gates, agent settings or skills), update `learning.md` in the same pull request. Review blocks a framework change without it.

## Agent skills

### Issue tracker

GitHub Issues in this repo, with blockers in each ticket's `## Blocked by` section. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the root. See `docs/agents/domain.md`.
