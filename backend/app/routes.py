import asyncio
import json
import logging
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, select
from sse_starlette.sse import EventSourceResponse

from app.db import PersonaRow, Study, TurnRow
from app.llm import Meter
from app.panel import StudyRun
from app.report import interview
from app.schemas import Persona, StudySpec

log = logging.getLogger(__name__)
MAX_PDF_BYTES = 10 * 1024 * 1024
CHANNEL_TTL_S = 600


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
            if done and i >= len(self.history):
                return


def require_token(request: Request) -> None:
    token = request.app.state.settings.app_token
    if token is None:
        return
    given = request.headers.get("authorization", "").removeprefix("Bearer ")
    if not secrets.compare_digest(given.encode(), token.get_secret_value().encode()):
        raise HTTPException(401, "Invalid or missing token")


router = APIRouter(prefix="/api", dependencies=[Depends(require_token)])


def load(engine, study_id: int):
    with Session(engine) as s:
        study = s.get(Study, study_id)
        if study is None:
            raise HTTPException(404, "Study not found")
        personas = s.exec(select(PersonaRow).where(PersonaRow.study_id == study_id).order_by(PersonaRow.idx)).all()
        turns = s.exec(select(TurnRow).where(TurnRow.study_id == study_id).order_by(TurnRow.id)).all()
    return study, [Persona.model_validate_json(p.data_json) for p in personas], turns


@router.post("/studies", status_code=201)
async def create_study(
    request: Request,
    brief: Annotated[str, Form(min_length=20, max_length=20_000)],
    panel_size: Annotated[int, Form(ge=4, le=12)] = 8,
    rounds: Annotated[int, Form(ge=1, le=5)] = 3,
    pdf: Annotated[UploadFile | None, File()] = None,
):
    data = None
    if pdf is not None:
        data = await pdf.read(MAX_PDF_BYTES + 1)
        if len(data) > MAX_PDF_BYTES or not data.startswith(b"%PDF"):
            raise HTTPException(422, "Attachment must be a PDF under 10 MB")
    state = request.app.state
    llm = state.llm_factory(Meter(state.settings.budget_usd))
    with Session(state.engine) as s:
        study = Study(brief=brief, panel_size=panel_size, rounds=rounds)
        s.add(study)
        s.commit()
        study_id = study.id

    channel = state.channels[study_id] = Channel()
    task = asyncio.create_task(StudyRun(study_id, llm, state.engine, channel.publish).run(pdf=data))
    state.tasks.add(task)
    task.add_done_callback(state.tasks.discard)
    task.add_done_callback(lambda _: asyncio.get_running_loop().call_later(
        CHANNEL_TTL_S, state.channels.pop, study_id, None))
    return {"id": study_id}


@router.get("/studies")
def list_studies(request: Request):
    with Session(request.app.state.engine) as s:
        studies = s.exec(select(Study).order_by(Study.id.desc()).limit(100)).all()
    return [{"id": st.id, "created_at": st.created_at, "status": st.status, "cost_usd": st.cost_usd,
             "product_name": json.loads(st.spec_json)["product_name"] if st.spec_json else None}
            for st in studies]


@router.get("/studies/{study_id}")
def get_study(study_id: int, request: Request):
    study, personas, turns = load(request.app.state.engine, study_id)
    interviews: dict[str, list] = {}
    for t in turns:
        if t.kind.startswith("interview"):
            interviews.setdefault(str(t.persona_idx), []).append({"kind": t.kind, "text": t.text})
    return {
        **study.model_dump(exclude={"spec_json"}),
        "spec": json.loads(study.spec_json) if study.spec_json else None,
        "personas": [p.model_dump() for p in personas],
        "turns": [t.model_dump(exclude={"data_json", "study_id"}) for t in turns
                  if t.kind in ("question", "answer")],
        "scores": [json.loads(t.data_json) | {"persona": t.persona_idx} for t in turns if t.kind == "score"],
        "interviews": interviews,
    }


@router.get("/studies/{study_id}/events")
async def study_events(study_id: int, request: Request):
    channel = request.app.state.channels.get(study_id)
    if channel is None:  # finished long ago or server restarted: send a snapshot instead of a replay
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
    study, personas, turns = load(state.engine, study_id)
    if study.status != "done":
        raise HTTPException(409, "Interviews open once the study is done")
    if not 0 <= idx < len(personas):
        raise HTTPException(404, "Persona not found")
    spec = StudySpec.model_validate_json(study.spec_json)
    session = [t for t in turns if t.kind in ("question", "answer")]
    mine = [t.text for t in turns if t.persona_idx == idx and t.kind.startswith("interview")]
    history = list(zip(mine[::2], mine[1::2], strict=False))
    llm = state.llm_factory(Meter(state.settings.budget_usd))
    queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def produce():
        try:
            answer = await interview(llm, spec, personas, idx, session, history, body.message, queue.put)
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

    # Held in app state so a client disconnect can't garbage-collect it mid-write.
    task = asyncio.create_task(produce())
    state.tasks.add(task)
    task.add_done_callback(state.tasks.discard)

    async def stream():
        while (chunk := await queue.get()) is not None:
            yield chunk

    return StreamingResponse(stream(), media_type="text/plain; charset=utf-8")
