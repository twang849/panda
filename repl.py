import readline
import sys

import sqlite_vec
from agents import AgentsException
from openai import OpenAI, OpenAIError

import agent
from pipeline import embeddings

THRESHOLD = 0.4


def best_match(client, connection, text):
    response = client.embeddings.create(
        model=embeddings.MODEL,
        input=text,
        dimensions=embeddings.DIMENSIONS,
    )
    vector = sqlite_vec.serialize_float32(response.data[0].embedding)
    title, distance = connection.execute(
        "SELECT chunks.title, chunk_vectors.distance "
        "FROM chunk_vectors JOIN chunks ON chunks.id = chunk_vectors.rowid "
        "WHERE embedding MATCH ? AND k = 1",
        (vector,),
    ).fetchone()
    return title, 1 - distance


def main():
    try:
        client = OpenAI()
    except OpenAIError:
        sys.exit("OPENAI_API_KEY is not set.")

    connection = embeddings.open_database(embeddings.DATABASE_PATH)
    panda = agent.build()
    session = agent.new_session()
    print(f"Model: {agent.MODEL}. Type /reset to start over, /exit to quit.")

    while True:
        try:
            text = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return

        if not text:
            continue
        if text == "/exit":
            return
        if text == "/reset":
            session = agent.new_session()
            print("Conversation cleared.")
            continue

        try:
            title, score = best_match(client, connection, text)
            print(f"Best match: {title} (score {score:.3f})")
            if score < THRESHOLD:
                print(f"Score is below {THRESHOLD}. Message not sent.")
                continue
            agent.send(panda, text, session)
        except (OpenAIError, AgentsException) as error:
            print(f"\nError: {error}", file=sys.stderr)
        except KeyboardInterrupt:
            print("\nStopped.")


if __name__ == "__main__":
    main()
