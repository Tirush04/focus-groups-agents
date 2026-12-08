import asyncio
import json
import logging

from anthropic import AsyncAnthropic
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlmodel import Session, select

from app import accounts
from app.config import DEFAULT_MODELS, Settings, get_settings
from app.db import Study, make_engine
from app.llm import LLM, GeminiLLM, GroqLLM, Meter, OpenAILLM
from app.routes import require_token, router
from app.web import LimitBody, web_router


class JsonFormatter(logging.Formatter):
    def format(self, record):
        entry = {"level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry)


def make_llm(provider: str, key: str, model: str):
    """One API client for one key; returns a factory giving each study or interview its own budget meter."""
    if provider == "gemini":
        from google import genai
        from google.genai import types

        # One try per request: GeminiLLM does the retrying, so it can switch models instead of repeating itself.
        client = genai.Client(api_key=key, http_options=types.HttpOptions(
            retry_options=types.HttpRetryOptions(attempts=1)))
        slots = asyncio.Semaphore(3)  # one limit per key, not per study
        return lambda meter: GeminiLLM(client, model, slots)

    if provider == "openai":
        from openai import AsyncOpenAI

        openai = AsyncOpenAI(api_key=key, max_retries=5, timeout=90)
        return lambda meter: OpenAILLM(openai, model, meter)

    if provider == "groq":
        from openai import AsyncOpenAI

        groq = AsyncOpenAI(api_key=key, base_url="https://api.groq.com/openai/v1", max_retries=0, timeout=90)
        slots = asyncio.Semaphore(3)
        return lambda meter: GroqLLM(groq, model, slots)

    client = AsyncAnthropic(api_key=key)
    return lambda meter: LLM(client, model, meter)


def make_user_llm(provider: str, key: str, meter: Meter):
    """A model call on a visitor's own key, which lives only as long as the work it was sent for."""
    return make_llm(provider, key, DEFAULT_MODELS[provider])(meter)


def create_app(settings: Settings | None = None, llm_factory=None, user_llm=make_user_llm,
               verify_google=accounts.verify_google) -> FastAPI:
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

    if llm_factory is None and settings.server_key:
        llm_factory = make_llm(settings.provider, settings.server_key, settings.model)

    app = FastAPI(title="Focus Groups Agents", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings, app.state.engine, app.state.llm_factory = settings, engine, llm_factory
    app.state.user_llm, app.state.verify_google = user_llm, verify_google
    app.state.channels, app.state.runs, app.state.tasks = {}, {}, set()
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"],
                       allow_headers=["*"])
    app.add_middleware(LimitBody)
    app.include_router(router)
    app.include_router(accounts.router, dependencies=[Depends(require_token)])

    @app.get("/api/health")
    def health():
        return {"status": "ok", "provider": settings.provider, "model": settings.model}

    if settings.web_dir:
        app.include_router(web_router(settings.web_dir))  # last: it answers every other address

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        logging.getLogger("app").exception("unhandled error on %s", request.url.path)
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    return app
