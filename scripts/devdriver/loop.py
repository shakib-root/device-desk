import argparse
import datetime as dt
import hashlib
import re
import shutil
import string
import time
import traceback
from dataclasses import dataclass
from pathlib import Path

from devdriver import clock, evidence, jsonv, publish, pulls, records, sessions, tickets
from devdriver.shell import CommandError, gh_json, git, run

MAX_ATTEMPTS = 3
TRIAGE_AFTER = 2
POLL_SECONDS = 30
IDLE_MINUTES = 10
MERGE_TIMEOUT = dt.timedelta(minutes=60)
DEPLOY_TIMEOUT = dt.timedelta(minutes=40)
LOG_LIMIT = 12000
PERSONAS = ("trainee", "regular", "organizer", "office-manager")
FAILED_CONCLUSIONS = frozenset(
    {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"}
)
SPEC_PARENT = re.compile(r"^##\s+Parent\s+#1\b", re.MULTILINE)
ATTRIBUTION = "🤖 Generated with [Claude Code](https://claude.com/claude-code)"

FINDING: jsonv.JSON = {
    "type": "object",
    "properties": {
        "file": {"type": "string"},
        "line": {"type": "integer"},
        "problem": {"type": "string"},
        "fix": {"type": "string"},
    },
    "required": ["file", "problem", "fix"],
}
REVIEW_SCHEMA: jsonv.JSON = {
    "type": "object",
    "properties": {
        "blocking": {"type": "array", "items": FINDING},
        "non_blocking": {"type": "array", "items": {"type": "string"}},
        "summary": {"type": "string"},
    },
    "required": ["blocking", "non_blocking", "summary"],
}
TICKET: jsonv.JSON = {
    "type": "object",
    "properties": {"title": {"type": "string"}, "body": {"type": "string"}},
    "required": ["title", "body"],
}
TRIAGE_SCHEMA: jsonv.JSON = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": ["retry", "split", "escalate"]},
        "guidance": {"type": "string"},
        "tickets": {"type": "array", "items": TICKET},
        "summary": {"type": "string"},
    },
    "required": ["decision", "guidance", "tickets", "summary"],
}
PROPOSALS_SCHEMA: jsonv.JSON = {
    "type": "object",
    "properties": {
        "proposals": {"type": "array", "items": TICKET},
        "summary": {"type": "string"},
    },
    "required": ["proposals", "summary"],
}


class StopRequestedError(Exception):
    pass


@dataclass(frozen=True)
class Paths:
    repo: Path

    @property
    def runs(self) -> Path:
        return self.repo / "runs"

    @property
    def work(self) -> Path:
        return self.repo / ".worktrees" / "driver"

    @property
    def site(self) -> Path:
        return self.repo / ".worktrees" / "evidence"

    @property
    def status(self) -> Path:
        return self.repo / "run-status.md"

    @property
    def state(self) -> Path:
        return self.runs / "state.json"

    @property
    def pending_corrections(self) -> Path:
        return self.runs / "corrections-pending.md"

    @property
    def sessions_list(self) -> Path:
        return self.runs / "sessions.txt"

    @property
    def stop(self) -> Path:
        return self.repo / "STOP"

    @property
    def prompts(self) -> Path:
        return self.repo / "scripts" / "prompts"

    @property
    def routing(self) -> Path:
        return self.repo / "scripts" / "model-routing.toml"


@dataclass(frozen=True)
class Outcome:
    ok: bool
    reason: str
    log: str = ""


def clip(text: str, limit: int = LOG_LIMIT) -> str:
    return text if len(text) <= limit else f"[…clipped…]\n{text[-limit:]}"


def pr_number(url: str) -> int:
    return int(url.strip().rstrip("/").split("/")[-1])


