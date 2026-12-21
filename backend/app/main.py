import math

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.sessions import SessionMiddleware

from app.api import dashboard, links, playlists, spotify, sync, youtube
from app.core.config import settings
from app.core.errors import ExternalResponseError, SpotifyRateLimitError, is_youtube_quota_error
from app.core.frontend import mount_frontend
from app.core.logging import configure_logging, logger
from app.core.security_headers import SecurityHeadersMiddleware

configure_logging()

app = FastAPI(
    title="SyncTune",
    # The interactive docs are for development only.
    openapi_url=None if settings.production else "/openapi.json",
)

if settings.production:
    app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, https_only=settings.production)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(spotify.router)
app.include_router(youtube.router)
app.include_router(sync.router)
app.include_router(dashboard.router)
app.include_router(playlists.router)
app.include_router(links.router)


@app.get("/api/health", include_in_schema=False)
def health() -> dict:
    """For the hosting's health check. Doesn't touch the database on purpose:
    it is called every few seconds and would never let it go to sleep."""
    return {"ok": True}


@app.exception_handler(httpx.HTTPStatusError)
async def external_api_error_handler(request: Request, exc: httpx.HTTPStatusError) -> JSONResponse:
    """Catch-all for unhandled failures calling Spotify/YouTube (spec §41:
    never show a raw HTTP code as the only message). Endpoints that need a
    more specific/actionable message (e.g. VideoNotFoundError, expired
    token) still catch their own exceptions before this ever runs — this
    only covers what nothing more specific caught.
    """
    status = exc.response.status_code
    if is_youtube_quota_error(exc.response):
        detail = "Se alcanzó el límite de uso de YouTube. Se renueva cada día: probá de nuevo más tarde."
    elif status == 429:
        detail = "Spotify o YouTube están limitando las solicitudes por ahora. Esperá un momento y probá de nuevo."
    elif status in (401, 403):
        detail = "No pudimos completar la operación — puede que la conexión haya expirado. Reconectá tu cuenta."
    else:
        detail = "Uno de los servicios externos (Spotify o YouTube) no respondió correctamente. Probá de nuevo."
    logger.warning("external_api_error", extra={"status": status, "path": request.url.path})
    return JSONResponse(status_code=502, content={"detail": detail})


@app.exception_handler(httpx.TransportError)
async def external_api_unreachable_handler(request: Request, exc: httpx.TransportError) -> JSONResponse:
    """Timeouts and dropped connections: there is no response to look at."""
    logger.warning("external_api_unreachable", extra={"path": request.url.path, "error": type(exc).__name__})
    return JSONResponse(
        status_code=502,
        content={"detail": "No pudimos comunicarnos con Spotify o YouTube. Esperá un momento y probá de nuevo."},
    )


@app.exception_handler(SpotifyRateLimitError)
async def spotify_rate_limit_handler(request: Request, exc: SpotifyRateLimitError) -> JSONResponse:
    """Retries are exhausted (see spotify_service._send). Tells the user how
    long to wait when Spotify said it will be more than a minute."""
    wait = "Esperá un momento y probá de nuevo."
    headers = {}
    if exc.retry_after is not None and math.isfinite(exc.retry_after):
        headers["Retry-After"] = str(math.ceil(exc.retry_after))
        if exc.retry_after > 60:
            wait = f"Probá de nuevo en unos {math.ceil(exc.retry_after / 60)} minutos."
    logger.warning("spotify_rate_limit_exhausted", extra={"path": request.url.path})
    return JSONResponse(
        status_code=429,
        content={"detail": f"Spotify está limitando las solicitudes por ahora. {wait}"},
        headers=headers,
    )


@app.exception_handler(ExternalResponseError)
async def external_response_error_handler(request: Request, exc: ExternalResponseError) -> JSONResponse:
    """Spotify/YouTube answered OK but with a shape we don't understand
    (an API change). Logged with the detail for us; the user gets a
    plain-language message, never a stack trace."""
    logger.error("external_response_unexpected", extra={"path": request.url.path, "detail": str(exc)})
    return JSONResponse(
        status_code=502,
        content={"detail": "Spotify o YouTube respondieron algo que no esperábamos. Probá de nuevo en un rato."},
    )


# Last: it answers every path no router took.
if settings.static_dir:
    mount_frontend(app, settings.static_dir)
