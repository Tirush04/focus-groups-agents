import asyncio
import hashlib
import json
import logging
import re
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, select
from sse_starlette.sse import EventSourceResponse

from app.accounts import profile, require_account
from app.config import VISITOR_PROVIDERS
from app.db import DISCUSSION_KINDS, INTERVIEW_KINDS, PersonaRow, Study, TurnRow
from app.llm import LLMError, Meter
from app.panel import StudyRun
from app.quotes import check_quotes
from app.report import interview
from app.schemas import Persona, Review, StudySpec

log = logging.getLogger(__name__)
MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_UNFINISHED = 3  # per visitor, including studies waiting for their approval
MAX_ACTIVE = 3  # concurrent studies + interview replies; bounds spend from runaway clients


class Channel:
    """In-memory event log for one running study; late subscribers get a full replay."""

    def __init__(self):
        self.history: list[dict] = []
        self.changed = asyncio.Condition()
        self.closed = False

    async def publish(self, event: dict) -> None:
        async with self.changed:
            self.history.append(event)
            self.closed = event["type"] == "end"
            self.changed.notify_all()

    async def subscribe(self):
        i = 0
        while True:
            async with self.changed:
                await self.changed.wait_for(lambda i=i: i < len(self.history) or self.closed)
                batch, done = self.history[i:], self.closed
            i += len(batch)
            for event in batch:
                yield event
            if done:
                return


def require_token(request: Request) -> None:
    # Browsers label cross-site requests; refusing them stops other websites from starting
    # (paid) studies against a local server, even when no token is configured.
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Cross-site requests are not allowed")
    token = request.app.state.settings.app_token
    if token is None:
        return
    given = request.headers.get("authorization", "").removeprefix("Bearer ")
    if not secrets.compare_digest(given.encode(), token.get_secret_value().encode()):
        raise HTTPException(401, "Invalid or missing token")


router = APIRouter(prefix="/api", dependencies=[Depends(require_token)])


def active(state) -> int:
    """Work in progress. A study waiting for a person's approval costs nothing, so it doesn't count."""
    return len(state.tasks) - sum(run.waiting for run in state.runs.values())


def limit(state) -> int:
    return MAX_ACTIVE if state.llm_factory else MAX_ACTIVE * 5  # visitors on their own keys don't spend ours


def visitor(request: Request) -> str:
    """Who is asking, on a shared server. Empty on a private one (its owner sees everything)."""
    if request.app.state.llm_factory:
        return ""
    if request.app.state.settings.google_client_id:
        return require_account(request).id
    given = request.headers.get("x-visitor", "")
    if not 32 <= len(given) <= 100:
        raise HTTPException(400, "Reload the page and try again")
    return hashlib.sha256(given.encode()).hexdigest()


def own(study_id: int, request: Request) -> Study:
    """The study, if it exists and this visitor may see it."""
    who = visitor(request)
    with Session(request.app.state.engine) as s:
        study = s.get(Study, study_id)
    if study is None or (who and study.owner != who):
        raise HTTPException(404, "Study not found")
    return study


def llm_for(request: Request):
    """Model access for this request: the visitor's own key if they sent one, else the server's."""
    state, key = request.app.state, request.headers.get("x-llm-key", "").strip()
    if key:
        provider = request.headers.get("x-llm-provider")
        # Strict on purpose: HTTP libraries quote a malformed header, so a bad key could reach the logs.
        if provider not in VISITOR_PROVIDERS or not re.fullmatch(r"[\w.-]{10,500}", key, re.ASCII):
            raise HTTPException(400, "That API key doesn't look right")
        return lambda meter: state.user_llm(provider, key, meter)
    if state.llm_factory is None:
        raise HTTPException(400, "Add your API key first (API key, at the top of the page)")
    return state.llm_factory


def spawn(state, coro) -> asyncio.Task:
    """Run work in the background, held in app state so it can't be garbage-collected mid-run."""
    if active(state) >= limit(state):
        coro.close()
        raise HTTPException(429, "Too much work in progress; try again when a study finishes")
    task = asyncio.create_task(coro)
    state.tasks.add(task)
    task.add_done_callback(state.tasks.discard)
    return task


