"""Serves the built frontend from the API's own server, so a deployment is a
single service and the session cookie stays first-party."""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse


def mount_frontend(app: FastAPI, directory: str) -> None:
    root = Path(directory).resolve()
    index = root / "index.html"
    if not index.is_file():
        raise RuntimeError(f"STATIC_DIR no tiene un index.html: {root}")

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="No encontrado.")
        file = (root / path).resolve()
        if file.is_file() and file.is_relative_to(root):
            # Vite puts a content hash in the name of everything in assets/.
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(file, headers={"Cache-Control": cache})
        if path.startswith("assets/"):
            raise HTTPException(status_code=404, detail="No encontrado.")
        # React Router resolves every other path in the browser.
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
