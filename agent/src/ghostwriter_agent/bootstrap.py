"""Composition root: the only place that knows about concrete adapters.

Everything else depends on abstractions; here they are wired together.
To swap an implementation (another LLM, a Postgres checkpointer, a fake clock)
you change this file, not the core.
"""

from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from ghostwriter_agent.adapters import (
    LLM_ERRORS,
    InMemoryProcessedMessages,
    SystemClock,
    YamlPromptReader,
    create_chat_model,
)
from ghostwriter_agent.application import AgentService
from ghostwriter_agent.config import Settings
from ghostwriter_agent.core import AgentContext, build_graph
from ghostwriter_agent.tools import DEFAULT_TOOLS


@asynccontextmanager
async def build_agent_service(
    settings: Settings, checkpointer: BaseCheckpointSaver | None = None
) -> AsyncGenerator[AgentService]:
    """Build the agent service and release its resources on exit."""
    context = AgentContext(
        model=create_chat_model(settings.llm),
        clock=SystemClock(),
        prompts=YamlPromptReader(settings.prompts_dir),
        owner_name=settings.owner_name,
    )
    async with AsyncExitStack() as stack:
        if checkpointer is None:
            if settings.database_url:
                checkpointer = await stack.enter_async_context(
                    AsyncPostgresSaver.from_conn_string(settings.database_url.get_secret_value())
                )
                await checkpointer.setup()
            else:
                checkpointer = InMemorySaver()

        graph = build_graph(tools=DEFAULT_TOOLS, checkpointer=checkpointer)
        yield AgentService(
            graph=graph,
            context=context,
            processed_messages=InMemoryProcessedMessages(),
            llm_errors=LLM_ERRORS,
        )
