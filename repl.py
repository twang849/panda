import argparse
import readline
import sys

import sqlite_vec
from agents import AgentsException
from openai import OpenAI, OpenAIError

import affordance
import agent
import attribution
import calculator
import context
import features
import feedback
import verifier
from pipeline import embeddings

THRESHOLD = 0.4
TOPIC_THRESHOLD = 0.25
TOP_CHUNKS = 3


def embed_query(client, text):
    response = client.embeddings.create(
        model=embeddings.MODEL,
        input=text,
        dimensions=embeddings.DIMENSIONS,
    )
    return sqlite_vec.serialize_float32(response.data[0].embedding)


def top_chunks(connection, vector):
    rows = connection.execute(
        "SELECT chunks.id, chunks.source_type, chunks.title, chunks.url, chunks.text, "
        "chunk_vectors.distance "
        "FROM chunk_vectors JOIN chunks ON chunks.id = chunk_vectors.rowid "
        "WHERE embedding MATCH ? AND k = ? "
        "ORDER BY chunk_vectors.distance",
        (vector, TOP_CHUNKS),
    ).fetchall()
    return [
        {
            "id": chunk_id,
            "source_type": source_type,
            "title": title,
            "url": url,
            "text": text,
            "score": 1 - distance,
        }
        for chunk_id, source_type, title, url, text, distance in rows
    ]


def describe(extracted):
    return ", ".join(
        f"{feature['metric']} ({'problematic' if feature['problematic'] else 'normal'})"
        for feature in extracted
    )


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


def parse_arguments():
    parser = argparse.ArgumentParser(description="Ask Panda about a MySQL problem.")
    parser.add_argument(
        "--run",
        default=features.DEFAULT_RUN,
        help="ID of the DBSherlock telemetry run to use (default: %(default)s)",
    )
    parser.add_argument(
        "--calculator",
        action="store_true",
        help="let the agent run Python code on the full telemetry of the run",
    )
    return parser.parse_args()


def main():
    arguments = parse_arguments()
    try:
        run = features.load_run(arguments.run)
    except ValueError as error:
        sys.exit(str(error))
    try:
        client = OpenAI()
    except OpenAIError:
        sys.exit("OPENAI_API_KEY is not set.")

    connection = embeddings.open_database(embeddings.DATABASE_PATH)
    store = feedback.open_store()
    calls = None
    if arguments.calculator:
        tool, calls = calculator.build(run)
        panda = agent.build([tool])
    else:
        panda = agent.build()
    checker = verifier.build()
    print(
        f"Model: {agent.MODEL}. Telemetry run: {run['run_id']}. "
        f"Calculator: {'on' if arguments.calculator else 'off'}. "
        "The program ends after one answer."
    )

    while True:
        try:
            text = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return

        if not text:
            continue

        question = text
        try:
            vector = embed_query(client, text)
            chunks = top_chunks(connection, vector)
            title, score = chunks[0]["title"], chunks[0]["score"]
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
            metrics = features.top_metrics(connection, [chunk["id"] for chunk in chunks])
            extracted = features.extract(run, metrics)
            print(f"Metrics used: {describe(extracted)}")
            queries = features.recent_queries(run["run_id"])
            print(f"Recent queries used: {len(queries)}")
            premise = context.build(text, chunks, run["run_id"], extracted, queries)
            text = premise
            if examples:
                text = f"{examples}\n\nContext for the new question:\n{text}"
            print(f"--- Sent to agent ---\n{text}\n--- Verification ---")
            answer = verifier.answer_verified(panda, checker, text, premise, calls)
            if answer is None:
                print(f"--- Answer ---\n{verifier.failure_message(chunks)}")
                return
            if calls:
                print(f"--- Calculations ---\n{calculator.describe(calls)}")
            print(f"--- Answer ---\n{attribution.attribute(answer, chunks)}")
            warning = affordance.warn(answer)
            if warning:
                print(f"--- Warning ---\n{warning}")
            rating = ask_feedback()
            if rating is not None:
                feedback.save(store, question, vector, answer, rating)
                print("Feedback saved.")
            return
        except (OpenAIError, AgentsException) as error:
            print(f"\nError: {error}", file=sys.stderr)
        except KeyboardInterrupt:
            print("\nStopped.")


if __name__ == "__main__":
    main()
