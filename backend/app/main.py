from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import Settings
from .database import Database
from .errors import install_handlers
from .exercise_routes import router as exercise_router
from .exercises import CATALOG_PATH, load_catalog
from .routes import router
from .plan_routes import router as plan_router
from .workout_agent import configure_agent_logging
from .workout_routes import router as workout_router


def create_app(settings: Settings | None = None, catalog_path=None):
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_agent_logging()
        app.state.catalog = load_catalog(catalog_path or CATALOG_PATH)
        database = Database(settings.database_url)
        database.prepare()
        app.state.database = database
        try:
            yield
        finally:
            database.engine.dispose()

    app = FastAPI(title="FitAgent — local demo", version="1.0.0", lifespan=lifespan)
    app.state.settings = settings
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins),
                       allow_credentials=False, allow_methods=["GET", "POST", "PUT", "DELETE"],
                       allow_headers=["Authorization", "Content-Type"],
                       expose_headers=["Retry-After"])

    @app.middleware("http")
    async def private_responses(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    install_handlers(app)
    app.include_router(router)
    app.include_router(exercise_router)
    app.include_router(plan_router)
    app.include_router(workout_router)
    return app


app = create_app()
