from collections.abc import Mapping

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response

from devicedesk.ops._checks import Check, CheckResult


def _run(checks: Mapping[str, Check]) -> dict[str, CheckResult]:
    results: dict[str, CheckResult] = {}
    for name, check in checks.items():
        try:
            results[name] = check()
        except Exception as error:
            results[name] = CheckResult(False, f"The check itself failed: {error}")
    return results


def ops_router(checks: Mapping[str, Check], git_sha: str) -> APIRouter:
    router = APIRouter()

    @router.get("/healthz")
    def healthz() -> Response:
        return JSONResponse({"status": "ok", "git_sha": git_sha})

    @router.get("/readyz")
    def readyz() -> Response:
        results = _run(checks)
        ready = all(result.ok for result in results.values())
        body = {
            "status": "ok" if ready else "failing",
            "git_sha": git_sha,
            "checks": {
                name: {"ok": result.ok, "detail": result.detail} for name, result in results.items()
            },
        }
        return JSONResponse(body, status_code=200 if ready else 503)

    return router
