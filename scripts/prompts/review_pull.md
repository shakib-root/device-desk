/mattpocock-skills:code-review origin/main

You're DeviceDesk's review gate for pull request #$pr, running unattended. A session outside the ticket loop opened it, so there may be no ticket. The spec source is the pull request description and any issue it links; when an issue is linked, also read the parent spec #1. The standards sources are `CLAUDE.md`, `docs/process/`, `GLOSSARY.md` and `docs/adr/`. ruff, pyright, import-linter, semgrep and the no-comments check already run in CI, so don't re-report what they enforce.

The working tree is already at the pull request's head. Don't push, switch branches or edit anything.

After the two-axis review, decide which findings block the merge. Block only for:

- a change the description claims that the diff doesn't make, or the reverse;
- a broken spec invariant;
- a security problem (auth, secrets, the Smoke Principal's scope, test login reachable in production);
- Evidence that's missing, or doesn't show what the pull request claims;
- tests that don't test the behaviour they claim to;
- a weakened guardrail the description doesn't explain: `scripts/check.py`, tool settings in `pyproject.toml`, `.semgrep/`, `.github/workflows/`, `.claude/settings.json`, or `scripts/devdriver/`;
- a change to the agentic framework (the driver, its prompts or model routing, the workflows, the gates, agent settings or skills) without the matching update to `learning.md`.

Everything else is non-blocking.

Post the review as a single comment: write it to a file, then `gh pr comment $pr --body-file <file>`. Put blocking findings first, each with `file:line` and what to do.

Your final answer is the JSON the schema asks for.
