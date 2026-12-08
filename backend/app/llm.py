"""The only module that talks to model APIs (Claude, Gemini, ChatGPT or Groq): structured output, streaming, cost."""
import asyncio
import re
from collections.abc import Awaitable, Callable
from types import SimpleNamespace

from pydantic import ValidationError

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOKENS = 16000
# $ per million tokens: (input, output, cache read). Cache writes bill at 1.25x input.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "gpt-6-luna": (0.10, 0.50, 0.01),
}


class LLMError(Exception):
    code: int | None = None  # the provider's HTTP status, if that's what went wrong


def explain(name: str, e: Exception) -> LLMError:
    """Why a provider turned a request down, in plain words. Never echoes the request, which may hold the key."""
    code, said = getattr(e, "status_code", None) or getattr(e, "code", None), f"{e} {getattr(e, 'body', '')}"
    if code in (401, 403) or (code == 400 and "API key" in said):
        why = f"{name} didn't accept the API key (HTTP {code}). Check it on the API key page."
    elif code == 429 and name == "ChatGPT" and "insufficient_quota" in said:
        why = f"This {name} account has no credit (HTTP 429). Add some at platform.openai.com, or use a free Gemini key."
    elif code == 429 and re.search(r"per\W?_?day", said, re.IGNORECASE):
        why = f"This {name} key's limit for today is used up (HTTP 429). Try again tomorrow, or use another key."
    elif code == 429:
        why = f"This {name} key has reached its usage limit (HTTP 429). Wait a few minutes, or use another key."
    elif code == 413 and name == "Groq":
        why = "This study is too long for Groq's free plan. Use fewer panelists and rounds, or a Gemini key."
    elif code == 404:
        why = f"This {name} key can't use the model this app needs (HTTP 404). Try another key."
    elif code is None and "Connect" in type(e).__name__:
        why = f"Couldn't reach {name}. It isn't your key. Try again in a minute."
    elif code in (500, 503):
        why = f"{name} is overloaded right now (HTTP {code}). It isn't your key. Try again in a few minutes."
    else:
        why = f"{name} request failed ({type(e).__name__}{f', HTTP {code}' if code else ''})."
    error = LLMError(why)
    error.code = code
    return error


class BudgetExceeded(LLMError):
    pass


class Meter:
    def __init__(self, budget_usd: float):
        self.budget_usd = budget_usd
        self.cost_usd = 0.0

    def add(self, model: str, usage) -> None:
        inp, out, cached = PRICES.get(model, PRICES["claude-opus-5-5"])
        self.cost_usd += (
            usage.input_tokens * inp
            + (usage.cache_creation_input_tokens or 0) * inp * 1.25
            + (usage.cache_read_input_tokens or 0) * cached
            + usage.output_tokens * out
        ) / 1_000_000
        if self.cost_usd > self.budget_usd:
            raise BudgetExceeded(f"Study budget of ${self.budget_usd:.2f} exceeded (${self.cost_usd:.2f}).")


class LLM:
    def __init__(self, client, model: str, meter: Meter):
        self.client, self.model, self.meter = client, model, meter

    @property
    def cost_usd(self) -> float:
        return self.meter.cost_usd

    def _kwargs(self, system: str, messages: list, effort: str) -> dict:
        kwargs = {
            "model": self.model, "max_tokens": MAX_TOKENS, "system": system, "messages": messages,
            "output_config": {"effort": effort},
        }
        if not self.model.startswith("claude-haiku"):  # Haiku has no server-side fallback
            kwargs |= {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        return kwargs

    def _check(self, message) -> None:
        self.meter.add(getattr(message, "model", None) or self.model, message.usage)  # fallback may differ
        if message.stop_reason == "refusal":
            category = getattr(message.stop_details, "category", None)
            raise LLMError(f"Model refused the request (category: {category}).")
        if message.stop_reason == "max_tokens":
            raise LLMError("Response hit max_tokens before finishing.")

    async def check(self) -> None:
        """Raises if the key can't use the model. Costs nothing."""
        await self.client.models.retrieve(self.model)

    async def parse(self, schema, *, system: str, messages: list, effort: str):
        message = await self.client.beta.messages.parse(
            **self._kwargs(system, messages, effort), output_format=schema)
        self._check(message)
        if message.parsed_output is None:
            raise LLMError("Model returned no structured output.")
        return message.parsed_output

    async def stream_text(self, *, system: str, messages: list, effort: str,
                          on_delta: Callable[[str], Awaitable[None]] | None = None) -> str:
        async with self.client.beta.messages.stream(**self._kwargs(system, messages, effort)) as stream:
            async for text in stream.text_stream:
                if on_delta:
                    await on_delta(text)
            message = await stream.get_final_message()
        self._check(message)
        return "".join(b.text for b in message.content if b.type == "text")


def _gemini_step(message: dict) -> dict:
    """Anthropic-style message -> Gemini Interactions step (cache_control hints are dropped)."""
    content = message["content"]
    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
    parts = [{"type": "document", "mime_type": b["source"]["media_type"], "data": b["source"]["data"]}
             if b["type"] == "document" else {"type": "text", "text": b["text"]} for b in blocks]
    return {"type": "user_input" if message["role"] == "user" else "model_output", "content": parts}


# Free Gemini models, tried in order: each has its own limits, and one is often overloaded while another answers.
# The "lite" ones first: the others allow about 20 free requests a day, less than one study needs.
FREE_GEMINI = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.5-flash", "gemini-3.6-flash",
               "gemini-3.7-flash", "gemini-3.8-flash")


