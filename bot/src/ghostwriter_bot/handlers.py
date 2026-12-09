import hashlib
import logging
from asyncio import sleep

import httpx
from aiogram import Bot
from aiogram.enums import ChatType
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.types import BusinessConnection, Message

from .agent_client import AgentClient
from .delivery_log import DeliveryLog

logger = logging.getLogger(__name__)
MAX_SEND_RETRY_DELAY = 5  # Seconds that sequential polling may wait for flood control.


async def _send_reply(bot: Bot, chat_id: int, connection_id: str | None, text: str) -> None:
    for attempt in range(2):
        try:
            await bot.send_message(chat_id=chat_id, business_connection_id=connection_id, text=text)
            return
        except TelegramRetryAfter as exc:
            if attempt == 1 or not 0 <= exc.retry_after <= MAX_SEND_RETRY_DELAY:
                raise
            await sleep(exc.retry_after)


async def on_connection(
    business_connection: BusinessConnection, connections: dict[str, BusinessConnection]
) -> None:
    connections[business_connection.id] = business_connection
    logger.info(
        "Business connection %s enabled=%s", business_connection.id, business_connection.is_enabled
    )


async def on_message(
    message: Message,
    bot: Bot,
    agent: AgentClient,
    owner_id: int,
    connections: dict[str, BusinessConnection],
    delivery_log: DeliveryLog,
) -> None:
    connection_id = message.business_connection_id
    sender = message.from_user
    if (
        not connection_id
        or message.chat.type != ChatType.PRIVATE
        or not message.text
        or sender is None
        or sender.id == owner_id
        or sender.is_bot
        or message.sender_business_bot
    ):
        return

    connection = connections.get(connection_id)
    if connection is None:
        connection = await bot.get_business_connection(connection_id)
        connections[connection_id] = connection
    if not (
        connection.user.id == owner_id
        and connection.is_enabled
        and connection.rights
        and connection.rights.can_reply
    ):
        return

    # Hash the opaque connection ID so the thread fits in one URL segment.
    connection_key = hashlib.sha256(connection_id.encode()).hexdigest()
    thread_id = f"{connection_key}-{message.chat.id}"
    await _reply(message, message.text, thread_id, bot, agent, delivery_log, connections)


async def on_direct_message(
    message: Message, bot: Bot, agent: AgentClient, owner_id: int, delivery_log: DeliveryLog
) -> None:
    if (
        message.chat.type != ChatType.PRIVATE
        or message.from_user is None
        or message.from_user.id != owner_id
        or not message.text
        or message.business_connection_id is not None
    ):
        return
    await _reply(message, message.text, f"direct-{message.chat.id}", bot, agent, delivery_log)


async def _reply(
    message: Message,
    text: str,
    thread_id: str,
    bot: Bot,
    agent: AgentClient,
    delivery_log: DeliveryLog,
    connections: dict[str, BusinessConnection] | None = None,
) -> None:
    connection_id = message.business_connection_id
    key = (connection_id, message.chat.id, message.message_id)
    if key in delivery_log:
        return

    try:
        answer = await agent.reply(thread_id, message.message_id, text)
    except httpx.HTTPStatusError as exc:
        logger.warning(
            "Agent returned HTTP %s for message %s", exc.response.status_code, message.message_id
        )
        return
    except (httpx.RequestError, ValueError) as exc:
        logger.warning(
            "Agent request failed for message %s (%s)", message.message_id, type(exc).__name__
        )
        return
    if not answer:
        return
    if len(answer) > 4096:
        logger.warning("Agent reply exceeds Telegram limit for message %s", message.message_id)
        return

    try:
        await _send_reply(bot, message.chat.id, connection_id, answer)
    except TelegramRetryAfter as exc:
        logger.warning(
            "Telegram rate limit prevented sending reply for message %s (retry after %ss)",
            message.message_id,
            exc.retry_after,
        )
        return
    except (TelegramForbiddenError, TelegramBadRequest) as exc:
        if connections is not None and connection_id is not None:
            connections.pop(connection_id, None)
        logger.warning(
            "Telegram rejected reply for message %s (%s)", message.message_id, type(exc).__name__
        )
        return
    except TelegramNetworkError as exc:
        if not isinstance(exc.__cause__, TimeoutError):
            raise
        delivery_log.record(key, "unknown")
        logger.warning("Telegram send timed out for message %s", message.message_id)
        return
    delivery_log.record(key, "sent")
