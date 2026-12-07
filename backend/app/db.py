import json
from datetime import UTC, datetime

from sqlalchemy import inspect, text
from sqlalchemy.pool import StaticPool
from sqlmodel import Field, SQLModel, create_engine

DISCUSSION_KINDS = ("question", "answer")  # the group transcript every panelist sees
INTERVIEW_KINDS = ("interview_q", "interview_a")  # 1:1 chats after the session


class Study(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    brief: str
    panel_size: int
    rounds: int
    status: str = "pending"  # pending | running | review | done | failed
    error: str | None = None
    spec_json: str | None = None
    cost_usd: float = 0.0
    report_md: str | None = None
    owner: str = ""  # hash of the visitor's id on a shared server; an Account id on a public one; empty on a private one


class Account(SQLModel, table=True):
    id: str = Field(primary_key=True)  # Google's id for the person; also the owner of their studies
    email: str
    name: str = ""
    wants_email: bool = False  # agreed to be emailed about the app
    created_at: int  # Unix seconds
    last_seen: int
    visits: int = 1


class Login(SQLModel, table=True):
    id: str = Field(primary_key=True)  # hash of the session cookie
    account_id: str = Field(foreign_key="account.id", index=True)
    expires_at: int


class PersonaRow(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    study_id: int = Field(foreign_key="study.id", index=True)
    idx: int
    data_json: str


class TurnRow(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    study_id: int = Field(foreign_key="study.id", index=True)
    round: int
    persona_idx: int | None = None  # None = moderator
    kind: str  # DISCUSSION_KINDS | "score" | "highlight" | INTERVIEW_KINDS
    text: str
    data_json: str | None = None

    def out(self) -> dict:
        """The one wire format for a turn (live events and snapshots)."""
        if self.kind == "score":
            return json.loads(self.data_json) | {"persona": self.persona_idx}
        if self.kind == "highlight":  # data_json holds kind + label; text holds the exact quote
            return json.loads(self.data_json) | {"persona": self.persona_idx, "round": self.round, "quote": self.text}
        why = json.loads(self.data_json) if self.kind == "question" and self.data_json else {}
        return {"round": self.round, "persona": self.persona_idx, "kind": self.kind, "text": self.text, **why}


def make_engine(url: str):
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False} if url.startswith("sqlite") else {},
        pool_pre_ping=True,  # hosted databases drop idle connections
        poolclass=StaticPool if url == "sqlite://" else None,  # in-memory: one shared connection
    )
    SQLModel.metadata.create_all(engine)
    if "owner" not in {c["name"] for c in inspect(engine).get_columns("study")}:  # made before shared servers
        with engine.begin() as db:
            db.execute(text("ALTER TABLE study ADD COLUMN owner VARCHAR NOT NULL DEFAULT ''"))
    return engine