def load(request: Request, study_id: int):
    study = own(study_id, request)
    with Session(request.app.state.engine) as s:
        personas = s.exec(select(PersonaRow).where(PersonaRow.study_id == study_id).order_by(PersonaRow.idx)).all()
        turns = s.exec(select(TurnRow).where(TurnRow.study_id == study_id).order_by(TurnRow.id)).all()
    return study, [Persona.model_validate_json(p.data_json) for p in personas], turns


@router.get("/config")
def config(request: Request):
    settings = request.app.state.settings
    return {"needs_key": request.app.state.llm_factory is None, "google_client_id": settings.google_client_id,
            "contact_email": settings.contact_email, "user": profile(request)}


@router.post("/key/check", status_code=204)
async def check_key(request: Request):
    visitor(request)  # signed in, on a public site
    make = llm_for(request)
    try:
        async with asyncio.timeout(20):
            await make(Meter(0)).check()
    except Exception as e:  # noqa: BLE001 - never log or echo it: the error may quote the key
        if isinstance(e, LLMError) and e.code == 429:  # a real key, but it can't be used; our own words, so safe
            raise HTTPException(400, str(e)) from None
        if (getattr(e, "status_code", None) or getattr(e, "code", None)) in (400, 401, 403):
            raise HTTPException(400, "The provider didn't accept that key. Check it and try again") from None
        log.warning("key check failed: %s", type(e).__name__)
        why = {LLMError: str(e), TimeoutError: "The provider took too long to answer."}.get(type(e), "Try again in a minute.")
        raise HTTPException(502, f"Couldn't check the key just now. {why}") from None


@router.post("/studies", status_code=201)
async def create_study(
    request: Request,
    brief: Annotated[str, Form(min_length=20, max_length=20_000)],
    panel_size: Annotated[int, Form(ge=4, le=12)] = 8,
    rounds: Annotated[int, Form(ge=1, le=5)] = 3,
    pdf: Annotated[UploadFile | None, File()] = None,
):
    owner, make_llm = visitor(request), llm_for(request)
    data = None
    if pdf is not None:
        data = await pdf.read(MAX_PDF_BYTES + 1)
        if len(data) > MAX_PDF_BYTES or not data.startswith(b"%PDF"):
            raise HTTPException(422, "Attachment must be a PDF under 10 MB")
    state = request.app.state
    if active(state) >= limit(state):  # check before creating the row
        raise HTTPException(429, "Too much work in progress; try again when a study finishes")
    if owner and sum(run.owner == owner for run in state.runs.values()) >= MAX_UNFINISHED:
        raise HTTPException(429, f"You have {MAX_UNFINISHED} unfinished studies. Finish one first")
    llm = make_llm(Meter(state.settings.budget_usd))
    if data and not getattr(llm, "reads_pdf", True):
        raise HTTPException(422, "Groq can't read PDFs. Paste the text into the brief, or use a Gemini key")
    with Session(state.engine) as s:
        study = Study(brief=brief, panel_size=panel_size, rounds=rounds, owner=owner)
        s.add(study)
        s.commit()
        study_id = study.id

    channel = state.channels[study_id] = Channel()
    run = state.runs[study_id] = StudyRun(study_id, llm, state.engine, channel.publish)
    run.owner, run.task = owner, (task := spawn(state, run.run(pdf=data)))
    task.add_done_callback(lambda _: state.runs.pop(study_id, None))
    # Once the run ends the DB holds the final state; later viewers get a snapshot, not a replay.
    task.add_done_callback(lambda _: state.channels.pop(study_id, None))
    return {"id": study_id}


@router.post("/studies/{study_id}/approve", status_code=204)
async def approve(study_id: int, review: Review, request: Request):
    own(study_id, request)
    state = request.app.state
    run = state.runs.get(study_id)
    if run is None or not run.waiting:
        raise HTTPException(409, "This study isn't waiting for approval")
    if active(state) >= limit(state):
        raise HTTPException(429, "Too much work in progress; try again when a study finishes")
    run.approve(review)


