import json
from typing import Literal

from agents import Agent

import agent

MAX_TRIES = 3
FAILURE_MESSAGE = (
    "Apologies, I do not possess enough information to answer this question. "
    "You can retry by rephrasing the query. Also, here are some relevant documents "
    "that you can use to get started"
)
INSTRUCTIONS = (
    "You check answers about MySQL database problems. This is a Natural Language "
    "Inference task. The message has a premise and a hypothesis. The premise is a JSON "
    "object with 'documents' (text from MySQL manual pages and solved forum questions) "
    "and 'telemetry' (features of metrics measured on the user's database, and the "
    "recent SQL statements that ran on it). The premise can be followed by "
    "'calculations': Python code that the answer ran on the full telemetry, and the "
    "output of that code. Treat that output as part of the premise. The "
    "hypothesis is an answer that was generated for the 'question' in the premise. "
    "Reply 'accept' when the premise supports the main claims and recommendations of "
    "the hypothesis. Reply 'reject' when the premise contradicts the hypothesis. Reply "
    "'neutral' when the premise does not have enough information to decide. Use only "
    "the premise, not your own knowledge."
)


def build():
    return Agent(
        name="Verifier",
        instructions=INSTRUCTIONS,
        model=agent.MODEL,
        output_type=Literal["accept", "reject", "neutral"],
    )


def verify(verifier, premise, answer):
    return agent.send(verifier, f"Premise:\n{premise}\n\nHypothesis:\n{answer}")


def with_calculations(premise, calls):
    if not calls:
        return premise
    return f"{premise}\n\ncalculations:\n{json.dumps(calls, indent=2)}"


def answer_verified(panda, verifier, text, premise, calls=None):
    for attempt in range(1, MAX_TRIES + 1):
        if calls is not None:
            calls.clear()
        answer = agent.send(panda, text)
        label = verify(verifier, with_calculations(premise, calls), answer)
        print(f"Try {attempt} of {MAX_TRIES}: the verifier replied '{label}'")
        if label == "accept":
            return answer
    return None


def failure_message(chunks):
    lines = [f"{FAILURE_MESSAGE}:"]
    seen = set()
    for chunk in chunks:
        if chunk["source_type"] == "ticket" or chunk["url"] in seen:
            continue
        seen.add(chunk["url"])
        lines.append(f"- {chunk['title']}: {chunk['url']}")
    return "\n".join(lines)
