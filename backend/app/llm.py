"""The only module that talks to model APIs (Claude or Gemini): structured output, streaming, cost."""
import asyncio
from collections.abc import Awaitable, Callable

from pydantic import ValidationError

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOKENS = 16000
# $ per million tokens: (input, output, cache read). Cache writes bill at 1.25x input.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}


class LLMError(Exception):
    pass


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


class GeminiLLM:
    """Same interface as LLM, on Google's Gemini API. Assumes the free tier: cost is reported as $0 and
    the per-study budget cap does not apply (on a paid Gemini key, set a spend limit in Google AI Studio)."""

    cost_usd = 0.0
    ATTEMPTS = 3

    def __init__(self, client, model: str, slots: asyncio.Semaphore | None = None, timeout_s: float = 90):
        self.client, self.model, self.timeout_s = client, model, timeout_s
        self._slots = slots or asyncio.Semaphore(3)  # share one across instances: free-tier rate limits

    def _kwargs(self, system: str, messages: list, effort: str) -> dict:
        return {
            "model": self.model, "system_instruction": system, "input": [_gemini_step(m) for m in messages],
            "generation_config": {"thinking_level": effort, "max_output_tokens": MAX_TOKENS},
            "store": False,  # stateless: don't keep conversations on Google's servers
        }

    @staticmethod
    def _check(status: str) -> None:
        if status != "completed":
            raise LLMError(f"Gemini did not finish (status: {status}).")

    async def _create(self, **kwargs):
        try:
            return await self.client.aio.interactions.create(**kwargs)
        except Exception as e:  # SDK/HTTP errors -> LLMError; name the status, never echo the request
            code = getattr(e, "status_code", None) or getattr(e, "code", None)
            raise LLMError(f"Gemini request failed ({type(e).__name__}{f', HTTP {code}' if code else ''}).") from e

    async def _attempts(self, call):
        """Free-tier requests sometimes stall with no reply. Give each attempt a deadline and re-send a
        stalled call, unless it already streamed text to the user (`call.streamed`): then fail instead."""
        for _ in range(self.ATTEMPTS):
            try:
                async with self._slots, asyncio.timeout(self.timeout_s):
                    return await call()
            except TimeoutError:
                if getattr(call, "streamed", False):
                    break
        raise LLMError(f"Gemini timed out ({self.timeout_s:.0f}s per attempt).")

    async def check(self) -> None:
        await self.client.aio.models.get(model=self.model)

    async def parse(self, schema, *, system: str, messages: list, effort: str):
        async def call():
            return await self._create(**self._kwargs(system, messages, effort), response_format={
                "type": "text", "mime_type": "application/json", "schema": schema.model_json_schema()})

        result = await self._attempts(call)
        self._check(result.status)
        try:
            return schema.model_validate_json(result.output_text or "")
        except ValidationError as e:
            raise LLMError(f"Gemini returned invalid structured output: {e.error_count()} error(s).") from e

    async def stream_text(self, *, system: str, messages: list, effort: str,
                          on_delta: Callable[[str], Awaitable[None]] | None = None) -> str:
        async def call():
            parts, status = [], "incomplete"
            stream = await self._create(**self._kwargs(system, messages, effort), stream=True)
            async for event in stream:
                if event.event_type == "step.delta" and getattr(event.delta, "type", None) == "text":
                    call.streamed = True  # text already reached the user: a stall now can't be re-sent
                    parts.append(event.delta.text)
                    if on_delta:
                        await on_delta(event.delta.text)
                elif event.event_type == "error":
                    raise LLMError(f"Gemini error: {getattr(event.error, 'message', None) or 'unknown'}")
                # Intermediate continuation hops end with requires_continuation; the SDK resumes them.
                elif (event.event_type == "interaction.completed"
                      and event.interaction.status != "requires_continuation"):
                    status = event.interaction.status
            self._check(status)
            return "".join(parts)

        call.streamed = False
        return await self._attempts(call)
