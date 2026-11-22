"""The only module that talks to the Claude API: structured output, streaming, cost metering."""
from collections.abc import Awaitable, Callable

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
