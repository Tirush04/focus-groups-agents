from sqlmodel import Session, select

from app.db import Study, TurnRow, make_engine
from app.llm import BudgetExceeded
from app.panel import StudyRun
from app.schemas import ModeratorMove, PersonaPanel, PersonaScore, StudySpec
from tests.conftest import FakeLLM
from tests.test_study import SPEC, persona

SCORE = PersonaScore(purchase_intent=4, willingness_to_pay="$8/mo", top_driver="saves time",
                     top_objection="price", quote="I'd try it.")


def results(n=4, move_indexes=(0, 2, 9, 2)):
    return {
        StudySpec: SPEC,
        PersonaPanel: PersonaPanel(personas=[persona(i) for i in range(n)]),
        ModeratorMove: ModeratorMove(question="What would make you pay?",
                                     persona_indexes=list(move_indexes), rationale="probe price"),
        PersonaScore: SCORE,
    }


def new_study(engine, panel_size=4, rounds=2):
    with Session(engine) as s:
        study = Study(brief="An AI meal planner for grad students at $12/mo", panel_size=panel_size,
                      rounds=rounds)
        s.add(study)
        s.commit()
        return study.id


async def run(llm, engine, study_id):
    events = []

    async def emit(e):
        events.append(e)

    await StudyRun(study_id, llm, engine, emit).run(pdf=None)
    return events


async def test_full_study_runs_rounds_scores_and_report():
    engine = make_engine("sqlite://")
    sid = new_study(engine)
    llm = FakeLLM(results())
    events = await run(llm, engine, sid)

    with Session(engine) as s:
        study = s.get(Study, sid)
        turns = s.exec(select(TurnRow).where(TurnRow.study_id == sid)).all()
    assert study.status == "done", study.error
    assert study.report_md == llm.text
    kinds = [t.kind for t in turns]
    assert kinds.count("question") == 3          # first impressions + 2 moderated rounds
    assert kinds.count("answer") == 4 + 2 * 2    # all 4 in round 0; [0, 2] after filtering 9 and dupes
    assert kinds.count("score") == 4
    assert {e["type"] for e in events} >= {"spec", "personas", "delta", "turn", "scores", "report", "end"}
    assert events[-1]["type"] == "end"


async def test_first_impressions_are_independent_and_later_turns_see_transcript():
    engine = make_engine("sqlite://")
    llm = FakeLLM(results())
    await run(llm, engine, new_study(engine))
    persona_calls = [c for c in llm.calls if c["schema"] is None and c["effort"] == "low"]
    first, later = persona_calls[0], persona_calls[-1]
    assert len(first["messages"][0]["content"]) == 1          # just the question
    assert len(later["messages"][0]["content"]) > 4           # transcript blocks + question


async def test_effort_per_role():
    engine = make_engine("sqlite://")
    llm = FakeLLM(results())
    await run(llm, engine, new_study(engine))
    by_schema = {c["schema"]: c["effort"] for c in llm.calls if c["schema"]}
    assert by_schema[ModeratorMove] == "medium" and by_schema[PersonaScore] == "low"
    assert llm.calls[-1]["effort"] == "high"  # report


async def test_budget_exceeded_fails_study_cleanly():
    class Broke(FakeLLM):
        async def stream_text(self, **kw):
            raise BudgetExceeded("Study budget of $3.00 exceeded")

    engine = make_engine("sqlite://")
    sid = new_study(engine)
    events = await run(Broke(results()), engine, sid)
    with Session(engine) as s:
        study = s.get(Study, sid)
    assert study.status == "failed" and "budget" in study.error
    assert events[-1]["type"] == "end"


async def test_end_is_emitted_even_if_db_update_fails(monkeypatch):
    class Broke(FakeLLM):
        async def parse(self, schema, **kw):
            raise RuntimeError("boom")

    engine = make_engine("sqlite://")
    sid = new_study(engine)
    run_ = StudyRun(sid, Broke(results()), engine, None)
    events = []

    async def emit(e):
        events.append(e)
    run_.emit = emit
    real_update = run_._update

    def flaky_update(**fields):
        if "status" in fields and fields["status"] == "failed" or "cost_usd" in fields:
            raise RuntimeError("database is locked")
        return real_update(**fields)
    monkeypatch.setattr(run_, "_update", flaky_update)
    await run_.run(pdf=None)
    assert events[-1]["type"] == "end"


async def test_unexpected_errors_are_not_leaked_to_clients():
    class Broke(FakeLLM):
        async def parse(self, schema, **kw):
            raise RuntimeError("internal detail /secret/path")

    engine = make_engine("sqlite://")
    sid = new_study(engine)
    await run(Broke(results()), engine, sid)
    with Session(engine) as s:
        assert "secret" not in s.get(Study, sid).error


async def test_parallel_failure_cancels_sibling_calls():
    import asyncio
    finished = []

    class OneFails(FakeLLM):
        async def stream_text(self, *, system, **kw):
            if system.startswith("You are P0,"):
                raise BudgetExceeded("Study budget exceeded")
            await asyncio.sleep(0.2)
            finished.append(system)
            return "ok"

    engine = make_engine("sqlite://")
    sid = new_study(engine)
    await run(OneFails(results()), engine, sid)
    with Session(engine) as s:
        assert "budget" in s.get(Study, sid).error
    await asyncio.sleep(0.3)  # give any un-cancelled siblings time to finish
    assert finished == []


async def test_scores_are_not_broadcast_as_turns_and_carry_their_persona():
    engine = make_engine("sqlite://")
    events = await run(FakeLLM(results()), engine, new_study(engine))
    assert all(e["kind"] in ("question", "answer") for e in events if e["type"] == "turn")
    scores = next(e for e in events if e["type"] == "scores")["scores"]
    assert [s["persona"] for s in scores] == [0, 1, 2, 3]
