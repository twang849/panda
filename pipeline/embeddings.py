import json
import sqlite3
import sys
from pathlib import Path

import sqlite_vec
import tiktoken
from dotenv import load_dotenv
from openai import OpenAI, OpenAIError

DOCUMENTS_PATH = Path("data/processed/documents.jsonl")
TICKETS_PATH = Path("data/processed/tickets.jsonl")
METRICS_PATH = Path("sources/metric_descriptions.json")
DATABASE_PATH = Path("data/processed/embeddings.db")
MODEL = "text-embedding-3-large"
DIMENSIONS = 3072
ENCODING = tiktoken.get_encoding("cl100k_base")
CHUNK_TOKENS = 500
OVERLAP_TOKENS = 50
BATCH_SIZE = 100
TOPIC_TOKENS = 250
SCHEMA = f"""
CREATE TABLE chunks (
    id INTEGER PRIMARY KEY,
    source_type TEXT NOT NULL,
    source_id TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT,
    chunk_index INTEGER NOT NULL,
    text TEXT NOT NULL
);
CREATE VIRTUAL TABLE chunk_vectors USING vec0(
    embedding float[{DIMENSIONS}] distance_metric=cosine
);
CREATE TABLE topics (
    id INTEGER PRIMARY KEY,
    source_id TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT,
    text TEXT NOT NULL
);
CREATE VIRTUAL TABLE topic_vectors USING vec0(
    embedding float[{DIMENSIONS}] distance_metric=cosine
);
CREATE TABLE metrics (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL
);
CREATE VIRTUAL TABLE metric_vectors USING vec0(
    embedding float[{DIMENSIONS}] distance_metric=cosine
);
"""


def read_jsonl(path):
    with path.open() as file:
        return [json.loads(line) for line in file if line.strip()]


def read_items():
    items = []
    for record in read_jsonl(DOCUMENTS_PATH):
        items.append({
            "source_type": "document",
            "source_id": record["document_id"],
            "title": record["title"],
            "url": record["url"],
            "text": f"{record['title']}\n{record['text']}",
        })
    for record in read_jsonl(TICKETS_PATH):
        items.append({
            "source_type": "ticket",
            "source_id": str(record["ticket_id"]),
            "title": record["title"],
            "url": record["url"],
            "text": f"{record['title']}\n{record['question']}\n{record['accepted_answer']}",
        })
    return items


def read_metrics():
    descriptions = json.loads(METRICS_PATH.read_text())
    return [
        {"name": name, "description": description, "text": f"{name}: {description}"}
        for name, description in descriptions.items()
    ]


def count_tokens(text):
    return len(ENCODING.encode(text))


def split_line(line):
    tokens = ENCODING.encode(line)
    if len(tokens) <= CHUNK_TOKENS:
        return [(line, len(tokens) + 1)]
    pieces = []
    for start in range(0, len(tokens), CHUNK_TOKENS):
        piece = tokens[start:start + CHUNK_TOKENS]
        pieces.append((ENCODING.decode(piece), len(piece) + 1))
    return pieces


def overlap_lines(lines):
    kept = []
    size = 0
    for line, count in reversed(lines):
        if size + count > OVERLAP_TOKENS:
            break
        kept.insert(0, (line, count))
        size += count
    return kept


def split_text(text):
    lines = [piece for line in text.splitlines() if line.strip() for piece in split_line(line)]
    chunks = []
    current = []
    size = 0
    new_lines = 0
    for line, count in lines:
        if new_lines and size + count > CHUNK_TOKENS:
            chunks.append("\n".join(text for text, _ in current))
            current = overlap_lines(current)
            size = sum(count for _, count in current)
            if size + count > CHUNK_TOKENS:
                current = []
                size = 0
            new_lines = 0
        current.append((line, count))
        size += count
        new_lines += 1
    if new_lines:
        chunks.append("\n".join(text for text, _ in current))
    return chunks


