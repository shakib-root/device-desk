# An agentic delivery framework

This document explains a framework that lets coding agents build and release software. A human makes decisions only at fixed gates or when the system is blocked.

Read it as a learner to understand the framework. Read it as a practitioner to find where to improve it.

Examples come from one project that uses the framework: a desk-booking web app. The framework does not depend on that project.

## 1. The goal

Agents run the full product cycle: plan, build, verify, release, collect feedback, and improve the process.

The human does three things:

- Make the decisions that only a human can make.
- Supply inputs that agents cannot get, such as credentials and real user feedback.
- Remove blockers that the system reports.

Success means that human time goes down from ticket to ticket, while quality stays the same.

## 2. Five principles

1. **A script controls the flow. Models do bounded work.** The script picks work, starts sessions, applies gates and starts merges. A model writes code, reviews or advises. A model never decides that its own work is good enough.
2. **Each step runs in a fresh session.** Each session has one role, one model, a turn limit and a time limit. A session gets the facts it needs from files and logs, not from an earlier conversation.
3. **Machines check. Humans decide.** Checks that a machine can do are required and automatic. Humans decide only on scope, priority and taste.
4. **A mistake becomes a check.** When the same correction occurs a second time, encode it as a lint rule, a type, a test or an API change. Then the mistake cannot occur again.
5. **Evidence comes from the running app.** A change is not done because the tests pass. It is done when screenshots, state data or logs from the running app show the behavior.

## 3. The parts

| Part | What it does |
|---|---|
| Spec | One document that states what to build and the rules that must always be true (invariants). |
| Tickets | Small, vertical slices of the spec. Each ticket lists the tickets that block it. |
| Glossary and decision records | Fix the words and the past decisions, so that each fresh session uses them the same way. |
| Driver | A plain script that runs the loop. It holds no intelligence. It has a stop switch. |
| Role prompts | One prompt template for each role: implement, review, critique, triage, persona, and others. |
| Model routing | A table that maps each role to a model, an effort level and limits. |
| Permissions | An allowlist and a denylist for the agent tools. A command outside the allowlist fails and gets logged. |
| Guardrails | Strict types, lint, architecture rules, custom rules and tests. The build fails when one fails. |
| Project CLI | One command-line tool (`scripts/devicedesk-ctl`) that drives the running app and writes the Evidence manifest. Agents, personas and checks use it. |
| Feature map | A skill (`verification/verify-devicedesk`, loaded as `.claude/skills/verify-devicedesk`) that tells an agent how to verify each feature: user path, commands, selectors and known problems. |
| Required checks | Statuses that must pass before a merge: build checks, evidence, design critique and agent review. |
| Release gate | Checks after each deploy: health, smoke test, error rate and latency against a baseline. It rolls back a bad release. |
| Records | A run log for each step, a corrections log and the evidence store. |

Example: the desk-booking project uses a Python CLI that wraps a browser driver. The CLI books desks, reads the state of each desk as JSON, and takes screenshots at phone and desktop sizes.

## 4. The life cycle

1. **Interview.** An agent asks the human hard questions about the plan. The output is the glossary and the decision records.
2. **Spec.** An agent writes the spec as an issue. *Human gate: approve the spec.*
3. **Tickets.** An agent splits the spec into tickets with blockers. *Human gate: approve the tickets.*
4. **Bootstrap.** An interactive session builds the driver, guardrails, checks, workflows and permissions.
5. **Ticket loop.** The driver builds each ticket (see section 5).
6. **Feedback rounds.** Persona agents use the released app. Then real users give feedback. *Human gate: choose which proposals to build.*
7. **Retrospective.** An agent reads the records and proposes process changes. *Human gate: choose which changes to make.*

## 5. The ticket loop

The driver does these steps for each ticket:

1. Pick the lowest-numbered ready ticket whose blockers are all closed.
2. Start an implement session on a new branch from the main branch. The agent works test-first, runs all checks and captures evidence.
3. Run all checks again. Make sure the evidence is complete.
4. Push the branch, publish the evidence and open a pull request.
5. Start a review session on a strong model. The driver posts the result as a required status.
6. For a UI change, start a design critique session. It posts its own required status.
7. Turn on auto-merge. The code host merges when all required checks pass.
8. Wait for the deploy and the release gate.

A failed attempt starts again from the main branch, in a fresh session, with the failure log in the prompt.

- After the second failure, a triage session chooses one of three decisions: retry with guidance, split the ticket, or escalate to the human.
- After the third failure, the driver labels the ticket for a human and goes to the next ticket.

A usage limit is not a failure. The driver waits for the limit to reset and repeats the step.

## 6. One merge path

All pull requests merge the same way. It does not matter who opened the pull request: the driver, an interactive session or the human.

1. The driver finds each open pull request whose latest commit has no review result.
2. A review session checks the pull request against its description and the standards.
3. The driver posts the review result as a required status.
4. For a UI change, a critique session posts its status.
5. If the review passes, the driver turns on auto-merge for that exact commit.
6. The code host merges when every required check passes.

A new commit gets a new review. To stop a merge, mark the pull request as a draft or add a hold label.

