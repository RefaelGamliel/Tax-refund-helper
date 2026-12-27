# webapp/security.py
# The server listens only on this computer, but any web page open in the same
# browser can still send requests to 127.0.0.1. This keeps other sites out:
#   - only our own address is accepted as Host (stops DNS rebinding)
#   - requests that a browser sent from another site are refused (stops CSRF)
#   - the page may load and contact nothing but this server (limits injected text)
#   - requests have a size limit
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

HOSTS = {"127.0.0.1", "localhost"}
MAX_BODY = 60_000_000

CSP = "; ".join([
    "default-src 'none'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "connect-src 'self' data:",       # data: the viewer opens a stored signature
    "frame-src blob:",                # the viewer shows an uploaded PDF
    "base-uri 'none'", "form-action 'none'", "frame-ancestors 'none'",
])

HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


def refusal(method: str, path: str, headers) -> tuple[int, str] | None:
    """(status, reason) when the request must not be served."""
    host = headers.get("host", "")
    if host.rsplit(":", 1)[0] not in HOSTS:
        return 403, "unknown host"
    origin = headers.get("origin")
    if origin is not None and origin != f"http://{host}":
        return 403, "other site"
    # following a link to the home page is fine; calling the API or loading files from another site is not
    if headers.get("sec-fetch-site", "none") not in ("same-origin", "none") and path != "/":
        return 403, "other site"
    if method not in ("GET", "HEAD"):
        length = headers.get("content-length", "")
        if not length.isdigit():
            return 411, "length required"
        if int(length) > MAX_BODY:
            return 413, "הקובץ גדול מדי"
    return None


class LocalOnly:
    """ASGI middleware: checks each request before its body is read, and adds the security headers."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "websocket":        # the app has none
            return await send({"type": "websocket.close", "code": 1008})
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def secured(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in HEADERS.items():
                    headers[name] = value
                headers["Cache-Control"] = "no-store" if scope["path"].startswith("/api/") else "no-cache"
            await send(message)

        refused = refusal(scope["method"], scope["path"], Headers(scope=scope))
        if refused:
            return await JSONResponse({"detail": refused[1]}, refused[0])(scope, receive, secured)
        await self.app(scope, receive, secured)