def build_chunks(items):
    chunks = []
    for item in items:
        for index, text in enumerate(split_text(item["text"])):
            chunks.append({**item, "chunk_index": index, "text": text})
    return chunks


def build_topics(items):
    topics = []
    for item in items:
        if item["source_type"] != "document":
            continue
        tokens = ENCODING.encode(item["text"])[:TOPIC_TOKENS]
        topics.append({**item, "text": ENCODING.decode(tokens)})
    return topics


def embed(client, chunks):
    vectors = []
    tokens_used = 0
    for start in range(0, len(chunks), BATCH_SIZE):
        batch = chunks[start:start + BATCH_SIZE]
        response = client.embeddings.create(
            model=MODEL,
            input=[chunk["text"] for chunk in batch],
            dimensions=DIMENSIONS,
        )
        vectors.extend(item.embedding for item in sorted(response.data, key=lambda item: item.index))
        tokens_used += response.usage.total_tokens
        print(f"Embedded {len(vectors)} of {len(chunks)} texts.")
    return vectors, tokens_used


def open_database(path):
    connection = sqlite3.connect(path)
    connection.enable_load_extension(True)
    sqlite_vec.load(connection)
    connection.enable_load_extension(False)
    return connection


def save(chunks, vectors, topics, topic_vectors, metrics, metric_vectors):
    DATABASE_PATH.unlink(missing_ok=True)
    connection = open_database(DATABASE_PATH)
    with connection:
        connection.executescript(SCHEMA)
        for chunk_id, (chunk, vector) in enumerate(zip(chunks, vectors), start=1):
            connection.execute(
                "INSERT INTO chunks (id, source_type, source_id, title, url, chunk_index, text) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    chunk_id,
                    chunk["source_type"],
                    chunk["source_id"],
                    chunk["title"],
                    chunk["url"],
                    chunk["chunk_index"],
                    chunk["text"],
                ),
            )
            connection.execute(
                "INSERT INTO chunk_vectors (rowid, embedding) VALUES (?, ?)",
                (chunk_id, sqlite_vec.serialize_float32(vector)),
            )
        for topic_id, (topic, vector) in enumerate(zip(topics, topic_vectors), start=1):
            connection.execute(
                "INSERT INTO topics (id, source_id, title, url, text) VALUES (?, ?, ?, ?, ?)",
                (topic_id, topic["source_id"], topic["title"], topic["url"], topic["text"]),
            )
            connection.execute(
                "INSERT INTO topic_vectors (rowid, embedding) VALUES (?, ?)",
                (topic_id, sqlite_vec.serialize_float32(vector)),
            )
        for metric_id, (metric, vector) in enumerate(zip(metrics, metric_vectors), start=1):
            connection.execute(
                "INSERT INTO metrics (id, name, description) VALUES (?, ?, ?)",
                (metric_id, metric["name"], metric["description"]),
            )
            connection.execute(
                "INSERT INTO metric_vectors (rowid, embedding) VALUES (?, ?)",
                (metric_id, sqlite_vec.serialize_float32(vector)),
            )
    connection.execute("VACUUM")
    connection.close()


def main():
    load_dotenv()
    try:
        client = OpenAI()
    except OpenAIError:
        sys.exit("OPENAI_API_KEY is not set.")
    items = read_items()
    chunks = build_chunks(items)
    topics = build_topics(items)
    metrics = read_metrics()
    print(
        f"Split {len(items)} items into {len(chunks)} chunks and {len(topics)} topics. "
        f"Read {len(metrics)} metrics."
    )
    vectors, chunk_tokens = embed(client, chunks)
    topic_vectors, topic_tokens = embed(client, topics)
    metric_vectors, metric_tokens = embed(client, metrics)
    save(chunks, vectors, topics, topic_vectors, metrics, metric_vectors)
    print(
        f"Wrote {len(chunks)} chunks, {len(topics)} topics and {len(metrics)} metrics "
        f"to {DATABASE_PATH}. Used {chunk_tokens + topic_tokens + metric_tokens} tokens."
    )


if __name__ == "__main__":
    main()
