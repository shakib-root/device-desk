import datetime as dt
from collections.abc import Callable
from typing import Annotated
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from devicedesk.booking import BlockPreview, Bookings, Clock, Refusal
from devicedesk.identity import Admin, Member
from devicedesk.layout import Layout
from devicedesk.web._admin_views import ADMIN_ADDRESS, admin_address
from devicedesk.web._block_views import (
    BLOCKS_ADDRESS,
    NEW_BLOCK_ADDRESS,
    block_refusal_view,
    preview_view,
)

type CurrentActor = Callable[[Request], Member | Admin | None]
type SignInRedirect = Callable[[Request], Response]
type Render = Callable[..., Response]


async def submitted_block(request: Request) -> tuple[str, dt.date, dt.date]:
    fields = parse_qs((await request.body()).decode("utf-8", errors="replace"))
    try:
        return (
            fields["scope"][0],
            dt.date.fromisoformat(fields["from"][0]),
            dt.date.fromisoformat(fields["to"][0]),
        )
    except KeyError, IndexError, ValueError:
        raise HTTPException(
            status_code=422, detail="Send scope, from=YYYY-MM-DD and to=YYYY-MM-DD."
        ) from None


def add_block_routes(
    app: FastAPI,
    *,
    layout: Layout,
    bookings: Bookings,
    clock: Clock,
    current_actor: CurrentActor,
    sign_in_redirect: SignInRedirect,
    render: Render,
) -> None:
    def preview_page(
        request: Request, actor: Member | Admin, result: BlockPreview | Refusal
    ) -> Response:
        if isinstance(result, Refusal):
            shown = block_refusal_view(result)
            response = render(
                request,
                "block_preview.html",
                actor,
                title="Block Spaces",
                refusal=shown,
                preview=None,
            )
            response.status_code = shown.status
            return response
        return render(
            request,
            "block_preview.html",
            actor,
            title="Block Spaces",
            refusal=None,
            preview=preview_view(layout, result),
            create_address=BLOCKS_ADDRESS,
            back_address=ADMIN_ADDRESS,
        )

    @app.get(NEW_BLOCK_ADDRESS, response_class=HTMLResponse)
    def preview_block(
        request: Request,
        scope: Annotated[str, Query()],
        from_date: Annotated[dt.date, Query(alias="from")],
        to_date: Annotated[dt.date, Query(alias="to")],
    ) -> Response:
        actor = current_actor(request)
        if actor is None:
            return sign_in_redirect(request)
        return preview_page(
            request, actor, bookings.preview_block(actor, scope, from_date, to_date, clock)
        )

    @app.post(BLOCKS_ADDRESS, response_class=HTMLResponse)
    async def create_block(request: Request) -> Response:
        actor = current_actor(request)
        if actor is None:
            return sign_in_redirect(request)
        scope, from_date, to_date = await submitted_block(request)
        result = bookings.create_block(actor, scope, from_date, to_date, clock)
        if isinstance(result, Refusal):
            return preview_page(request, actor, result)
        return RedirectResponse(admin_address(from_date.isoformat()), status_code=303)

    @app.post(BLOCKS_ADDRESS + "/{block_id}/lift", response_class=HTMLResponse)
    def lift_block(request: Request, block_id: int) -> Response:
        actor = current_actor(request)
        if actor is None:
            return sign_in_redirect(request)
        result = bookings.lift_block(actor, block_id, clock)
        if isinstance(result, Refusal):
            return preview_page(request, actor, result)
        return RedirectResponse(ADMIN_ADDRESS, status_code=303)
