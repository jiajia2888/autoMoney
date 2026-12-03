"""Shared navigation assets for the unified workbench and development servers."""
from pathlib import Path

from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse


def install_navigation(app):
    app.mount("/workbench-static", StaticFiles(directory=Path(__file__).parent / "web" / "shared"), name="workbench-static")
    @app.get("/account-login/", include_in_schema=False)
    def login_help():
        return FileResponse(Path(__file__).parent / "web" / "tenant" / "scan-help.html")

    @app.get("/browser-extension/", include_in_schema=False)
    @app.get("/browser-extension/{path:path}", include_in_schema=False)
    def legacy_helper(path: str = ""):
        return RedirectResponse("/account-login/", status_code=302)
