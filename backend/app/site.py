"""Public deployment: the web app at /, the API under /api, one URL for both.

Run: uvicorn backend.app.site:site. Local development keeps using backend.app.main:app.
"""

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, PlainTextResponse

from .main import create_app

DEFAULT_WEB_DIR = Path(__file__).resolve().parents[2] / "dist"


def web_file(root: Path, path: str) -> Path | None:
    """Expo exports /plan as plan.html. Never serve anything outside the export folder."""
    for name in (path, f"{path}.html") if path else ("index.html",):
        candidate = (root / name).resolve()
        if candidate.is_relative_to(root) and candidate.is_file():
            return candidate
    return None


def create_site(settings=None, web_dir: Path | None = None):
    api = create_app(settings)
    root = Path(web_dir or os.getenv("WEB_DIR") or DEFAULT_WEB_DIR).resolve()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # A mounted app does not run its own startup.
        async with api.router.lifespan_context(api):
            yield

    app = FastAPI(title="FitAgent", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/api", api)

    @app.get("/{path:path}")
    def web(path: str):
        found = web_file(root, path) or web_file(root, "+not-found")
        if found is None:
            return PlainTextResponse("Web app is not built.", status_code=404)
        return FileResponse(found, status_code=404 if found.name == "+not-found.html" else 200)

    return app


site = create_site()
