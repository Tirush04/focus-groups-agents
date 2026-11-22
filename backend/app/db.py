from datetime import UTC, datetime

from sqlalchemy.pool import StaticPool
from sqlmodel import Field, SQLModel, create_engine


class Study(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    brief: str
    panel_size: int
    rounds: int
    status: str = "pending"  # pending | running | done | failed
    error: str | None = None
    spec_json: str | None = None
    cost_usd: float = 0.0
    report_md: str | None = None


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
    kind: str  # question | answer | score | interview_q | interview_a
    text: str
    data_json: str | None = None


def make_engine(url: str):
    if url == "sqlite://":  # in-memory: share one connection across sessions
        engine = create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    else:
        engine = create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {})
    SQLModel.metadata.create_all(engine)
    return engine
