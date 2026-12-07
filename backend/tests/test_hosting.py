"""One container serves the API and the built web page, with the right headers, on Postgres or SQLite."""
import os

import httpx
import pytest

from app.config import Settings
from app.main import create_app
from tests.conftest import new_db_url


@pytest.fixture
def web(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<title>page</title>")
    (dist / "assets" / "app-1.js").write_text("js")
    (tmp_path / "secret.txt").write_text("secret")
    app = create_app(Settings(_env_file=None, db_url=new_db_url(), web_dir=str(dist)))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://t")


async def test_the_page_is_served_for_every_address_with_safe_headers(web):
    async with web as c:
        for path in ("/", "/key", "/studies/3"):
            r = await c.get(path)
            assert r.status_code == 200 and "<title>page</title>" in r.text
            assert "accounts.google.com/gsi/client" in r.headers["content-security-policy"]
            assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
            assert r.headers["x-content-type-options"] == "nosniff"
            assert r.headers["cross-origin-opener-policy"] == "same-origin-allow-popups"
            assert r.headers["cache-control"] == "no-cache"
        r = await c.get("/assets/app-1.js")
        assert r.text == "js" and "immutable" in r.headers["cache-control"]


async def test_missing_files_and_unknown_api_paths_are_404(web):
    async with web as c:
        for path in ("/api/nope", "/assets/old-build.js"):
            assert (await c.get(path)).status_code == 404
        for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "/..%5csecret.txt"):
            assert "secret" not in (await c.get(path)).text


@pytest.mark.parametrize("path,kind,head", [
    ("/api/signin", "application/json", b""),
    ("/api/studies", "multipart/form-data; boundary=b",
     b'--b\r\nContent-Disposition: form-data; name="pdf"; filename="a"\r\n\r\n')])
async def test_huge_uploads_are_refused_while_being_read(web, path, kind, head):
    sent = []

    async def stream():  # no length declared up front
        yield head
        for _ in range(40):
            sent.append(1)
            yield b"x" * 1024 * 1024
    async with web as c:
        assert (await c.post(path, content=stream(), headers={"Content-Type": kind})).status_code == 413
    assert len(sent) < 15


@pytest.mark.parametrize("given", ["postgres://u:p@h/d", "postgresql://u:p@h/d"])
def test_hosts_postgres_addresses_work_as_given(given):
    assert Settings(_env_file=None, db_url=given).db_url == "postgresql+psycopg://u:p@h/d"


@pytest.mark.skipif(not os.environ.get("TEST_POSTGRES_URL"), reason="needs a Postgres server")
async def test_the_whole_flow_on_postgres():
    from sqlmodel import Session, select

    from app.db import Account, Study
    from tests.test_accounts import STUDY, browser, make_app, sign_in, user, wait_done
    app = make_app(os.environ["TEST_POSTGRES_URL"])
    async with browser(app) as c:
        await sign_in(c, "boss", wants_email=True)
        sid = (await c.post("/api/studies", data=STUDY)).json()["id"]
        assert (await wait_done(c, sid))["status"] == "done"
        await c.post(f"/api/studies/{sid}/personas/0/chat", json={"message": "hi"})
        assert len((await c.get("/api/studies")).json()) == 1
        assert (await c.get("/api/admin/users")).json()[0]["studies"] == 1
        make_app(os.environ["TEST_POSTGRES_URL"])  # a restart on the same database
        assert (await user(c))["is_admin"]
        assert (await c.delete("/api/me")).status_code == 204
    with Session(app.state.engine) as s:
        assert not s.exec(select(Account)).all() and not s.exec(select(Study)).all()
