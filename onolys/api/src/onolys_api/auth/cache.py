"""Cache policy for private HTTP API responses."""

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_NO_STORE_EXEMPT = frozenset({"/v1/healthz", "/v1/docs", "/v1/docs/redoc.standalone.js",
                              "/v1/openapi.json"})  # fmt: skip


class NoStoreMiddleware:
    """`Cache-Control: private, no-store` on every /v1 response but health and docs.

    A route's own Cache-Control wins. Errors get it too: harmless, and one rule is simpler.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/v1/") or path in _NO_STORE_EXEMPT:
            await self.app(scope, receive, send)
            return

        async def send_no_store(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = message.get("headers", [])
                if not any(k.lower() == b"cache-control" for k, _ in headers):
                    message = {
                        **message,
                        "headers": [*headers, (b"cache-control", b"private, no-store")],
                    }
            await send(message)

        await self.app(scope, receive, send_no_store)
