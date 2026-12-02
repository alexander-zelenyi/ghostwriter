"""Scrollback-friendly terminal chat."""

import asyncio
import io
import subprocess
import sys
from contextlib import suppress
from pathlib import Path
from uuid import uuid4

from rich.console import Console
from rich.markdown import Markdown
from rich.rule import Rule
from rich.text import Text

from ghostwriter_agent.application import AgentService, AgentUnavailableError
from ghostwriter_agent.bootstrap import build_agent_service
from ghostwriter_agent.config import Settings
from ghostwriter_agent.core import QUIT_COMMAND


def use_utf8_console() -> None:
    """Use UTF-8 for text streams and terminal line editing."""
    for stream in (sys.stdin, sys.stdout):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    if sys.platform == "linux" and sys.stdin.isatty():
        # Let the terminal erase a whole UTF-8 character on Backspace.
        with suppress(FileNotFoundError):
            subprocess.run(["stty", "iutf8"], stdin=sys.stdin, check=False)


def read_message(console: Console) -> str:
    console.print(Rule(style="dim"))
    text = console.input(Text("› ", style="bold cyan"))
    if text.strip() != "/multi":
        return text

    console.print("Enter or paste your text. A single dot on its own line sends it.", style="dim")
    lines: list[str] = []
    while (line := console.input()) != ".":
        lines.append(line)
    return "\n".join(lines)


async def chat_loop(console: Console, service: AgentService) -> None:
    try:
        thread_id = console.input("Thread ID (press Enter to generate one): ").strip()
    except EOFError:
        return
    thread_id = thread_id or str(uuid4())
    console.print(Text(f"Thread ID: {thread_id}"))
    while True:
        try:
            text = read_message(console)
        except EOFError:
            return
        if text.strip() in {"/exit", QUIT_COMMAND}:
            return
        if not text.strip():
            continue

        try:
            with console.status("Thinking…", spinner="dots", spinner_style="cyan"):
                reply = await service.reply(thread_id, message_id=str(uuid4()), text=text)
        except AgentUnavailableError:
            console.print("The model could not answer. Try again.", style="yellow")
            continue
        if reply.text:
            console.print()
            console.print("Ghostwriter", style="bold cyan")
            console.print(Markdown(reply.text))
            console.print()
        if reply.is_finished:
            return


async def main() -> None:
    use_utf8_console()
    agent_dir = Path(__file__).resolve().parents[1]
    settings = Settings(_env_file=agent_dir / ".env")  # type: ignore[call-arg]
    settings.prompts_dir = agent_dir / settings.prompts_dir
    console = Console(highlight=False)
    console.print(Text.assemble(("Ghostwriter", "bold cyan"), ("  " + settings.llm_model, "dim")))
    console.print("Enter to send   /multi for multiple lines   /exit to quit", style="dim")
    async with build_agent_service(settings) as service:
        await chat_loop(console, service)


if __name__ == "__main__":
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    with suppress(KeyboardInterrupt), asyncio.Runner(loop_factory=loop_factory) as runner:
        runner.run(main())
