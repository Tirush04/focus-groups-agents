import asyncio
import json
import logging

from anthropic import AsyncAnthropic
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlmodel import Session, select

from app.config import Settings, get_settings
from app.db import Study, make_engine
from app.llm import LLM, GeminiLLM
from app.routes import router


class JsonFormatter(logging.Formatter):
    def format(self, record):
        entry = {"level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry)


def make_llm_factory(settings: Settings):
    """One shared API client; a fresh LLM (with its own budget meter) per study or interview."""
    if settings.provider == "gemini":
        from google import genai
        from google.genai import types

        client = genai.Client(
            api_key=settings.gemini_api_key.get_secret_value(),
            # The free tier rate-limits bursts; back off and retry instead of failing the study.
            http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(
                attempts=6, initial_delay=2.0, max_delay=60.0, http_status_codes=[429, 500, 503])))
        slots = asyncio.Semaphore(3)  # one limit for the whole server, not per study
        return lambda meter: GeminiLLM(client, settings.model, slots)

    client = AsyncAnthropic(api_key=settings.anthropic_api_key.get_secret_value())
    return lambda meter: LLM(client, settings.model, meter)


def create_app(settings: Settings | None = None, llm_factory=None) -> FastAPI:
    settings = settings or get_settings()
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)

    engine = make_engine(settings.db_url)
    with Session(engine) as s:  # anything mid-run when the server stopped can never finish
        for study in s.exec(select(Study).where(Study.status.in_(["pending", "running", "review"]))):
            study.status, study.error = "failed", "Interrupted by a server restart."
            s.add(study)
        s.commit()

    if llm_factory is None:
        llm_factory = make_llm_factory(settings)

    app = FastAPI(title="Focus Groups Agents", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings, app.state.engine, app.state.llm_factory = settings, engine, llm_factory
    app.state.channels, app.state.runs, app.state.tasks = {}, {}, set()
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"],
                       allow_headers=["*"])
    app.include_router(router)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "provider": settings.provider, "model": settings.model}

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        logging.getLogger("app").exception("unhandled error on %s", request.url.path)
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    return app
