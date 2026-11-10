import asyncio
import contextlib
import os

from agents import Agent, Runner, SQLiteSession
from dotenv import load_dotenv

load_dotenv()

MODEL = os.environ.get("OPENAI_MODEL", "gpt-6-luna")
LOOP = asyncio.new_event_loop()
INSTRUCTIONS = "You help people find and fix problems with MySQL databases."


def build():
    return Agent(name="Panda", instructions=INSTRUCTIONS, model=MODEL)


def new_session():
    return SQLiteSession("repl")


async def stream_reply(agent, text, session):
    result = Runner.run_streamed(agent, text, session=session)
    async for event in result.stream_events():
        if event.type != "raw_response_event":
            continue
        if event.data.type == "response.output_text.delta":
            print(event.data.delta, end="", flush=True)
    print()


def send(agent, text, session):
    task = LOOP.create_task(stream_reply(agent, text, session))
    try:
        LOOP.run_until_complete(task)
    except KeyboardInterrupt:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            LOOP.run_until_complete(task)
        raise
