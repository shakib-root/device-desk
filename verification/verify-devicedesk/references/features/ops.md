# Ops: health, readiness, logs and deploy

## Sub-features

- `GET /healthz` answers `{"status": "ok", "git_sha": ...}` with no sign-in. It means the process is alive.
- `GET /readyz` answers per-check JSON with no sign-in: `database` (the SQLite file opens), `migrations` (the database is at the Alembic head) and `auth` (production has a strong session secret and test login off). HTTP 200 when every check passes, 503 otherwise. Entra checks join `auth` when sign-in lands.
- Every response carries `x-request-id`. A caller's own `x-request-id` is kept when it is short and printable.
- Logs are JSON, one object per line on stdout: `time`, `level`, `logger`, `message`, `git_sha`, `request_id`. An unhandled exception adds `route` (the route template, such as `/boom/{item}`), `method`, `exception_type` and `exception`, and the caller gets a 500 with the request id.
- `devicedesk` runs Alembic to head on every start, against `DEVICEDESK_DATABASE`, before it serves. On Fly that is the volume at `/data`. Add a migration with `uv run alembic revision -m "<what>"`, which writes into `src/devicedesk/ops/migrations/versions/`.

## Deploy

- `fly.toml`: app `nc-devicedesk`, region `sin`, one `shared-cpu-1x` 256 MB machine, `auto_stop_machines = "suspend"`, 1 GB volume at `/data`. `scripts/check_fly.py` (part of `scripts/check.py`) fails on anything else, and on a `flyctl deploy` without `--ha=false` or any `flyctl scale` in a workflow.
- `deploy` workflow: builds the image remotely, labelled with the git SHA, deploys it, polls `/healthz` and `/readyz` for 60 s, and keeps the deploy log and both JSON answers as the `deploy-evidence-<sha>` artifact. It uses only the `FLY_API_TOKEN` Actions secret and creates `DEVICEDESK_SESSION_SECRET` on Fly once. Every other runtime secret is set by hand with `fly secrets set`.
- `suspend-check` workflow (manual): waits for the machine to reach `suspended`, wakes it with a request and fails if it does not. If it fails, fall back to `stop` and update ADR 0003.

## CLI

```bash
uv run python scripts/devicedesk-ctl reset
curl -s http://localhost:<port>/readyz
uv run python scripts/devicedesk-ctl server-log --tail 20 --save
```

## Gotchas

- Run `devicedesk-ctl` through `uv run python`. Plain `python` can pick another checkout's `devicedesk` entry point.
- `create_app` does not migrate; only `devicedesk` (`main`) does. In tests, call `devicedesk.ops.migrate(path)` before expecting `/readyz` to be green.
- `/metrics` and the request-latency metrics are not built yet.
