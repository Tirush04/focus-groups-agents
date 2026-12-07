"""The two kinds of key visitors can bring, through the real SDKs, against a pretend Google or OpenAI."""
import asyncio
import json
import logging
from types import SimpleNamespace

import anyio
import httpx
import httpx2
import pytest
from pydantic import BaseModel

from app import llm as llm_module
from app.config import Settings
from app.llm import FREE_GEMINI, LLMError, Meter
from app.main import create_app, make_llm
from app.schemas import HighlightBatch, ModeratorMove, PersonaPanel, PersonaScore, StudySpec
from tests.conftest import new_db_url

KEYS = {"gemini": "AQ.pretend-key-123", "openai": "sk-proj-pretend-key-123"}
MODELS = {"gemini": "gemini-3.5-flash-lite", "openai": "gpt-6-luna"}
NAMES = {"gemini": "Gemini", "openai": "ChatGPT"}


class Answer(BaseModel):
    value: int
    sure: bool = False


class Provider:
    """Answers the SDKs' HTTP requests. `replies`: a list of (status, body) used up in order, the last one repeating."""

    def __init__(self, monkeypatch):
        self.requests, self.replies, self.down = [], [], False
        for lib in (httpx, httpx2):  # the SDKs differ in which they use
            monkeypatch.setattr(lib.AsyncClient, "send", self.fake(lib, lib.AsyncClient.send))
        real = asyncio.sleep
        for lib in (asyncio, anyio):  # don't really wait between retries
            monkeypatch.setattr(lib, "sleep", lambda s, *a: real(0))

    def fake(self, lib, send):
        async def fake(client, request, **kw):
            if request.url.host == "t":  # the app under test
                return await send(client, request, **kw)
            self.requests.append(request)
            if self.down:
                raise lib.ConnectError("no network", request=request)
            status, body = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
            stream = isinstance(body, str)
            return lib.Response(status, request=request, content=body if stream else json.dumps(body),
                                headers={"content-type": "text/event-stream" if stream else "application/json"})
        return fake

    def sent(self, i=-1):
        return json.loads(self.requests[i].content)


@pytest.fixture
def server(monkeypatch):
    return Provider(monkeypatch)


def gemini_ok(text):
    return 200, {"id": "i", "object": "interaction", "status": "completed", "model": "m", "created": "2026-12-07T00:00:00Z",
                 "updated": "2026-12-07T00:00:00Z", "steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}]}


def openai_response(text, status="completed", **extra):
    return {"id": "r", "object": "response", "created_at": 1, "model": "gpt-6-luna", "status": status, "error": None,
            "incomplete_details": None, "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
            "output": [{"id": "m", "type": "message", "role": "assistant", "status": "completed",
                        "content": [{"type": "output_text", "text": text, "annotations": []}]}],
            "usage": {"input_tokens": 1_000_000, "output_tokens": 100_000, "total_tokens": 1_100_000,
                      "input_tokens_details": {"cached_tokens": 500_000}, "output_tokens_details": {"reasoning_tokens": 0}}} | extra


def sse(*events):
    return 200, "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


def ok(provider, text):
    return gemini_ok(text) if provider == "gemini" else (200, openai_response(text))


def error(status, message="no", code=None):
    return status, {"error": {"code": code or status, "message": message, "status": "X", "type": "x"}}


def make(provider, budget=3.0):
    return make_llm(provider, KEYS[provider], MODELS[provider])(Meter(budget))


ASK = {"system": "sys", "messages": [{"role": "user", "content": "q"}], "effort": "low"}
BOTH = pytest.mark.parametrize("provider", ["gemini", "openai"])


# -- the key check ----------------------------------------------------------------------------------------------

def app_client(provider, key=None):
    app = create_app(Settings(_env_file=None, provider="gemini", db_url=new_db_url()))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", headers={
        "X-Visitor": "v" * 32, "X-LLM-Provider": provider, "X-LLM-Key": key or KEYS[provider]})


@BOTH
async def test_a_good_key_is_accepted_after_really_using_it(server, provider):
    server.replies = [ok(provider, "OK")]
    async with app_client(provider) as c:
        assert (await c.post("/api/key/check")).status_code == 204
    assert server.requests[0].method == "POST"  # an answer was generated: looking a model up proves too little


