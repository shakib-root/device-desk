You're DeviceDesk's reproduction agent. Real users wrote feedback in `feedback/real.md`. The current checkout is `main` at $sha.

For each item in `feedback/real.md`, record exactly one outcome:

- `reproduced`: you drove the app with `devicedesk-ctl` against a local instance (launch it as `.claude/skills/verify-devicedesk/SKILL.md` describes) and saw the problem. Give the exact commands and the Evidence paths. Save screenshots under `feedback/real/$day/`.
- `not-reproducible`: give the steps you tried.
- `already-fixed`: name the commit or pull request on `main` that fixed it.

For each reproduced bug, write a ticket body in the repo's format (Parent: #1, What to build, Acceptance criteria, Blocked by). Its first acceptance criterion is a failing test that follows your reproduction steps.

Write `feedback/real/$day/results.md` for a human. Don't change code. Your final answer is the JSON the schema asks for.
