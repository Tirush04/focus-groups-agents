"""Visitors bring their own model key; the server never stores it, and visitors can't see each other's studies."""
import logging
import sqlite3

import httpx
import pytest

from app.config import Settings
from app.main import create_app
from tests.conftest import FakeLLM, new_db_url
from tests.test_api import BRIEF, wait_done
from tests.test_panel import results

KEY = "my-very-secret-key-123"
ANA = {"X-Visitor": "ana-" + "a" * 32, "X-LLM-Provider": "gemini", "X-LLM-Key": KEY}
BEN = ANA | {"X-Visitor": "ben-" + "b" * 32}
STUDY = {"brief": BRIEF, "panel_size": 4, "rounds": 1}


def client(used=None, server_key=None, headers=ANA, check=None, url=None):
    used = [] if used is None else used

    class Checked(FakeLLM):
        async def check(self):
            if check:
                raise check

    def user_llm(provider, key, meter):
        used.append((provider, key))
        return Checked(results())

    settings = Settings(provider="gemini", gemini_api_key=server_key, db_url=url or new_db_url())
    server_llm = (lambda meter: used.append("server") or FakeLLM(results())) if server_key else None
    app = create_app(settings, llm_factory=server_llm, user_llm=user_llm)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", headers=headers)


async def test_without_a_server_key_visitors_must_bring_one():
    async with client(headers={"X-Visitor": ANA["X-Visitor"]}) as c:
        assert (await c.get("/api/config")).json() == {"needs_key": True}
        r = await c.post("/api/studies", data=STUDY)
        assert r.status_code == 400 and "API key" in r.json()["detail"]
        assert (await c.get("/api/studies")).json() == []


async def test_the_visitors_key_runs_their_study_and_interview():
    used = []
    async with client(used) as c:
        sid = (await c.post("/api/studies", data=STUDY)).json()["id"]
        assert (await wait_done(c, sid))["status"] == "done"
        assert "try it" in (await c.post(f"/api/studies/{sid}/personas/0/chat", json={"message": "hi"})).text
    assert used == [("gemini", KEY)] * 2


async def test_with_a_server_key_it_is_used_unless_the_visitor_brings_one():
    used = []
    async with client(used, server_key="owner", headers={}) as c:
        assert (await c.get("/api/config")).json() == {"needs_key": False}
        await wait_done(c, (await c.post("/api/studies", data=STUDY)).json()["id"])
        await wait_done(c, (await c.post("/api/studies", data=STUDY, headers=ANA)).json()["id"])
        assert len((await c.get("/api/studies")).json()) == 2  # a private server: its owner sees everything
    assert used == ["server", ("gemini", KEY)]


async def test_the_key_is_never_stored_logged_or_returned(caplog):
    caplog.set_level(logging.DEBUG)
    url = new_db_url()
    async with client(url=url, check=RuntimeError(f"boom {KEY}")) as c:
        sid = (await c.post("/api/studies", data=STUDY)).json()["id"]
        await wait_done(c, sid)
        assert KEY not in (await c.get(f"/api/studies/{sid}")).text
        assert KEY not in (await c.get(f"/api/studies/{sid}/events")).text
        assert KEY not in (await c.post("/api/key/check")).text
    dump = "\n".join(sqlite3.connect(url.removeprefix("sqlite:///")).iterdump())
    assert BRIEF in dump and KEY not in dump and ANA["X-Visitor"] not in dump
    assert KEY not in caplog.text


async def test_visitors_cannot_see_or_touch_each_others_studies():
    async with client() as c:
        sid = (await c.post("/api/studies", data=STUDY)).json()["id"]
        study = await wait_done(c, sid)
        assert "owner" not in study
        assert (await c.get("/api/studies", headers=BEN)).json() == []
        for path in ("", "/events"):
            assert (await c.get(f"/api/studies/{sid}{path}", headers=BEN)).status_code == 404
        r = await c.post(f"/api/studies/{sid}/personas/0/chat", json={"message": "hi"}, headers=BEN)
        assert r.status_code == 404
        assert (await c.get(f"/api/studies/{sid}", headers={"X-Visitor": ""})).status_code == 400


async def test_a_running_study_is_private_too():
    from tests.test_api import review_of, wait_review
    async with client() as c:
        sid = (await c.post("/api/studies", data=STUDY)).json()["id"]
        review = review_of(await wait_review(c, sid))
        assert (await c.get(f"/api/studies/{sid}/events", headers=BEN)).status_code == 404
        assert (await c.post(f"/api/studies/{sid}/approve", json=review, headers=BEN)).status_code == 404
        await wait_done(c, sid)


class Refused(Exception):
    status_code = 401


@pytest.mark.parametrize("error,status,words", [
    (None, 204, ""), (Refused(), 400, "didn't accept"), (RuntimeError("x"), 502, "Couldn't check")])
async def test_key_check(error, status, words):
    async with client(check=error) as c:
        r = await c.post("/api/key/check")
        assert r.status_code == status and words in r.text


@pytest.mark.parametrize("bad", [{"X-LLM-Provider": "openai"}, {"X-LLM-Key": "x" * 501}, {"X-LLM-Key": "two words"}])
async def test_bad_key_headers_are_refused(bad):
    async with client(headers=ANA | bad) as c:
        assert (await c.post("/api/key/check")).status_code == 400


def test_older_databases_gain_the_owner_column(tmp_path):
    from sqlmodel import Session

    from app.db import Study, make_engine
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE study (id INTEGER PRIMARY KEY, created_at DATETIME, brief VARCHAR, panel_size INTEGER,"
                   " rounds INTEGER, status VARCHAR, error VARCHAR, spec_json VARCHAR, cost_usd FLOAT, report_md VARCHAR)")
        db.execute("INSERT INTO study (id, brief, panel_size, rounds, status, cost_usd) VALUES (1,'b',4,1,'done',0)")
    for _ in range(2):  # and it only happens once
        with Session(make_engine(f"sqlite:///{path.as_posix()}")) as s:
            assert s.get(Study, 1).owner == ""
