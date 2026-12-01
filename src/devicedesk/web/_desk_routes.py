import datetime as dt
from collections.abc import Callable
from typing import Annotated
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from devicedesk.booking import Bookings, Clock, Reason, Refusal
from devicedesk.identity import Admin, Member
from devicedesk.layout import Layout
from devicedesk.web._own_bookings import asks_for_someone_else, refuse_booking_for_someone_else
from devicedesk.web._views import area_address, date_label, find_desk, refusal_view

type CurrentActor = Callable[[Request], Member | Admin | None]
type SignInRedirect = Callable[[Request], Response]
type Render = Callable[..., Response]


async def submitted_date(request: Request) -> dt.date:
    fields = parse_qs((await request.body()).decode("utf-8", errors="replace"))
    try:
        return dt.date.fromisoformat(fields["date"][0])
    except KeyError, IndexError, ValueError:
        raise HTTPException(status_code=422, detail="Send the date as date=YYYY-MM-DD.") from None


def add_desk_booking_routes(
    app: FastAPI,
    *,
    layout: Layout,
    bookings: Bookings,
    clock: Clock,
    current_actor: CurrentActor,
    sign_in_redirect: SignInRedirect,
    render: Render,
) -> None:
    def confirmation_page(
        request: Request,
        actor: Member | Admin,
        desk_id: str,
        date: dt.date,
        refusal: Refusal | None,
    ) -> Response:
        found = find_desk(layout, desk_id)
        if found is None or (refusal is not None and refusal.reason is Reason.UNKNOWN_SPACE):
            raise HTTPException(status_code=404, detail="No such Desk")
        area, desk = found
        shown = None if refusal is None else refusal_view(layout, refusal, area, desk, date)
        response = render(
            request,
            "book_desk.html",
            actor,
            title="Book a Desk",
            desk_id=desk.id,
            where=f"{area.name}, {desk.label}",
            date=date,
            date_text=date_label(date),
            refusal=shown,
            back_address=area_address(area, date),
        )
        response.status_code = 200 if shown is None else shown.status
        return response

    @app.get("/desks/{desk_id}/book", response_class=HTMLResponse)
    async def confirm_desk_booking(
        request: Request, desk_id: str, date: Annotated[dt.date, Query()]
    ) -> Response:
        actor = current_actor(request)
        if actor is None:
            return sign_in_redirect(request)
        if await asks_for_someone_else(request):
            return refuse_booking_for_someone_else(request, actor, render)
        refusal = bookings.check_desk_booking(actor, desk_id, date, clock)
        return confirmation_page(request, actor, desk_id, date, refusal)

    @app.post("/desks/{desk_id}/book", response_class=HTMLResponse)
    async def book_desk(request: Request, desk_id: str) -> Response:
        actor = current_actor(request)
        if actor is None:
            return sign_in_redirect(request)
        if await asks_for_someone_else(request):
            return refuse_booking_for_someone_else(request, actor, render)
        date = await submitted_date(request)
        result = bookings.book_desk(actor, desk_id, date, clock)
        if isinstance(result, Refusal):
            return confirmation_page(request, actor, desk_id, date, result)
        found = find_desk(layout, desk_id)
        if found is None:
            raise HTTPException(status_code=404, detail="No such Desk")
        return RedirectResponse(area_address(found[0], date), status_code=303)
