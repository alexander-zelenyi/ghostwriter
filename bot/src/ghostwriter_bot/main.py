import asyncio
import logging

import httpx
from aiogram import Bot, Dispatcher

from .agent_client import AgentClient
from .config import Settings
from .delivery_log import DeliveryLog
from .handlers import on_connection, on_message


async def run() -> None:
    settings = Settings()
    dispatcher = Dispatcher()
    dispatcher.business_connection.register(on_connection)
    dispatcher.business_message.register(on_message)
    async with httpx.AsyncClient(
        base_url=str(settings.agent_base_url),
        headers={"Authorization": f"Bearer {settings.agent_api_token.get_secret_value()}"},
        timeout=httpx.Timeout(120, connect=5),
    ) as http:
        await dispatcher.start_polling(
            Bot(token=settings.telegram_bot_token.get_secret_value()),
            agent=AgentClient(http),
            owner_id=settings.telegram_owner_id,
            connections={},
            delivery_log=DeliveryLog(),
            handle_as_tasks=False,
        )


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run())
