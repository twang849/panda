import argparse
import json
import re
import sys
from pathlib import Path

from agents import Agent
from openai import OpenAI

import agent
import calculator
import context
import features
import repl
import verifier
from pipeline import embeddings

PANDA_MODEL = "gpt-5.6-sol"
JUDGE_MODEL = "gpt-6.1-sol"
BUDGET = 2.0
JUDGE_PATH = Path("judge_prompt.md")
RESULTS = Path("results")
CRITERIA = ("Trust", "Understandability", "Usefulness")
QUESTIONS = [
    {
        "problem": "Lock Contention",
        "run": "run_0276628033",
        "question": (
            "For my MySQL database, I see a lot of sessions waiting for row locks, the lock "
            "wait time keeps going up, and parallel updates fail with \"Lock wait timeout "
            "exceeded; try restarting transaction\". What's the issue and how can I fix it?"
        ),
        "key_metrics": ["dbmsCurrentLockWaits", "dbmsLockWaitTime", "dbmsLockWaits"],
    },
    {
        "problem": "DB Backup",
        "run": "run_0041d25bbb",
        "question": (
            "For my MySQL database, queries get slow every time I run `mysqldump` to back up "
            "the large live production database, and disk reads go up sharply. What's the "
            "issue and how can I fix it?"
        ),
        "key_metrics": [
            "osNumberOfSectorReads",
            "osNumberOfReadsIssued",
            "dbmsPhysicalReadsMB",
            "dbmsNumberOfDataReads",
            "osDiskUtilization",
        ],
    },
    {
        "problem": "Poorly Written Query",
        "run": "run_af03b84baa",
        "question": (
            "For my MySQL database, a slow SELECT ... WHERE query with joins reads a very "
            "large number of rows with \"read next row\" requests, but few rows are changed. "
            "Can I add an index to make it faster? What's the issue and how can I fix it?"
        ),
        "key_metrics": ["dbmsNumberOfNextRowReadRequests", "dbmsChangedRows"],
    },
]
NUMBER = re.compile(r"-?\d+(?:,\d{3})*(?:\.\d+)?")


def parse_arguments():
    parser = argparse.ArgumentParser(
        description="Compare Panda with and without the calculator on the example questions."
    )
    parser.add_argument("--budget", type=float, default=BUDGET, help="most dollars to spend")
    parser.add_argument("--questions", type=int, default=len(QUESTIONS), help="how many questions to use")
    return parser.parse_args()


def prepare(client, connection, item):
    run = features.load_run(item["run"])
    vector = repl.embed_query(client, item["question"])
    chunks = repl.top_chunks(connection, vector)
    metrics = features.top_metrics(connection, [chunk["id"] for chunk in chunks])
    extracted = features.extract(run, metrics)
    queries = features.recent_queries(run["run_id"])
    premise = context.build(item["question"], chunks, run["run_id"], extracted, queries)
    return run, premise


def entries_since(start):
    return agent.USAGE[start:]


def answer(run, premise, use_calculator):
    calls = None
    tools = ()
    if use_calculator:
        tool, calls = calculator.build(run)
        tools = (tool,)
    panda = agent.build(tools)
    checker = verifier.build()
    start = len(agent.USAGE)
    text = verifier.answer_verified(panda, checker, premise, premise, calls)
    used = entries_since(start)
    return {
        "answer": text,
        "accepted": text is not None,
        "tries": sum(1 for entry in used if entry["agent"] == "Verifier"),
        "calls": list(calls or []),
        "requests": sum(entry["requests"] for entry in used),
        "input_tokens": sum(entry["input_tokens"] for entry in used),
        "output_tokens": sum(entry["output_tokens"] for entry in used),
        "cost": sum(entry["cost"] for entry in used),
    }


def metric_names():
    return list(calculator.descriptions())


def mentioned(text, names):
    return [name for name in names if re.search(rf"\b{re.escape(name)}\b", text or "")]


def numbers(text):
    return [float(match.replace(",", "")) for match in NUMBER.findall(text or "")]


def decimals(token):
    return len(token.split(".")[1]) if "." in token else 0


def traceable(token, evidence):
    value = float(token.replace(",", ""))
    places = decimals(token)
    for item in evidence:
        if round(item, places) == value:
            return True
        if value != 0 and abs(item - value) / abs(value) < 0.005:
            return True
    return False


def check_numbers(text, names, evidence_text):
    evidence = numbers(evidence_text)
    stated = 0
    found = 0
    for line in (text or "").splitlines():
        if not mentioned(line, names):
            continue
        cleaned = line
        for name in names:
            cleaned = cleaned.replace(name, " ")
        for token in NUMBER.findall(cleaned):
            stated += 1
            found += traceable(token, evidence)
    return {"stated": stated, "traceable": found}


def judge_agent():
    return Agent(name="Judge", instructions=JUDGE_PATH.read_text(), model=JUDGE_MODEL)


