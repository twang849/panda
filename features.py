import json
from pathlib import Path

import numpy as np

RUNS_PATH = Path("data/processed/telemetry_runs.jsonl")
QUERIES_PATH = Path("sources/recent_queries.json")
DEFAULT_RUN = "run_0276628033"
TOP_METRICS = 3
LATENCY = "Combined Avg Latency"
LIMIT = 3
DIGITS = 4


def load_run(run_id=DEFAULT_RUN):
    with RUNS_PATH.open() as file:
        for line in file:
            run = json.loads(line)
            if run["run_id"] == run_id:
                return run
    raise ValueError(f"Run {run_id} is not in {RUNS_PATH}.")


def recent_queries(run_id):
    with QUERIES_PATH.open() as file:
        return json.load(file).get(run_id, [])


def top_metrics(connection, chunk_ids):
    best = {}
    for chunk_id in chunk_ids:
        (vector,) = connection.execute(
            "SELECT embedding FROM chunk_vectors WHERE rowid = ?", (chunk_id,)
        ).fetchone()
        rows = connection.execute(
            "SELECT metrics.name, metrics.description, metric_vectors.distance "
            "FROM metric_vectors JOIN metrics ON metrics.id = metric_vectors.rowid "
            "WHERE embedding MATCH ? AND k = ?",
            (vector, TOP_METRICS),
        ).fetchall()
        for name, description, distance in rows:
            if name not in best or distance < best[name][1]:
                best[name] = (description, distance)
    ranked = sorted(best.items(), key=lambda item: item[1][1])[:TOP_METRICS]
    return [
        {"metric": name, "description": description, "score": 1 - distance}
        for name, (description, distance) in ranked
    ]


def tidy(value):
    return round(float(value), DIGITS)


def summarize(series):
    return {"mean": tidy(series.mean()), "p95": tidy(np.percentile(series, 95))}


def slope(series):
    if len(series) < 2:
        return 0.0
    return tidy(np.polyfit(np.arange(len(series)), series, 1)[0])


def correlation(series, latency):
    if series.std() == 0 or latency.std() == 0:
        return None
    return tidy(np.corrcoef(series, latency)[0, 1])


def is_problematic(baseline, problem):
    shift = abs(problem.mean() - baseline.mean())
    error = np.sqrt(baseline.var() / len(baseline) + problem.var() / len(problem))
    if error == 0:
        return bool(shift > 0)
    return bool(shift > LIMIT * error)


def extract(run, metrics):
    values = np.array(run["values"], dtype=float)
    names = run["metric_names"]
    latency = values[:, names.index(LATENCY)]
    features = []
    for metric in metrics:
        series = values[:, names.index(metric["metric"])]
        baseline = series[run["normal_rows"]]
        problem = series[run["problem_rows"]]
        features.append(
            {
                "metric": metric["metric"],
                "description": metric["description"],
                "problematic": is_problematic(baseline, problem),
                "baseline": summarize(baseline),
                "problem": summarize(problem),
                "trend": slope(problem),
                "correlation_with_latency": correlation(series, latency),
            }
        )
    return features
