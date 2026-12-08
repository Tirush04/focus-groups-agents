"""Groq keys (free GPT and Qwen models), through the real SDK, against a pretend Groq."""
import json

import pytest

from app.llm import GROQ, LLMError
from app.main import make_llm
from tests.test_providers import ASK, Answer, Provider, app_client, error

BIG = ASK | {"messages": [{"role": "user", "content": [{"type": "text", "text": "word " * 8000}]}]}


@pytest.fixture
def server(monkeypatch):
    return Provider(monkeypatch)


def ok(text, finish="stop"):
    return 200, {"id": "c", "object": "chat.completion", "created": 1, "model": "m", "choices": [
        {"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": text}}]}


def stream(*texts, finish="stop"):
    parts = [{"content": t} for t in texts] + ([{}] if finish else [])
    return 200, "".join("data: " + json.dumps({
        "id": "c", "object": "chat.completion.chunk", "created": 1, "model": "m", "choices": [
            {"index": 0, "delta": d, "finish_reason": None if d else finish}]}) + "\n\n" for d in parts) + "data: [DONE]\n\n"


def make():
    return make_llm("groq", "gsk_pretend123", GROQ[0])(None)


def used(server):
    return [json.loads(r.content)["model"] for r in server.requests]


async def test_structured_answers(server):
    server.replies = [ok('{"value": 1, "sure": true}')]
    llm = make()
    assert await llm.parse(Answer, **ASK) == Answer(value=1, sure=True)
    sent = server.sent()
    assert str(server.requests[0].url) == "https://api.groq.com/openai/v1/chat/completions"
    assert sent["messages"] == [{"role": "system", "content": "sys"}, {"role": "user", "content": "q"}]
    assert sent["response_format"]["json_schema"]["strict"] is True
    assert llm.cost_usd == 0


async def test_text_streams_as_it_arrives(server):
    server.replies = [stream("Hel", "lo")]
    shown = []

    async def on_delta(text):
        shown.append(text)

    assert await make().stream_text(**ASK, on_delta=on_delta) == "Hello"
    assert shown == ["Hel", "lo"]


@pytest.mark.parametrize("ask", [ASK, ASK | {"effort": "high"}, BIG | {"messages": [{"role": "user", "content": "word " * 3000}]}])
async def test_a_request_always_fits_the_free_plan(server, ask):
    server.replies = [ok('{"value": 1}')]
    await make().parse(Answer, **ask)
    body = server.sent()
    assert len(body["messages"][1]["content"]) / 4 + body["max_completion_tokens"] < 8000


@pytest.mark.parametrize("ask,reply", [(BIG, None), (ASK, error(413, "Request too large"))])
async def test_too_long_for_the_free_plan_says_so(server, ask, reply):
    server.replies = [reply]
    with pytest.raises(LLMError, match="too long for Groq"):
        await make().stream_text(**ask)
    assert len(server.requests) <= 1  # trying again can't help


@pytest.mark.parametrize("trouble", [error(429, "per minute"), error(429, "tokens per day"), error(503), error(404),
                                     error(400, "Failed to validate JSON", "json_validate_failed"), ok("not json"), ok('{"val', "length")])
async def test_another_model_takes_over(server, trouble):
    server.replies = [trouble, trouble, ok('{"value": 1}')]
    assert (await make().parse(Answer, **ASK)).value == 1
    assert sorted(used(server)) == sorted(GROQ)


async def test_work_is_spread_over_the_models(server):
    server.replies = [ok('{"value": 1}')]
    llm = make()
    for _ in GROQ:
        await llm.parse(Answer, **ASK)
    assert sorted(used(server)) == sorted(GROQ)


async def test_when_all_are_busy_it_waits_and_goes_on(server):
    server.replies = [error(429, "per minute")] * 7 + [ok('{"value": 1}')]
    assert (await make().parse(Answer, **ASK)).value == 1


async def test_an_answer_that_runs_out_of_room_gets_more(server):
    server.replies = [ok('{"val', "length"), ok('{"value": 1}')]
    await make().parse(Answer, **ASK)
    assert server.sent(1)["max_completion_tokens"] > server.sent(0)["max_completion_tokens"]


@pytest.mark.parametrize("reply,words,tries", [(error(401), "didn't accept", 1), (error(429, "tokens per day (TPD)"), "for today", 3),
                                               (error(429, "per minute"), "usage limit", None), (error(503), "overloaded", None)])
async def test_it_gives_up_with_the_reason(server, reply, words, tries):
    server.replies = [reply]
    with pytest.raises(LLMError, match=words):
        await make().parse(Answer, **ASK)
    assert tries in (None, len(server.requests))


@pytest.mark.parametrize("finish", [None, "length"])
async def test_an_answer_cut_off_halfway_is_redone_off_screen(server, finish):
    server.replies = [stream("Hel", finish=finish), stream("Hello")]
    shown = []

    async def on_delta(text):
        shown.append(text)

    assert await make().stream_text(**ASK, on_delta=on_delta) == "Hello"
    assert shown == ["Hel"]


async def test_a_key_is_checked_by_using_it(server):
    server.replies = [ok("OK")]
    async with app_client("groq", "gsk_pretend123") as c:
        assert (await c.post("/api/key/check")).status_code == 204
        server.replies = [error(401)]
        assert "didn't accept" in (await c.post("/api/key/check")).text


async def test_a_pdf_is_refused_before_the_study_starts(server):
    async with app_client("groq", "gsk_pretend123") as c:
        r = await c.post("/api/studies", data={"brief": "A lamp for students. Would they buy it?"},
                         files={"pdf": ("a.pdf", b"%PDF-1.4", "application/pdf")})
        assert r.status_code == 422 and "can't read PDFs" in r.text
        assert (await c.get("/api/studies")).json() == []


@pytest.mark.parametrize("provider", ["gemini", "openai", "groq"])
async def test_a_failed_check_says_why(server, provider):
    name = {"gemini": "Gemini", "openai": "ChatGPT", "groq": "Groq"}[provider]
    async with app_client(provider, "gsk_pretend123") as c:
        server.down = True
        r = await c.post("/api/key/check")
        assert r.status_code == 502 and f"Couldn't reach {name}" in r.text
        server.down, server.replies = False, [error(404)]
        r = await c.post("/api/key/check")
        assert r.status_code == 502 and "can't use" in r.text
