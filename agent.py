import asyncio
import contextlib
import os

from agents import Agent, Runner
from dotenv import load_dotenv

import affordance

load_dotenv()

MODEL = os.environ.get("OPENAI_MODEL", "gpt-6-luna")
LOOP = asyncio.new_event_loop()
INSTRUCTIONS = (
    "You help people find and fix problems with MySQL databases. "
    "A message can start with past answers to similar questions that users rated "
    "helpful or not helpful. Use the helpful answers as a guide, and do not repeat "
    "the mistakes of the answers that were not helpful. "
    "The message has a JSON object with three parts. 'documents' has text from MySQL "
    "manual pages and solved forum questions that relate to the question. 'telemetry' "
    "has features of metrics measured on the user's database, which compare a normal "
    "period with the problem period, and 'recent_queries', the SQL statements that ran "
    "on the database during the recording. 'question' is the new question. Use "
    "the documents and the telemetry to form your answer if they are relevant, and name "
    "the metrics, queries and documents you used. "
    "When a sentence from a document supports your point, use that sentence word for "
    "word, so that the program can cite it. "
    "Answer only the new question. "
) + affordance.INSTRUCTIONS


def build():
    return Agent(name="Panda", instructions=INSTRUCTIONS, model=MODEL)


async def reply(agent, text):
    result = await Runner.run(agent, text)
    return result.final_output


def send(agent, text):
    task = LOOP.create_task(reply(agent, text))
    try:
        return LOOP.run_until_complete(task)
    except KeyboardInterrupt:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            LOOP.run_until_complete(task)
        raise
