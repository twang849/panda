# Panda

Panda is a class project that answers database performance questions. It gives an LLM facts about a database, plus related troubleshooting knowledge.

The data used in the original Panda paper is private, so this project uses public data instead.

## What exists today

- `repl.py`: a command-line chat with an OpenAI model. It isn't connected to the data yet.
- `pipeline/`: three scripts that build the data files.
- `sources/`: the hand-written lists those scripts use.

There is no search, embedding, document splitting or prompt code yet.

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

In the chat, `/reset` starts a new conversation and `/exit` quits.

## Building the data

The built `data/` folder is stored in git, so you only need these steps to rebuild it. Run them from the project folder:

```
uv run python -m pipeline.telemetry
uv run python -m pipeline.documents
uv run python -m pipeline.tickets
```

None of these steps use OpenAI, so they have no OpenAI cost.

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

Each record has `document_id`, `source`, `url`, `title` and `text`. Menus and other page furniture are removed. Pages are not split into smaller pieces.

### Tickets

Each record has `ticket_id`, `url`, `title`, `question`, `accepted_answer`, `question_author`, `answer_author`, `question_license`, `answer_license`, `tags`, `question_score`, `answer_score` and `search_term`.

Posts must be tagged `mysql` and have an accepted answer. The question must score at least 2 and the answer at least 1. The script keeps up to 15 posts per problem type, using the search terms in `sources/ticket_searches.json`.

These automatic searches are loose, so only about a third of the posts look useful for their problem type, based on a review of their titles. `Flush Log/Table` and `Network Congestion` have almost nothing useful.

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

## Known limits

- The telemetry uses labeled problem periods. The paper detects these automatically, so Panda gets information here that it wouldn't have in real use.
- Each run lasts about 2 to 3 minutes, not 24 hours.
- DBSherlock has no SQL text, table definitions or wait events.
- The telemetry comes from a 2016 MySQL setup, while the documents describe MySQL 8.4. Some settings and behavior may differ.
- The manual is mainly a reference guide, so it has less step-by-step troubleshooting advice than the paper's documents. It says little about backups slowing a server down.
- The `mysqldump` page is very long, so its useful parts may be hard to find until pages are split.
- Forum posts are public posts, not customer tickets, and they aren't linked to specific runs.
- A few tickets have no license listed for the question, because Stack Exchange didn't return one.

## Sharing the data

This repository contains copied MySQL manual pages and Stack Exchange posts in `data/`, so keep it private. If you share Stack Exchange text, credit the authors and follow the CC BY-SA license.
