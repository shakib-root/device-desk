from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from devicedesk.booking import Booking, Bookings, Clock, Refusal
from devicedesk.identity import Admin, Member
from devicedesk.layout import Layout
from devicedesk.web._admin_views import admin_address
from devicedesk.web._views import (
    MY_BOOKINGS_ADDRESS,
    booking_started,
    booking_view,
    booking_when,
    booking_where,
    cancel_refusal_view,
)

type CurrentActor = Callable[[Request], Member | Admin | None]
type SignInRedirect = Callable[[Request], Response]
type Render = Callable[..., Response]


def add_my_bookings_routes(
    app: FastAPI,
    *,
    layout: Layout,
    bookings: Bookings,
    clock: Clock,
    current_actor: CurrentActor,
    sign_in_redirect: SignInRedirect,
    render: Render,
) -> None:
    def cancellation_page(
        request: Request, actor: Member | Admin, booking_id: int, result: Booking | Refusal
    ) -> Response:
        if isinstance(result, Refusal):
            shown = cancel_refusal_view(result)
            response = render(
                request,
                "cancel_booking.html",
                actor,
                title="Cancel a Booking",
                booking_id=booking_id,
                where=None,
                date_text=None,
                started=False,
                refusal=shown,
                others=False,
                back_address=MY_BOOKINGS_ADDRESS,
            )
            response.status_code = shown.status
            return response
        others = result.owner_id != actor.id
        return render(
            request,
            "cancel_booking.html",
            actor,
            title="Cancel a Booking",
            booking_id=booking_id,
            where=booking_where(layout, result),
            date_text=booking_when(result),
            started=booking_started(result, clock),
            refusal=None,
            others=others,
            back_address=admin_address(result.date.isoformat()) if others else MY_BOOKINGS_ADDRESS,
        )

    @app.get("/my-bookings", response_class=HTMLResponse)
    def my_bookings(request: Request) -> Response:
        actor = current_actor(request)
        if actor is None:
            return sign_in_redirect(request)
        listed = bookings.list_bookings(actor, clock)
        views = (
            []
            if isinstance(listed, Refusal)
            else [booking_view(layout, booking, clock) for booking in listed]
        )
        return render(
            request,
            "my_bookings.html",
            actor,
            title="My bookings",
            upcoming=[view for view in views if view.status == "upcoming"],
            history=[view for view in views if view.status != "upcoming"],
        )

    @app.get("/bookings/{booking_id}/cancel", response_class=HTMLResponse)
    def confirm_cancellation(request: Request, booking_id: int) -> Response:
        actor = current_actor(request)
        if actor is None:
            return sign_in_redirect(request)
        return cancellation_page(
            request, actor, booking_id, bookings.check_cancellation(actor, booking_id, clock)
        )

    @app.post("/bookings/{booking_id}/cancel", response_class=HTMLResponse)
    def cancel_booking(request: Request, booking_id: int) -> Response:
        actor = current_actor(request)
        if actor is None:
            return sign_in_redirect(request)
        result = bookings.cancel(actor, booking_id, clock)
        if isinstance(result, Refusal):
            return cancellation_page(request, actor, booking_id, result)
        if result.owner_id != actor.id:
            return RedirectResponse(admin_address(result.date.isoformat()), status_code=303)
        return RedirectResponse(MY_BOOKINGS_ADDRESS, status_code=303)
