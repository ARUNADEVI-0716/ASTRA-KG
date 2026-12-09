"""Public SPA shell routes for a separately protected same-origin API."""

from pathlib import Path, PurePosixPath

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
PUBLIC_FILE = "/orbital-banner.jpg"
RESERVED = {"api", "docs", "redoc", "openapi.json"}


def frontend_path(path):
    pieces = path.lstrip("/").split("/")
    if pieces[0] in RESERVED or "\\" in path or any(part.startswith(".") for part in pieces):
        return False
    return path == PUBLIC_FILE or path.startswith("/assets/") or not PurePosixPath(path).suffix


def install_frontend(app: FastAPI, directory: Path):
    index = directory / "index.html"
    if not index.is_file() or not (directory / "assets").is_dir():
        raise RuntimeError("Frontend serving is enabled. Build frontend/dist before starting the API.")
    app.mount("/assets", StaticFiles(directory=directory / "assets"), name="frontend-assets")

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def frontend(request: Request, path: str):
        location = "/" + path
        if frontend_path(location) and location == PUBLIC_FILE and (directory / path).is_file():
            return FileResponse(directory / path)
        accepts_html = "text/html" in request.headers.get("accept", "").lower()
        if not frontend_path(location) or location.startswith("/assets/") or location == PUBLIC_FILE or not accepts_html:
            raise HTTPException(status_code=404)
        return FileResponse(index)
