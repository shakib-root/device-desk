import datetime as dt
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from devicedesk.booking import Bookings, Clock, Refusal, State, local_today
from devicedesk.identity import Admin, Member, actor_for_test_login
from devicedesk.layout import load_layout
from devicedesk.ops import (
    RequestContextMiddleware,
    database_check,
    migrations_check,
    ops_router,
)
from devicedesk.web._session import (
    local_path_or_home,
    sign_in,
    sign_in_address,
    sign_out,
    signed_in_actor,
)
from devicedesk.web._settings import Environment, Settings, auth_config_check
from devicedesk.web._views import (
    area_views,
    date_label,
    meeting_room_views,
    overview_cards,
)

PACKAGE = Path(__file__).parent
SESSION_COOKIE = "devicedesk_session"
SESSION_LIFETIME_SECONDS = 14 * 24 * 60 * 60

type Day = Annotated[dt.date | None, Query(alias="date")]


def create_app(settings: Settings, clock: Clock) -> FastAPI:
    layout = load_layout(settings.layout_path)
    bookings = Bookings(settings.database_path, layout)
    templates = Jinja2Templates(directory=PACKAGE / "templates")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret,
        session_cookie=SESSION_COOKIE,
        max_age=SESSION_LIFETIME_SECONDS,
        same_site="lax",
        https_only=settings.environment is Environment.PRODUCTION,
    )
    app.add_middleware(RequestContextMiddleware)
    app.include_router(
        ops_router(
            {
                "database": database_check(settings.database_path),
                "migrations": migrations_check(settings.database_path),
                "auth": lambda: auth_config_check(settings),
            },
            settings.git_sha,
        )
    )
    app.mount("/static", StaticFiles(directory=PACKAGE / "static"), name="static")

    def current_actor(request: Request) -> Member | Admin | None:
        return signed_in_actor(request.session, settings.admin_emails)

    def sign_in_redirect(request: Request) -> Response:
        path_and_query = request.url.path
        if request.url.query:
            path_and_query = f"{path_and_query}?{request.url.query}"
        return RedirectResponse(sign_in_address(path_and_query), status_code=303)

    def state_for(actor: Member | Admin, day: dt.date | None) -> State:
        result = bookings.state_for_date(actor, day or local_today(clock), clock)
        if isinstance(result, Refusal):
            raise HTTPException(status_code=403, detail=result.reason.value)
        return result

    def render(request: Request, name: str, actor: Member | Admin, **context: object) -> Response:
        return templates.TemplateResponse(
            request,
            name,
            {
                "actor": actor,
                "areas": layout.areas,
                "meeting_rooms_name": layout.meeting_rooms.name,
                **context,
            },
        )

    @app.get("/", response_class=HTMLResponse)
    def office_overview(request: Request, day: Day = None) -> Response:
        actor = current_actor(request)
        if actor is None:
            return sign_in_redirect(request)
        state = state_for(actor, day)
        return render(
            request,
            "overview.html",
            actor,
            title="Office Overview",
            date=state.date,
            date_text=date_label(state.date),
            readonly=state.readonly,
            cards=overview_cards(layout, state, state.date),
        )

    @app.get("/areas/{area_id}", response_class=HTMLResponse)
    def area_page(request: Request, area_id: str, day: Day = None) -> Response:
        actor = current_actor(request)
        if actor is None:
            return sign_in_redirect(request)
        state = state_for(actor, day)
        spaces = area_views(layout, state, area_id)
        if spaces is None:
            raise HTTPException(status_code=404, detail="No such area")
        area_name = next(area.name for area in layout.areas if area.id == area_id)
        return render(
            request,
            "area.html",
            actor,
            title=area_name,
            date=state.date,
            date_text=date_label(state.date),
            readonly=state.readonly,
            spaces=spaces,
        )

    @app.get("/meeting-rooms", response_class=HTMLResponse)
    def meeting_rooms_page(request: Request, day: Day = None) -> Response:
        actor = current_actor(request)
        if actor is None:
            return sign_in_redirect(request)
        state = state_for(actor, day)
        return render(
            request,
            "meeting_rooms.html",
            actor,
            title=layout.meeting_rooms.name,
            date=state.date,
            date_text=date_label(state.date),
            readonly=state.readonly,
            spaces=meeting_room_views(state),
        )

    @app.get("/api/state")
    def state_endpoint(request: Request, day: Day = None) -> Response:
        actor = current_actor(request)
        if actor is None:
            return JSONResponse({"detail": "Sign in first"}, status_code=401)
        return JSONResponse(state_for(actor, day).to_json())

    @app.get("/api/version")
    def version_endpoint() -> Response:
        return JSONResponse({"git_sha": settings.git_sha})

    @app.get("/login", response_class=HTMLResponse)
    def login_page(
        request: Request, next_path: Annotated[str, Query(alias="next")] = "/"
    ) -> Response:
        return templates.TemplateResponse(
            request,
            "login.html",
            {
                "next_path": local_path_or_home(next_path),
                "test_login_enabled": settings.test_login_enabled,
                "actor": None,
                "areas": layout.areas,
                "meeting_rooms_name": layout.meeting_rooms.name,
                "title": "Sign in",
            },
            status_code=200 if settings.test_login_enabled else 503,
        )

    @app.post("/logout")
    def logout(request: Request) -> Response:
        sign_out(request.session)
        return RedirectResponse("/login", status_code=303)

    if settings.test_login_enabled:

        def sign_in_for_testing(
            request: Request,
            who: Annotated[str, Query(alias="as")],
            next_path: Annotated[str, Query(alias="next")] = "/",
        ) -> Response:
            actor = actor_for_test_login(who, settings.admin_emails)
            if actor is None:
                raise HTTPException(
                    status_code=400,
                    detail="Use as=member, as=admin or as=<an email address>.",
                )
            sign_in(request.session, actor)
            return RedirectResponse(local_path_or_home(next_path), status_code=303)

        app.add_api_route("/test-login", sign_in_for_testing, methods=["GET"])

    return app
