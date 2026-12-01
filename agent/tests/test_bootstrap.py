from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from ghostwriter_agent.application import AgentService
from ghostwriter_agent.bootstrap import build_agent_service
from tests.conftest import make_settings

TEST_DATABASE_URL = "postgresql://test:test@localhost/test"


def test_llm_timeout_and_retries_have_defaults() -> None:
    llm = make_settings().llm

    assert llm.timeout == 30.0
    assert llm.max_retries == 2


async def test_build_agent_service_defaults_to_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    async with build_agent_service(make_settings()) as service:
        assert isinstance(service, AgentService)
        assert isinstance(service._graph.checkpointer, InMemorySaver)


async def test_build_agent_service_uses_the_given_checkpointer() -> None:
    checkpointer = InMemorySaver()

    settings = make_settings(DATABASE_URL=TEST_DATABASE_URL)
    async with build_agent_service(settings, checkpointer=checkpointer) as service:
        assert service._graph.checkpointer is checkpointer


async def test_build_agent_service_manages_postgres_lifetime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    checkpointer = InMemorySaver()
    events: list[str] = []

    @asynccontextmanager
    async def open_checkpointer(url: str) -> AsyncGenerator[InMemorySaver]:
        assert url == TEST_DATABASE_URL
        events.append("open")
        try:
            yield checkpointer
        finally:
            events.append("close")

    monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setattr(AsyncPostgresSaver, "from_conn_string", open_checkpointer)

    async with build_agent_service(make_settings()) as service:
        assert service._graph.checkpointer is checkpointer
        assert events == ["open"]

    assert events == ["open", "close"]
