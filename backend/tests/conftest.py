import itertools
import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
os.environ.setdefault("DB_URL", "sqlite://")  # in-memory
os.environ["PROVIDER"] = "anthropic"  # tests use fakes; ignore a developer's exported PROVIDER

from app.config import Settings

Settings.model_config["env_file"] = None  # tests must not read the developer's backend/.env


def usage(inp=100, out=50, cache_read=0, cache_write=0):
    return SimpleNamespace(
        input_tokens=inp, output_tokens=out,
        cache_read_input_tokens=cache_read, cache_creation_input_tokens=cache_write,
    )


class FakeLLM:
    """Stands in for app.llm.LLM in higher-level tests. Never touches the network."""

    def __init__(self, parse_results=None, text="Honestly, I'd want to try it first."):
        self.parse_results = parse_results or {}  # schema class -> value or callable(call) -> value
        self.text = text
        self.calls = []
        self.cost_usd = 0.0

    async def parse(self, schema, *, system, messages, effort):
        call = {"schema": schema, "system": system, "messages": messages, "effort": effort}
        self.calls.append(call)
        result = self.parse_results[schema]
        return result(call) if callable(result) else result

    async def stream_text(self, *, system, messages, effort, on_delta=None):
        self.calls.append({"schema": None, "system": system, "messages": messages, "effort": effort})
        for word in self.text.split(" "):
            if on_delta:
                await on_delta(word + " ")
        return self.text


_db_dir, _db_counter = [None], itertools.count()


@pytest.fixture(autouse=True)
def _db_dir_for_test(tmp_path):
    _db_dir[0] = tmp_path


def new_db_url() -> str:
    """A throwaway database file. API tests need a real file: an in-memory database is one shared
    connection, which the app's threadpool readers and its event-loop writers would corrupt."""
    return f"sqlite:///{(_db_dir[0] / f'test{next(_db_counter)}.db').as_posix()}"


@pytest.fixture
def fake_llm():
    return FakeLLM
