"""App factory shared by the HTTP services: health checks and structured request logs."""

import json
import logging
import sys
import time
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from sqlalchemy import text

from .db import engine
from .settings import common_settings


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            **getattr(record, "fields", {}),
        }
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def configure_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=common_settings().log_level, handlers=[handler], force=True)
    logging.getLogger("uvicorn.access").disabled = True


def create_app(title: str) -> FastAPI:
    configure_logging()
    app = FastAPI(title=title, version="0.1.0")
    log = logging.getLogger("http")

    @app.middleware("http")
    async def request_log(request: Request, call_next) -> Response:
        request_id = request.headers.get("x-request-id") or str(uuid4())
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["x-request-id"] = request_id
        if not request.url.path.startswith("/health"):
            fields = {
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "ms": round((time.perf_counter() - started) * 1000, 1),
            }
            log.info("request", extra={"fields": fields})
        return response

    @app.get("/healthz", include_in_schema=False)
    def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/healthz/ready", include_in_schema=False)
    def ready() -> dict[str, str]:
        with engine().connect() as c:
            c.execute(text("SELECT 1"))
        return {"status": "ready"}

    return app