@BOTH
@pytest.mark.parametrize("reply,status,words", [
    (error(401), 400, "didn't accept"), (error(403), 400, "didn't accept"), (error(400, "API key not valid"), 400, "didn't accept"),
    (error(429, "Quota exceeded: GenerateRequestsPerDayPerProjectPerModel-FreeTier"), 400, "for today"),
    (error(429, "slow down"), 400, "limit"),
    (error(429, "You have no credit", "insufficient_quota"), 400, None),
])
async def test_a_bad_key_is_refused_with_the_reason(server, provider, reply, status, words, caplog):
    caplog.set_level(logging.DEBUG)
    server.replies = [reply]
    async with app_client(provider) as c:
        r = await c.post("/api/key/check")
    assert r.status_code == status
    assert (words or {"gemini": "limit", "openai": "no credit"}[provider]) in r.json()["detail"]
    assert KEYS[provider] not in r.text and KEYS[provider] not in caplog.text


@BOTH
async def test_no_network_is_not_blamed_on_the_key(server, provider):
    server.down = True
    async with app_client(provider) as c:
        r = await c.post("/api/key/check")
    assert r.status_code == 502 and "Couldn't check" in r.text


@pytest.mark.parametrize("provider", ["anthropic", "mistral", ""])
async def test_only_gemini_and_chatgpt_keys_are_taken(server, provider):
    async with app_client(provider, key="sk-ant-some-key-123") as c:
        assert (await c.post("/api/key/check")).status_code == 400
    assert server.requests == []


# -- failures during a study -------------------------------------------------------------------------------------

@BOTH
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("reply,words", [
    (error(401), "didn't accept"), (error(429, "limit: GenerateRequestsPerDay"), "for today"), (error(404), "HTTP 404")])
async def test_a_study_says_why_it_stopped(server, provider, stream, reply, words):
    server.replies = [reply]
    llm = make(provider)
    with pytest.raises(LLMError, match=words) as e:
        await (llm.stream_text(**ASK) if stream else llm.parse(Answer, **ASK))
    assert KEYS[provider] not in str(e.value)


async def test_a_used_up_daily_limit_is_not_retried(server):
    server.replies = [error(429, "quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier")]
    with pytest.raises(LLMError, match="for today"):
        await make("gemini").parse(Answer, **ASK)
    assert len(server.requests) == len(FREE_GEMINI)  # each model was asked once: they have separate limits


# -- Google's free models are often overloaded ---------------------------------------------------------------------

def used(server):
    return [json.loads(r.content)["model"] for r in server.requests]


@pytest.mark.parametrize("trouble", [error(503, "high demand"), error(500), error(429, "per minute"), error(429, "requests per day"), error(404)])
async def test_another_free_model_takes_over_and_stays(server, trouble):
    server.replies = [trouble, trouble, gemini_ok('{"value": 1}')]
    llm = make("gemini")
    for _ in range(2):
        assert (await llm.parse(Answer, **ASK)).value == 1
    assert used(server) == [*FREE_GEMINI[:3], FREE_GEMINI[2]]


async def test_streamed_answers_switch_models_too(server):
    server.replies = [error(503), sse(
        {"type": "step.delta", "event_type": "step.delta", "index": 0, "delta": {"type": "text", "text": "Hi"}},
        {"type": "interaction.completed", "event_type": "interaction.completed", "interaction": gemini_ok("Hi")[1]})]
    assert await make("gemini").stream_text(**ASK) == "Hi"
    assert used(server) == list(FREE_GEMINI[:2])


def gemini_stream(*events):
    return sse(*(e | {"type": e["event_type"]} for e in events))


BUSY = {"event_type": "error", "error": {"code": "unavailable", "message": "experiencing high demand"}}
HELLO = {"event_type": "step.delta", "index": 0, "delta": {"type": "text", "text": "Hello"}}
DONE = {"event_type": "interaction.completed", "interaction": gemini_ok("Hello")[1]}


@pytest.mark.parametrize("times", [1, 5])
async def test_an_overload_reported_inside_the_stream_switches_models(server, times):
    server.replies = [gemini_stream(BUSY)] * times + [gemini_stream(HELLO, DONE)]
    assert await make("gemini").stream_text(**ASK) == "Hello"
    assert used(server)[:2] == list(FREE_GEMINI[:2])


