from collections.abc import Callable
from urllib.parse import parse_qs

from fastapi import Request
from fastapi.responses import Response

from devicedesk.identity import Admin, Member

type Render = Callable[..., Response]

OTHER_OWNER_FIELDS = frozenset({"owner", "owner_id", "member", "member_id", "for", "on_behalf_of"})
REASON = "booking_for_someone_else"
MESSAGE = (
    "A Booking is always made by its Owner, for themselves. Nobody, Admins included, can book "
    "for someone else, so nothing was booked."
)
STATUS = 403


async def asks_for_someone_else(request: Request) -> bool:
    names = set(request.query_params)
    if request.method == "POST":
        body = (await request.body()).decode("utf-8", errors="replace")
        names |= set(parse_qs(body))
    return not OTHER_OWNER_FIELDS.isdisjoint(names)


def refuse_booking_for_someone_else(
    request: Request, actor: Member | Admin, render: Render
) -> Response:
    response = render(
        request,
        "refusal.html",
        actor,
        title="Book for yourself",
        reason=REASON,
        message=MESSAGE,
        link_address="/",
        link_text="Back to the Office Overview",
    )
    response.status_code = STATUS
    return response
