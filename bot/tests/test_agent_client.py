import asyncio
import json

import httpx
import pytest

from ghostwriter_bot.agent_client import AgentClient
from tests.fakes import FakeAgentAPI


async def test_sends_message_to_thread(agent: AgentClient, agent_api: FakeAgentAPI) -> None:
    await agent.reply("demo", 42, "Hi")

    [request] = agent_api.requests
    assert request.method == "POST"
    assert request.url.path == "/v1/threads/demo/messages"
    assert json.loads(request.content) == {"message_id": "42", "text": "Hi"}


async def test_returns_reply_text(agent: AgentClient) -> None:
    assert await agent.reply("demo", 42, "Hi") == "Hello!"


async def test_no_reply_returns_none(agent: AgentClient, agent_api: FakeAgentAPI) -> None:
    agent_api.response = httpx.Response(200, json={"status": "no_reply", "reply": None})

    assert await agent.reply("demo", 42, "Hi") is None


async def test_waits_for_retry_after_before_retrying(agent, agent_api):
    agent_api.first_result = httpx.Response(
        503, headers={"Retry-After": "1"}, json={"error": {"code": "llm_unavailable"}}
    )
    loop = asyncio.get_running_loop()
    start = loop.time()
    assert await agent.reply("demo", 42, "Hi") == "Hello!"
    assert loop.time() - start >= 0.99
    first, second = agent_api.requests
    assert first.url == second.url
    assert first.content == second.content


@pytest.mark.parametrize(
    ("status", "code", "retry_after"),
    [
        (401, "unauthorized", "0"),
        (422, "invalid_request", "0"),
        (503, "another_error", "0"),
        (503, "llm_unavailable", None),
        (503, "llm_unavailable", "-1"),
        (503, "llm_unavailable", "151"),
    ],
)
async def test_ineligible_error_skips_retry(agent, agent_api, status, code, retry_after):
    agent_api.response = httpx.Response(
        status,
        headers={"Retry-After": retry_after} if retry_after is not None else {},
        json={"error": {"code": code}},
    )
    async with asyncio.timeout(1):
        with pytest.raises(httpx.HTTPStatusError):
            await agent.reply("demo", 42, "Hi")
    assert len(agent_api.requests) == 1


async def test_second_failure_ends_retry(agent, agent_api):
    agent_api.response = httpx.Response(
        503, headers={"Retry-After": "0"}, json={"error": {"code": "llm_unavailable"}}
    )
    with pytest.raises(httpx.HTTPStatusError):
        await agent.reply("demo", 42, "Hi")
    assert len(agent_api.requests) == 2


async def test_total_budget_interrupts_a_stalled_retry():
    attempts = 0

    async def stalled_retry(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ReadTimeout("Lost agent response", request=request)
        await asyncio.sleep(10)
        raise AssertionError("The deadline should cancel the pending request")

    async with httpx.AsyncClient(
        base_url="http://agent", transport=httpx.MockTransport(stalled_retry)
    ) as http:
        async with asyncio.timeout(1):
            with pytest.raises(httpx.TimeoutException):
                await AgentClient(http, budget_seconds=0.05).reply("demo", 42, "Hi")
    assert attempts == 2
