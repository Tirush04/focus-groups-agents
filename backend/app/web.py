"""Serves the built web page from the same address as the API, so one container is the whole app."""
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

MAX_BODY_BYTES = 12 * 1024 * 1024
GOOGLE = "https://accounts.google.com/gsi"
HEADERS = {
    "Content-Security-Policy": (
        f"default-src 'self'; script-src 'self' {GOOGLE}/client; frame-src {GOOGLE}/; connect-src 'self' {GOOGLE}/; "
        f"style-src 'self' 'unsafe-inline' {GOOGLE}/style; img-src 'self' data:; font-src 'self' data:; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"),
    "Cross-Origin-Opener-Policy": "same-origin-allow-popups",  # Google's sign-in window
    "Referrer-Policy": "strict-origin-when-cross-origin",  # Google checks which site the button is on
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
}


def web_router(folder: str) -> APIRouter:
    root, router = Path(folder).resolve(), APIRouter()

    @router.get("/{path:path}")
    def page(path: str):
        file = (root / path).resolve()
        if path.startswith(("api/", "assets/")) and not (file.is_relative_to(root) and file.is_file()):
            raise HTTPException(404, "Not found")
        if not file.is_relative_to(root) or not file.is_file():
            file = root / "index.html"  # the page's own addresses, e.g. /studies/3
        cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
        return FileResponse(file, headers=HEADERS | {"Cache-Control": cache})
    return router


class LimitBody:
    """Stops reading an oversized upload (form data is read before any sign-in check runs)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        size = 0

        async def counted():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_BODY_BYTES:
                raise HTTPException(413, "That upload is too large")
            return message
        await self.app(scope, counted, send)