class Driver:
    def __init__(self, paths: Paths, slug: str) -> None:
        self.paths = paths
        self.slug = slug
        self.roles = sessions.load_roles(paths.routing)
        self.state = records.load_state(paths.state)
        self.site = publish.open_site(paths.repo, paths.site, slug)

    def save(self) -> None:
        records.save_state(self.paths.state, self.state)

    def check_stop(self) -> None:
        if self.paths.stop.exists():
            raise StopRequestedError

    def note(self, ticket: str, attempt: str, step: str, result: str) -> None:
        records.status_row(self.paths.status, ticket, attempt, step, result)

    def pending(self, ticket: str, text: str, layer: str = "none yet") -> None:
        records.correction(self.paths.pending_corrections, ticket, text, layer)

    def prompt(self, name: str, **values: str | int) -> str:
        template = string.Template((self.paths.prompts / f"{name}.md").read_text())
        return template.substitute({key: str(value) for key, value in values.items()})

    def sleep_until(self, moment: dt.datetime) -> None:
        while clock.now() < moment:
            self.check_stop()
            time.sleep(min(60.0, max(1.0, (moment - clock.now()).total_seconds())))

    def session(
        self,
        role: str,
        prompt: str,
        log_dir: Path,
        name: str,
        ticket: str,
        attempt: str,
        schema: jsonv.JSON | None = None,
        cwd: Path | None = None,
        extra_dirs: tuple[Path, ...] = (),
    ) -> sessions.Session:
        while True:
            self.check_stop()
            result = sessions.run(
                self.roles[role],
                prompt,
                cwd or self.paths.work,
                log_dir,
                name,
                schema,
                extra_dirs,
            )
            if result.session_id:
                with self.paths.sessions_list.open("a") as handle:
                    handle.write(f"{clock.stamp(clock.now())}\t{ticket}\t{name}\t")
                    handle.write(f"{result.session_id}\n")
            for denial in result.denials:
                self.pending(ticket, f"Permission refused in {name}: {denial}", "settings")
            outcome = "ok" if result.ok else result.subtype
            records.status_row(self.paths.status, ticket, attempt, name, outcome, result)
            if result.limited_until is None:
                return result
            wake = result.limited_until + dt.timedelta(minutes=2)
            self.note(ticket, attempt, name, f"usage limit; waiting until {clock.stamp(wake)}")
            self.sleep_until(wake)

    def gh(self, args: list[str]) -> jsonv.JSON:
        return gh_json(args, self.paths.repo)

    def fetch_tickets(self) -> list[tickets.Ticket]:
        items = self.gh(
            [
                "issue",
                "list",
                "--state",
                "all",
                "--limit",
                "500",
                "--json",
                "number,title,body,state,labels",
            ]
        )
        return [tickets.from_gh(item) for item in jsonv.arr(items)]

    def prepare_work(self, ref: str, branch: str | None) -> None:
        work = self.paths.work
        if not (work / ".git").exists():
            git(
                ["worktree", "add", "--force", "--detach", str(work), "origin/main"],
                self.paths.repo,
            )
        git(["fetch", "origin", "--prune"], work)
        if branch:
            git(["switch", "-C", branch, ref], work)
        else:
            git(["checkout", "--detach", ref], work)
        git(["reset", "--hard", ref], work)
        git(["clean", "-fd"], work)
        shutil.rmtree(work / ".evidence", ignore_errors=True)
        run(["uv", "sync"], work, timeout=900)

    def work_ticket(self, ticket: tickets.Ticket) -> None:
        label = f"#{ticket.number}"
        failures = self.state.failures_for(ticket.number)
        guidance_path = self.paths.runs / str(ticket.number) / "guidance.md"
        while failures < MAX_ATTEMPTS:
            self.check_stop()
            attempt = failures + 1
            guidance = guidance_path.read_text() if guidance_path.exists() else ""
            self.note(label, str(attempt), "start", ticket.title)
            try:
                outcome = self.attempt(ticket, attempt, guidance)
            except StopRequestedError, KeyboardInterrupt:
                raise
            except Exception as error:
                outcome = Outcome(False, f"driver error: {error}", traceback.format_exc())
            if outcome.ok:
                self.note(label, str(attempt), "done", outcome.reason)
                self.publish_status()
                return
            failure = self.attempt_dir(ticket.number, attempt) / "failure.md"
            failure.parent.mkdir(parents=True, exist_ok=True)
            failure.write_text(f"# Attempt {attempt} failed\n\n{outcome.reason}\n\n{outcome.log}\n")
            failures = attempt
            self.state.set_failures(ticket.number, failures)
            self.save()
            self.note(label, str(attempt), "failed", outcome.reason)
            if failures == TRIAGE_AFTER and not self.triage(ticket, guidance_path):
                self.publish_status()
                return
        self.give_up(ticket)
        self.publish_status()

    def attempt_dir(self, number: int, attempt: int) -> Path:
        return self.paths.runs / str(number) / f"attempt-{attempt}"

    def previous_text(self, number: int, attempt: int, guidance: str) -> str:
        parts: list[str] = []
        for earlier in range(1, attempt):
            failure = self.attempt_dir(number, earlier) / "failure.md"
            if failure.exists():
                parts.append(clip(failure.read_text(), 6000))
        if not parts and not guidance:
            return ""
        text = "## Earlier attempts failed\n\nDon't repeat these failures.\n\n" + "\n\n".join(parts)
        if guidance:
            text += f"\n\n## Triage guidance for this attempt\n\n{guidance}"
        return text

    def attempt(self, ticket: tickets.Ticket, attempt: int, guidance: str) -> Outcome:
        work = self.paths.work
        number = ticket.number
        label = f"#{number}"
        log_dir = self.attempt_dir(number, attempt)
        branch = f"agent/{number}-a{attempt}"
        self.close_open_prs(number, f"Superseded by attempt {attempt}.")
        self.prepare_work("origin/main", branch)
        implement = self.session(
            "implement",
            self.prompt(
                "implement",
                ticket=number,
                attempt=attempt,
                branch=branch,
                previous=self.previous_text(number, attempt, guidance),
            ),
            log_dir,
            "implement",
            label,
            str(attempt),
        )
        if not implement.ok:
            return Outcome(False, f"implement session ended: {implement.subtype}", implement.text)
        if git(["status", "--porcelain"], work):
            git(["add", "-A"], work)
            git(["commit", "-m", "Commit changes the implement session left uncommitted"], work)
            self.pending(label, "Implement session left uncommitted changes", "prompt")
        if git(["rev-list", "--count", "origin/main..HEAD"], work) == "0":
            return Outcome(False, "implement session made no commits", implement.text)
        checks = run(["uv", "run", "python", "scripts/check.py"], work, check=False, timeout=1800)
        self.note(label, str(attempt), "local checks", "pass" if checks.code == 0 else "fail")
        if checks.code != 0:
            return Outcome(False, "local checks failed", clip(checks.out + checks.err))
        changed = git(["diff", "--name-only", "origin/main...HEAD"], work).splitlines()
        kind = evidence.classify(changed)
        sha = git(["rev-parse", "HEAD"], work)
        manifest: jsonv.JSON = None
        evidence_dir = work / ".evidence"
        if kind != "docs":
            manifest_path = evidence_dir / "manifest.json"
            if not manifest_path.exists():
                return Outcome(
                    False,
                    "no Evidence: .evidence/manifest.json is missing",
                    "Capture Evidence as docs/process/evidence.md describes.",
                )
            try:
                manifest = jsonv.parse(manifest_path.read_text())
            except ValueError as error:
                return Outcome(False, "Evidence manifest isn't valid JSON", str(error))
            present = {
                str(p.relative_to(evidence_dir)) for p in evidence_dir.rglob("*") if p.is_file()
            }
            problems = evidence.problems(manifest, kind, present)
            if problems:
                return Outcome(False, "Evidence incomplete", "\n".join(problems))
        git(["push", "--force", "-u", "origin", branch], work)
        if kind != "docs":
            publish.publish_evidence(self.site, evidence_dir, sha)
        number_pr = self.open_pr(ticket, attempt, branch, implement.text, kind, sha, manifest)
        self.note(label, str(attempt), "pull request", f"#{number_pr} ({kind})")
        review = self.review(ticket, number_pr, sha, log_dir, attempt)
        if review is not None:
            self.close_pr(number_pr, f"Attempt {attempt} failed review. Next attempt starts fresh.")
            return review
        if kind == "ui":
            critique = self.critique(number_pr, sha, log_dir, label, str(attempt))
            if critique is not None:
                self.close_pr(number_pr, f"Attempt {attempt} failed design critique.")
                return critique
        return self.merge_and_release(ticket, number_pr, attempt)

    def open_pr(
        self,
        ticket: tickets.Ticket,
        attempt: int,
        branch: str,
        summary: str,
        kind: evidence.Kind,
        sha: str,
        manifest: jsonv.JSON,
    ) -> int:
        evidence_text = (
            publish.evidence_markdown(self.site, sha, manifest)
            if kind != "docs"
            else "Docs-only change: no Evidence required."
        )
        body = (
            f"Closes #{ticket.number}\n\n## Summary\n\n{clip(summary, 6000)}\n\n"
            f"## Evidence\n\n{evidence_text}\n\n---\n"
            f"Attempt {attempt} of {MAX_ATTEMPTS}, opened by `scripts/drive.py`. "
            f"Change kind: `{kind}`.\n\n{ATTRIBUTION}\n"
        )
        body_path = self.attempt_dir(ticket.number, attempt) / "pr-body.md"
        body_path.write_text(body)
        url = run(
            [
                "gh",
                "pr",
                "create",
                "--base",
                "main",
                "--head",
                branch,
                "--title",
                ticket.title,
                "--body-file",
                str(body_path),
            ],
            self.paths.work,
        ).out
        return pr_number(url.strip().splitlines()[-1])

    def review(
        self, ticket: tickets.Ticket, pr: int, sha: str, log_dir: Path, attempt: int
    ) -> Outcome | None:
        label = f"#{ticket.number}"
        result = self.session(
            "review",
            self.prompt("review", pr=pr, ticket=ticket.number),
            log_dir,
            "review",
            label,
            str(attempt),
            schema=REVIEW_SCHEMA,
        )
        return self.settle_review(sha, result)

    def settle_review(self, sha: str, result: sessions.Session) -> Outcome | None:
        if not result.ok or not isinstance(result.structured, dict):
            self.post_status(
                sha, pulls.REVIEW_CONTEXT, "error", f"Review session ended: {result.subtype}"
            )
            return Outcome(False, f"review session ended: {result.subtype}", result.text)
        blocking = jsonv.arr(result.structured.get("blocking"))
        self.post_status(
            sha,
            pulls.REVIEW_CONTEXT,
            "failure" if blocking else "success",
            pulls.review_description(len(blocking)),
        )
        if not blocking:
            return None
        lines: list[str] = []
        for item in blocking:
            finding = jsonv.obj(item)
            where = jsonv.text(finding.get("file"))
            line = finding.get("line")
            if isinstance(line, int):
                where += f":{line}"
            problem = jsonv.text(finding.get("problem"))
            fix = jsonv.text(finding.get("fix"))
            lines.append(f"- `{where}`: {problem} Fix: {fix}")
        return Outcome(False, f"{len(blocking)} blocking review finding(s)", "\n".join(lines))

    def critique(
        self, pr: int, sha: str, log_dir: Path, label: str, attempt: str
    ) -> Outcome | None:
        result = self.session(
            "critique",
            self.prompt("critique", pr=pr, sha=sha),
            log_dir,
            "critique",
            label,
            attempt,
        )
        state = self.commit_status(sha, "design-critique")
        if state == "success":
            return None
        return Outcome(False, f"design critique status is {state or 'missing'}", result.text)

    def post_status(self, sha: str, context: str, state: str, description: str) -> None:
        run(
            [
                "gh",
                "api",
                f"repos/{self.slug}/statuses/{sha}",
                "-f",
                f"state={state}",
                "-f",
                f"context={context}",
                "-f",
                f"description={description[:140]}",
            ],
            self.paths.repo,
            check=False,
        )

    def open_pulls(self) -> list[pulls.OpenPull]:
        found = self.gh(
            ["pr", "list", "--state", "open", "--limit", "100", "--json", pulls.LIST_FIELDS]
        )
        return [pulls.from_gh(item) for item in jsonv.arr(found)]

    def pulls_awaiting_review(self) -> list[pulls.OpenPull]:
        return [
            pull
            for pull in self.open_pulls()
            if pulls.awaits_review(pull, self.commit_status(pull.sha, pulls.REVIEW_CONTEXT))
        ]

    def review_open_pulls(self) -> None:
        for pull in self.pulls_awaiting_review():
            self.check_stop()
            try:
                self.review_pull(pull)
            except StopRequestedError, KeyboardInterrupt:
                raise
            except Exception as error:
                self.note(f"PR #{pull.number}", pull.sha[:12], "review", f"driver error: {error}")
                self.post_status(pull.sha, pulls.REVIEW_CONTEXT, "error", f"Driver error: {error}")

    def review_pull(self, pull: pulls.OpenPull) -> None:
        label = f"PR #{pull.number}"
        short = pull.sha[:12]
        log_dir = self.paths.runs / "pulls" / str(pull.number) / short
        self.prepare_work(pull.sha, None)
        result = self.session(
            "review",
            self.prompt("review_pull", pr=pull.number),
            log_dir,
            "review",
            label,
            short,
            schema=REVIEW_SCHEMA,
        )
        refused = self.settle_review(pull.sha, result)
        if refused is not None:
            self.note(label, short, "review", refused.reason)
            return
        changed = git(["diff", "--name-only", "origin/main...HEAD"], self.paths.work).splitlines()
        if evidence.classify(changed) == "ui":
            critique = self.critique(pull.number, pull.sha, log_dir, label, short)
            if critique is not None:
                self.note(label, short, "critique", critique.reason)
                return
        self.enable_auto_merge(pull.number, pull.sha)
        self.note(label, short, "auto-merge", "on; GitHub merges once the required checks pass")

    def enable_auto_merge(self, pr: int, sha: str) -> None:
        run(
            ["gh", "pr", "merge", str(pr), "--auto", "--squash", "--match-head-commit", sha],
            self.paths.repo,
            check=False,
        )

    def commit_status(self, sha: str, context: str) -> str:
        statuses = self.gh(["api", f"repos/{self.slug}/commits/{sha}/statuses"])
        for item in jsonv.arr(statuses):
            status = jsonv.obj(item)
            if status.get("context") == context:
                return jsonv.text(status.get("state"))
        return ""

    def merge_and_release(self, ticket: tickets.Ticket, pr: int, attempt: int) -> Outcome:
        label = f"#{ticket.number}"
        run(["gh", "pr", "merge", str(pr), "--auto", "--squash"], self.paths.repo)
        deadline = clock.now() + MERGE_TIMEOUT
        merge_sha = ""
        while clock.now() < deadline:
            self.check_stop()
            view = jsonv.obj(
                self.gh(["pr", "view", str(pr), "--json", "state,statusCheckRollup,mergeCommit"])
            )
            state = jsonv.text(view.get("state"))
            if state == "MERGED":
                commit = view.get("mergeCommit")
                merge_sha = jsonv.text(jsonv.obj(commit).get("oid")) if commit else ""
                break
            if state == "CLOSED":
                return Outcome(False, f"pull request #{pr} was closed before merging")
            failed = self.failed_checks(view.get("statusCheckRollup"))
            if failed:
                self.close_pr(pr, f"Attempt {attempt}: required checks failed.")
                return Outcome(
                    False, "required checks failed: " + ", ".join(failed), self.ci_logs(view)
                )
            time.sleep(POLL_SECONDS)
        if not merge_sha:
            self.close_pr(pr, f"Attempt {attempt}: not merged within {MERGE_TIMEOUT}.")
            return Outcome(False, f"pull request #{pr} not merged within {MERGE_TIMEOUT}")
        self.note(label, str(attempt), "merged", f"#{pr} {merge_sha[:12]}")
        deploy = self.wait_deploy(merge_sha)
        self.note(label, str(attempt), "deploy", deploy)
        if deploy in {"success", "skipped", "no deploy run"}:
            return Outcome(True, f"merged #{pr}; deploy {deploy}")
        run(
            [
                "gh",
                "issue",
                "reopen",
                str(ticket.number),
                "--comment",
                f"Reopened by the driver: #{pr} merged, but the deploy and Release Gate "
                f"ended `{deploy}`. The next attempt fixes forward on `main`.",
            ],
            self.paths.repo,
            check=False,
        )
        return Outcome(
            False, f"deploy after merging #{pr} ended {deploy}", self.deploy_logs(merge_sha)
        )

    def failed_checks(self, rollup: jsonv.JSON) -> list[str]:
        failed: list[str] = []
        for item in jsonv.arr(rollup) if isinstance(rollup, list) else []:
            check = jsonv.obj(item)
            conclusion = check.get("conclusion") or check.get("state")
            name = check.get("name") or check.get("context")
            if isinstance(conclusion, str) and conclusion.upper() in FAILED_CONCLUSIONS:
                failed.append(name if isinstance(name, str) else "?")
        return failed

    def ci_logs(self, view: dict[str, jsonv.JSON]) -> str:
        rollup = view.get("statusCheckRollup")
        logs: list[str] = []
        for item in jsonv.arr(rollup) if isinstance(rollup, list) else []:
            check = jsonv.obj(item)
            conclusion = check.get("conclusion")
            url = check.get("detailsUrl")
            if not (isinstance(conclusion, str) and conclusion.upper() in FAILED_CONCLUSIONS):
                continue
            if not isinstance(url, str) or "/actions/runs/" not in url:
                continue
            run_id = url.split("/actions/runs/")[1].split("/")[0]
            out = run(["gh", "run", "view", run_id, "--log-failed"], self.paths.repo, check=False)
            logs.append(f"### {check.get('name')}\n\n{clip(out.out, 5000)}")
        return "\n\n".join(logs)

    def wait_deploy(self, sha: str) -> str:
        if run(["git", "cat-file", "-e", f"{sha}:fly.toml"], self.paths.repo, check=False).code:
            git(["fetch", "origin", "main"], self.paths.repo)
            if run(["git", "cat-file", "-e", f"{sha}:fly.toml"], self.paths.repo, check=False).code:
                return "skipped"
        deadline = clock.now() + DEPLOY_TIMEOUT
        appeared = clock.now() + dt.timedelta(minutes=5)
        while clock.now() < deadline:
            self.check_stop()
            runs = jsonv.arr(
                self.gh(
                    [
                        "run",
                        "list",
                        "--workflow",
                        "deploy.yml",
                        "--commit",
                        sha,
                        "--json",
                        "status,conclusion",
                    ]
                )
            )
            if runs:
                latest = jsonv.obj(runs[0])
                if latest.get("status") == "completed":
                    return jsonv.text(latest.get("conclusion"), "unknown")
            elif clock.now() > appeared:
                return "no deploy run"
            time.sleep(POLL_SECONDS)
        return "timed out"

    def deploy_logs(self, sha: str) -> str:
        runs = jsonv.arr(
            self.gh(
                ["run", "list", "--workflow", "deploy.yml", "--commit", sha, "--json", "databaseId"]
            )
        )
        if not runs:
            return ""
        run_id = str(jsonv.integer(jsonv.obj(runs[0]).get("databaseId")))
        return clip(
            run(["gh", "run", "view", run_id, "--log-failed"], self.paths.repo, check=False).out
        )

    def close_pr(self, pr: int, comment: str) -> None:
        run(
            ["gh", "pr", "close", str(pr), "--comment", comment, "--delete-branch"],
            self.paths.repo,
            check=False,
        )

    def close_open_prs(self, number: int, comment: str) -> None:
        found = self.gh(["pr", "list", "--state", "open", "--json", "number,headRefName"])
        for item in jsonv.arr(found):
            pr = jsonv.obj(item)
            if jsonv.text(pr.get("headRefName")).startswith(f"agent/{number}-a"):
                self.close_pr(jsonv.integer(pr.get("number")), comment)

    def triage(self, ticket: tickets.Ticket, guidance_path: Path) -> bool:
        label = f"#{ticket.number}"
        logs = [
            clip((self.attempt_dir(ticket.number, n) / "failure.md").read_text(), 8000)
            for n in (1, 2)
        ]
        result = self.session(
            "triage",
            self.prompt(
                "triage", ticket=ticket.number, title=ticket.title, log1=logs[0], log2=logs[1]
            ),
            self.paths.runs / str(ticket.number),
            "triage",
            label,
            "2",
            schema=TRIAGE_SCHEMA,
            cwd=self.paths.repo,
        )
        decision = jsonv.obj(result.structured) if isinstance(result.structured, dict) else {}
        (self.paths.runs / str(ticket.number) / "triage.json").write_text(jsonv.dump(decision))
        choice = jsonv.text(decision.get("decision"), "escalate")
        summary = jsonv.text(decision.get("summary")) or result.text
        self.note(label, "2", "triage", choice)
        if choice == "retry":
            guidance_path.write_text(jsonv.text(decision.get("guidance")))
            return True
        if choice == "split":
            links = self.file_proposals(
                decision.get("tickets"), f"Proposed split of #{ticket.number}"
            )
            self.hold(
                ticket,
                f"Triage proposes splitting this ticket after two failed attempts.\n\n{summary}\n\n"
                f"Proposed tickets: {', '.join(links)}. Label the ones you approve "
                "`agent-ready`, then close this one.",
            )
            return False
        self.hold(ticket, f"Triage escalated this ticket after two failed attempts.\n\n{summary}")
        return False

    def hold(self, ticket: tickets.Ticket, comment: str) -> None:
        run(["gh", "issue", "comment", str(ticket.number), "--body", comment], self.paths.repo)
        run(
            ["gh", "issue", "edit", str(ticket.number), "--add-label", "needs-human"],
            self.paths.repo,
        )

    def give_up(self, ticket: tickets.Ticket) -> None:
        reasons: list[str] = []
        for n in range(1, MAX_ATTEMPTS + 1):
            failure = self.attempt_dir(ticket.number, n) / "failure.md"
            if failure.exists():
                first = (
                    failure.read_text().split("\n\n")[1] if "\n\n" in failure.read_text() else ""
                )
                reasons.append(f"- Attempt {n}: {first}")
        run(
            [
                "gh",
                "issue",
                "comment",
                str(ticket.number),
                "--body",
                "The driver gave up after three attempts.\n\n" + "\n".join(reasons),
            ],
            self.paths.repo,
        )
        run(
            [
                "gh",
                "issue",
                "edit",
                str(ticket.number),
                "--add-label",
                "agent-failed",
                "--add-label",
                "needs-human",
            ],
            self.paths.repo,
        )
        self.pending(
            f"#{ticket.number}",
            "Failed three attempts: " + "; ".join(r.split(": ", 1)[-1] for r in reasons),
        )
        self.note(f"#{ticket.number}", "3", "agent-failed", "labelled agent-failed and needs-human")

    def file_proposals(self, items: jsonv.JSON, origin: str) -> list[str]:
        links: list[str] = []
        for item in jsonv.arr(items) if isinstance(items, list) else []:
            proposal = jsonv.obj(item)
            body = f"{jsonv.text(proposal.get('body'))}\n\n---\n{origin}. {ATTRIBUTION}\n"
            url = run(
                [
                    "gh",
                    "issue",
                    "create",
                    "--label",
                    "proposal",
                    "--title",
                    jsonv.text(proposal.get("title")),
                    "--body",
                    body,
                ],
                self.paths.repo,
            ).out.strip()
            links.append(url)
        return links

    def needs_human(self, title: str, body: str) -> str:
        return run(
            ["gh", "issue", "create", "--label", "needs-human", "--title", title, "--body", body],
            self.paths.repo,
        ).out.strip()

    def publish_status(self) -> None:
        if self.paths.status.exists():
            publish.publish_file(
                self.site, self.paths.status.read_text(), "run-status.md", "Update run status"
            )

    def wrap_day_if_due(self) -> None:
        last = dt.date.fromisoformat(self.state.last_wrapped)
        due = clock.build_day_due(clock.now(), last)
        if due is None:
            return
        day = due.isoformat()
        self.note("day", day, "end of build day", "start")
        merged = jsonv.arr(
            self.gh(
                [
                    "pr",
                    "list",
                    "--state",
                    "merged",
                    "--search",
                    f"merged:{day}",
                    "--limit",
                    "100",
                    "--json",
                    "number,title,headRefOid",
                ]
            )
        )
        corrections = self.ship_corrections(day)
        maintenance = self.maintain_feature_map(day)
        gallery = self.build_gallery(day, merged)
        self.publish_status()
        pr_lines = "\n".join(
            f"- #{jsonv.integer(pr.get('number'))} {jsonv.text(pr.get('title'))}"
            for pr in (jsonv.obj(item) for item in merged)
        )
        body = (
            f"## Build day {day}\n\n"
            f"- **Gallery:** {gallery}\n"
            f"- **Run status:** {self.site.blob_url('run-status.md')}\n"
            f"- **Corrections:** {corrections}\n"
            f"- **Feature Map maintenance:** {maintenance}\n\n"
            f"### Merged\n\n{pr_lines or 'Nothing merged.'}\n\n"
            "### Your gate\n\nReview the gallery. Write anything you dislike as a comment here; "
            "each one becomes a row in `corrections.md` and the retro reads them. "
            "Log your minutes in the run status's gate table. Then close this issue. "
            "The driver keeps working meanwhile.\n\n"
            f"{ATTRIBUTION}\n"
        )
        self.needs_human(f"Build day {day}: review the gallery", body)
        self.state.last_wrapped = day
        self.save()
        self.note("day", day, "end of build day", "done")

    def ship_corrections(self, day: str) -> str:
        pending = self.paths.pending_corrections
        if not pending.exists():
            return "none"
        rows = [
            line
            for line in pending.read_text().splitlines()
            if line.startswith("| ") and not line.startswith(("| Date", "|---"))
        ]
        if not rows:
            return "none"
        branch = f"agent/eod-{day}-corrections"
        self.prepare_work("origin/main", branch)
        target = self.paths.work / "corrections.md"
        if not target.exists():
            target.write_text(records.CORRECTIONS_HEADER)
        with target.open("a") as handle:
            handle.write("\n".join(rows) + "\n")
        git(["add", "corrections.md"], self.paths.work)
        git(["commit", "-m", f"Log corrections from build day {day}"], self.paths.work)
        git(["push", "--force", "-u", "origin", branch], self.paths.work)
        url = run(
            [
                "gh",
                "pr",
                "create",
                "--base",
                "main",
                "--head",
                branch,
                "--title",
                f"Corrections from build day {day}",
                "--body",
                f"Rows the driver logged on {day}.\n\n{ATTRIBUTION}\n",
            ],
            self.paths.work,
        ).out.strip()
        shipped = self.paths.runs / "corrections-shipped.md"
        with shipped.open("a") as handle:
            handle.write("\n".join(rows) + "\n")
        pending.unlink()
        return url

    def maintain_feature_map(self, day: str) -> str:
        has_skill = run(
            ["git", "cat-file", "-e", "origin/main:.claude/skills/verify-devicedesk/SKILL.md"],
            self.paths.repo,
            check=False,
        )
        if has_skill.code:
            return "skipped (no Feature Map yet)"
        branch = f"agent/eod-{day}-feature-map"
        self.prepare_work("origin/main", branch)
        result = self.session(
            "maintain",
            self.prompt("maintain", branch=branch),
            self.paths.runs / "days" / day,
            "maintain",
            "day",
            day,
        )
        found = jsonv.arr(
            self.gh(["pr", "list", "--head", branch, "--state", "open", "--json", "url"])
        )
        if found:
            url = jsonv.text(jsonv.obj(found[0]).get("url"))
            return f"changed: {url}"
        return clip(result.text, 300) or result.subtype

    def build_gallery(self, day: str, merged: list[jsonv.JSON]) -> str:
        publish.sync(self.site)
        shots: list[publish.Shot] = []
        for item in merged:
            pr = jsonv.obj(item)
            sha = jsonv.text(pr.get("headRefOid"))
            manifest_path = self.site.tree / "sha" / sha / "manifest.json"
            if not manifest_path.exists():
                continue
            for entry in publish.manifest_items(jsonv.parse(manifest_path.read_text())):
                if entry.get("kind") != "screenshot":
                    continue
                viewport = entry.get("viewport")
                note = entry.get("note")
                shots.append(
                    publish.Shot(
                        pr=jsonv.integer(pr.get("number")),
                        title=jsonv.text(pr.get("title")),
                        sha=sha,
                        path=jsonv.text(entry.get("path")),
                        label=" ".join(
                            x
                            for x in (
                                viewport if isinstance(viewport, str) else "",
                                note if isinstance(note, str) else "",
                            )
                            if x
                        ),
                    )
                )
        dest = f"gallery/{day}.html"
        publish.publish_file(self.site, publish.gallery_html(day, shots), dest, f"Gallery {day}")
        return self.site.page_url(dest)

    def latest_deploy(self) -> tuple[str, str]:
        runs = jsonv.arr(
            self.gh(
                [
                    "run",
                    "list",
                    "--workflow",
                    "deploy.yml",
                    "--branch",
                    "main",
                    "--limit",
                    "1",
                    "--json",
                    "conclusion,headSha,status",
                ]
            )
        )
        if not runs:
            return "", ""
        latest = jsonv.obj(runs[0])
        return jsonv.text(latest.get("conclusion")), jsonv.text(latest.get("headSha"))

    def v1_open(self, all_tickets: list[tickets.Ticket]) -> list[int]:
        return [
            t.number
            for t in all_tickets
            if t.is_open and SPEC_PARENT.search(t.body) and "proposal" not in t.labels
        ]

    def idle_step(self, all_tickets: list[tickets.Ticket]) -> bool:
        stalled = tickets.stalled(all_tickets)
        if stalled:
            signature = jsonv.dump(
                {str(k): [str(b) for b in v] for k, v in sorted(stalled.items())}
            )
            if signature != self.state.stall_reported:
                lines = "\n".join(
                    f"- #{n} waits on {', '.join(f'#{b}' for b in blocked)}"
                    for n, blocked in sorted(stalled.items())
                )
                self.needs_human(
                    "Driver stalled: agent-ready tickets are blocked",
                    "Every `agent-ready` ticket waits on an open blocker that the driver "
                    f"can't work on (held for a human, failed, or not agent-ready).\n\n{lines}\n\n"
                    f"{ATTRIBUTION}\n",
                )
                self.state.stall_reported = signature
                self.save()
            return False
        if not self.state.persona_round:
            conclusion, sha = self.latest_deploy()
            if self.v1_open(all_tickets) or conclusion != "success":
                return False
            self.persona_round(sha)
            return True
        real = run(["git", "show", "origin/main:feedback/real.md"], self.paths.repo, check=False)
        if real.code == 0:
            digest = hashlib.sha256(real.out.encode()).hexdigest()
            if digest != self.state.real_feedback_hash:
                self.reproduce(digest)
                return True
        if self.state.real_feedback_hash and not self.state.retro_done:
            self.retro()
            return True
        return False

    def persona_round(self, sha: str) -> None:
        day = clock.now().date().isoformat()
        log_dir = self.paths.runs / "personas" / day
        self.note("personas", day, "persona round", f"start at {sha[:12]}")
        self.prepare_work(sha, None)
        for persona in PERSONAS:
            self.session(
                "persona",
                self.prompt("persona", persona=persona, round=day, sha=sha),
                log_dir,
                persona,
                "personas",
                day,
            )
        owner = self.session(
            "product_owner",
            self.prompt("product_owner", round=day),
            log_dir,
            "product-owner",
            "personas",
            day,
            schema=PROPOSALS_SCHEMA,
        )
        folder = self.paths.work / "feedback" / "personas" / day
        if folder.exists():
            publish.publish_dir(self.site, folder, f"feedback/personas/{day}", f"Personas {day}")
        decision = jsonv.obj(owner.structured) if isinstance(owner.structured, dict) else {}
        links = self.file_proposals(decision.get("proposals"), f"Persona round {day}")
        self.needs_human(
            f"Persona round {day}: choose proposals",
            f"{jsonv.text(decision.get('summary')) or owner.text}\n\n"
            f"Ranked list: {self.site.blob_url(f'feedback/personas/{day}/ranked.md')}\n\n"
            + "\n".join(f"{i}. {link}" for i, link in enumerate(links, 1))
            + "\n\n### Your gate\n\nLabel the proposals you want built `agent-ready` "
            "(and remove `proposal`). When you have real user feedback, commit it as "
            f"`feedback/real.md` on `main`.\n\n{ATTRIBUTION}\n",
        )
        self.state.persona_round = day
        self.save()

    def reproduce(self, digest: str) -> None:
        day = clock.now().date().isoformat()
        log_dir = self.paths.runs / "real" / day
        self.prepare_work("origin/main", None)
        sha = git(["rev-parse", "HEAD"], self.paths.work)
        result = self.session(
            "reproduce",
            self.prompt("reproduce", sha=sha, day=day),
            log_dir,
            "reproduce",
            "real feedback",
            day,
            schema=PROPOSALS_SCHEMA,
        )
        folder = self.paths.work / "feedback" / "real" / day
        if folder.exists():
            publish.publish_dir(self.site, folder, f"feedback/real/{day}", f"Real feedback {day}")
        decision = jsonv.obj(result.structured) if isinstance(result.structured, dict) else {}
        links = self.file_proposals(decision.get("proposals"), f"Real feedback {day}")
        self.needs_human(
            f"Real feedback {day}: choose bug fixes",
            f"{jsonv.text(decision.get('summary')) or result.text}\n\n"
            f"Results: {self.site.blob_url(f'feedback/real/{day}/results.md')}\n\n"
            + "\n".join(f"- {link}" for link in links)
            + "\n\n### Your gate\n\nLabel the fixes you want built `agent-ready`.\n\n"
            f"{ATTRIBUTION}\n",
        )
        self.state.real_feedback_hash = digest
        self.save()

    def retro(self) -> None:
        day = clock.now().date().isoformat()
        self.prepare_work("origin/main", None)
        result = self.session(
            "retro",
            self.prompt("retro", status=str(self.paths.status), runs=str(self.paths.runs)),
            self.paths.runs / "retro",
            "retro",
            "retro",
            day,
            schema=PROPOSALS_SCHEMA,
            extra_dirs=(self.paths.runs, self.paths.repo),
        )
        decision = jsonv.obj(result.structured) if isinstance(result.structured, dict) else {}
        links = self.file_proposals(decision.get("proposals"), f"Retro {day}")
        self.needs_human(
            f"Retro {day}: choose changes",
            f"{jsonv.text(decision.get('summary')) or result.text}\n\n"
            + "\n".join(f"- {link}" for link in links)
            + "\n\n### Your gate\n\nLabel the changes you approve `agent-ready`.\n\n"
            f"{ATTRIBUTION}\n",
        )
        self.state.retro_done = True
        self.save()