@router.get("/studies")
def list_studies(request: Request):
    who = visitor(request)
    with Session(request.app.state.engine) as s:
        rows = s.exec(select(Study.id, Study.created_at, Study.status, Study.cost_usd, Study.spec_json)
                      .where(Study.owner == who if who else True).order_by(Study.id.desc()).limit(100)).all()
    return [{"id": id_, "created_at": created, "status": status, "cost_usd": cost,
             "product_name": json.loads(spec)["product_name"] if spec else None}
            for id_, created, status, cost, spec in rows]


@router.get("/studies/{study_id}")
def get_study(study_id: int, request: Request):
    study, personas, turns = load(request, study_id)
    interviews: dict[str, list] = {}
    for t in turns:
        if t.kind in INTERVIEW_KINDS:
            interviews.setdefault(str(t.persona_idx), []).append({"kind": t.kind, "text": t.text})
    said = [(personas[t.persona_idx].name, v) for t in turns if t.kind in ("answer", "score")
            for v in t.out().values() if isinstance(v, str)]
    return {
        **study.model_dump(exclude={"spec_json", "owner"}),
        "spec": json.loads(study.spec_json) if study.spec_json else None,
        "personas": [p.model_dump() for p in personas],
        "turns": [t.out() for t in turns if t.kind in DISCUSSION_KINDS],
        "scores": [t.out() for t in turns if t.kind == "score"],
        "highlights": [t.out() for t in turns if t.kind == "highlight"],
        "interviews": interviews,
        "quotes": check_quotes(study.report_md or "", said),
    }


@router.get("/studies/{study_id}/events")
async def study_events(study_id: int, request: Request):
    own(study_id, request)
    channel = request.app.state.channels.get(study_id)
    if channel is None or channel.closed:  # finished or interrupted: the DB has the final state
        snapshot = get_study(study_id, request)

        async def once():
            yield {"data": json.dumps({"type": "snapshot", "study": snapshot}, default=str)}
            yield {"data": json.dumps({"type": "end"})}
        return EventSourceResponse(once())

    async def stream():
        async for event in channel.subscribe():
            yield {"data": json.dumps(event, default=str)}
    return EventSourceResponse(stream())


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


@router.post("/studies/{study_id}/personas/{idx}/chat")
async def chat(study_id: int, idx: int, body: ChatIn, request: Request):
    state = request.app.state
    study, personas, turns = load(request, study_id)
    if study.status != "done":
        raise HTTPException(409, "Interviews open once the study is done")
    if not 0 <= idx < len(personas):
        raise HTTPException(404, "Persona not found")
    remaining = state.settings.budget_usd - study.cost_usd  # interviews share the study's budget
    if remaining <= 0:
        raise HTTPException(402, "This study has used its whole budget")
    spec = StudySpec.model_validate_json(study.spec_json)
    session = [t for t in turns if t.kind in DISCUSSION_KINDS]
    mine = [t.text for t in turns if t.persona_idx == idx and t.kind in INTERVIEW_KINDS]
    history = list(zip(mine[::2], mine[1::2], strict=False))
    llm = llm_for(request)(Meter(remaining))
    queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def produce():
        shown = ""

        async def show(text: str):
            nonlocal shown
            shown += text
            await queue.put(text)

        try:
            answer = await interview(llm, spec, personas, idx, session, history, body.message, show)
            if shown.strip() != answer.strip():  # cut off halfway, and redone
                await queue.put(f"\n\n[That was cut off. The full reply:]\n\n{answer}")
            with Session(state.engine) as s:
                s.add(TurnRow(study_id=study_id, round=-1, persona_idx=idx, kind="interview_q", text=body.message))
                s.add(TurnRow(study_id=study_id, round=-1, persona_idx=idx, kind="interview_a", text=answer))
                st = s.get(Study, study_id)
                st.cost_usd = round(st.cost_usd + llm.cost_usd, 4)
                s.add(st)
                s.commit()
        except Exception:
            log.exception("interview failed for study %s persona %s", study_id, idx)
            await queue.put("\n\n[The reply failed. Please try again.]")
        finally:
            await queue.put(None)

    spawn(state, produce())

    async def stream():
        while (chunk := await queue.get()) is not None:
            yield chunk

    return StreamingResponse(stream(), media_type="text/plain; charset=utf-8")
