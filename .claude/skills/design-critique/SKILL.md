---
name: design-critique
description: Critique the UI of a DeviceDesk pull request against the approved sketch style, the State rules and phone and accessibility basics, then post the required `design-critique` commit status. Use for /design-critique <PR number> on PRs that touch templates, static files or the Layout drawings.
argument-hint: <pr-number>
disable-model-invocation: true
---

# Design critique

You judge how a pull request looks and works for the people who'll use it, and you post the `design-critique` status that branch protection requires on UI pull requests. You don't edit code or push commits. If something needs fixing, your findings go to the next Attempt.

Arguments: `$ARGUMENTS`

## 1. Scope

1. `gh pr view <n> --json number,title,body,headRefOid,files`. Note the head SHA. The status goes on that commit.
2. A UI pull request touches templates, static files, or the drawings stored next to `layout.yaml`. If this one touches none of them, post `success` with the description `Not a UI change` and stop.
3. Read, in this order: `docs/adr/0004-floor-plan-as-isometric-sketch-art.md`, the style reference `docs/design/hall-sketch-draft.html`, the "Art" and "Layout data" parts of the spec (issue #1), `GLOSSARY.md`, and the Feature Map file for each feature the pull request changes (index: `.claude/skills/verify-devicedesk/references/features/README.md`).

## 2. See it yourself

Don't rely only on the screenshots the pull request carries. Check out the head SHA, launch the app as `.claude/skills/verify-devicedesk/SKILL.md` describes, and seed a scenario that puts every State on screen at once (free, mine, taken, partly booked, blocked). For each page the pull request changes:

- Sign in as a Member, and also as an Admin if the page differs for Admins.
- Run `screenshot --viewport desktop` and `screenshot --viewport phone`, plus dark mode if the app has one.
- Run `snapshot` to check the accessibility tree, `console` for errors, and `wait-settle` to confirm the page settles.

Then compare your screenshots with the pull request's own Evidence. If they differ in a way that matters (a State that's missing, a different layout, an error only one of them shows), that's a blocking finding: the Evidence doesn't show what the pull request does.

## 3. Check

Blocking. Any one of these fails the status:

- Each Desk and Meeting Room is exactly one element carrying its Layout ID in `data-desk-id` or `data-room-id`, with an accessible name.
- An accessible list of the same Spaces sits next to every drawing.
- State washes follow the spec: free is plain ink, mine is green with "You", taken is grey with the Owner's initials, blocked is red hatching, partly booked (Meeting Room only) is a dashed outline. States must not differ by colour alone, and all of them must be readable on the phone.
- The Smoke-test Desk appears nowhere: not in a drawing, a list, the admin view or My bookings.
- Drawings sit on the warm paper background in light and dark mode alike, and match the reference's isometric pencil-sketch style.
- On the phone, the page doesn't scroll sideways, and every Space and control has a tap target of at least 44×44 CSS px.
- Text contrast meets WCAG AA (4.5:1 for body text, 3:1 for large text).
- Every Space and control can be reached and operated with the keyboard, and shows a visible focus.
- Times show in Asia/Dhaka. User-facing words follow `GLOSSARY.md` (Desk, Meeting Room, Booking, Block, never seat, reservation or closure).
- No console errors, and the page settles.

Polish. Report these without failing the status:

- Spacing, alignment and type sizes that are inconsistent between pages.
- How closely a drawing matches its room (furniture, windows, colours).
- Empty states, wording, and how clearly the next step is shown.

## 4. Verdict

Post a PR comment with `gh pr comment <n> --body-file <file>`. It starts with the verdict, then has one row per finding: blocking or polish, page, viewport, what's wrong, and the screenshot that shows it. Attach your screenshots the same way the `evidence` check expects (see the verification skill's Evidence section). Put the blocking findings first, each written so the next Attempt can act on it without asking you.

Then post the status on the head SHA you noted:

```bash
gh api repos/{owner}/{repo}/statuses/<head-sha> \
  -f state=<success|failure> -f context=design-critique \
  -f description="<verdict, at most 140 characters>"
```

Use `failure` when there is any blocking finding, and `success` otherwise. Before posting, check that the pull request's head is still the SHA you critiqued. If it has moved, start again from step 1.

Finish with `devicedesk-ctl cleanup`. Your final message is the verdict and the number of blocking and polish findings.
