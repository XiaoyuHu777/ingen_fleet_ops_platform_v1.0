"""Serve the no-build Operator Dashboard and its same-origin scripts."""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter(include_in_schema=False)
ASSETS = Path(__file__).with_name("dashboard_assets")
HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; "
        "connect-src 'self'; form-action 'self'; base-uri 'none'; "
        "frame-ancestors 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


@router.get("/dashboard")
def dashboard() -> FileResponse:
    return FileResponse(ASSETS / "index.html", media_type="text/html", headers=HEADERS)


@router.get("/dashboard/assets/{asset}")
def dashboard_asset(asset: str) -> FileResponse:
    media_types = {"dashboard.css": "text/css", "dashboard.js": "text/javascript"}
    if asset not in media_types:
        raise HTTPException(status_code=404)
    return FileResponse(ASSETS / asset, media_type=media_types[asset], headers=HEADERS)
