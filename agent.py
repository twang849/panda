import asyncio
import contextlib
import os

from agents import Agent, Runner
from dotenv import load_dotenv

import affordance
import calculator

load_dotenv()

MODEL = os.environ.get("OPENAI_MODEL", "gpt-6-luna")
LOOP = asyncio.new_event_loop()
PRICES = {
    "gpt-5.6-sol": (5.0, 30.0),
    "gpt-6.1-sol": (2.0, 10.0),
}
USAGE = []
BUDGET = None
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


class BudgetError(Exception):
    pass


def build(tools=()):
    instructions = INSTRUCTIONS
    if tools:
        instructions = f"{INSTRUCTIONS} {calculator.INSTRUCTIONS}"
    return Agent(name="Panda", instructions=instructions, model=MODEL, tools=list(tools))


def cost(model, input_tokens, output_tokens):
    input_price, output_price = PRICES.get(model, max(PRICES.values()))
    return (input_tokens * input_price + output_tokens * output_price) / 1_000_000


def spent():
    return sum(entry["cost"] for entry in USAGE)


async def reply(agent, text):
    result = await Runner.run(agent, text)
    usage = result.context_wrapper.usage
    USAGE.append(
        {
            "agent": agent.name,
            "model": agent.model,
            "requests": usage.requests,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cost": cost(agent.model, usage.input_tokens, usage.output_tokens),
        }
    )
    return result.final_output


def send(agent, text):
    if BUDGET is not None and spent() >= BUDGET:
        raise BudgetError(f"The budget of ${BUDGET:.2f} is used up (${spent():.4f} spent).")
    task = LOOP.create_task(reply(agent, text))
    try:
        return LOOP.run_until_complete(task)
    except KeyboardInterrupt:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            LOOP.run_until_complete(task)
        raise
