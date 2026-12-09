from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import httpx
import pytest
from aiogram import Bot, Dispatcher
from aiogram.types import BusinessConnection, Update

from ghostwriter_bot.agent_client import AgentClient
from ghostwriter_bot.delivery_log import DeliveryLog
from ghostwriter_bot.handlers import on_connection, on_message
from tests.fakes import FakeAgentAPI


@pytest.fixture
def agent_api() -> FakeAgentAPI:
    return FakeAgentAPI()


@pytest.fixture
async def agent(agent_api: FakeAgentAPI) -> AsyncIterator[AgentClient]:
    async with httpx.AsyncClient(
        base_url="http://agent", transport=httpx.MockTransport(agent_api.handle)
    ) as http:
        yield AgentClient(http)


@pytest.fixture
def connection() -> BusinessConnection:
    return BusinessConnection.model_validate(
        {
            "id": "business/test",
            "user": {"id": 10, "is_bot": False, "first_name": "Owner"},
            "user_chat_id": 10,
            "date": 1,
            "is_enabled": True,
            "rights": {"can_reply": True},
        }
    )


@pytest.fixture
def bot(connection: BusinessConnection) -> AsyncMock:
    bot = AsyncMock(spec=Bot)
    bot.id = 30
    bot.get_business_connection.return_value = connection
    return bot


@pytest.fixture
def send_message(bot: AsyncMock, agent: AgentClient, connection: BusinessConnection):
    dispatcher = Dispatcher()
    dispatcher.business_connection.register(on_connection)
    dispatcher.business_message.register(on_message)
    connections = {}
    delivery_log = DeliveryLog(capacity=2)

    async def send(sender_id: int = 20, message_id: int = 1) -> None:
        update = Update.model_validate(
            {
                "update_id": message_id,
                "business_message": {
                    "message_id": message_id,
                    "date": 1,
                    "chat": {"id": 20, "type": "private"},
                    "from": {"id": sender_id, "is_bot": False, "first_name": "Sender"},
                    "text": "Hi",
                    "business_connection_id": connection.id,
                },
            }
        )
        await dispatcher.feed_update(
            bot,
            update,
            agent=agent,
            owner_id=connection.user.id,
            connections=connections,
            delivery_log=delivery_log,
        )

    return send
