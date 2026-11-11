import json

NOTES = {
    "baseline": "Mean and 95th percentile while the database worked normally.",
    "problem": "Mean and 95th percentile during the problem period.",
    "trend": "Change of the metric for each second during the problem period.",
    "correlation_with_latency": "From -1 to 1. How closely the metric moves with transaction latency.",
    "problematic": "True when the mean changed by more than random variation can explain.",
    "recent_queries": "SQL statements that ran on the database during the recording.",
}


def build(question, chunks, run_id, features, queries):
    documents = [
        {
            "type": chunk["source_type"],
            "title": chunk["title"],
            "url": chunk["url"],
            "text": chunk["text"],
        }
        for chunk in chunks
    ]
    context = {
        "documents": documents,
        "telemetry": {
            "run_id": run_id,
            "notes": NOTES,
            "metrics": features,
            "recent_queries": queries,
        },
        "question": question,
    }
    return json.dumps(context, indent=2)
