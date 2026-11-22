import pytest

from app.llm import LLMError
from app.schemas import Persona, PersonaPanel, StudySpec
from app.study import analyze_brief, generate_personas

SPEC = StudySpec(
    product_name="MealMate", summary="AI meal planner, $12/mo", target_audience="grad students",
    research_questions=["Would you pay?", "What would stop you?"], segments=["budget", "fitness"],
)


def persona(i, stance="neutral"):
    return Persona(name=f"P{i}", age=25, occupation="student", location="DC", segment="budget",
                   background="b", attitudes="a", buying_behavior="c", stance=stance, speaking_style="s")


async def test_analyze_brief_includes_pdf_as_document_block(fake_llm):
    llm = fake_llm({StudySpec: SPEC})
    spec = await analyze_brief(llm, "A meal planning app for students", pdf=b"%PDF-1.4 fake")
    assert spec == SPEC
    content = llm.calls[0]["messages"][0]["content"]
    assert content[0]["type"] == "document"
    assert content[0]["source"]["media_type"] == "application/pdf"
    assert "meal planning" in content[-1]["text"]


async def test_analyze_brief_text_only(fake_llm):
    llm = fake_llm({StudySpec: SPEC})
    await analyze_brief(llm, "A meal planning app", pdf=None)
    content = llm.calls[0]["messages"][0]["content"]
    assert [b["type"] for b in content] == ["text"]


async def test_generate_personas_returns_requested_count_and_asks_for_stance_mix(fake_llm):
    panel = PersonaPanel(personas=[persona(i, s) for i, s in enumerate(
        ["supporter", "skeptic", "neutral", "skeptic", "supporter", "neutral", "neutral"])])
    llm = fake_llm({PersonaPanel: panel})
    out = await generate_personas(llm, SPEC, n=6)
    assert len(out) == 6
    prompt = llm.calls[0]["messages"][0]["content"]
    assert "6" in prompt and "skeptic" in prompt


async def test_generate_personas_rejects_short_panel(fake_llm):
    llm = fake_llm({PersonaPanel: PersonaPanel(personas=[persona(1)])})
    with pytest.raises(LLMError):
        await generate_personas(llm, SPEC, n=6)


def test_user_msg_puts_cache_breakpoint_on_last_transcript_block():
    from app.db import TurnRow
    from app.study import user_msg
    turns = [TurnRow(study_id=1, round=0, kind="question", text="Q?"),
             TurnRow(study_id=1, round=0, persona_idx=0, kind="answer", text="A.")]
    content = user_msg(turns, [persona(0)], "Your turn")["content"]
    assert [("cache_control" in b) for b in content] == [False, True, False]
    assert content[-1]["text"] == "Your turn"
    assert "cache_control" not in user_msg([], [persona(0)], "First!")["content"][0]
