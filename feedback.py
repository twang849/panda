from datetime import datetime, timezone
from pathlib import Path

from pipeline import embeddings

DATABASE_PATH = Path("data/feedback.db")
LIMIT = 3
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY,
    query TEXT NOT NULL,
    response TEXT NOT NULL,
    helpful INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS feedback_vectors USING vec0(
    embedding float[{embeddings.DIMENSIONS}] distance_metric=cosine,
    helpful integer
);
"""


def open_store(path=DATABASE_PATH):
    connection = embeddings.open_database(path)
    with connection:
        connection.executescript(SCHEMA)
    return connection


def save(connection, query, vector, response, helpful):
    with connection:
        cursor = connection.execute(
            "INSERT INTO feedback (query, response, helpful, created_at) VALUES (?, ?, ?, ?)",
            (query, response, int(helpful), datetime.now(timezone.utc).isoformat()),
        )
        connection.execute(
            "INSERT INTO feedback_vectors (rowid, embedding, helpful) VALUES (?, ?, ?)",
            (cursor.lastrowid, vector, int(helpful)),
        )


def search(connection, vector, helpful):
    return connection.execute(
        "SELECT feedback.query, feedback.response "
        "FROM feedback_vectors JOIN feedback ON feedback.id = feedback_vectors.rowid "
        "WHERE feedback_vectors.embedding MATCH ? AND k = ? AND feedback_vectors.helpful = ? "
        "ORDER BY feedback_vectors.distance",
        (vector, LIMIT, int(helpful)),
    ).fetchall()


def similar(connection, vector):
    return search(connection, vector, True), search(connection, vector, False)


def format_group(heading, examples):
    lines = [heading]
    for query, response in examples:
        lines.append(f"Question: {query}\nAnswer: {response}")
    return "\n\n".join(lines)


def format_examples(helpful, not_helpful):
    groups = []
    if helpful:
        groups.append(
            format_group("Past answers that users rated HELPFUL for similar questions:", helpful)
        )
    if not_helpful:
        groups.append(
            format_group("Past answers that users rated NOT HELPFUL for similar questions:", not_helpful)
        )
    return "\n\n".join(groups)
