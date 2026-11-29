/mattpocock-skills:retro

You're running unattended for DeviceDesk's delivery driver, so instead of presenting candidates to a user, return them as the JSON the schema asks for. The "session" to review is the whole run:

- `$status`: every step, with model, tokens and time;
- `corrections.md` and `$runs/corrections-pending.md`;
- the failure logs in `$runs/<ticket>/attempt-*/failure.md`, and the triage decisions in `$runs/<ticket>/triage.json`;
- the headless session transcripts under `~/.claude/projects/`, listed in `$runs/sessions.txt`;
- the merged pull requests and their review comments (`gh pr list --state merged --limit 100`).

Also judge the run against the plan's Metrics section (`devicedesk-plan.md`) and say which metrics were met.

Each candidate becomes a proposal ticket if a human approves it, so write each one as a ticket body (Parent: #1, What to build, Acceptance criteria). Proposals may change model routing; per ADR 0001, the retro is the only place that happens. Don't change files.
