"""A public site: people sign in with Google, see only their own studies, and the owner sees who uses the app."""
import asyncio
import csv
import io

import httpx
import pytest
from google.auth.exceptions import TransportError
from sqlmodel import Session, select

from app import accounts
from app.config import Settings
from app.db import Account, Login, PersonaRow, Study, TurnRow
from app.main import create_app
from tests.conftest import FakeLLM, new_db_url
from tests.test_api import BRIEF, wait_done, wait_review
from tests.test_panel import results

KEY = {"X-LLM-Provider": "gemini", "X-LLM-Key": "my-very-secret-key-123"}
STUDY = {"brief": BRIEF, "panel_size": 4, "rounds": 1}
PEOPLE = {
    "ana": {"sub": "1", "email": "ana@example.com", "name": "Ana", "email_verified": True},
    "ben": {"sub": "2", "email": "ben@example.com", "name": "=HYPERLINK(1)", "email_verified": True},
    "boss": {"sub": "3", "email": "Boss@Example.com", "name": "Boss", "email_verified": True},
    "unproven": {"sub": "4", "email": "boss@example.com", "name": "X", "email_verified": False},
}


def verify(credential, client_id):
    assert client_id == "client-1"
    if credential == "offline":
        raise TransportError("down")
    if credential not in PEOPLE:
        raise ValueError("bad token")
    return PEOPLE[credential]


def make_app(url=None, **settings):
    settings = Settings(_env_file=None, provider="gemini", db_url=url or new_db_url(), google_client_id="client-1",
                        admin_emails="boss@example.com, other@example.com", **settings)
    return create_app(settings, user_llm=lambda *a: FakeLLM(results()), verify_google=verify)


def browser(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://t", headers=KEY)


async def sign_in(c, who, **extra):
    return await c.post("/api/signin", json={"credential": who, **extra})


async def user(c):
    return (await c.get("/api/config")).json()["user"]


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/studies"), ("POST", "/api/studies"), ("GET", "/api/studies/1"), ("GET", "/api/studies/1/events"),
    ("POST", "/api/studies/1/approve"), ("POST", "/api/studies/1/personas/0/chat"), ("POST", "/api/key/check"),
    ("PATCH", "/api/me"), ("DELETE", "/api/me"), ("GET", "/api/admin/users"), ("GET", "/api/admin/users.csv")])
async def test_everything_needs_a_sign_in(method, path):
    persona = {"name": "A", "age": 30, "occupation": "x", "location": "x", "segment": "x", "background": "x",
               "attitudes": "x", "buying_behavior": "x", "stance": "neutral", "speaking_style": "x"}
    body = {"message": "hi", "wants_email": True, "summary": "s", "research_questions": ["q"], "is_free": False,
            "personas": [persona | {"name": n} for n in "ABCD"]}
    kwargs = {} if method in ("GET", "DELETE") else {"data": STUDY} if path == "/api/studies" else {"json": body}
    async with browser(make_app()) as c:
        for cookie in (None, "made-up"):
            if cookie:
                c.cookies.set("session", cookie)
            r = await c.request(method, path, **kwargs)
            assert (r.status_code, r.json()["detail"]) == (401, "Sign in first")


async def test_sign_in_sets_a_safe_cookie_and_sign_out_ends_the_session():
    app = make_app()
    async with browser(app) as c:
        assert (await c.get("/api/config")).json() == {
            "needs_key": True, "google_client_id": "client-1", "contact_email": "", "user": None}
        r = await sign_in(c, "ana")
        assert r.status_code == 204
        cookie = r.headers["set-cookie"].lower()
        assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
        assert await user(c) == {"email": "ana@example.com", "name": "Ana", "wants_email": False, "is_admin": False}
        token = c.cookies["session"]
        with Session(app.state.engine) as s:
            assert token not in s.exec(select(Login)).one().id  # only a hash is stored
        assert (await c.post("/api/signout")).status_code == 204
        c.cookies.set("session", token)  # a copied cookie is dead too
        assert await user(c) is None


@pytest.mark.parametrize("who,status", [("forged", 400), ("unproven", 400), ("offline", 502)])
async def test_bad_sign_ins_are_refused(who, status):
    async with browser(make_app()) as c:
        assert (await sign_in(c, who)).status_code == status
        assert await user(c) is None


async def test_another_website_cannot_sign_a_visitor_in():
    async with browser(make_app()) as c:
        r = await c.post("/api/signin", json={"credential": "ana"}, headers={"Sec-Fetch-Site": "cross-site"})
        assert r.status_code == 403


async def test_sessions_expire(monkeypatch):
    async with browser(make_app()) as c:
        await sign_in(c, "ana")
        now = accounts.time()
        monkeypatch.setattr(accounts, "time", lambda: now + accounts.SESSION_SECONDS + 1)
        assert await user(c) is None


