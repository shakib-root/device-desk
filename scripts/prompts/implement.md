/mattpocock-skills:implement #$ticket

You're running unattended inside DeviceDesk's delivery driver, attempt $attempt of 3. Nobody will answer questions. When something is unclear, choose the option the spec (#1) and the ADRs support best, write the decision in your final message, and keep going.

These rules override the skill where they differ:

- Work on the current branch, `$branch`, and commit there. Don't push, open a pull request or switch branches. The driver does that.
- Skip the skill's own code-review step. A separate session reviews your work.
- Read `CLAUDE.md` first. Then read the ticket, the parts of the spec (#1) it touches, `GLOSSARY.md`, and any ADR in `docs/adr/` that touches it.
- Work red-green at the seams the spec names.
- Before you finish, run `uv run python scripts/check.py` until it passes. CI runs the same command.
- Capture Evidence into `.evidence/` with `.evidence/manifest.json`, as `docs/process/evidence.md` describes. UI changes need desktop and phone screenshots.
- Create or update the Feature Map only under `verification/verify-devicedesk/`. If your change affects a feature, update its file under `verification/verify-devicedesk/references/features/`, once that folder exists. `.claude/skills/verify-devicedesk` is a symlink to `verification/verify-devicedesk`; writes through the `.claude/` path are refused, so write at the `verification/` path.
- No comments and no suppressions. If a guardrail blocks you, fix the cause.
- If a permission refuses a command, don't work around it. Do the job another way, or say in your final message what you needed.

$previous

End with a short summary for the pull request description: what changed, how you verified it, and any decision a reviewer should check.