def parse_verdict(text):
    verdict = {}
    for criterion in CRITERIA:
        match = re.search(rf"{criterion}\s*:\s*\**\s*([AB])\b", text or "")
        verdict[criterion] = match.group(1) if match else None
    return verdict


def ask_judge(judge, question, first, second):
    message = f"Question:\n{question}\n\nAnswer A:\n{first}\n\nAnswer B:\n{second}"
    reply = agent.send(judge, message)
    return reply, parse_verdict(reply)


def score(item, without, with_tool, judge):
    wins = {criterion: 0 for criterion in CRITERIA}
    replies = []
    for order in ("calculator_first", "calculator_second"):
        if order == "calculator_first":
            reply, verdict = ask_judge(judge, item["question"], with_tool, without)
            winner = "A"
        else:
            reply, verdict = ask_judge(judge, item["question"], without, with_tool)
            winner = "B"
        replies.append({"order": order, "reply": reply})
        for criterion in CRITERIA:
            wins[criterion] += verdict[criterion] == winner
    return wins, replies


def save(results):
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "compare.json").write_text(json.dumps(results, indent=2))
    (RESULTS / "compare.md").write_text(report(results))


def report(results):
    lines = [
        "# Panda with and without the calculator",
        "",
        f"Panda model: {results['panda_model']}. Judge model: {results['judge_model']}. "
        f"Spent: ${results['spent']:.4f} of ${results['budget']:.2f} (estimated from token counts).",
        "",
        "The judge compared the two answers twice, once in each order. Each cell counts the "
        "times the calculator answer won, out of 2.",
        "",
        "| Problem | Trust | Understandability | Usefulness | Key metrics named (off / on) | Telemetry numbers traceable (off / on) | Calculations | Cost (off / on) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in results["questions"]:
        off, on = row["without"], row["with"]
        wins = row.get("wins") or {}
        cells = [wins.get(criterion, "-") for criterion in CRITERIA]
        lines.append(
            f"| {row['problem']} | {cells[0]} | {cells[1]} | {cells[2]} | "
            f"{len(off['key_metrics'])}/{len(row['key_metrics'])} / {len(on['key_metrics'])}/{len(row['key_metrics'])} | "
            f"{off['numbers']['traceable']}/{off['numbers']['stated']} / {on['numbers']['traceable']}/{on['numbers']['stated']} | "
            f"{len(on['calls'])} | ${off['cost']:.3f} / ${on['cost']:.3f} |"
        )
    for row in results["questions"]:
        lines += ["", f"## {row['problem']}", "", row["question"]]
        for label, key in (("Without the calculator", "without"), ("With the calculator", "with")):
            side = row[key]
            lines += [
                "",
                f"### {label}",
                "",
                f"Verifier tries: {side['tries']}. Accepted: {side['accepted']}. "
                f"Metrics named: {', '.join(side['metrics']) or 'none'}.",
            ]
            if side["calls"]:
                lines += ["", "Calculations:", "", "```", calculator.describe(side["calls"]), "```"]
            lines += ["", side["answer"] or "(No accepted answer.)"]
    return "\n".join(lines) + "\n"


def main():
    arguments = parse_arguments()
    agent.MODEL = PANDA_MODEL
    agent.BUDGET = arguments.budget
    client = OpenAI()
    connection = embeddings.open_database(embeddings.DATABASE_PATH)
    names = metric_names()
    results = {
        "panda_model": PANDA_MODEL,
        "judge_model": JUDGE_MODEL,
        "budget": arguments.budget,
        "spent": 0.0,
        "questions": [],
    }
    rows = []
    try:
        for item in QUESTIONS[: arguments.questions]:
            print(f"== {item['problem']} ({item['run']})")
            run, premise = prepare(client, connection, item)
            row = {key: item[key] for key in ("problem", "run", "question", "key_metrics")}
            for key, use_calculator in (("without", False), ("with", True)):
                print(f"-- Calculator {'on' if use_calculator else 'off'}")
                side = answer(run, premise, use_calculator)
                evidence = premise + json.dumps(side["calls"])
                side["metrics"] = mentioned(side["answer"], names)
                side["key_metrics"] = mentioned(side["answer"], item["key_metrics"])
                side["numbers"] = check_numbers(side["answer"], names, evidence)
                row[key] = side
                print(f"   cost ${side['cost']:.4f}, total ${agent.spent():.4f}")
            rows.append(row)
            results["questions"] = rows
            results["spent"] = agent.spent()
            save(results)
        judge = judge_agent()
        for row in rows:
            if row["without"]["answer"] and row["with"]["answer"]:
                print(f"== Judging {row['problem']}")
                row["wins"], row["judge_replies"] = score(row, row["without"]["answer"], row["with"]["answer"], judge)
                results["spent"] = agent.spent()
                save(results)
    except agent.BudgetError as error:
        print(error, file=sys.stderr)
    results["spent"] = agent.spent()
    results["usage"] = agent.USAGE
    save(results)
    print(f"Spent ${agent.spent():.4f}. Results are in {RESULTS}/compare.md")


if __name__ == "__main__":
    main()
