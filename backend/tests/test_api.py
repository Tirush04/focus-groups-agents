import asyncio
import json

import httpx
import pytest

from app.config import Settings
from app.main import create_app
from tests.conftest import FakeLLM, new_db_url
from tests.test_panel import results

BRIEF = "An AI meal-planning app for grad students, $12 per month, plans + grocery lists."


def make_client(token=None):
    settings = Settings(anthropic_api_key="k", db_url=new_db_url(), app_token=token)
    llm = FakeLLM(results())
    app = create_app(settings, llm_factory=lambda meter: llm)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", headers=headers)


def review_of(study):
    return {"summary": study["spec"]["summary"], "research_questions": study["spec"]["research_questions"],
            "is_free": False, "personas": study["personas"]}


async def wait_review(client, sid):
    for _ in range(200):
        study = (await client.get(f"/api/studies/{sid}")).json()
        if study["status"] == "review":
            return study
        await asyncio.sleep(0.01)
    raise AssertionError("study did not reach review")


async def wait_done(client, sid):
    for _ in range(200):
        study = (await client.get(f"/api/studies/{sid}")).json()
        if study["status"] == "review":
            await client.post(f"/api/studies/{sid}/approve", json=review_of(study))
        if study["status"] in ("done", "failed"):
            return study
        await asyncio.sleep(0.01)
    raise AssertionError("study did not finish")


async def test_create_run_and_fetch_study():
    async with make_client() as c:
        r = await c.post("/api/studies", data={"brief": BRIEF, "panel_size": 4, "rounds": 2})
        assert r.status_code == 201
        study = await wait_done(c, r.json()["id"])
        assert study["status"] == "done"
        assert study["spec"]["product_name"] == "MealMate"
        assert len(study["personas"]) == 4 and len(study["scores"]) == 4
        assert study["report_md"]
        listing = (await c.get("/api/studies")).json()
        assert listing[0]["product_name"] == "MealMate"


async def test_events_stream_replays_and_ends():
    async with make_client() as c:
        sid = (await c.post("/api/studies", data={"brief": BRIEF, "panel_size": 4, "rounds": 1})).json()["id"]
        await wait_done(c, sid)
        r = await c.get(f"/api/studies/{sid}/events")
        events = [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]
        assert events[0]["type"] in ("status", "snapshot") and events[-1]["type"] == "end"


async def test_interview_streams_reply_and_is_stored():
    async with make_client() as c:
        sid = (await c.post("/api/studies", data={"brief": BRIEF, "panel_size": 4, "rounds": 1})).json()["id"]
        await wait_done(c, sid)
        r = await c.post(f"/api/studies/{sid}/personas/1/chat", json={"message": "Why that price?"})
        assert r.status_code == 200 and "try it" in r.text
        study = (await c.get(f"/api/studies/{sid}")).json()
        assert [t["kind"] for t in study["interviews"]["1"]] == ["interview_q", "interview_a"]
        assert (await c.post(f"/api/studies/{sid}/personas/99/chat", json={"message": "hi"})).status_code == 404


@pytest.mark.parametrize("data,status", [
    ({"brief": "too short"}, 422),
    ({"brief": BRIEF, "panel_size": 30}, 422),
    ({"brief": BRIEF, "rounds": 0}, 422),
])
async def test_validation(data, status):
    async with make_client() as c:
        assert (await c.post("/api/studies", data=data)).status_code == status


async def test_rejects_non_pdf_upload():
    async with make_client() as c:
        files = {"pdf": ("x.pdf", b"not a pdf", "application/pdf")}
        r = await c.post("/api/studies", data={"brief": BRIEF}, files=files)
        assert r.status_code == 422


async def test_token_required_when_configured():
    async with make_client(token="s3cret-token-0123456789") as c:
        assert (await c.get("/api/studies")).status_code == 200
        assert (await c.get("/api/studies", headers={"Authorization": "Bearer wrong"})).status_code == 401
        assert (await c.get("/api/health", headers={"Authorization": ""})).status_code == 200


async def test_unknown_study_is_404():
    async with make_client() as c:
        assert (await c.get("/api/studies/12345")).status_code == 404


