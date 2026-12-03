"""Bound request bodies before decoding or writing them."""

from collections.abc import AsyncIterator, Callable

from starlette.requests import ClientDisconnect, Request
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class BodyTooLarge(Exception):
    """Signal that the declared body size or streamed byte count exceeds the limit."""
    pass


async def bounded_stream(request: Request, limit: int) -> AsyncIterator[bytes]:
    """Check declared lengths first, then stop yielding at the chunk that exceeds the limit."""
    limit_digits = str(limit)
    for length in request.headers.getlist("content-length"):
        if length.isascii() and length.isdecimal():
            digits = length.lstrip("0") or "0"
            if (len(digits), digits) > (len(limit_digits), limit_digits):
                raise BodyTooLarge

    seen = 0
    async for chunk in request.stream():
        seen += len(chunk)
        if seen > limit:
            raise BodyTooLarge
        yield chunk


async def read_bounded_body(request: Request, limit: int) -> bytearray:
    """Accumulate request chunks while applying the shared byte cap."""
    body = bytearray()
    async for chunk in bounded_stream(request, limit):
        body.extend(chunk)
    return body


class BodyLimitMiddleware:
    """Dispatch only after a complete request body fits within the configured limit."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        limit: int,
        reject: Callable[[Scope], Response],
        exempt: Callable[[Scope], bool],
    ) -> None:
        self.app = app
        self.limit = limit
        self.reject = reject
        self.exempt = exempt

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Buffer capped HTTP requests and replay only bodies that fit."""
        if scope["type"] != "http" or self.exempt(scope):
            await self.app(scope, receive, send)
            return

        try:
            body: bytes | None = bytes(await read_bounded_body(Request(scope, receive), self.limit))
        except BodyTooLarge:
            await self.reject(scope)(scope, receive, send)
            return
        except ClientDisconnect:
            return

        async def replay() -> Message:
            nonlocal body
            if body is None:
                return await receive()
            message = {"type": "http.request", "body": body, "more_body": False}
            body = None
            return message

        await self.app(scope, replay, send)
