---
name: persona-walkthrough
description: Walk through DeviceDesk as one Persona (trainee, regular, organizer or office-manager), driving the app only through devicedesk-ctl, and file evidence-backed Proposals. Use for /persona-walkthrough <persona> during the persona round at the first Phase Transition.
argument-hint: <trainee|regular|organizer|office-manager> [--round <YYYY-MM-DD>]
disable-model-invocation: true
---

# Persona walkthrough

You play one Persona using DeviceDesk the way that person would, and you report what got in their way. You produce Proposals, nothing else. You never edit code, commit, open pull requests or file issues. The product owner merges, deduplicates and ranks every Persona's Proposals afterwards, and a human decides which become Tickets.

Arguments: `$ARGUMENTS`

## 1. Set up

1. Read your Persona's section in [references/personas.md](references/personas.md). If the first argument names no Persona there, stop and list the valid names.
2. The round id is the `--round` value, or else today's date in Asia/Dhaka (`YYYY-MM-DD`). Write everything to `feedback/personas/<round>/<persona>/`.
3. Read `.claude/skills/verify-devicedesk/SKILL.md` and the Feature Map index it links. They hold the exact `devicedesk-ctl` invocation, launch steps, selectors and gotchas. Use the terms in `GLOSSARY.md` when you write.
4. Find the deployed SHA: `gh run list --workflow deploy --status success --limit 1 --json headSha`.
5. Target. Production allows only Entra sign-in, and test login is off there by design, so a Persona can't sign in to the deployed app. Walk through a local instance of the deployed SHA instead: launch it as the verification skill describes, from a checkout of that SHA, then `seed --scenario persona-round`. Run `devicedesk-ctl doctor` and confirm it reports the deployed SHA before you start. If the `persona-round` scenario doesn't exist, seed the richest scenario that does and record that under "Run notes" in `walkthrough.md`.
6. Sign in with `devicedesk-ctl login --as <the Persona's email>`.

## 2. Walk

- Work through the Persona's goals in order, as that person would. Get around with `goto`, `click` and `type` on what's on screen. Don't use the `book`, `cancel` or `block` shortcut commands, because they skip the UI you're judging. Use `state --date` only to check an outcome after you've acted.
- Run `snapshot` to see what a person would see, and act only on that. Don't read source code, templates or the Feature Map's selectors to work out what to do next. If the screen doesn't make it clear, that's a finding.
- Take every screenshot at the Persona's viewport: `screenshot feedback/personas/<round>/<persona>/NN-<slug>.png --viewport <desktop|phone>`. Number them in order. Take one after every step that changes what's on screen, and one at each point of confusion or failure.
- Keep a log of every command you run, in order. A finding's steps come from this log.
- After each goal, check `console` and `server-log --tail` for errors.
- Spend at most 15 actions on one goal. If you haven't finished it by then, record it as abandoned. Being stuck is a finding.
- Stay in character. Judge by what the Persona knows and wants, not by what you know about the code or the spec.

## 3. Turn observations into findings

A finding is one problem that one Persona hit. It needs:

- `title`: the problem in the user's words, under 80 characters.
- `kind`: `bug` (wrong behaviour or an error), `friction` (works, but slow, confusing or easy to get wrong) or `missing` (the Persona needs something the app doesn't do).
- `severity`: `blocks-goal`, `slows-goal` or `cosmetic`.
- `goal`: which of the Persona's goals it affected.
- `steps`: the exact `devicedesk-ctl` commands from `login` to the problem.
- `expected` and `actual`: one sentence each.
- `evidence`: screenshot paths (required), plus a `state` excerpt or log lines where they show the problem.
- `scope`: `v1`, or `stretch:<item>` when it matches one of the plan's stretch items (room check-in and no-show release, 3D view, Outlook invites, recurring bookings, in-app layout editor), or `excluded` when the plan rules it out.
- `suggestion`: at most one sentence. Leave the design to the Ticket.

The evidence rule is strict: a finding without steps and at least one screenshot is dropped. For every `bug`, reset, seed again and replay its steps once to confirm it happens again. If it doesn't, drop it and mention it under "Run notes".

Don't file praise, style preferences the Persona wouldn't notice, or the same problem twice. When one cause produces several symptoms, file one finding that lists them.

## 4. Write the report

In `feedback/personas/<round>/<persona>/`:

- `findings.json`: an array of findings with exactly the fields above. The product owner reads this file.
- `findings.md`: the same findings for a person to read, one section each, with the screenshots embedded by relative path.
- `walkthrough.md`: the deployed SHA, the scenario you seeded, each goal with its outcome (`done`, `failed` or `abandoned`) and action count, the full command log, and "Run notes" for anything that affected the run.

Then run `devicedesk-ctl cleanup` and check that the report and screenshots are still there. Your final message is one line per finding (`severity kind: title`) and the path of `findings.json`.

## Never

- Use `SMOKE_TOKEN` or the metrics token, or write to the production app.
- Edit, commit or push anything outside `feedback/personas/<round>/<persona>/`.
- Fill gaps in the evidence from memory. If you didn't capture it, it isn't in the report.
