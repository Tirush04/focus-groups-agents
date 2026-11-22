from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from app.config import Settings
from app.llm import GeminiLLM, LLMError


class Answer(BaseModel):
    value: int


def ev(event_type, **kw):
    return SimpleNamespace(event_type=event_type, **kw)


class FakeInteractions:
    """Stands in for google-genai's client.aio.interactions."""

    def __init__(self, result=None, events=()):
        self.result, self.events, self.kwargs = result, list(events), None

    async def create(self, **kwargs):
        self.kwargs = kwargs
        if kwargs.get("stream"):
            async def stream():
                for e in self.events:
                    yield e
            return stream()
        return self.result


def make(result=None, events=()):
    interactions = FakeInteractions(result, events)
    client = SimpleNamespace(aio=SimpleNamespace(interactions=interactions))
    return GeminiLLM(client, model="gemini-4-hydrogen"), interactions


def done(text, status="completed"):
    return SimpleNamespace(status=status, output_text=text)


async def test_parse_sends_schema_steps_and_effort_and_validates():
    llm, it = make(done('{"value": 7}'))
    pdf = {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": "QUJD"}}
    messages = [{"role": "user", "content": [pdf, {"type": "text", "text": "q", "cache_control": {"type": "ephemeral"}}]}]
    out = await llm.parse(Answer, system="sys", messages=messages, effort="medium")
    assert out == Answer(value=7)
    kw = it.kwargs
    assert kw["model"] == "gemini-4-hydrogen" and kw["system_instruction"] == "sys"
    assert kw["generation_config"]["thinking_level"] == "medium"
    assert kw["store"] is False  # don't keep conversations on Google's servers
    assert kw["response_format"]["mime_type"] == "application/json"
    assert kw["response_format"]["schema"] == Answer.model_json_schema()
    assert kw["input"] == [{"type": "user_input", "content": [
        {"type": "document", "mime_type": "application/pdf", "data": "QUJD"},
        {"type": "text", "text": "q"}]}]
    assert llm.cost_usd == 0.0


async def test_parse_raises_on_unfinished_status_or_bad_json():
    llm, _ = make(done("", status="incomplete"))
    with pytest.raises(LLMError, match="incomplete"):
        await llm.parse(Answer, system="s", messages=[{"role": "user", "content": "q"}], effort="low")
    llm, _ = make(done('{"value": "not a number"}'))
    with pytest.raises(LLMError, match="invalid"):
        await llm.parse(Answer, system="s", messages=[{"role": "user", "content": "q"}], effort="low")


async def test_stream_text_forwards_text_deltas_only_and_maps_turns():
    events = [
        ev("interaction.created"),
        ev("step.delta", delta=SimpleNamespace(type="thought", text="hmm")),
        ev("step.delta", delta=SimpleNamespace(type="text", text="Hel")),
        ev("step.delta", delta=SimpleNamespace(type="text", text="lo")),
        ev("interaction.completed", interaction=SimpleNamespace(status="completed")),
    ]
    llm, it = make(events=events)
    seen = []

    async def on_delta(t):
        seen.append(t)

    messages = [{"role": "user", "content": "Q1"}, {"role": "assistant", "content": "A1"},
                {"role": "user", "content": "Q2"}]
    text = await llm.stream_text(system="s", messages=messages, effort="low", on_delta=on_delta)
    assert text == "Hello" and seen == ["Hel", "lo"]
    assert [s["type"] for s in it.kwargs["input"]] == ["user_input", "model_output", "user_input"]
    assert it.kwargs["input"][1]["content"] == [{"type": "text", "text": "A1"}]


async def test_stream_text_raises_when_generation_fails():
    events = [ev("step.delta", delta=SimpleNamespace(type="text", text="Hi")),
              ev("interaction.completed", interaction=SimpleNamespace(status="failed"))]
    llm, _ = make(events=events)
    with pytest.raises(LLMError, match="failed"):
        await llm.stream_text(system="s", messages=[{"role": "user", "content": "q"}], effort="low")


def test_settings_pick_provider_default_model_and_require_its_key():
    s = Settings(provider="gemini", gemini_api_key="g-key", anthropic_api_key=None)
    assert s.model == "gemini-4-hydrogen"
    assert Settings(anthropic_api_key="k").model == "claude-opus-5-5"
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        Settings(provider="gemini", gemini_api_key=None)


def test_app_builds_a_gemini_llm_when_provider_is_gemini():
    from app.main import create_app
    app = create_app(Settings(provider="gemini", gemini_api_key="g-key", db_url="sqlite://"))
    llm = app.state.llm_factory(None)
    assert isinstance(llm, GeminiLLM) and llm.model == "gemini-4-hydrogen"
