# The driver

`scripts/drive.py` runs the delivery loop from `devicedesk-plan.md` (Orchestration). It's a plain script: it picks tickets, starts headless `claude -p` sessions on the models in `scripts/model-routing.toml`, and leaves gates, checks and merges to GitHub.

## Run it

```bash
tmux new -d -s driver 'cd ~/device-desk && while [ ! -f STOP ]; do uv run python scripts/drive.py 2>&1 | tee -a runs/driver.log; [ -f STOP ] || sleep 120; done'
```

The loop starts the driver again 2 minutes after a crash, until `STOP` exists. If GitHub can't be reached, for example just after the machine wakes from sleep, the driver retries the command for about 17 minutes. If GitHub is still unreachable after that, the driver logs a `crash` row and the loop starts it again. The driver can't run while the machine sleeps, so keep the machine awake during a run.

- `--dry-run` prints the next ticket and exits.
- `--once` works one ticket and exits.

It works in its own git worktree, `.worktrees/driver`, so your checkout is never touched. Its records live in `runs/` (gitignored). `run-status.md` gets a row for every step, and is published to the `evidence` branch after every ticket.

## Stop it

Create a file named `STOP` in the repo root. The driver halts before its next step, including while it waits out a usage limit. Delete the file and start it again to resume; it picks up from `runs/state.json`.

## One ticket

1. Pick the lowest-numbered open `agent-ready` issue whose `## Blocked by` issues are all closed, skipping `needs-human` and `agent-failed`.
2. **Implement**, on a fresh branch `agent/<n>-a<attempt>`: `/mattpocock-skills:implement`. The implement role caps it at 45 minutes.
3. Commit anything left over, run `scripts/check.py`, and check the Evidence manifest.
4. Push, publish the Evidence, and open the pull request.
5. **Review**: `/mattpocock-skills:code-review` on Opus. The driver posts the result as the `agent-review` status on the head commit. Any blocking finding fails the attempt.
6. **Design critique**, on UI pull requests only: `/design-critique`, which posts the `design-critique` status.
7. `gh pr merge --auto --squash`. GitHub merges once `ci`, `evidence`, `design-critique` and `agent-review` pass.
8. Wait for `deploy` and the Release Gate on the merge commit. A failed gate reopens the ticket.

A failed attempt starts over from `main` in a fresh session, with the failure log. After the second failure, triage on Opus chooses `retry` (with guidance), `split` (filed as `proposal` issues) or `escalate`. After the third, the ticket gets `agent-failed` and `needs-human`, and the failure is logged for `corrections.md`.

A usage limit doesn't count as a failure: the driver waits until the reset time the message states, and repeats the step. That includes the 5-hour and weekly limits. A failed GitHub connection doesn't count either: the command is retried with backoff.

## Every other pull request

Every pull request merges the same way, whoever opened it: an interactive session, the end-of-day work, or you. Before each ticket, and every 10 minutes when idle, the driver reviews each open pull request whose head commit has no settled `agent-review` status:

1. **Review** on Opus with `scripts/prompts/review_pull.md`, which takes the pull request description as the spec. The result becomes the `agent-review` status: `success`, `failure` (see the review comment) or `error`.
2. **Design critique**, on UI pull requests only.
3. `gh pr merge --auto --squash --match-head-commit <sha>`. GitHub merges once the required checks pass.

A new push changes the head commit, so the driver reviews it again. To keep a pull request open, make it a draft or add the `hold` label. Pull requests from forks are never reviewed. Interactive sessions can't publish Evidence, so a pull request from one merges by itself only when it is docs-only.

The driver turns on auto-merge, not a workflow. A merge started by the Actions token doesn't trigger other workflows, so `deploy` wouldn't run.

## End of a build day

The first time the driver is between steps after 22:00 Asia/Dhaka, it wraps up that day once:

1. ships the day's pending corrections as a pull request to `corrections.md`;
2. runs `/pstack:maintain-verification-skill` on Haiku, once the Feature Map exists;
3. builds `gallery/<date>.html` from the day's screenshots;
4. opens a `needs-human` issue linking all of it.

It keeps working while you review.

## Phase transitions

- **v1 done** (every ticket under #1 closed and the latest deploy green): runs the four Personas on a local copy of the deployed SHA, then the product owner. It files the ranked proposals and opens a `needs-human` issue.
- **`feedback/real.md` appears or changes on `main`**: runs the reproduction agent, files reproduced bugs as proposals, and opens a `needs-human` issue.
- **After that, once no `agent-ready` tickets are left**: runs `/mattpocock-skills:retro` and files its proposals.

Approve a proposal by adding `agent-ready` (and removing `proposal`). The driver checks for new work every 10 minutes.
