from sqlmodel import Session, select

from app.db import PersonaRow, Study, TurnRow, make_engine
from app.llm import BudgetExceeded
from app.panel import StudyRun
from app.schemas import (
    Highlight,
    HighlightBatch,
    ModeratorMove,
    PersonaPanel,
    PersonaScore,
    Review,
    StudySpec,
)
from tests.conftest import FakeLLM
from tests.test_study import SPEC, persona

SCORE = PersonaScore(purchase_intent=4, willingness_to_pay="$8/mo", top_driver="saves time",
                     top_objection="price", objection_type="price", quote="I'd try it.")
HIGHLIGHT = Highlight(persona=1, kind="bad", label="Wants a trial", quote="I'd want to try it first")


def results(n=4, move_indexes=(0, 2, 9, 2)):
    return {
        StudySpec: SPEC,
        PersonaPanel: PersonaPanel(personas=[persona(i) for i in range(n)]),
        ModeratorMove: ModeratorMove(question="What would make you pay?",
                                     persona_indexes=list(move_indexes), rationale="probe price"),
        PersonaScore: SCORE,
        HighlightBatch: HighlightBatch(highlights=[HIGHLIGHT]),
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

    run_ = approving(StudyRun(study_id, llm, engine, emit))
    await run_.run(pdf=None)
    return events


def approving(run_, **edits):
    """A person who approves the panel as soon as it is shown, with any edits given."""
    emit = run_.emit

    async def watch(e):
        await emit(e)
        if e.get("status") == "review":
            assert run_.approve(Review(**{"summary": run_.spec.summary, "is_free": run_.spec.is_free,
                                          "research_questions": run_.spec.research_questions,
                                          "personas": run_.personas} | edits))
    run_.emit = watch
    return run_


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


async def test_progress_events_tell_the_screen_where_the_study_is():
    engine = make_engine("sqlite://")
    events = await run(FakeLLM(results()), engine, new_study(engine))
    phases = [(e["phase"], e.get("round")) for e in events if e["type"] == "phase"]
    assert phases == [("panel", None), ("reactions", None), ("rounds", 1), ("rounds", 2),
                      ("vote", None), ("report", None)]
    running = next(e for e in events if e["type"] == "status" and e["status"] == "running")
    assert running["panel_size"] == 4 and running["rounds"] == 2 and isinstance(running["started_ms"], int)
    assert [e["count"] for e in events if e["type"] == "polled"] == [1, 2, 3, 4]


async def test_first_reactions_appear_as_each_panelist_finishes():
    import asyncio

    class SlowFirst(FakeLLM):
        slowed = False

        async def stream_text(self, *, system, **kw):
            if system.startswith("You are P0,") and not self.slowed:
                self.slowed = True
                await asyncio.sleep(0.2)
            return await super().stream_text(system=system, **kw)

    engine = make_engine("sqlite://")
    events = await run(SlowFirst(results()), engine, new_study(engine))
    first_round = [e["persona"] for e in events
                   if e["type"] == "turn" and e["round"] == 0 and e["kind"] == "answer"]
    assert sorted(first_round) == [0, 1, 2, 3] and first_round[-1] == 0  # the slow one lands last


async def test_highlights_are_saved_broadcast_and_returned_with_the_study():
    engine = make_engine("sqlite://")
    sid = new_study(engine)
    events = await run(FakeLLM(results()), engine, sid)
    sent = [i for e in events if e["type"] == "highlights" for i in e["items"]]
    assert sent and sent[0] == {"persona": 1, "round": 0, "kind": "bad", "label": "Wants a trial",
                                "quote": "I'd want to try it first"}
    with Session(engine) as s:
        rows = s.exec(select(TurnRow).where(TurnRow.study_id == sid, TurnRow.kind == "highlight")).all()
    assert len(rows) == len(sent) and rows[0].out() == sent[0]


async def test_a_failing_highlight_call_never_breaks_the_study():
    r = results()
    del r[HighlightBatch]  # the fake raises KeyError on that call
    engine = make_engine("sqlite://")
    sid = new_study(engine)
    events = await run(FakeLLM(r), engine, sid)
    with Session(engine) as s:
        assert s.get(Study, sid).status == "done"
    assert not [e for e in events if e["type"] == "highlights"] and events[-1]["type"] == "end"


async def test_slow_highlights_are_cancelled_so_nothing_is_sent_after_end():
    import asyncio

    class SlowHighlights(FakeLLM):
        async def parse(self, schema, **kw):
            if schema is HighlightBatch:
                await asyncio.sleep(30)
            return await super().parse(schema, **kw)

    engine = make_engine("sqlite://")
    events = await asyncio.wait_for(run(SlowHighlights(results()), engine, new_study(engine)), timeout=5)
    assert events[-1]["type"] == "end" and not [e for e in events if e["type"] == "highlights"]


async def test_each_round_is_announced_before_the_slow_moderator_call():
    seen = []

    class Watching(FakeLLM):
        async def parse(self, schema, **kw):
            if schema is ModeratorMove:
                seen.append([e.get("round") for e in events if e["type"] == "phase" and e["phase"] == "rounds"])
            return await super().parse(schema, **kw)

    events = []
    engine = make_engine("sqlite://")
    sid = new_study(engine)

    async def emit(e):
        events.append(e)

    await approving(StudyRun(sid, Watching(results()), engine, emit)).run(pdf=None)
    assert seen == [[1], [1, 2]]  # round r is already on screen when the moderator starts thinking


async def test_no_discussion_until_a_person_approves():
    import asyncio
    engine = make_engine("sqlite://")
    sid = new_study(engine)
    llm = FakeLLM(results())
    events = []

    async def emit(e):
        events.append(e)
    run_ = StudyRun(sid, llm, engine, emit)
    task = asyncio.create_task(run_.run(pdf=None))
    while not run_.waiting:
        await asyncio.sleep(0)
    await asyncio.sleep(0.05)
    with Session(engine) as s:
        assert s.get(Study, sid).status == "review"
    assert len(llm.calls) == 2 and not [e for e in events if e["type"] == "turn"]  # analyst + recruiter only
    task.cancel()


async def test_edits_at_the_gate_are_what_the_ai_uses():
    engine = make_engine("sqlite://")
    sid = new_study(engine, panel_size=5)
    llm = FakeLLM(results(n=5))

    async def emit(e):
        pass
    kept = [persona(i).model_copy(update={"name": f"Edited{i}"}) for i in range(4)]
    await approving(StudyRun(sid, llm, engine, emit), summary="A corrected summary", is_free=False,
                    research_questions=["Is it safe?"], personas=kept).run(pdf=None)
    after = llm.calls[2:]
    moderator = next(c for c in after if c["schema"] is ModeratorMove)
    assert "Is it safe?" in moderator["system"] and "Would you pay?" not in moderator["system"]
    assert "Edited3" in moderator["system"] and "4:" not in moderator["system"]
    assert all("A corrected summary" in c["system"] for c in after if c["effort"] == "low" and c["schema"] is None)
    with Session(engine) as s:
        study = s.get(Study, sid)
        rows = s.exec(select(PersonaRow).where(PersonaRow.study_id == sid)).all()
    assert (study.status, study.panel_size, len(rows)) == ("done", 4, 4) and "Is it safe?" in study.spec_json


async def test_an_abandoned_review_ends_the_study(monkeypatch):
    monkeypatch.setattr("app.panel.REVIEW_SECONDS", 0.01)
    engine = make_engine("sqlite://")
    sid = new_study(engine)

    async def emit(e):
        pass
    run_ = StudyRun(sid, FakeLLM(results()), engine, emit)
    await run_.run(pdf=None)
    with Session(engine) as s:
        assert s.get(Study, sid).status == "failed" and "approved" in s.get(Study, sid).error
    assert not run_.waiting


async def test_moderator_questions_carry_their_reason():
    events = await run(FakeLLM(results()), (engine := make_engine("sqlite://")), new_study(engine))
    questions = [e for e in events if e["type"] == "turn" and e["kind"] == "question"]
    assert "why" not in questions[0] and [q["why"] for q in questions[1:]] == ["probe price"] * 2


async def test_free_programs_are_not_asked_to_pay():
    for free in (True, False):
        llm, engine = FakeLLM(results()), make_engine("sqlite://")
        sid = new_study(engine)

        async def emit(e):
            pass
        await approving(StudyRun(sid, llm, engine, emit), is_free=free).run(pdf=None)
        poll = next(c for c in llm.calls if c["schema"] is PersonaScore)["messages"][0]["content"][-1]["text"]
        report = llm.calls[-1]["messages"][0]["content"][-1]["text"]
        assert ("free to use" in poll) == free and ("pays $8/mo" in report) != free
