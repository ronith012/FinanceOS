"""FastAPI app factory (02-architecture.md #2, 06-security-testing.md).

Loopback-only in packaged mode, restrictive CORS, stable error envelope.
"""
from __future__ import annotations

import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ..config import Settings, load_settings
from ..errors import AppError
from ..persistence.archive import SourceArchive
from ..persistence.db import create_db_engine, init_schema
from ..services.ai_service import AIService
from ..services.analysis_service import AnalysisService
from ..services.dataset_service import DatasetService
from ..services.import_service import ImportService
from ..services.portfolio_service import PortfolioService
from ..services.workspace_service import WorkspaceService
from .routes import router


def create_app(
    settings: Settings | None = None,
    archive_dir: str = "./financeos_archive",
    allowed_origins: list[str] | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(title="FinanceOS API", version="v1")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins or ["tauri://localhost", "http://localhost:1420"],
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-Id"],
    )

    engine = create_db_engine(settings.database_url)
    init_schema(engine)
    archive = SourceArchive(archive_dir)

    app.state.settings = settings
    app.state.engine = engine
    app.state.workspace_service = WorkspaceService(engine)
    app.state.import_service = ImportService(engine, archive, settings)
    app.state.dataset_service = DatasetService(engine)
    app.state.analysis_service = AnalysisService(engine)
    app.state.portfolio_service = PortfolioService(engine)
    app.state.ai_service = AIService(engine)

    app.include_router(router)

    @app.middleware("http")
    async def add_request_id(request: Request, call_next):
        request_id = request.headers.get("X-Request-Id", str(uuid.uuid4()))
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        return response

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError):
        request_id = request.headers.get("X-Request-Id", str(uuid.uuid4()))
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                    "request_id": request_id,
                }
            },
        )

    return app