class GeminiLLM:
    """Same interface as LLM, on Google's Gemini API. Assumes the free tier: cost is reported as $0 and
    the per-study budget cap does not apply (on a paid Gemini key, set a spend limit in Google AI Studio)."""

    cost_usd = 0.0
    ATTEMPTS = 3
    _busy: LLMError | None = None  # why models last turned us away, in case waiting it out takes too long

    def __init__(self, client, model: str, slots: asyncio.Semaphore | None = None, timeout_s: float = 90):
        self.client, self.model, self.timeout_s = client, model, timeout_s
        self.models = [model, *(m for m in FREE_GEMINI if m != model)]  # the one in use comes first
        self._slots = slots or asyncio.Semaphore(3)  # share one across instances: free-tier rate limits

    def _kwargs(self, system: str, messages: list, effort: str) -> dict:
        return {
            "model": self.models[0], "system_instruction": system, "input": [_gemini_step(m) for m in messages],
            "generation_config": {"thinking_level": effort, "max_output_tokens": MAX_TOKENS},
            "store": False,  # stateless: don't keep conversations on Google's servers
        }

    @staticmethod
    def _check(status: str) -> None:
        if status != "completed":
            raise LLMError(f"Gemini did not finish (status: {status}).")

    async def _create(self, **kwargs):
        """Ask the model in use; if it's overloaded or used up, the next one; if all are, wait and go round again."""
        for delay in (2, 4, 8, 16, 32, 60, None):
            hopeless = True  # nothing that waiting would fix
            for model in list(self.models):
                try:
                    result = await self.client.aio.interactions.create(**kwargs | {"model": model})
                except Exception as e:  # SDK/HTTP errors -> LLMError
                    error = explain("Gemini", e)
                    if error.code not in (404, 429, 500, 503):
                        raise error from e
                    if error.code != 404:  # 404: this key can't use that model
                        self._busy = error
                        hopeless = hopeless and "today" in str(error)
                else:
                    self._start_with(model)
                    return result
            if hopeless or delay is None:
                raise self._busy or error
            await asyncio.sleep(delay)

    def _start_with(self, model: str) -> None:
        i = self.models.index(model)
        self.models = self.models[i:] + self.models[:i]

    async def _attempts(self, call, split: int = 1):
        """Free-tier requests sometimes stall with no reply. Give each attempt a deadline and re-send a stalled call."""
        seconds = self.timeout_s / split  # short answers: more, shorter attempts in the same time
        for _ in range(self.ATTEMPTS * split):
            model = self.models[0]
            try:
                async with self._slots, asyncio.timeout(seconds):
                    return await call()
            except TimeoutError:
                if self.models[0] == model:  # it stalled: ask another one
                    self._start_with(self.models[1])
        if self._busy:
            raise self._busy
        raise LLMError(f"Gemini timed out ({seconds:.0f}s per attempt).")

    async def check(self) -> None:
        """Raises unless the key really produces an answer: a key with no free uses left can still look models up."""
        async def ask(model):
            try:
                async with asyncio.timeout(8):
                    await self.client.aio.interactions.create(
                        **self._kwargs("Reply with OK.", [{"role": "user", "content": "OK?"}], "low") | {"model": model})
            except TimeoutError:
                return explain("Gemini", LLMError())
            except Exception as e:  # noqa: BLE001 - becomes an LLMError that says why
                return explain("Gemini", e)

        errors = []
        for model in self.models[:2]:
            error = await ask(model)
            if error is None:
                return
            if error.code in (400, 401, 403):
                raise error
            errors.append(error)
        if all(e.code == 429 for e in errors):
            raise errors[0]
        try:
            await self.client.aio.models.get(model=self.models[0])  # overloaded: at least the key is real
        except Exception as e:
            raise explain("Gemini", e) from e

    async def parse(self, schema, *, system: str, messages: list, effort: str):
        async def call():
            return await self._create(**self._kwargs(system, messages, effort), response_format={
                "type": "text", "mime_type": "application/json", "schema": schema.model_json_schema()})

        result = await self._attempts(call, split=2)
        self._check(result.status)
        try:
            return schema.model_validate_json(result.output_text or "")
        except ValidationError as e:
            raise LLMError(f"Gemini returned invalid structured output: {e.error_count()} error(s).") from e

    async def stream_text(self, *, system: str, messages: list, effort: str,
                          on_delta: Callable[[str], Awaitable[None]] | None = None) -> str:
        shown = False  # an answer that gets cut off is redone off screen; the caller shows the finished one

        async def read():
            """The answer, or None if it never came or was cut off."""
            nonlocal shown
            parts, show = [], on_delta and not shown
            stream = await self._create(**self._kwargs(system, messages, effort), stream=True)
            events = aiter(stream)
            while True:
                try:
                    event = await anext(events)
                except StopAsyncIteration:
                    self._busy = LLMError("Gemini did not finish (status: incomplete).")
                    return None
                except Exception as e:  # noqa: BLE001 - the connection broke
                    self._busy = explain("Gemini", e)
                    return None
                if event.event_type == "step.delta" and getattr(event.delta, "type", None) == "text":
                    parts.append(event.delta.text)
                    if show:
                        shown = True
                        await on_delta(event.delta.text)
                elif event.event_type == "error":
                    self._busy = LLMError(f"Gemini error: {getattr(event.error, 'message', None) or 'unknown'}")
                    return None
                # Intermediate continuation hops end with requires_continuation; the SDK resumes them.
                elif (event.event_type == "interaction.completed"
                      and event.interaction.status != "requires_continuation"):
                    self._check(event.interaction.status)
                    return "".join(parts)

        async def call():
            for delay in (0, 0, 0, 0, 0, 2, 4, 8, 16):  # ask another model
                if (text := await read()) is not None:
                    return text
                self._start_with(self.models[1])
                await asyncio.sleep(delay)
            raise self._busy

        return await self._attempts(call)


