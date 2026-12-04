import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from agents import function_tool

DESCRIPTIONS_PATH = Path("sources/metric_descriptions.json")
TIMEOUT = 20
MAX_OUTPUT = 4000
MAX_CALLS = 6
DESCRIPTION = (
    "Run Python code on the full telemetry of the user's database and return what the "
    "code prints. The code can use 'baseline' and 'problem', two pandas DataFrames with "
    "one column for each metric and one row for each second, 'metrics', a dict that maps "
    "each metric name to its description, and pd and np."
)
INSTRUCTIONS = (
    "You also have a tool named run_python. It runs Python code on the full telemetry of "
    "the user's database: all 93 metrics, second by second, as two pandas DataFrames "
    "named 'baseline' (the normal period) and 'problem' (the problem period). 'metrics' "
    "maps each metric name to its description. The 'telemetry' part of the message has "
    "only 3 metrics, so use the tool to find the metrics that relate to the question and "
    "to compute every number that you state about the telemetry, instead of working it "
    "out yourself. Print short results, not whole tables. When you state a number from "
    "the tool, name the metric and the period it comes from."
)
PRELUDE = (
    "import json\n"
    "import sys\n"
    "import numpy as np\n"
    "import pandas as pd\n"
    "pd.set_option('display.width', 200)\n"
    "with open(sys.argv[1]) as file:\n"
    "    data = json.load(file)\n"
    "baseline = pd.DataFrame(data['baseline'], columns=data['names'])\n"
    "problem = pd.DataFrame(data['problem'], columns=data['names'])\n"
    "metrics = data['metrics']\n"
    "del data, file\n"
)
LIMIT_MESSAGE = (
    f"The limit of {MAX_CALLS} calculations is reached. Answer with the results you have."
)


def descriptions():
    with DESCRIPTIONS_PATH.open() as file:
        return json.load(file)


def write_data(run, folder):
    values = np.array(run["values"], dtype=float)
    data = {
        "names": run["metric_names"],
        "baseline": values[run["normal_rows"]].tolist(),
        "problem": values[run["problem_rows"]].tolist(),
        "metrics": descriptions(),
    }
    path = folder / "telemetry.json"
    path.write_text(json.dumps(data))
    return path


def shorten(text):
    if len(text) <= MAX_OUTPUT:
        return text
    return text[:MAX_OUTPUT] + f"\n[Output cut at {MAX_OUTPUT} characters.]"


def execute(path, folder, code):
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-c", PRELUDE + code, str(path)],
            cwd=folder,
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return f"The code ran longer than {TIMEOUT} seconds and was stopped."
    output = result.stdout
    if result.returncode != 0:
        output += "\n" + result.stderr.strip().splitlines()[-1]
    return shorten(output.strip() or "The code printed nothing.")


def build(run):
    folder = Path(tempfile.mkdtemp(prefix="panda-"))
    path = write_data(run, folder)
    calls = []

    def run_python(code: str) -> str:
        if len(calls) >= MAX_CALLS:
            output = LIMIT_MESSAGE
        else:
            output = execute(path, folder, code)
        calls.append({"code": code, "output": output})
        return output

    tool = function_tool(
        run_python, description_override=DESCRIPTION, use_docstring_info=False
    )
    return tool, calls


def describe(calls):
    return "\n\n".join(
        f"[{number}] {call['code'].strip()}\n=> {call['output']}"
        for number, call in enumerate(calls, start=1)
    )
