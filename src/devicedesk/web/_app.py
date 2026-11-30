from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated, cast

import uvicorn
from fastapi import APIRouter, Depends, FastAPI, Query
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request

from devicedesk.booking import Bookings, Clock, DayState, RoomView, SystemClock, office_today
from devicedesk.identity import Admin, Member
from devicedesk.layout import Layout, load_layout
from devicedesk.web import _session, _view
from devicedesk.web._settings import Settings

HERE = Path(__file__).parent
DATE_HINT = "Use a date like 2026-11-29 (YYYY-MM-DD)."
SESSION_DAYS = 14

NextText = Annotated[str | None, Query(alias="next")]
DateText = Annotated[str | None, Query(alias="date")]


@dataclass(frozen=True)
class Services:
    settings: Settings
    layout: Layout
    bookings: Bookings
    clock: Clock
    templates: Jinja2Templates


def _services(request: Request) -> Services:
    return cast(Services, request.app.state.services)


def _signed_in_actor(request: Request) -> Member | Admin:
    found = _session.signed_in_actor(request, _services(request).settings.admin_emails)
    if found is None:
        raise _session.LoginRequiredError(_session.current_path(request))
    return found


SignedIn = Annotated[Member | Admin, Depends(_signed_in_actor)]


def create_app(settings: Settings, clock: Clock | None = None) -> FastAPI:
    layout = load_layout()
    bookings = Bookings.open(settings.database_path, layout)
    services = Services(
        settings=settings,
        layout=layout,
        bookings=bookings,
        clock=clock or SystemClock(),
        templates=Jinja2Templates(directory=HERE / "templates"),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        yield
        bookings.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.services = services
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret,
        same_site="lax",
        https_only=settings.environment == "production",
        max_age=SESSION_DAYS * 24 * 3600,
    )
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    _add_error_handlers(app, services)
    app.include_router(_auth_routes(services))
    app.include_router(_floor_routes(services))
    return app


def create_app_from_environment() -> FastAPI:
    return create_app(Settings.from_environment())


def main() -> None:
    settings = Settings.from_environment()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="info")


def _is_api(request: Request) -> bool:
    return request.url.path.startswith("/api/")


def _add_error_handlers(app: FastAPI, services: Services) -> None:
    async def login_required(request: Request, error: Exception) -> Response:
        target = _session.login_url(cast(_session.LoginRequiredError, error).next_path)
        if _is_api(request):
            return JSONResponse({"error": "Sign in first.", "next": target}, status_code=401)
        return RedirectResponse(target, status_code=303)

    async def bad_request(request: Request, error: Exception) -> Response:
        message = str(error)
        if _is_api(request):
            return JSONResponse({"error": message}, status_code=400)
        return services.templates.TemplateResponse(
            request,
            "error.html",
            {"message": message, "title": "Can't show that"},
            status_code=400,
        )

    app.add_exception_handler(_session.LoginRequiredError, login_required)
    app.add_exception_handler(_session.BadRequestError, bad_request)


def _auth_routes(services: Services) -> APIRouter:
    router = APIRouter()

    @router.get("/login")
    def login_page(request: Request, next_text: NextText = None) -> Response:
        return services.templates.TemplateResponse(
            request,
            "login.html",
            {
                "title": "Sign in",
                "test_login": services.settings.test_login_enabled,
                "next_path": _session.safe_next(next_text),
            },
        )

    @router.get("/test-login")
    def test_login(
        request: Request, requested: Annotated[str, Query(alias="as")], next_text: NextText = None
    ) -> Response:
        if not services.settings.test_login_enabled:
            return Response(status_code=404)
        member_id, email, name = _session.identity_for_test_login(
            requested, services.settings.admin_emails
        )
        _session.sign_in(request, member_id, email, name)
        return RedirectResponse(_session.safe_next(next_text), status_code=303)

    @router.post("/logout")
    def logout(request: Request) -> Response:
        _session.sign_out(request)
        return RedirectResponse("/login", status_code=303)

    return router


def _floor_routes(services: Services) -> APIRouter:
    router = APIRouter()
    layout = services.layout
    room = layout.meeting_rooms[0]

    def chosen_date(text: str | None) -> date:
        if text is None:
            return office_today(services.clock)
        try:
            return date.fromisoformat(text)
        except ValueError as error:
            raise _session.BadRequestError(f"{text!r} is not a date. {DATE_HINT}") from error

    def render(
        request: Request,
        who: Member | Admin,
        state: DayState,
        template: str,
        **context: object,
    ) -> Response:
        return services.templates.TemplateResponse(
            request,
            template,
            {
                "who": who,
                "is_admin": isinstance(who, Admin),
                "readonly": state.readonly,
                "day_iso": state.date.isoformat(),
                "day_text": _view.format_day(state.date),
                "areas": layout.areas,
                "room": room,
                **context,
            },
        )

    @router.get("/")
    def overview(request: Request, who: SignedIn, date_text: DateText = None) -> Response:
        state = services.bookings.state_for_date(who, chosen_date(date_text), services.clock)
        return render(
            request,
            who,
            state,
            "overview.html",
            title="Office Overview",
            page="overview",
            cards=_view.overview_cards(state, layout),
        )

    @router.get("/areas/{area_id}")
    def area_page(
        request: Request, area_id: str, who: SignedIn, date_text: DateText = None
    ) -> Response:
        area = layout.area(area_id)
        if area is None:
            return Response("No such area.", status_code=404)
        state = services.bookings.state_for_date(who, chosen_date(date_text), services.clock)
        return render(
            request,
            who,
            state,
            "area.html",
            title=area.name,
            page=area.id,
            area=area,
            spaces=_view.desk_rows(state, layout, area.id),
        )

    @router.get("/meeting-room")
    def meeting_room_page(request: Request, who: SignedIn, date_text: DateText = None) -> Response:
        state = services.bookings.state_for_date(who, chosen_date(date_text), services.clock)
        view = next(
            space for space in state.spaces if isinstance(space, RoomView) and space.id == room.id
        )
        return render(
            request,
            who,
            state,
            "meeting_room.html",
            title=room.name,
            page="meeting-room",
            space=_view.room_row(view),
            capacity=view.capacity,
            slots=_view.slot_rows(view),
        )

    @router.get("/api/state")
    def state_endpoint(who: SignedIn, date_text: DateText = None) -> JSONResponse:
        state = services.bookings.state_for_date(who, chosen_date(date_text), services.clock)
        return JSONResponse(_view.state_to_json(state))

    return router
