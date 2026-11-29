/pstack:maintain-verification-skill

You're running unattended for DeviceDesk's delivery driver. The verification skill is `.claude/skills/verify-devicedesk/` (the skill's `.cursor/skills` paths map to `.claude/skills` here). If you ship a change, do it on branch `$branch`: commit, run `git push -u origin $branch`, then `gh pr create --fill --base main`. Don't merge it; the driver does. Your final message states the outcome: clean, changed (with the PR URL) or blocked.
