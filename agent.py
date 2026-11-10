import asyncio
import contextlib
import os

from agents import Agent, Runner
from dotenv import load_dotenv

load_dotenv()

MODEL = os.environ.get("OPENAI_MODEL", "gpt-6-luna")
LOOP = asyncio.new_event_loop()
INSTRUCTIONS = (
    "You help people find and fix problems with MySQL databases. "
    "A message can start with past answers to similar questions that users rated "
    "helpful or not helpful. Use the helpful answers as a guide, and do not repeat "
    "the mistakes of the answers that were not helpful. Answer only the new question."
)


def build():
    return Agent(name="Panda", instructions=INSTRUCTIONS, model=MODEL)


async def stream_reply(agent, text):
    result = Runner.run_streamed(agent, text)
    parts = []
    async for event in result.stream_events():
        if event.type != "raw_response_event":
            continue
        if event.data.type == "response.output_text.delta":
            parts.append(event.data.delta)
            print(event.data.delta, end="", flush=True)
    print()
    return "".join(parts)


def send(agent, text):
    task = LOOP.create_task(stream_reply(agent, text))
    try:
        return LOOP.run_until_complete(task)
    except KeyboardInterrupt:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            LOOP.run_until_complete(task)
        raise