async def test_chat_error_is_visible_and_not_stored():
    settings = Settings(anthropic_api_key="k", db_url=new_db_url())

    class FailsOnChat(FakeLLM):
        async def stream_text(self, *, system, **kw):
            if "interviewing you" in system:
                raise RuntimeError("upstream exploded")
            return await super().stream_text(system=system, **kw)

    llm = FailsOnChat(results())
    app = create_app(settings, llm_factory=lambda meter: llm)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        sid = (await c.post("/api/studies", data={"brief": BRIEF, "panel_size": 4, "rounds": 1})).json()["id"]
        await wait_done(c, sid)
        r = await c.post(f"/api/studies/{sid}/personas/0/chat", json={"message": "hi"})
        assert "reply failed" in r.text and "exploded" not in r.text
        assert (await c.get(f"/api/studies/{sid}")).json()["interviews"] == {}


async def test_a_reply_that_had_to_be_redone_is_shown_whole():
    class CutOff(FakeLLM):
        async def stream_text(self, *, system, on_delta=None, **kw):
            if "interviewing you" not in system:
                return await super().stream_text(system=system, on_delta=on_delta, **kw)
            await on_delta("I would")
            return "Yes, I'd pay for it."

    llm = CutOff(results())
    app = create_app(Settings(anthropic_api_key="k", db_url=new_db_url()), llm_factory=lambda meter: llm)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        sid = (await c.post("/api/studies", data={"brief": BRIEF, "panel_size": 4, "rounds": 1})).json()["id"]
        await wait_done(c, sid)
        r = await c.post(f"/api/studies/{sid}/personas/0/chat", json={"message": "hi"})
        assert r.text.startswith("I would") and r.text.endswith("Yes, I'd pay for it.")


async def test_snapshot_when_no_live_channel():
    async with make_client() as c:
        sid = (await c.post("/api/studies", data={"brief": BRIEF, "panel_size": 4, "rounds": 1})).json()["id"]
        await wait_done(c, sid)
        c._transport.app.state.channels.clear()
        r = await c.get(f"/api/studies/{sid}/events")
        events = [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]
        assert events[0]["type"] == "snapshot" and events[0]["study"]["status"] == "done"


async def test_oversized_pdf_rejected(monkeypatch):
    monkeypatch.setattr("app.routes.MAX_PDF_BYTES", 10)
    async with make_client() as c:
        files = {"pdf": ("x.pdf", b"%PDF-1.4 " + b"x" * 50, "application/pdf")}
        assert (await c.post("/api/studies", data={"brief": BRIEF}, files=files)).status_code == 422


def test_startup_marks_interrupted_studies_failed(tmp_path):
    from sqlmodel import Session

    from app.db import Study, make_engine
    url = f"sqlite:///{tmp_path / 'f.db'}"
    with Session(make_engine(url)) as s:
        s.add(Study(brief=BRIEF, panel_size=4, rounds=1, status="running"))
        s.commit()
    app = create_app(Settings(anthropic_api_key="k", db_url=url), llm_factory=lambda m: None)
    with Session(app.state.engine) as s:
        assert s.get(Study, 1).status == "failed"


async def test_channel_replays_to_late_and_concurrent_subscribers():
    from app.routes import Channel
    ch = Channel()
    await ch.publish({"type": "a"})

    async def collect():
        return [e["type"] async for e in ch.subscribe()]
    early = asyncio.create_task(collect())
    await asyncio.sleep(0)
    await ch.publish({"type": "b"})
    await ch.publish({"type": "end"})
    assert await early == ["a", "b", "end"]
    assert await collect() == ["a", "b", "end"]  # subscribe after close


async def test_cross_site_requests_are_refused():
    async with make_client() as c:
        r = await c.post("/api/studies", data={"brief": BRIEF}, headers={"Sec-Fetch-Site": "cross-site"})
        assert r.status_code == 403
        assert (await c.get("/api/studies", headers={"Sec-Fetch-Site": "same-origin"})).status_code == 200


@pytest.mark.parametrize("token", ["", "short"])
def test_weak_app_token_is_rejected_at_startup(token):
    from pydantic import ValidationError
    with pytest.raises(ValidationError, match="APP_TOKEN"):
        Settings(anthropic_api_key="k", app_token=token)


