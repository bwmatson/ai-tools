"""The API and the web app. No login: it is published on loopback only."""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from src.db.database import Database
from src.routes import ROUTERS, guards
from src.routes.state import AppState
from src.settings import Settings


def create_app(settings: Settings, database: Database) -> FastAPI:
    app = FastAPI(title="object-detector")
    app.state.detector = AppState(settings, database)
    guards.install(app, settings.allowed_hosts)
    for router in ROUTERS:
        app.include_router(router)
    if settings.web_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
    return app
