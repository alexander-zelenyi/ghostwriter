import json
import re

import httpx
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import SendMessage


async def test_delivers_reply_to_business_chat(send_message, bot, connection) -> None:
    await send_message()

    bot.send_message.assert_awaited_once_with(
        chat_id=20, business_connection_id=connection.id, text="Hello!"
    )


async def test_ignores_owner_message(send_message, agent_api, bot, connection) -> None:
    await send_message(sender_id=connection.user.id)

    assert not agent_api.requests
    bot.send_message.assert_not_awaited()


async def test_no_reply_skips_telegram_send(send_message, agent_api, bot) -> None:
    agent_api.response = httpx.Response(200, json={"status": "no_reply", "reply": None})

    await send_message()

    assert len(agent_api.requests) == 1
    bot.send_message.assert_not_awaited()


async def test_reuses_thread_for_followup(send_message, agent_api, bot) -> None:
    await send_message(message_id=1)
    await send_message(message_id=3)

    first, second = agent_api.requests
    assert bot.send_message.await_count == 2
    assert first.url == second.url
    assert re.fullmatch(r"/v1/threads/[0-9a-f]{64}-20/messages", first.url.path)
    assert [json.loads(req.content)["message_id"] for req in (first, second)] == ["1", "3"]


async def test_fetches_unknown_connection_only_once(send_message, bot, connection) -> None:
    await send_message(message_id=1)
    await send_message(message_id=2)

    bot.get_business_connection.assert_awaited_once_with(connection.id)


async def test_duplicate_update_skips_agent_and_telegram(send_message, agent_api, bot) -> None:
    await send_message()
    await send_message()

    assert len(agent_api.requests) == 1
    bot.send_message.assert_awaited_once()


async def test_agent_timeout_retries_same_request_and_sends_once(send_message, agent_api, bot):
    agent_api.first_result = httpx.ReadTimeout("Lost agent response")
    await send_message()

    first, second = agent_api.requests
    assert first.url == second.url
    assert first.content == second.content
    bot.send_message.assert_awaited_once()


async def test_send_timeout_suppresses_duplicate(send_message, agent_api, bot) -> None:
    async def timeout(**kwargs):
        raise TelegramNetworkError(
            method=SendMessage(**kwargs), message="Request timeout error"
        ) from TimeoutError()

    bot.send_message.side_effect = timeout
    await send_message()
    await send_message()

    assert len(agent_api.requests) == 1
    bot.send_message.assert_awaited_once()


async def test_agent_failure_allows_redelivery(send_message, agent_api, bot) -> None:
    success = agent_api.response
    agent_api.response = httpx.Response(503)
    await send_message()
    bot.send_message.assert_not_awaited()

    agent_api.response = success
    await send_message()
    assert len(agent_api.requests) == 2
    bot.send_message.assert_awaited_once()


async def test_oldest_delivery_is_evicted(send_message, agent_api, bot) -> None:
    for message_id in (1, 2, 3, 2, 1):
        await send_message(message_id=message_id)

    assert [json.loads(req.content)["message_id"] for req in agent_api.requests] == [
        "1",
        "2",
        "3",
        "1",
    ]
    assert bot.send_message.await_count == 4
