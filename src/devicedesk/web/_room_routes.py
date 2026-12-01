import datetime as dt
from collections.abc import Callable
from typing import Annotated
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from devicedesk.booking import Bookings, Clock, Reason, Refusal
from devicedesk.identity import Admin, Member
from devicedesk.layout import Layout, MeetingRoom
from devicedesk.web._own_bookings import asks_for_someone_else, refuse_booking_for_someone_else
from devicedesk.web._room_views import (
    parse_slots,
    room_refusal_view,
    timeline_address,
    when_text,
)
from devicedesk.web._views import find_room

type CurrentActor = Callable[[Request], Member | Admin | None]
type SignInRedirect = Callable[[Request], Response]
type Render = Callable[..., Response]


async def submitted_booking(request: Request) -> tuple[dt.date, str, str]:
    fields = parse_qs((await request.body()).decode("utf-8", errors="replace"))
    try:
        date = dt.date.fromisoformat(fields["date"][0])
        return date, fields["start"][0], fields["end"][0]
    except KeyError, IndexError, ValueError:
        raise HTTPException(
            status_code=422, detail="Send date=YYYY-MM-DD, start=HH:MM and end=HH:MM."
        ) from None


def add_room_booking_routes(
    app: FastAPI,
    *,
    layout: Layout,
    bookings: Bookings,
    clock: Clock,
    current_actor: CurrentActor,
    sign_in_redirect: SignInRedirect,
    render: Render,
) -> None:
    def known_room(room_id: str) -> MeetingRoom:
        room = find_room(layout, room_id)
        if room is None:
            raise HTTPException(status_code=404, detail="No such Meeting Room")
        return room

    def check(
        actor: Member | Admin, room: MeetingRoom, date: dt.date, start: str, end: str
    ) -> Refusal | None:
        slots = parse_slots(start, end)
        if slots is None:
            return Refusal(Reason.INVALID_SLOTS)
        return bookings.check_room_booking(actor, room.id, date, slots, clock)

    def confirmation_page(
        request: Request,
        actor: Member | Admin,
        room: MeetingRoom,
        fields: tuple[dt.date, str, str],
        refusal: Refusal | None,
    ) -> Response:
        date, start, end = fields
        shown = None if refusal is None else room_refusal_view(refusal, room, date)
        response = render(
            request,
            "book_room.html",
            actor,
            title=f"Book the {room.label}",
            room_id=room.id,
            where=room.label,
            date=date,
            start=start,
            end=end,
            when_text=when_text(date, start, end),
            refusal=shown,
            back_address=timeline_address(date),
        )
        response.status_code = 200 if shown is None else shown.status
        return response

    @app.get("/rooms/{room_id}/book", response_class=HTMLResponse)
    async def confirm_room_booking(
        request: Request,
        room_id: str,
        date: Annotated[dt.date, Query()],
        start: Annotated[str, Query()],
        end: Annotated[str, Query()],
    ) -> Response:
        actor = current_actor(request)
        if actor is None:
            return sign_in_redirect(request)
        if await asks_for_someone_else(request):
            return refuse_booking_for_someone_else(request, actor, render)
        room = known_room(room_id)
        return confirmation_page(
            request, actor, room, (date, start, end), check(actor, room, date, start, end)
        )

    @app.post("/rooms/{room_id}/book", response_class=HTMLResponse)
    async def book_room(request: Request, room_id: str) -> Response:
        actor = current_actor(request)
        if actor is None:
            return sign_in_redirect(request)
        if await asks_for_someone_else(request):
            return refuse_booking_for_someone_else(request, actor, render)
        room = known_room(room_id)
        fields = await submitted_booking(request)
        date, start, end = fields
        slots = parse_slots(start, end)
        if slots is None:
            return confirmation_page(request, actor, room, fields, Refusal(Reason.INVALID_SLOTS))
        result = bookings.book_room(actor, room.id, date, slots, clock)
        if isinstance(result, Refusal):
            return confirmation_page(request, actor, room, fields, result)
        return RedirectResponse(timeline_address(date), status_code=303)
