import json

import httpx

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