async def test_concurrency_cap_returns_429(monkeypatch):
    monkeypatch.setattr("app.routes.MAX_ACTIVE", 0)
    async with make_client() as c:
        assert (await c.post("/api/studies", data={"brief": BRIEF})).status_code == 429
        assert (await c.get("/api/studies")).json() == []  # no orphaned row


async def test_interviews_share_the_study_budget():
    settings = Settings(anthropic_api_key="k", db_url=new_db_url(), budget_usd=0.0)
    app = create_app(settings, llm_factory=lambda meter: FakeLLM(results()))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        sid = (await c.post("/api/studies", data={"brief": BRIEF, "panel_size": 4, "rounds": 1})).json()["id"]
        await wait_done(c, sid)
        r = await c.post(f"/api/studies/{sid}/personas/0/chat", json={"message": "hi"})
        assert r.status_code == 402


async def test_study_snapshot_includes_highlights():
    async with make_client() as c:
        sid = (await c.post("/api/studies", data={"brief": BRIEF, "panel_size": 4, "rounds": 1})).json()["id"]
        study = await wait_done(c, sid)
        assert study["highlights"][0]["label"] == "Wants a trial" and study["highlights"][0]["persona"] == 1
        assert study["panel_size"] == 4 and study["rounds"] == 1


async def test_approve_validates_and_works_once():
    async with make_client() as c:
        sid = (await c.post("/api/studies", data={"brief": BRIEF, "panel_size": 4, "rounds": 1})).json()["id"]
        review = review_of(await wait_review(c, sid))
        url = f"/api/studies/{sid}/approve"
        blank = [review["personas"][0] | {"name": " "}, *review["personas"][1:]]
        huge = [review["personas"][0] | {"background": "x" * 2001}, *review["personas"][1:]]
        twins = [review["personas"][0], *review["personas"][:3]]
        for bad in ({"personas": review["personas"][:3]}, {"research_questions": []}, {"research_questions": [" "]},
                    {"personas": blank}, {"personas": huge}, {"personas": twins}):
            assert (await c.post(url, json=review | bad)).status_code == 422
        assert (await c.post(url, json=review)).status_code == 204
        assert (await c.post(url, json=review)).status_code == 409
        assert (await wait_done(c, sid))["status"] == "done"
        assert (await c.post("/api/studies/999/approve", json=review)).status_code == 404


async def test_studies_waiting_for_review_do_not_block_new_ones(monkeypatch):
    monkeypatch.setattr("app.routes.MAX_ACTIVE", 1)
    async with make_client() as c:
        for _ in range(2):
            r = await c.post("/api/studies", data={"brief": BRIEF, "panel_size": 4, "rounds": 1})
            assert r.status_code == 201
            await wait_review(c, r.json()["id"])


async def test_study_reports_which_quotes_are_real():
    class Quoting(FakeLLM):
        async def stream_text(self, *, effort, **kw):
            await super().stream_text(effort=effort, **kw)
            return 'P0 said "I\'d want to try it first." P1 said "this will change my life".' if effort == "high" else self.text
    app = create_app(Settings(anthropic_api_key="k", db_url=new_db_url()), llm_factory=lambda m: Quoting(results()))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        sid = (await c.post("/api/studies", data={"brief": BRIEF, "panel_size": 4, "rounds": 1})).json()["id"]
        quotes = (await wait_done(c, sid))["quotes"]
        assert [(q["quote"], bool(q["said_by"])) for q in quotes] == [
            ("I'd want to try it first.", True), ("this will change my life", False)]


def test_a_review_interrupted_by_a_restart_is_failed(tmp_path):
    from sqlmodel import Session

    from app.db import Study, make_engine
    url = f"sqlite:///{tmp_path / 'f.db'}"
    with Session(make_engine(url)) as s:
        s.add(Study(brief=BRIEF, panel_size=4, rounds=1, status="review"))
        s.commit()
    app = create_app(Settings(anthropic_api_key="k", db_url=url), llm_factory=lambda m: None)
    with Session(app.state.engine) as s:
        assert s.get(Study, 1).status == "failed"
