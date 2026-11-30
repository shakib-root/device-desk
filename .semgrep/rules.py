from fastapi import FastAPI


def unguarded_route(app: FastAPI, handler) -> None:
    # ruleid: test-login-route-only-when-enabled
    app.add_api_route("/test-login", handler, methods=["GET"])


def guarded_route(app: FastAPI, handler, settings) -> None:
    if settings.test_login_enabled:
        # ok: test-login-route-only-when-enabled
        app.add_api_route("/test-login", handler, methods=["GET"])


def unguarded_decorator(app: FastAPI) -> None:
    # ruleid: test-login-route-only-when-enabled
    @app.get("/test-login")
    def sign_in() -> None: ...


def other_route(app: FastAPI, handler) -> None:
    # ok: test-login-route-only-when-enabled
    app.add_api_route("/login", handler)


def hard_coded_on() -> None:
    # ruleid: test-login-setting-only-from-settings
    Settings(environment="development", test_login_enabled=True)


def hard_coded_off() -> None:
    # ok: test-login-setting-only-from-settings
    Settings(environment="development", test_login_enabled=False)


def assigned(settings) -> None:
    # ruleid: test-login-setting-only-from-settings
    settings.test_login_enabled = True
