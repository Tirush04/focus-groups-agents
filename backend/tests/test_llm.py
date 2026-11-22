from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from app.llm import LLM, BudgetExceeded, LLMError, Meter
from tests.conftest import usage


class Answer(BaseModel):
    value: int


class FakeStream:
    def __init__(self, chunks, message):
        self.chunks, self.message = chunks, message

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    @property
    async def text_stream(self):
        for c in self.chunks:
            yield c

    async def get_final_message(self):
        return self.message


class FakeMessages:
    def __init__(self, response):
        self.response = response
        self.kwargs = None

    async def parse(self, **kwargs):
        self.kwargs = kwargs
        return self.response

    def stream(self, **kwargs):
        self.kwargs = kwargs
        return FakeStream(["Hel", "lo"], self.response)


def make_llm(response, budget=3.0):
    messages = FakeMessages(response)
    client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    return LLM(client, model="claude-opus-5-5", meter=Meter(budget_usd=budget)), messages


def msg(stop="end_turn", parsed=None, u=None):
    return SimpleNamespace(stop_reason=stop, parsed_output=parsed, usage=u or usage(), stop_details=None)


def test_meter_prices_opus_tokens():
    m = Meter(budget_usd=10)
    m.add("claude-opus-5-5", usage(inp=1_000_000, out=100_000, cache_read=1_000_000, cache_write=0))
    assert m.cost_usd == pytest.approx(4.0 + 2.0 + 0.20)


def test_meter_raises_when_budget_exceeded():
    m = Meter(budget_usd=0.01)
    with pytest.raises(BudgetExceeded):
        m.add("claude-opus-5-5", usage(inp=1_000_000, out=0))


async def test_parse_returns_validated_output_and_sends_required_params():
    llm, messages = make_llm(msg(parsed=Answer(value=7)))
    out = await llm.parse(Answer, system="sys", messages=[{"role": "user", "content": "q"}], effort="low")
    assert out == Answer(value=7)
    kw = messages.kwargs
    assert kw["model"] == "claude-opus-5-5"
    assert kw["output_format"] is Answer
    assert kw["output_config"] == {"effort": "low"}
    assert kw["fallbacks"] == "default" and kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert "cache_control" not in kw  # breakpoints are placed explicitly by study.user_msg
    assert "thinking" not in kw and "tool_choice" not in kw
    assert llm.cost_usd > 0


async def test_parse_raises_on_refusal():
    llm, _ = make_llm(msg(stop="refusal"))
    with pytest.raises(LLMError, match="refus"):
        await llm.parse(Answer, system="s", messages=[{"role": "user", "content": "q"}], effort="low")


async def test_parse_raises_on_truncation():
    llm, _ = make_llm(msg(stop="max_tokens"))
    with pytest.raises(LLMError, match="max_tokens"):
        await llm.parse(Answer, system="s", messages=[{"role": "user", "content": "q"}], effort="low")


async def test_stream_text_forwards_deltas_and_returns_full_text():
    final = SimpleNamespace(stop_reason="end_turn", usage=usage(), stop_details=None,
                            content=[SimpleNamespace(type="text", text="Hello")])
    llm, _ = make_llm(final)
    seen = []

    async def on_delta(t):
        seen.append(t)

    text = await llm.stream_text(system="s", messages=[{"role": "user", "content": "q"}],
                                 effort="low", on_delta=on_delta)
    assert text == "Hello" and seen == ["Hel", "lo"]


async def test_haiku_requests_omit_server_side_fallbacks():
    messages = FakeMessages(msg(parsed=Answer(value=1)))
    client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    llm = LLM(client, model="claude-haiku-5-5", meter=Meter(budget_usd=3))
    await llm.parse(Answer, system="s", messages=[{"role": "user", "content": "q"}], effort="low")
    assert "fallbacks" not in messages.kwargs and "betas" not in messages.kwargs
