import logging
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from devicedesk.ops._logging import REQUEST_ID

REQUEST_ID_HEADER = "x-request-id"
UNMATCHED_ROUTE = "unmatched"
MAXIMUM_REQUEST_ID_LENGTH = 64
SERVER_ERROR_BODY = b'{"detail":"Something went wrong. Quote the request id when you report it."}'
LOGGER = logging.getLogger("devicedesk.requests")


def _request_id_from(scope: Scope) -> str:
    for name, value in scope["headers"]:
        if name.decode("latin-1").lower() == REQUEST_ID_HEADER:
            supplied = value.decode("latin-1").strip()
            if supplied and len(supplied) <= MAXIMUM_REQUEST_ID_LENGTH and supplied.isprintable():
                return supplied
    return uuid.uuid4().hex


def _route_of(scope: Scope) -> str:
    template = getattr(scope.get("route"), "path", None)
    return template if isinstance(template, str) else UNMATCHED_ROUTE


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request_id = _request_id_from(scope)
        token = REQUEST_ID.set(request_id)
        answered = False

        async def send_with_id(message: Message) -> None:
            nonlocal answered
            if message["type"] == "http.response.start":
                answered = True
                message["headers"] = [
                    *message.get("headers", []),
                    (REQUEST_ID_HEADER.encode(), request_id.encode("latin-1")),
                ]
            await send(message)

        try:
            await self._app(scope, receive, send_with_id)
        except Exception:
            LOGGER.exception(
                "Unhandled exception",
                extra={"route": _route_of(scope), "method": scope["method"]},
            )
            if answered:
                raise
            await _answer_with_server_error(send, request_id)
        finally:
            REQUEST_ID.reset(token)


async def _answer_with_server_error(send: Send, request_id: str) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": 500,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(SERVER_ERROR_BODY)).encode()),
                (REQUEST_ID_HEADER.encode(), request_id.encode("latin-1")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": SERVER_ERROR_BODY})
