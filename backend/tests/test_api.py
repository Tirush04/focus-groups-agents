import asyncio
import json

import httpx
import pytest

from app.config import Settings
from app.main import create_app
from tests.conftest import FakeLLM
from tests.test_panel import results

BRIEF = "An AI meal-planning app for grad students, $12 per month, plans + grocery lists."


def make_client(token=None):
    settings = Settings(anthropic_api_key="k", db_url="sqlite://", app_token=token)
    llm = FakeLLM(results())
    app = create_app(settings, llm_factory=lambda meter: llm)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", headers=headers)


async def wait_done(client, sid):
    for _ in range(200):
        study = (await client.get(f"/api/studies/{sid}")).json()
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
        assert events[0]["type"] in ("status", "spec") and events[-1]["type"] == "end"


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
    async with make_client(token="s3cret") as c:
        assert (await c.get("/api/studies")).status_code == 200
        assert (await c.get("/api/studies", headers={"Authorization": "Bearer wrong"})).status_code == 401
        assert (await c.get("/api/health", headers={"Authorization": ""})).status_code == 200


async def test_unknown_study_is_404():
    async with make_client() as c:
        assert (await c.get("/api/studies/12345")).status_code == 404