def repo_slug(repo: Path) -> str:
    return jsonv.text(
        jsonv.obj(gh_json(["repo", "view", "--json", "nameWithOwner"], repo)).get("nameWithOwner")
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="DeviceDesk delivery driver")
    parser.add_argument("--once", action="store_true", help="work one ticket, then exit")
    parser.add_argument("--dry-run", action="store_true", help="show the next ticket and exit")
    args = parser.parse_args(argv)
    paths = Paths(Path(__file__).resolve().parents[2])
    paths.runs.mkdir(exist_ok=True)
    driver = Driver(paths, repo_slug(paths.repo))
    if args.dry_run:
        all_tickets = driver.fetch_tickets()
        chosen = tickets.next_ticket(all_tickets)
        print(f"next: #{chosen.number} {chosen.title}" if chosen else "next: none")
        print(f"stalled: {tickets.stalled(all_tickets) if not chosen else {}}")
        last = dt.date.fromisoformat(driver.state.last_wrapped)
        print(f"build day due: {clock.build_day_due(clock.now(), last)}")
        waiting = [f"#{pull.number}" for pull in driver.pulls_awaiting_review()]
        print(f"pull requests awaiting review: {', '.join(waiting) or 'none'}")
        return 0
    driver.save()
    driver.note("driver", "", "start", f"pid-owned run in {paths.work}")
    try:
        while True:
            driver.check_stop()
            driver.wrap_day_if_due()
            driver.review_open_pulls()
            all_tickets = driver.fetch_tickets()
            chosen = tickets.next_ticket(all_tickets)
            if chosen is not None:
                driver.work_ticket(chosen)
                if args.once:
                    return 0
                continue
            if not driver.idle_step(all_tickets):
                driver.sleep_until(clock.now() + dt.timedelta(minutes=IDLE_MINUTES))
    except StopRequestedError:
        driver.note("driver", "", "stop", "STOP file found; halted before the next step")
        return 0
    except CommandError as error:
        driver.note("driver", "", "crash", str(error)[:300])
        raise