def strict_schema(schema) -> dict:
    """The JSON schema in the form OpenAI enforces: every field required, no extras, no defaults."""
    def fix(node):
        if isinstance(node, list):
            return [fix(v) for v in node]
        if not isinstance(node, dict):
            return node
        node = {k: fix(v) for k, v in node.items() if k != "default"}
        if node.get("type") == "object":
            node |= {"additionalProperties": False, "required": list(node["properties"])}
        return node
    return fix(schema.model_json_schema())


def _openai_message(message: dict) -> dict:
    """Anthropic-style message -> OpenAI Responses message (cache_control hints are dropped)."""
    content, kind = message["content"], "input_text" if message["role"] == "user" else "output_text"
    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
    return {"role": message["role"], "content": [
        {"type": "input_file", "filename": "brief.pdf",
         "file_data": f"data:{b['source']['media_type']};base64,{b['source']['data']}"}
        if b["type"] == "document" else {"type": kind, "text": b["text"]} for b in blocks]}


class OpenAILLM:
    """Same interface as LLM, on OpenAI's API (the models behind ChatGPT)."""

    def __init__(self, client, model: str, meter: Meter):
        self.client, self.model, self.meter = client, model, meter

    @property
    def cost_usd(self) -> float:
        return self.meter.cost_usd

    async def _create(self, system: str, messages: list, effort: str, client=None, **extra):
        try:
            return await (client or self.client).responses.create(
                model=self.model, instructions=system, input=[_openai_message(m) for m in messages],
                reasoning={"effort": effort}, max_output_tokens=MAX_TOKENS, store=False, **extra)
        except Exception as e:
            raise explain("ChatGPT", e) from e

    def _check(self, response) -> None:
        if response and response.usage:
            u, cached = response.usage, response.usage.input_tokens_details.cached_tokens
            self.meter.add(self.model, SimpleNamespace(
                input_tokens=u.input_tokens - cached, cache_read_input_tokens=cached,
                cache_creation_input_tokens=0, output_tokens=u.output_tokens))
        if response is None or response.status != "completed":
            raise LLMError(f"ChatGPT did not finish (status: {response.status if response else 'cut off'}).")

    async def check(self) -> None:
        """Raises unless the key really produces an answer."""
        await self._create("Reply with OK.", [{"role": "user", "content": "OK?"}], "low",
                           client=self.client.with_options(max_retries=0))

    async def parse(self, schema, *, system: str, messages: list, effort: str):
        response = await self._create(system, messages, effort, text={"format": {
            "type": "json_schema", "name": schema.__name__, "schema": strict_schema(schema), "strict": True}})
        self._check(response)
        try:
            return schema.model_validate_json(response.output_text)
        except ValidationError as e:
            raise LLMError(f"ChatGPT returned invalid structured output: {e.error_count()} error(s).") from e

    async def stream_text(self, *, system: str, messages: list, effort: str,
                          on_delta: Callable[[str], Awaitable[None]] | None = None) -> str:
        parts, final = [], None
        async for event in await self._create(system, messages, effort, stream=True):
            if event.type == "response.output_text.delta":
                parts.append(event.delta)
                if on_delta:
                    await on_delta(event.delta)
            elif event.type in ("response.completed", "response.incomplete", "response.failed"):
                final = event.response
        self._check(final)
        return "".join(parts)


