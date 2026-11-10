import readline
import sys

import sqlite_vec
from agents import AgentsException
from openai import OpenAI, OpenAIError

import agent
import feedback
from pipeline import embeddings

THRESHOLD = 0.4
TOPIC_THRESHOLD = 0.25


def embed_query(client, text):
    response = client.embeddings.create(
        model=embeddings.MODEL,
        input=text,
        dimensions=embeddings.DIMENSIONS,
    )
    return sqlite_vec.serialize_float32(response.data[0].embedding)


def best_match(connection, vector):
    title, distance = connection.execute(
        "SELECT chunks.title, chunk_vectors.distance "
        "FROM chunk_vectors JOIN chunks ON chunks.id = chunk_vectors.rowid "
        "WHERE embedding MATCH ? AND k = 1",
        (vector,),
    ).fetchone()
    return title, 1 - distance


def best_topic(connection, vector):
    title, url, distance = connection.execute(
        "SELECT topics.title, topics.url, topic_vectors.distance "
        "FROM topic_vectors JOIN topics ON topics.id = topic_vectors.rowid "
        "WHERE embedding MATCH ? AND k = 1",
        (vector,),
    ).fetchone()
    return title, url, 1 - distance


def ask_feedback():
    while True:
        try:
            reply = input("Was this helpful? [y/n, Enter to skip] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return None
        if not reply:
            return None
        if reply in ("y", "yes"):
            return True
        if reply in ("n", "no"):
            return False


def main():
    try:
        client = OpenAI()
    except OpenAIError:
        sys.exit("OPENAI_API_KEY is not set.")

    connection = embeddings.open_database(embeddings.DATABASE_PATH)
    store = feedback.open_store()
    panda = agent.build()
    print(f"Model: {agent.MODEL}. Each question is answered on its own. Type /exit to quit.")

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

        question = text
        try:
            vector = embed_query(client, text)
            title, score = best_match(connection, vector)
            print(f"Best match: {title} (score {score:.3f})")
            if score < THRESHOLD:
                topic, url, topic_score = best_topic(connection, vector)
                if topic_score < TOPIC_THRESHOLD:
                    print(
                        f"Closest topic: {topic} (score {topic_score:.3f}). "
                        "This question does not match any topic I know. "
                        "Please revise it or add more context."
                    )
                    continue
                print(f"Related topic: {topic} (score {topic_score:.3f})")
                text = f'{text}\n\n(This question relates to the MySQL manual topic "{topic}": {url})'
            helpful, not_helpful = feedback.similar(store, vector)
            examples = feedback.format_examples(helpful, not_helpful)
            if examples:
                print(f"Past feedback used: {len(helpful)} helpful, {len(not_helpful)} not helpful")
                text = f"{examples}\n\nNew question: {text}"
            answer = agent.send(panda, text)
            rating = ask_feedback()
            if rating is not None:
                feedback.save(store, question, vector, answer, rating)
        except (OpenAIError, AgentsException) as error:
            print(f"\nError: {error}", file=sys.stderr)
        except KeyboardInterrupt:
            print("\nStopped.")


if __name__ == "__main__":
    main()