Why the driver turns on auto-merge, and not a CI workflow: the code host does not start other workflows for events that the built-in CI token causes. A merge by that token does not start the deploy. The driver uses the human's credentials, so the deploy starts.

Why the review is a required status, and not a step inside the driver: a status applies to all pull requests. A step inside the driver applies only to the pull requests that the driver opens.

## 7. Human gates and blockers

The human acts only at these points:

- Approve the spec and the tickets.
- Review the daily summary of screenshots. Write each dislike as a correction.
- Choose proposals after each feedback round and after the retrospective.
- Supply real user feedback and external credentials.
- Answer each issue that the system labels for a human.

Everything else runs without the human. If you must open a pull request to see its state, the design has a gap. Report the gap as a blocker issue.

## 8. How the process learns

- **Corrections log.** The driver logs each refused command and each failure pattern. Each row names the layer of the fix: lint rule, type, test, API change, skill, prompt or settings.
- **Daily wrap-up.** At the end of each build day, the driver ships the corrections, updates the feature map, builds a screenshot gallery and opens one issue for the human.
- **Personas.** Agents act as typical users. They report problems with steps and screenshots. A product-owner agent removes duplicates and ranks the problems.
- **Real feedback.** A reproduction agent tries each real report. A reproduced bug becomes a proposal with its failing test.
- **Retrospective.** An agent reads the run log and the corrections. It proposes changes to prompts, routing, checks and skills.

## 9. Safety

- **Least privilege.** Agents cannot merge, force-push, push to the main branch, read secret files or touch production. The code host and the script do those actions.
- **Gates run from the main branch.** A check script comes from the main branch, not from the pull request. A pull request cannot weaken the check that judges it.
- **Guardrail changes get attention.** The review blocks a change that weakens a guardrail without a reason.
- **Release gate and rollback.** A bad deploy rolls back without a human. It also reopens the ticket.
- **Cost guard.** The hosting config pins one small machine, one region and suspend-on-idle. A check in the build checks fails the pull request if the config, or any deploy or rollback workflow, would allow a second machine, a bigger size, another region or another idle setting. No agent can raise the bill by accident.
- **Deploy waits for readiness.** After a deploy, the workflow polls the health and readiness endpoints for 60 seconds, fails if they do not turn green, and keeps the deploy log and both answers as a workflow artifact. A manual workflow confirms that the machine suspends when idle and wakes on the next request. The deploy holds one secret, the Fly token; every runtime secret lives only on Fly.
- **Stop switch.** A file in the repository root stops the driver before its next step.

## 10. Records and metrics

Keep these records:

- A row for each step: ticket, attempt, step, result, model, tokens, cost and minutes.
- Human minutes at each gate.
- The corrections log.
- Published evidence for each commit.

Measure these trends:

- Human interventions for each ticket. This must go down.
- Repeated corrections that became checks. The target is all of them.
- Deploys that passed the gate, or that the gate rolled back without help.
- Issues for a human that occurred outside the fixed gates. The target is zero.

## 11. Lessons from a real run

- **Check the environment before the first ticket.** In the example project, the first two attempts failed because the browser could not start. System libraries were missing, and agents cannot install system packages. A bootstrap check must start the browser once.
- **Read the refused commands.** Headless sessions cannot ask for permission. Each refusal costs turns. Allow safe read-only tools. Keep the refusal log, because it shows which tools the agents need.
- **Test permission rules with a cheap headless session.** Replay the refused commands before and after the change. Compare the results.
- **Know the CI token limits.** Events that the built-in token causes do not start other workflows.
- **Agents cannot write the agent tool's own configuration folder.** The tool protects that folder from all tools, and allow rules do not change this. Only a mode that removes all safeguards changes it. To let agents maintain a skill, keep the skill in a normal folder. Put a link to it in the configuration folder. The settings stay protected, and review still checks each skill change. A new skill loads in the next session, not in the session that writes it. A gate that treats the configuration folder in a special way, for example as documentation, must treat the normal folder the same way.
- **Make every pull request follow one path.** In the example project, a pull request from an interactive session waited for a manual merge. The driver had turned on auto-merge only for its own pull requests.

## 12. How to improve the framework

Use the retrospective, or change one part at a time:

| To fix this | Change this part |
|---|---|
| The agent repeats a code mistake | A guardrail: lint rule, type, test or custom rule |
| The agent uses a wrong word or idea | The glossary or a decision record |
| The agent does a step badly | The role prompt or its skill |
| A step costs too much or is too slow | The model routing |
| Commands get refused | The permissions, after a replay test |
| A bad change got through | A required check or the review rules |
| The human waits without a reason | The merge path or the gate design |

Keep this document correct. Each change to the framework updates this document in the same pull request.

## 13. The example, in short

| Generic part | In the desk-booking project |
|---|---|
| Driver | A Python script, run in a terminal multiplexer, with a stop file |
| Implement | A mid-size model, high effort, 45 minutes |
| Review, triage, ranking, retrospective | The strongest model |
| Feature-map upkeep | The smallest model |
| Required checks | Build checks, evidence, design critique, agent review |
| Release gate | Health and readiness endpoints, smoke traffic, metrics against a baseline |
| Personas | A new trainee on a phone, a regular, a meeting organizer, an office manager |
