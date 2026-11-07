import hashlib
import json
from pathlib import Path

import numpy as np
import requests
import scipy.io as sio

DATASET_URL = (
    "https://raw.githubusercontent.com/dongyoungy/dbsherlock-reproducibility/"
    "master/datasets/dbsherlock_dataset_tpcc_16w.mat"
)
RAW_PATH = Path("data/raw/dbsherlock_dataset_tpcc_16w.mat")
PROCESSED_DIR = Path("data/processed")
RUNS_PATH = PROCESSED_DIR / "telemetry_runs.jsonl"
ANSWERS_PATH = PROCESSED_DIR / "telemetry_answers.json"


def download_dataset():
    if RAW_PATH.exists():
        return
    RAW_PATH.parent.mkdir(parents=True, exist_ok=True)
    response = requests.get(DATASET_URL, timeout=120)
    response.raise_for_status()
    RAW_PATH.write_bytes(response.content)


def make_run_id(problem, index):
    digest = hashlib.sha256(f"{problem}-{index}".encode()).hexdigest()
    return f"run_{digest[:10]}"


def to_zero_based(region):
    return (np.ravel(region).astype(int) - 1).tolist()


def split_rows(row_count, normal_region, problem_region):
    problem_rows = to_zero_based(problem_region)
    listed_normal_rows = to_zero_based(normal_region)
    if listed_normal_rows:
        return listed_normal_rows, problem_rows
    problem_set = set(problem_rows)
    return [row for row in range(row_count) if row not in problem_set], problem_rows


def read_runs(mat):
    problems = [str(cause[0]) for cause in mat["causes"][0]]
    datasets = mat["test_datasets"]
    runs = []
    answers = {}
    for problem_index, problem in enumerate(problems):
        for run_index in range(datasets.shape[1]):
            run = datasets[problem_index, run_index][0, 0]
            names = [str(np.ravel(name)[0]) for name in np.ravel(run.field_names)]
            values = run.data[:, names.index("Epoch") + 1 :]
            normal_rows, problem_rows = split_rows(
                len(values),
                mat["normal_regions"][problem_index, run_index],
                mat["abnormal_regions"][problem_index, run_index],
            )
            run_id = make_run_id(problem, run_index)
            answers[run_id] = problem
            runs.append(
                {
                    "run_id": run_id,
                    "duration_seconds": len(values),
                    "metric_names": names[1:],
                    "values": values.tolist(),
                    "normal_rows": normal_rows,
                    "problem_rows": problem_rows,
                }
            )
    runs.sort(key=lambda run: run["run_id"])
    return runs, dict(sorted(answers.items()))


def main():
    download_dataset()
    mat = sio.loadmat(RAW_PATH, squeeze_me=False, struct_as_record=False)
    runs, answers = read_runs(mat)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    with RUNS_PATH.open("w") as file:
        for run in runs:
            file.write(json.dumps(run, allow_nan=False) + "\n")
    ANSWERS_PATH.write_text(json.dumps(answers, indent=2) + "\n")
    print(f"Wrote {len(runs)} runs to {RUNS_PATH} and answers to {ANSWERS_PATH}.")


if __name__ == "__main__":
    main()
