import json
from unittest.mock import call

import pytest
from aiogram.types import Update


def direct_update(
    message_id: int = 1, *, sender_id: int = 10, chat_type: str = "private", text: str | None = "Hi"
) -> Update:
    return Update.model_validate(
        {
            "update_id": message_id,
            "message": {
                "message_id": message_id,
                "date": 1,
                "chat": {"id": sender_id if chat_type == "private" else -100, "type": chat_type},
                "from": {"id": sender_id, "is_bot": False, "first_name": "Sender"},
                "text": text,
            },
        }
    )


async def test_owner_chat_reuses_thread_and_suppresses_duplicates(feed_update, bot, agent_api):
    await feed_update(direct_update())
    await feed_update(direct_update())
    await feed_update(direct_update(2, text="Remember me?"))

    first, second = agent_api.requests
    assert first.url.path == second.url.path == "/v1/threads/direct-10/messages"
    assert json.loads(second.content) == {"message_id": "2", "text": "Remember me?"}
    expected = call(chat_id=10, business_connection_id=None, text="Hello!")
    assert bot.send_message.await_args_list == [expected, expected]
    bot.get_business_connection.assert_not_awaited()


@pytest.mark.parametrize("kwargs", [{"sender_id": 20}, {"chat_type": "group"}, {"text": None}])
async def test_ignores_ineligible_direct_update(feed_update, bot, agent_api, kwargs):
    await feed_update(direct_update(**kwargs))

    assert not agent_api.requests
    bot.send_message.assert_not_awaited()
    bot.get_business_connection.assert_not_awaited()