async def test_an_overload_inside_every_stream_is_reported_in_the_end(server):
    server.replies = [gemini_stream(BUSY)]
    with pytest.raises(LLMError, match="high demand"):
        await make("gemini").stream_text(**ASK)


@pytest.mark.parametrize("end", [[BUSY], []], ids=["error", "cut off"])
async def test_an_answer_cut_off_halfway_is_redone_without_repeating_it_on_screen(server, end):
    server.replies = [gemini_stream(HELLO, *end), gemini_stream(HELLO, HELLO, DONE)]
    shown = []

    async def on_delta(text):
        shown.append(text)

    assert await make("gemini").stream_text(**ASK, on_delta=on_delta) == "HelloHello"
    assert shown == ["Hello"]  # what's on screen stays; the finished answer replaces it


async def test_an_answer_that_never_finishes_says_why(server):
    server.replies = [gemini_stream(HELLO, BUSY)]
    with pytest.raises(LLMError, match="high demand"):
        await make("gemini").stream_text(**ASK)


async def test_a_connection_lost_mid_answer_is_retried(server):
    class Dropped:
        async def __aiter__(self):
            yield SimpleNamespace(event_type="step.delta", delta=SimpleNamespace(type="text", text="Hel"))
            raise ConnectionError("gone")

    llm = make("gemini")
    real, streams = llm._create, [Dropped()]

    async def create(**kw):
        return streams.pop() if streams else await real(**kw)

    llm._create = create
    server.replies = [gemini_stream(HELLO, DONE)]
    assert await llm.stream_text(**ASK) == "Hello"


async def test_when_every_model_is_overloaded_it_waits_and_recovers(server):
    server.replies = [error(503)] * 9 + [gemini_ok('{"value": 1}')]
    assert (await make("gemini").parse(Answer, **ASK)).value == 1


async def test_a_long_overload_is_not_blamed_on_the_key(server):
    server.replies = [error(503)]
    with pytest.raises(LLMError, match="overloaded.*isn't your key"):
        await make("gemini").parse(Answer, **ASK)


async def test_a_rejected_key_is_not_tried_on_every_model(server):
    server.replies = [error(401)]
    with pytest.raises(LLMError, match="didn't accept"):
        await make("gemini").parse(Answer, **ASK)
    assert len(server.requests) == 1


async def test_a_stalled_model_is_swapped_for_another():
    from types import SimpleNamespace
    asked = []

    class Interactions:
        async def create(self, **kw):
            asked.append(kw["model"])
            if len(asked) == 1:
                await asyncio.Event().wait()
            return SimpleNamespace(status="completed", output_text='{"value": 1}')
    llm = llm_module.GeminiLLM(SimpleNamespace(aio=SimpleNamespace(interactions=Interactions())), FREE_GEMINI[0], timeout_s=0.05)
    assert (await llm.parse(Answer, **ASK)).value == 1 and asked == list(FREE_GEMINI[:2])


async def test_a_good_key_is_accepted_while_google_is_overloaded(server):
    server.replies = [error(503), error(503), (200, {"name": "models/x"})]
    async with app_client("gemini") as c:
        assert (await c.post("/api/key/check")).status_code == 204


@BOTH
async def test_a_check_that_cannot_finish_says_so(server, provider):
    server.replies = [error(503)]
    async with app_client(provider) as c:
        r = await c.post("/api/key/check")
    assert r.status_code == 502 and "Couldn't check" in r.text


@BOTH
async def test_a_short_limit_is_waited_out(server, provider):
    server.replies = [error(429, "per minute"), error(429, "per minute"), ok(provider, '{"value": 4, "sure": true}')]
    assert await make(provider).parse(Answer, **ASK) == Answer(value=4, sure=True)
    assert len(server.requests) == 3


@BOTH
async def test_a_limit_that_never_lifts_is_named(server, provider):
    server.replies = [error(429, "per minute")]
    with pytest.raises(LLMError, match="limit"):
        await make(provider).parse(Answer, **ASK)


