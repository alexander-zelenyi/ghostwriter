import json
import re
from unittest.mock import AsyncMock, call

import httpx
import pytest
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.methods import SendMessage

from ghostwriter_bot import handlers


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


def rate_limit(seconds: int) -> TelegramRetryAfter:
    return TelegramRetryAfter(
        method=SendMessage(chat_id=20, text="Hello!"),
        message="Too Many Requests",
        retry_after=seconds,
    )


async def test_rate_limit_retries_ready_reply_once(
    send_message, bot, connection, agent_api, monkeypatch
):
    sleep = AsyncMock()
    monkeypatch.setattr(handlers, "sleep", sleep)
    bot.send_message.side_effect = [rate_limit(5), None]
    await send_message()
    await send_message()

    sleep.assert_awaited_once_with(5)
    expected = call(chat_id=20, business_connection_id=connection.id, text="Hello!")
    assert bot.send_message.await_args_list == [expected, expected]
    assert len(agent_api.requests) == 1


@pytest.mark.parametrize("delays", [[6], [1, 1]])
async def test_stops_on_long_or_repeated_rate_limit(send_message, bot, monkeypatch, delays, caplog):
    sleep = AsyncMock()
    monkeypatch.setattr(handlers, "sleep", sleep)
    bot.send_message.side_effect = [rate_limit(delay) for delay in delays]
    await send_message()

    assert bot.send_message.await_count == len(delays)
    assert sleep.await_count == len(delays) - 1
    assert "rate limit" in caplog.text


async def test_timeout_on_rate_limit_retry_suppresses_duplicate(send_message, bot, agent_api):
    timeout = TelegramNetworkError(method=SendMessage(chat_id=20, text="Hello!"), message="timeout")
    timeout.__cause__ = TimeoutError()
    bot.send_message.side_effect = [rate_limit(0), timeout]
    await send_message()
    await send_message()

    assert bot.send_message.await_count == 2
    assert len(agent_api.requests) == 1


@pytest.mark.parametrize("error", [TelegramForbiddenError, TelegramBadRequest])
async def test_rechecks_connection_after_rejection(send_message, bot, connection, agent_api, error):
    method = SendMessage(chat_id=20, text="Hello!")
    bot.send_message.side_effect = [rate_limit(0), error(method=method, message="Access denied")]
    await send_message(message_id=1)

    revoked_rights = connection.rights.model_copy(update={"can_reply": False})
    bot.get_business_connection.return_value = connection.model_copy(
        update={"rights": revoked_rights}
    )
    await send_message(message_id=2)

    assert bot.get_business_connection.await_count == 2
    assert len(agent_api.requests) == 1
    assert bot.send_message.await_count == 2


async def test_chat_rejection_allows_future_sends_if_rights_are_valid(send_message, bot, agent_api):
    method = SendMessage(chat_id=20, text="Hello!")
    bot.send_message.side_effect = [
        TelegramForbiddenError(method=method, message="Forbidden"),
        None,
    ]
    await send_message(message_id=1)
    await send_message(message_id=2)

    assert bot.get_business_connection.await_count == 2
    assert len(agent_api.requests) == bot.send_message.await_count == 2
