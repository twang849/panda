# Panda

Panda is a class project that answers database performance questions. It gives an LLM facts about a database, plus related troubleshooting knowledge.

The data used in the original Panda paper is private, so this project uses public data instead.

## What exists today

- `repl.py`: a command-line prompt. It checks each question against the embeddings, adds related documents and telemetry features, sends it to the agent, verifies the answer, then asks if the answer was helpful.
- `agent.py`: the agent, built with the OpenAI Agents SDK.
- `verifier.py`: Answer Verification. A second LLM call labels each answer as accept, reject or neutral against the documents and telemetry. An answer that is not accepted is generated again, up to 3 tries. After 3 failed tries the program shows a failure message with links to the related manual pages. Forum posts are left out of that list.
- `attribution.py`: Source Attribution. After an answer is verified, it lists the retrieved manual pages and forum posts as sources, each with its title, its link and the sentences that the answer copied from it. It adds a mark such as `[s1]` after each answer sentence that is copied word for word from a passage.
- `affordance.py`: the Affordance Mechanism. It tells the agent to add an `Expected impact:` line after each fix, and it prints a warning when an answer has a high-risk action such as `DROP` or `DELETE`.
- `feedback.py`: saves each rated answer, and finds past rated answers to similar questions.
- `features.py`: the Feature Extractor. It picks the telemetry metrics that relate to a question and describes each one with a few numbers. It also reads the recent queries of the run.
- `context.py`: the Context Aggregator. It puts the documents, the telemetry features, the recent queries and the question in one JSON object for the agent.
- `calculator.py`: the calculator. With `--calculator`, the agent can run Python code on all 93 metrics of the run, and the verifier sees the code and its output.
- `compare.py`: answers the example questions with and without the calculator, and has a judge compare the answers.
- `pipeline/`: four scripts that build the data files, including the embeddings.
- `sources/`: the hand-written lists those scripts use.

Pages and posts are split into chunks and embedded. The chat uses the embeddings to check each message, and gives the 3 best-matching chunks to the agent.

## Setup

