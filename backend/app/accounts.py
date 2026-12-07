"""Sign-in with Google for a public site, and who uses it. All of it is off unless GOOGLE_CLIENT_ID is set."""
import asyncio
import csv
import hashlib
import io
import secrets
from time import time

import requests
from cachecontrol import CacheControl
from fastapi import APIRouter, HTTPException, Request, Response
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlmodel import Session, delete, select

from app.db import Account, Login, PersonaRow, Study, TurnRow

SESSION_SECONDS = 30 * 24 * 3600
VISIT_GAP_SECONDS = 30 * 60  # opening the app after this long counts as a new visit
router = APIRouter(prefix="/api")
# Google's signing certificates, kept for as long as Google says: junk sign-ins must not trigger a fetch each.
google = google_requests.Request(session=CacheControl(requests.Session()))


def verify_google(credential: str, client_id: str) -> dict:
    """Google's signed statement of who this is; raises if it's forged, expired or meant for another app."""
    return id_token.verify_oauth2_token(credential, google, client_id, clock_skew_in_seconds=10)


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def signed_in(request: Request) -> Account | None:
    token = request.cookies.get("session")
    if not token or not request.app.state.settings.google_client_id:
        return None
    with Session(request.app.state.engine) as s:
        login = s.get(Login, digest(token))
        return s.get(Account, login.account_id) if login and login.expires_at > time() else None


def require_account(request: Request) -> Account:
    if not request.app.state.settings.google_client_id:
        raise HTTPException(404, "This server has no accounts")
    account = signed_in(request)
    if account is None:
        raise HTTPException(401, "Sign in first")
    return account


def is_admin(request: Request, account: Account) -> bool:
    return account.email.lower() in request.app.state.settings.admins


def require_admin(request: Request) -> None:
    if not is_admin(request, require_account(request)):
        raise HTTPException(404, "Not found")


def profile(request: Request) -> dict | None:
    """The signed-in person, for the page header. Opening the app is what counts as a visit."""
    account, now = signed_in(request), int(time())
    if account is None:
        return None
    if now - account.last_seen > 60:  # don't write on every page load
        with Session(request.app.state.engine, expire_on_commit=False) as s:
            account.visits += now - account.last_seen > VISIT_GAP_SECONDS
            account.last_seen = now
            s.add(account)
            s.commit()
    return {"email": account.email, "name": account.name, "wants_email": account.wants_email,
            "is_admin": is_admin(request, account)}


class SignIn(BaseModel):
    credential: str = Field(max_length=5000)
    wants_email: bool = False


@router.post("/signin", status_code=204)
def sign_in(body: SignIn, request: Request, response: Response):
    state, now = request.app.state, int(time())
    if not state.settings.google_client_id:
        raise HTTPException(404, "This server has no accounts")
    try:
        who = state.verify_google(body.credential, state.settings.google_client_id)
    except TransportError:
        raise HTTPException(502, "Couldn't reach Google just now. Try again in a minute") from None
    except (ValueError, GoogleAuthError):
        raise HTTPException(400, "Google didn't confirm that sign-in. Try again") from None
    if not who.get("email") or who.get("email_verified") is not True:
        raise HTTPException(400, "Google hasn't verified that email address")
    token = secrets.token_urlsafe(32)
    with Session(state.engine) as s:
        s.exec(delete(Login).where(Login.expires_at < now))
        account = s.get(Account, who["sub"]) or Account(id=who["sub"], email="", created_at=now, last_seen=now)
        account.email, account.name = who["email"], who.get("name", "")
        account.wants_email = account.wants_email or body.wants_email  # only the account page turns it off
        s.add(account)
        s.flush()
        s.add(Login(id=digest(token), account_id=account.id, expires_at=now + SESSION_SECONDS))
        s.commit()
    response.set_cookie("session", token, max_age=SESSION_SECONDS, httponly=True, secure=True, samesite="lax")


@router.post("/signout", status_code=204)
def sign_out(request: Request, response: Response):
    with Session(request.app.state.engine) as s:
        s.exec(delete(Login).where(Login.id == digest(request.cookies.get("session", ""))))
        s.commit()
    response.delete_cookie("session", httponly=True, secure=True, samesite="lax")


class Preferences(BaseModel):
    wants_email: bool


@router.patch("/me", status_code=204)
def update_me(body: Preferences, request: Request):
    account = require_account(request)
    with Session(request.app.state.engine) as s:
        account.wants_email = body.wants_email
        s.add(account)
        s.commit()


@router.delete("/me", status_code=204)
async def delete_me(request: Request, response: Response):
    """Remove the person, their sign-ins and their studies, stopping any that are still running."""
    account, state = require_account(request), request.app.state
    tasks = [run.task for run in state.runs.values() if run.owner == account.id]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    with Session(state.engine) as s:
        studies = select(Study.id).where(Study.owner == account.id)
        for rows in (TurnRow, PersonaRow):
            s.exec(delete(rows).where(rows.study_id.in_(studies)))
        s.exec(delete(Study).where(Study.owner == account.id))
        s.exec(delete(Login).where(Login.account_id == account.id))
        s.exec(delete(Account).where(Account.id == account.id))
        s.commit()
    response.delete_cookie("session", httponly=True, secure=True, samesite="lax")


@router.get("/admin/users")
def users(request: Request):
    """Who uses the app and how much. Never what they asked: studies stay private to their owner."""
    require_admin(request)
    with Session(request.app.state.engine) as s:
        rows = s.exec(select(Account, func.count(Study.id)).join(Study, Study.owner == Account.id, isouter=True)
                      .group_by(Account.id).order_by(Account.last_seen.desc())).all()
    return [a.model_dump(exclude={"id"}) | {"studies": n} for a, n in rows]


@router.get("/admin/users.csv")
def mailing_list(request: Request):
    """Only the people who agreed to be emailed."""
    def cell(v):  # a spreadsheet would run a name that looks like a formula
        return f"'{v}" if str(v).lstrip().startswith(("=", "+", "-", "@")) else v
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["email", "name"])
    writer.writerows([cell(u["email"]), cell(u["name"])] for u in users(request) if u["wants_email"])
    return Response(out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="mailing-list.csv"'})
