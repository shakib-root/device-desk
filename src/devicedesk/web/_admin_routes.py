import datetime as dt
from collections.abc import Callable
from typing import Annotated

from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, Response

from devicedesk.booking import Bookings, Clock, Reason, Refusal, local_today
from devicedesk.identity import Admin, Member
from devicedesk.layout import Layout
from devicedesk.web._admin_views import ADMIN_ADDRESS, admin_sections
from devicedesk.web._block_views import NEW_BLOCK_ADDRESS, block_view, scope_groups
from devicedesk.web._views import date_label

type CurrentActor = Callable[[Request], Member | Admin | None]
type SignInRedirect = Callable[[Request], Response]
type Render = Callable[..., Response]

NOT_ADMIN_MESSAGE = (
    "Only Admins can see who holds every Space. Nothing is shown here. "
    "Your own Bookings are on My bookings."
)
NOT_ADMIN_STATUS = 403


def add_admin_routes(
    app: FastAPI,
    *,
    layout: Layout,
    bookings: Bookings,
    clock: Clock,
    current_actor: CurrentActor,
    sign_in_redirect: SignInRedirect,
    render: Render,
) -> None:
    def refusal_page(request: Request, actor: Member | Admin, reason: Reason) -> Response:
        response = render(
            request,
            "admin.html",
            actor,
            title="Admin",
            refusal={"reason": reason.value, "message": NOT_ADMIN_MESSAGE},
            sections=[],
        )
        response.status_code = NOT_ADMIN_STATUS
        return response

    @app.get(ADMIN_ADDRESS, response_class=HTMLResponse)
    def admin_page(
        request: Request, day: Annotated[dt.date | None, Query(alias="date")] = None
    ) -> Response:
        actor = current_actor(request)
        if actor is None:
            return sign_in_redirect(request)
        date = day or local_today(clock)
        held = bookings.holds_on(actor, date, clock)
        if isinstance(held, Refusal):
            return refusal_page(request, actor, held.reason)
        active = bookings.active_blocks(actor, clock)
        return render(
            request,
            "admin.html",
            actor,
            title="Admin",
            refusal=None,
            date=date,
            date_text=date_label(date),
            readonly=False,
            workday=True,
            sections=admin_sections(layout, held),
            blocks=[] if isinstance(active, Refusal) else [block_view(layout, b) for b in active],
            scope_groups=scope_groups(layout),
            today=local_today(clock).isoformat(),
            new_block_address=NEW_BLOCK_ADDRESS,
        )