This project uses [uv](https://docs.astral.sh/uv/).

```
uv sync
```

To use the chat, create a `.env` file with your OpenAI key:

```
OPENAI_API_KEY=your-key
```

You can also set `OPENAI_MODEL` to change the model. Then run:

```
uv run python repl.py
```

The program answers one question, asks for feedback, and then ends.

The telemetry comes from one DBSherlock run. To use a different run, give its ID with `--run`:

```
uv run python repl.py --run run_0041d25bbb
```

Without `--run`, the program uses `run_0276628033`, a `Lock Contention` run. `data/processed/telemetry_answers.json` lists the problem of each run.

## Building the data

The built `data/` folder is stored in git, so you only need these steps to rebuild it. Run them from the project folder:

```
uv run python -m pipeline.telemetry
uv run python -m pipeline.documents
uv run python -m pipeline.tickets
uv run python -m pipeline.embeddings
```

The first three steps don't use OpenAI. The last step **does** use OpenAI and costs about 5 cents. It needs the `.env` file described in Setup, and it must run after the documents and tickets steps.

### Saving the manual pages

The MySQL site refuses script downloads with a 403 error, and `pipeline/documents.py` stops at the first refusal. It doesn't try to get around this. Before running it:

1. Open each link in `sources/document_urls.txt` in a browser.
2. Save each page as HTML into `data/raw/manual/`.
3. Run the script. It lists any pages that are still missing.

### Stack Exchange limits

Stack Exchange allows 300 requests per day without a key, and one run of `pipeline/tickets.py` uses about 50 to 70. The script waits when the API asks it to, and it stops safely if it reaches the daily limit. Each run can return slightly different tickets.

## Data files

All output goes to `data/processed/`.

| File | Contents | Records |
|---|---|---|
| `telemetry_runs.jsonl` | Per-second metrics for each DBSherlock test run | 110 runs |
| `telemetry_answers.json` | The correct problem name for each run | 110 answers |
| `documents.jsonl` | Full pages from the MySQL 8.4 Reference Manual | 32 pages |
| `tickets.jsonl` | Solved MySQL posts from DBA Stack Exchange | About 157 posts |
| `embeddings.db` | SQLite file with text chunks of the pages and posts, and their embeddings | About 780 chunks |

### Telemetry

The data comes from the `dbsherlock_dataset_tpcc_16w.mat` file in the [DBSherlock repository](https://github.com/dongyoungy/dbsherlock-reproducibility). It has 10 problem types with 11 runs each. Each run lasts 131 to 187 seconds and has 93 metrics. The 66 combined-problem runs are not used.

Each record has `run_id`, `duration_seconds`, `metric_names`, `values`, `normal_rows` and `problem_rows`.

- **Row numbers start at 0**, so they can be used directly as positions in `values`.
- **Answers are kept apart.** Problem names are only in `telemetry_answers.json`, so they can't reach the LLM by accident.
- **Run order is hidden.** Timestamps are removed and run IDs are scrambled, because runs of the same problem were recorded back to back.
- **Normal rows:** most runs treat every row outside the problem as normal. `Poor Physical Design` runs use the researchers' own list instead, because those runs have a stretch where the database is almost idle. Those idle rows are in neither list.

Don't give the LLM the raw row lists. Only `Poor Physical Design` runs have rows missing from both lists, so the lists would reveal that answer.

`sources/metric_descriptions.json` has a short description of each metric. These were written from the metric names and general MySQL knowledge, not from an official DBSherlock list.

### Documents

Each record has `document_id`, `source`, `url`, `title` and `text`. Menus and other page furniture are removed. Pages are kept whole here and are split into chunks only in `embeddings.db`.

### Tickets

Each record has `ticket_id`, `url`, `title`, `question`, `accepted_answer`, `question_author`, `answer_author`, `question_license`, `answer_license`, `tags`, `question_score`, `answer_score` and `search_term`.

Posts must be tagged `mysql` and have an accepted answer. The question must score at least 2 and the answer at least 1. The script keeps up to 15 posts per problem type, using the search terms in `sources/ticket_searches.json`.

These automatic searches are loose, so only about a third of the posts look useful for their problem type, based on a review of their titles. `Flush Log/Table` and `Network Congestion` have almost nothing useful.

### Embeddings

`embeddings.db` is a SQLite file. It uses the [sqlite-vec](https://github.com/asg017/sqlite-vec) extension, so load that extension before you read it.

Each page (title and text) and each post (title, question and accepted answer) is split into chunks of at most 500 tokens. A new chunk starts with the last 50 or so tokens of the chunk before it. Each chunk is embedded with OpenAI's `text-embedding-3-large` model (3,072 numbers). `search_term` is not embedded. The telemetry is not embedded, because it is numbers, not text. The name and description of each metric in `sources/metric_descriptions.json` are embedded, so that a search can find the metrics that relate to a piece of text.

The file has six tables:

- `chunks`: one row for each chunk, with `id`, `source_type` (`document` or `ticket`), `source_id` (the `document_id`, or the `ticket_id` as text), `title`, `url`, `chunk_index` (0 for the first chunk of an item) and `text`.
- `chunk_vectors`: the embedding of each chunk. Its `rowid` is the same as `chunks.id`. It uses cosine distance, so search it with `WHERE embedding MATCH ? AND k = 10`.
- `topics`: one row for each manual page, with `id`, `source_id` (the `document_id`), `title`, `url` and `text` (the title and the first 250 tokens of the page).
- `topic_vectors`: the embedding of each topic. Its `rowid` is the same as `topics.id`. It also uses cosine distance.
- `metrics`: one row for each of the 93 telemetry metrics, with `id`, `name` and `description`.
- `metric_vectors`: the embedding of each metric (`name: description`). Its `rowid` is the same as `metrics.id`. It also uses cosine distance.

### Message check

`repl.py` embeds each message and compares it with the stored embeddings before it calls the agent:

1. If the most similar chunk has a score of 0.4 or more, the message is sent as typed.
2. If not, the message is compared with the 32 topics. If the most similar topic has a score of 0.25 or more, the message is sent with a note that names the topic and its URL.
3. If not, nothing is sent, and the chat asks you to revise the message or add more context.

The two limits are `THRESHOLD` and `TOPIC_THRESHOLD` in `repl.py`.

Every rebuild deletes the old file and makes a new one.

### Grounding

After a message passes the check, `repl.py` adds two kinds of evidence to it. This follows section 2.2 of the paper.

**Documents.** The 3 chunks most similar to the message are used. The limit is `TOP_CHUNKS` in `repl.py`.

**Telemetry features.** `features.py` does this in three steps:

1. It compares the stored embedding of each of the 3 chunks with the metric embeddings, and keeps the 3 closest metrics. This needs no OpenAI call.
2. It reads those metrics from one telemetry run. The run is the one given with `--run`. If none is given, it is `run_0276628033`, a `Lock Contention` run, set by `DEFAULT_RUN` in `features.py`.
3. It splits each metric into a normal part (`normal_rows`) and a problem part (`problem_rows`), and computes:
   - `baseline`: the mean and the 95th percentile of the normal part.
   - `problem`: the mean and the 95th percentile of the problem part.
   - `trend`: the slope of a straight line fitted to the problem part, as change for each second.
   - `correlation_with_latency`: from -1 to 1, how closely the metric moves with `Combined Avg Latency` over the full run. It is empty if the metric never changes.
   - `problematic`: true if the mean changed by more than 3 times its standard error. The standard error is the amount the mean can change by chance. The limit is `LIMIT` in `features.py`.

`context.py` then builds one JSON object with three parts: `documents`, `telemetry` and `question`. This object is the message sent to the agent. Past feedback, if there is any, is put in front of it. The chat prints the 3 metrics it used and whether each is problematic.

### Recent queries

DBSherlock did not record SQL text. `sources/recent_queries.json` has a hand-written list of SQL statements for each of the 3 runs in the example questions below. They are not recorded data: they are statements of the TPC-C workload that DBSherlock ran, plus statements that would cause the problem of that run. `features.py` reads the list for the chosen run, and `context.py` puts it in `telemetry` as `recent_queries`. A run that is not in the file gets an empty list. The chat prints how many queries it used.

### Feedback

After each answer, `repl.py` asks `Was this helpful?`. If you answer `y` or `n`, `feedback.py` saves the question, the answer and the rating in `data/feedback.db`. Press Enter to skip, and nothing is saved.

Before each new question goes to the agent, `feedback.py` finds the most similar saved questions: up to 3 with a helpful answer and up to 3 with an answer that was not helpful. Their questions and answers are put in front of the new question, so the agent can copy what worked and avoid what didn't.

`data/feedback.db` is a SQLite file that uses sqlite-vec, like `embeddings.db`. It is a separate file so that a rebuild of the embeddings doesn't delete it. It isn't stored in git. Delete the file to clear all feedback. It has two tables:

- `feedback`: one row for each rated answer, with `id`, `query`, `response`, `helpful` (1 or 0) and `created_at`.
- `feedback_vectors`: the embedding of each question, with the same `helpful` value. Its `rowid` is the same as `feedback.id`.

The question embedding made for the message check is used again here, so feedback adds no OpenAI cost.

### Affordance

This follows section 2.5 of the paper. `affordance.py` does two things:

**Expected impact.** `INSTRUCTIONS` in `affordance.py` is added to the agent's instructions. It tells the agent to write a line that starts with `Expected impact:` after each fix. The line names one telemetry metric that the fix should change, and the usual change that the documents report for that fix. If the documents do not report it, the agent must say so and must not invent numbers.

**High-risk actions.** `RISKS` in `affordance.py` is a fixed list of 10 actions that can lose data or stop the database, for example `DROP`, `DELETE`, `KILL`, a change of isolation level and a server restart. Each has a search pattern and a one-line reason. After an answer is verified, `repl.py` searches the answer for each pattern and prints a `--- Warning ---` section that lists each action found and its reason. This needs no OpenAI call.

### Calculator

The paper notes that LLMs cannot do complicated math, and the Feature Extractor gives the agent only 3 metrics. Start the chat with `--calculator` to give the agent a tool named `run_python`:

```
uv run python repl.py --calculator
```

The tool runs the agent's code in a separate Python process and returns what it prints. The code starts with two pandas DataFrames, `baseline` and `problem`, with one column for each of the 93 metrics and one row for each second, and `metrics`, a dict of metric descriptions. Row numbers are reset, so the code can't tell which rows were left out of both lists. Each call has a limit of 20 seconds and 4,000 characters of output, and an answer can use at most 6 calls. Answer Verification adds each call's code and output to the premise. The chat prints the calls before the answer.

### Comparing with and without the calculator

```
uv run python compare.py
```

This answers the three example questions below with `gpt-5.6-sol`, once without and once with the calculator, using the same documents and telemetry features. Then `gpt-6.1-sol` compares each pair twice with `judge_prompt.md`, once in each order. It also counts the metrics named in each answer and checks the telemetry numbers against the context and the tool output. It stops when the estimated cost reaches `--budget` dollars (default 2). The results are in `results/compare.md` and `results/compare.json`.

## Testing search with the answer key

`sources/rag_answer_key.json` lists posts and pages that were checked by hand and do help with three chosen problems:

| Problem | Runs | Posts | Pages |
|---|---|---|---|
| `Lock Contention` | 11 | 5 | 3 |
| `DB Backup` | 11 | 5 | 2 |
| `Poorly Written Query` | 11 | 4 | 3 |

These 22 items are mixed in with the other 167, which gives a search 189 items to look through. The test is whether it finds the right ones for a run.

When you build the search:

- **Don't search `search_term`.** The chosen posts have it set to `hand-picked`, which gives them away. Search only the title, question and answer.
- **Score on whether a listed item appears in the top results.** Not every other item is off-topic, so a search shouldn't lose points for finding a useful post that isn't on the list.

### Example questions

The paper's example questions name Aurora wait events, which this data doesn't have. These three questions describe the same kind of problem using the DBSherlock metrics, one for each problem in the answer key. Start the program with the run shown, so that the telemetry is from the same kind of problem as the question:

- **`Lock Contention`** (`run_0276628033`, the default)**:** For my MySQL database, I see a lot of sessions waiting for row locks, the lock wait time keeps going up, and parallel updates fail with "Lock wait timeout exceeded; try restarting transaction". What's the issue and how can I fix it?
- **`DB Backup`** (`--run run_0041d25bbb`)**:** For my MySQL database, queries get slow every time I run `mysqldump` to back up the large live production database, and disk reads go up sharply. What's the issue and how can I fix it?
- **`Poorly Written Query`** (`--run run_af03b84baa`)**:** For my MySQL database, a slow SELECT ... WHERE query with joins reads a very large number of rows with "read next row" requests, but few rows are changed. Can I add an index to make it faster? What's the issue and how can I fix it?

## Known limits

- The chat does not choose a telemetry run from the question. It uses the run given with `--run`, or the default run.
- The telemetry uses labeled problem periods. The paper detects these automatically, so Panda gets information here that it wouldn't have in real use.
- Each run lasts about 2 to 3 minutes, not 24 hours.
- DBSherlock has no SQL text, table definitions or wait events.
- The telemetry comes from a 2016 MySQL setup, while the documents describe MySQL 8.4. Some settings and behavior may differ.
- The manual is mainly a reference guide, so it has less step-by-step troubleshooting advice than the paper's documents. It says little about backups slowing a server down.
- Forum posts are public posts, not customer tickets, and they aren't linked to specific runs.
- A few tickets have no license listed for the question, because Stack Exchange didn't return one.

## Sharing the data

This repository contains copied MySQL manual pages and Stack Exchange posts in `data/`, so keep it private. If you share Stack Exchange text, credit the authors and follow the CC BY-SA license.