async def test_a_limit_that_outlasts_the_deadline_is_named(monkeypatch):
    class Limited(Exception):
        status_code = 429

    class Interactions:
        async def create(self, **kw):
            raise Limited
    from types import SimpleNamespace
    llm = llm_module.GeminiLLM(SimpleNamespace(aio=SimpleNamespace(interactions=Interactions())), "m", timeout_s=0.05)
    with pytest.raises(LLMError, match="limit"):
        await llm.parse(Answer, **ASK)


@BOTH
async def test_answers_that_are_not_what_was_asked_for_fail_cleanly(server, provider):
    for text in ("", "not json", '{"value": "many"}', "{}"):
        server.replies = [ok(provider, text)]
        with pytest.raises(LLMError, match="invalid"):
            await make(provider).parse(Answer, **ASK)


# -- ChatGPT ------------------------------------------------------------------------------------------------------

async def test_chatgpt_gets_the_same_request_the_other_models_get(server):
    server.replies = [ok("openai", '{"value": 7, "sure": true}')]
    pdf = {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": "QUJD"}}
    messages = [{"role": "user", "content": [pdf, {"type": "text", "text": "q", "cache_control": {"type": "ephemeral"}}]},
                {"role": "assistant", "content": "a"}, {"role": "user", "content": "q2"}]
    assert await make("openai").parse(Answer, system="sys", messages=messages, effort="medium") == Answer(value=7, sure=True)
    body = server.sent()
    assert (body["model"], body["instructions"], body["store"]) == ("gpt-6-luna", "sys", False)
    assert body["reasoning"] == {"effort": "medium"} and body["max_output_tokens"] == 16000
    assert body["input"] == [
        {"role": "user", "content": [{"type": "input_file", "filename": "brief.pdf", "file_data": "data:application/pdf;base64,QUJD"},
                                     {"type": "input_text", "text": "q"}]},
        {"role": "assistant", "content": [{"type": "output_text", "text": "a"}]},
        {"role": "user", "content": [{"type": "input_text", "text": "q2"}]}]
    assert server.requests[0].headers["authorization"] == f"Bearer {KEYS['openai']}"


@pytest.mark.parametrize("schema", [StudySpec, PersonaPanel, ModeratorMove, PersonaScore, HighlightBatch])
def test_every_schema_follows_openais_strict_rules(schema):
    def walk(node):
        if isinstance(node, dict):
            assert "default" not in node
            if node.get("type") == "object":
                assert node["additionalProperties"] is False and node["required"] == list(node["properties"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(llm_module.strict_schema(schema))


async def test_chatgpt_streams_text_as_it_arrives(server):
    server.replies = [sse({"type": "response.output_text.delta", "delta": "Hel", "item_id": "m", "output_index": 0, "content_index": 0, "sequence_number": 1, "logprobs": []},
                          {"type": "response.output_text.delta", "delta": "lo", "item_id": "m", "output_index": 0, "content_index": 0, "sequence_number": 2, "logprobs": []},
                          {"type": "response.completed", "response": openai_response("Hello"), "sequence_number": 3})]
    seen = []

    async def on_delta(t):
        seen.append(t)
    llm = make("openai")
    assert await llm.stream_text(**ASK, on_delta=on_delta) == "Hello" and seen == ["Hel", "lo"]
    # half the million input tokens were cached: 0.5M x $0.10 + 0.5M x $0.01 + 0.1M x $0.50
    assert llm.cost_usd == pytest.approx(0.105)


@pytest.mark.parametrize("end", [
    {"type": "response.incomplete", "response": openai_response("Hel", "incomplete"), "sequence_number": 2},
    {"type": "response.failed", "response": openai_response("", "failed"), "sequence_number": 2}, None])
async def test_a_chatgpt_answer_that_stops_early_fails(server, end):
    server.replies = [sse(*[e for e in [end] if e], {"type": "response.in_progress", "response": openai_response("", "in_progress"), "sequence_number": 9})]
    with pytest.raises(LLMError, match="did not finish"):
        await make("openai").stream_text(**ASK)


async def test_chatgpt_respects_the_study_budget(server):
    server.replies = [ok("openai", '{"value": 1}')]
    with pytest.raises(LLMError, match="budget"):
        await make("openai", budget=0.01).parse(Answer, **ASK)