# Groq's free plan allows each of these 8,000 tokens a minute, counting the room a request reserves for its answer.
GROQ = ("openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b")
GROQ_TOKENS = 7800
GROQ_ROOM = {"low": 1200, "medium": 3000, "high": GROQ_TOKENS}  # for an answer, by effort


class GroqLLM:
    """Same interface as LLM, on Groq's free plan: spreads the work over its models and waits when all are busy."""

    cost_usd = 0.0
    reads_pdf = False

    def __init__(self, client, model: str, slots: asyncio.Semaphore, timeout_s: float = 300):
        self.client, self.timeout_s, self._slots = client, timeout_s, slots
        self.models = [model, *(m for m in GROQ if m != model)]

    async def check(self) -> None:
        """Raises unless the key really produces an answer."""
        try:
            await self.client.chat.completions.create(model=self.models[0], max_completion_tokens=50,
                                                      messages=[{"role": "user", "content": "Reply with OK."}])
        except Exception as e:
            raise explain("Groq", e) from e

    async def _ask(self, read, system: str, messages: list, effort: str, **extra):
        """read(reply) -> the finished answer, or an LLMError if the model's answer is no good."""
        chat = [{"role": "system", "content": system}] + [
            {"role": m["role"], "content": m["content"] if isinstance(m["content"], str)
             else "\n\n".join(b["text"] for b in m["content"])} for m in messages]
        free = GROQ_TOKENS - len(f"{chat}{extra}") // 4
        if free < 1000:
            raise explain("Groq", SimpleNamespace(code=413))
        room, error = min(free, GROQ_ROOM[effort]), LLMError("Groq timed out.")
        try:
            async with self._slots, asyncio.timeout(self.timeout_s):
                for _ in range(8):
                    waits, hopeless = [], True  # hopeless: nothing that waiting would fix
                    for _ in GROQ:
                        self.models.append(model := self.models.pop(0))  # take turns
                        try:
                            # Little thinking: it would eat the room for the answer.
                            answer = await read(await self.client.chat.completions.create(
                                model=model, messages=chat, max_completion_tokens=room, reasoning_effort="low",
                                extra_body={"include_reasoning": False}, **extra))
                            if not isinstance(answer, LLMError):
                                return answer
                            error, room, hopeless = answer, min(free, room * 2), False
                        except Exception as e:
                            error = explain("Groq", e)
                            if error.code in (401, 403, 413) or (error.code == 400 and getattr(e, "code", "") != "json_validate_failed"):
                                raise error from e
                            hopeless = hopeless and (error.code == 404 or "today" in str(error))
                            after = e.response.headers.get("retry-after") if getattr(e, "response", None) else None
                            waits.append(float(after) if after and after.isdigit() else 10)
                    if hopeless:
                        break
                    await asyncio.sleep(min([60, *waits]))
        except TimeoutError:
            pass
        raise error

    async def parse(self, schema, *, system: str, messages: list, effort: str):
        async def read(reply):
            try:
                return schema.model_validate_json(reply.choices[0].message.content or "")
            except ValidationError as e:
                return LLMError(f"Groq returned invalid structured output: {e.error_count()} error(s).")

        return await self._ask(read, system, messages, effort, response_format={"type": "json_schema", "json_schema": {
            "name": schema.__name__, "schema": strict_schema(schema), "strict": True}})

    async def stream_text(self, *, system: str, messages: list, effort: str,
                          on_delta: Callable[[str], Awaitable[None]] | None = None) -> str:
        shown = False  # an answer that gets cut off is redone off screen; the caller shows the finished one

        async def read(stream):
            nonlocal shown
            parts, show, finish = [], on_delta and not shown, None
            async for chunk in stream:
                for choice in chunk.choices:
                    finish = choice.finish_reason or finish
                    if choice.delta.content:
                        parts.append(choice.delta.content)
                        if show:
                            shown = True
                            await on_delta(choice.delta.content)
            return "".join(parts) if finish == "stop" else LLMError(f"Groq did not finish ({finish or 'cut off'}).")

        return await self._ask(read, system, messages, effort, stream=True)
