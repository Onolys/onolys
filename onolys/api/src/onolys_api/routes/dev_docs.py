"""Interactive API docs for local/test only: `/v1/docs` serves vendored Redoc (no external host).
Not shipped: the wheel and image exclude this module and `static/` (see pyproject.toml)."""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, HTMLResponse

STATIC = Path(__file__).resolve().parent / "static"
REDOC_JS = "/v1/docs/redoc.standalone.js"  # redoc 2.1.5 (MIT), see static/redoc.LICENSE

_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Onolys API</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{margin:0;font-family:system-ui,sans-serif}</style>
</head>
<body>
<div id="redoc"></div>
<script src="@JS@"></script>
<script>
Redoc.init("/v1/openapi.json", {hideDownloadButton: false, theme: {typography: {
  fontFamily: "system-ui, sans-serif", headings: {fontFamily: "system-ui, sans-serif"},
  code: {fontFamily: "ui-monospace, monospace"}}}}, document.getElementById("redoc"));
</script>
</body>
</html>
""".replace("@JS@", REDOC_JS)


def make_docs_router() -> APIRouter:
    """Serve local Redoc and its vendored script outside the public API schema."""
    router = APIRouter(prefix="/v1", include_in_schema=False)

    @router.get("/docs")
    def docs() -> HTMLResponse:
        return HTMLResponse(_HTML)

    @router.get("/docs/redoc.standalone.js")
    def redoc_js() -> FileResponse:
        return FileResponse(
            STATIC / "redoc.standalone.js",
            media_type="application/javascript",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    return router