async def test_people_see_only_their_own_studies_on_any_device():
    app = make_app()
    async with browser(app) as ana, browser(app) as ben, browser(app) as phone:
        await sign_in(ana, "ana")
        await sign_in(ben, "ben")
        await sign_in(phone, "ana")
        sid = (await ana.post("/api/studies", data=STUDY)).json()["id"]
        await wait_done(ana, sid)
        assert (await ben.get("/api/studies")).json() == []
        assert (await ben.get(f"/api/studies/{sid}")).status_code == 404
        assert len((await phone.get("/api/studies")).json()) == 1


async def test_email_consent_is_off_by_default_and_signing_in_again_never_removes_it():
    async with browser(make_app()) as c:
        await sign_in(c, "ana", wants_email=True)
        await sign_in(c, "ana")
        assert (await user(c))["wants_email"] is True
        assert (await c.patch("/api/me", json={"wants_email": False})).status_code == 204
        assert (await user(c))["wants_email"] is False


async def test_the_owner_sees_who_uses_the_app_but_visitors_do_not():
    app = make_app()
    async with browser(app) as ana, browser(app) as boss:
        await sign_in(ana, "ana", wants_email=True)
        await wait_done(ana, (await ana.post("/api/studies", data=STUDY)).json()["id"])
        assert (await ana.get("/api/admin/users")).status_code == 404
        assert (await ana.get("/api/admin/users.csv")).status_code == 404
        await sign_in(boss, "boss")
        assert (await user(boss))["is_admin"] is True
        people = (await boss.get("/api/admin/users")).json()
        seen = next(p for p in people if p["email"] == "ana@example.com")
        assert (seen["name"], seen["studies"], seen["visits"], seen["wants_email"]) == ("Ana", 1, 1, True)
        assert seen["last_seen"] >= seen["created_at"] > 0
        assert (await boss.get("/api/studies")).json() == []  # knows who, not what they asked


async def test_a_return_after_half_an_hour_counts_as_a_new_visit(monkeypatch):
    async with browser(make_app()) as c:
        await sign_in(c, "boss")
        await user(c)
        now = accounts.time()
        monkeypatch.setattr(accounts, "time", lambda: now + 3600)
        await user(c)
        await user(c)
        assert (await c.get("/api/admin/users")).json()[0]["visits"] == 2


async def test_the_mailing_list_has_only_people_who_agreed_and_no_formulas():
    app = make_app()
    async with browser(app) as ana, browser(app) as ben, browser(app) as boss:
        await sign_in(ana, "ana")
        await sign_in(ben, "ben", wants_email=True)
        await sign_in(boss, "boss")
        r = await boss.get("/api/admin/users.csv")
        rows = list(csv.DictReader(io.StringIO(r.text)))
        assert "attachment" in r.headers["content-disposition"]
        assert [(p["email"], p["name"]) for p in rows] == [("ben@example.com", "'=HYPERLINK(1)")]


async def test_deleting_an_account_removes_everything_even_mid_study():
    app = make_app()
    async with browser(app) as ana, browser(app) as ben:
        await sign_in(ana, "ana")
        await sign_in(ben, "ben")
        done = (await ana.post("/api/studies", data=STUDY)).json()["id"]
        await wait_done(ana, done)
        await wait_review(ana, (await ana.post("/api/studies", data=STUDY)).json()["id"])
        bens = (await ben.post("/api/studies", data=STUDY)).json()["id"]
        await wait_done(ben, bens)
        assert (await ana.delete("/api/me")).status_code == 204
        await asyncio.sleep(0.05)
        assert await user(ana) is None and not app.state.runs
        with Session(app.state.engine) as s:
            assert [a.email for a in s.exec(select(Account))] == ["ben@example.com"]
            assert len(s.exec(select(Login)).all()) == 1
            assert [x.id for x in s.exec(select(Study))] == [bens]
            for table in (PersonaRow, TurnRow):
                assert {x.study_id for x in s.exec(select(table))} == {bens}


async def test_one_person_cannot_pile_up_unfinished_studies():
    async with browser(make_app()) as c:
        await sign_in(c, "ana")
        for _ in range(3):
            await wait_review(c, (await c.post("/api/studies", data=STUDY)).json()["id"])
        r = await c.post("/api/studies", data=STUDY)
        assert r.status_code == 429 and "unfinished" in r.json()["detail"]


async def test_a_public_site_never_spends_the_owners_key():
    app = make_app(gemini_api_key="owners-key")
    assert app.state.llm_factory is None


async def test_without_a_client_id_nobody_signs_in():
    app = create_app(Settings(_env_file=None, db_url=new_db_url(), anthropic_api_key="k"),
                     llm_factory=lambda m: FakeLLM(results()))
    async with browser(app) as c:
        assert (await c.get("/api/config")).json() == {
            "needs_key": False, "google_client_id": "", "contact_email": "", "user": None}
        assert (await c.get("/api/studies")).status_code == 200
        assert (await sign_in(c, "ana")).status_code == 404
        assert (await c.delete("/api/me")).status_code == 404
