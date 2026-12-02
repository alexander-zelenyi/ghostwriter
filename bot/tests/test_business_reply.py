import json
import re

import httpx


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


async def test_reuses_thread_for_followup(send_message, agent_api) -> None:
    await send_message(message_id=1)
    await send_message(message_id=3)

    first, second = agent_api.requests
    assert first.url == second.url
    assert re.fullmatch(r"/v1/threads/[0-9a-f]{64}-20/messages", first.url.path)
    assert [json.loads(req.content)["message_id"] for req in (first, second)] == ["1", "3"]


async def test_fetches_unknown_connection_only_once(send_message, bot, connection) -> None:
    await send_message(message_id=1)
    await send_message(message_id=2)

    bot.get_business_connection.assert_awaited_once_with(connection.id)
