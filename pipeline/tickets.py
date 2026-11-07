import html
import json
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

SEARCHES_PATH = Path("sources/ticket_searches.json")
ANSWER_KEY_PATH = Path("sources/rag_answer_key.json")
HAND_PICKED = "hand-picked"
OUTPUT_PATH = Path("data/processed/tickets.jsonl")
API_URL = "https://api.stackexchange.com/2.3"
SITE = "dba"
REQUIRED_TAG = "mysql"
MINIMUM_QUESTION_SCORE = 2
MINIMUM_ANSWER_SCORE = 1
TICKETS_PER_PROBLEM = 15
PAGE_SIZE = 100
PAUSE_SECONDS = 1
THROTTLE_ERROR_ID = 502


class LimitReached(Exception):
    pass


class StackExchange:
    def __init__(self):
        self.session = requests.Session()
        self.quota_remaining = None

    def get(self, path, params):
        if self.quota_remaining == 0:
            raise LimitReached("The daily request limit is used up.")
        response = self.session.get(
            f"{API_URL}/{path}",
            params={"site": SITE, "filter": "withbody", **params},
            timeout=30,
        )
        payload = response.json()
        if payload.get("error_id") == THROTTLE_ERROR_ID or response.status_code == 429:
            raise LimitReached(payload.get("error_message", "Too many requests."))
        response.raise_for_status()
        self.quota_remaining = payload.get("quota_remaining")
        time.sleep(payload.get("backoff", 0) + PAUSE_SECONDS)
        return payload["items"]

    def search(self, term):
        return self.get(
            "search/advanced",
            {
                "q": term,
                "tagged": REQUIRED_TAG,
                "accepted": "True",
                "sort": "votes",
                "order": "desc",
                "pagesize": PAGE_SIZE,
            },
        )

    def answers(self, answer_ids):
        found = {}
        for start in range(0, len(answer_ids), PAGE_SIZE):
            batch = answer_ids[start : start + PAGE_SIZE]
            joined = ";".join(str(answer_id) for answer_id in batch)
            for answer in self.get(f"answers/{joined}", {"pagesize": PAGE_SIZE}):
                found[answer["answer_id"]] = answer
        return found


def passes_question_checks(question):
    return (
        REQUIRED_TAG in question["tags"]
        and "accepted_answer_id" in question
        and question["score"] >= MINIMUM_QUESTION_SCORE
    )


def collect_candidates(api, searches):
    candidates = {problem: {} for problem in searches}
    try:
        for problem, terms in searches.items():
            for term in terms:
                for question in api.search(term):
                    if passes_question_checks(question):
                        candidates[problem].setdefault(
                            question["question_id"], (question, term)
                        )
    except LimitReached as error:
        print(f"Stopped searching early: {error}")
    return candidates


def fetch_answers(api, candidates):
    answer_ids = sorted(
        {
            question["accepted_answer_id"]
            for found in candidates.values()
            for question, _ in found.values()
        }
    )
    try:
        return api.answers(answer_ids)
    except LimitReached as error:
        print(f"Stopped fetching answers early: {error}")
        return {}


def choose_tickets(candidates, answers):
    chosen = {}
    for problem in sorted(candidates, key=lambda name: len(candidates[name])):
        usable = []
        for question, term in candidates[problem].values():
            answer = answers.get(question["accepted_answer_id"])
            if (
                answer
                and answer["score"] >= MINIMUM_ANSWER_SCORE
                and question["question_id"] not in chosen
            ):
                usable.append((question, answer, term))
        usable.sort(key=lambda item: (-item[0]["score"], item[0]["question_id"]))
        for question, answer, term in usable[:TICKETS_PER_PROBLEM]:
            chosen[question["question_id"]] = (question, answer, term)
        print(f"{problem}: {min(len(usable), TICKETS_PER_PROBLEM)} tickets")
    return chosen


def add_answer_key_tickets(api, chosen):
    answer_key = json.loads(ANSWER_KEY_PATH.read_text())
    ticket_ids = sorted(
        ticket_id for entry in answer_key.values() for ticket_id in entry["tickets"]
    )
    joined = ";".join(str(ticket_id) for ticket_id in ticket_ids)
    try:
        questions = api.get(f"questions/{joined}", {"pagesize": PAGE_SIZE})
        answers = api.answers(
            sorted(question["accepted_answer_id"] for question in questions)
        )
    except LimitReached as error:
        print(f"Could not add the hand-picked tickets: {error}")
        return
    for question in questions:
        answer = answers[question["accepted_answer_id"]]
        chosen[question["question_id"]] = (question, answer, HAND_PICKED)
    print(f"Added {len(questions)} of {len(ticket_ids)} hand-picked tickets.")


def to_text(body):
    return BeautifulSoup(body, "html.parser").get_text().strip()


def author_name(post):
    return html.unescape(post.get("owner", {}).get("display_name", "unknown"))


def build_record(question, answer, term):
    return {
        "ticket_id": question["question_id"],
        "url": question["link"],
        "title": html.unescape(question["title"]),
        "question": to_text(question["body"]),
        "accepted_answer": to_text(answer["body"]),
        "question_author": author_name(question),
        "answer_author": author_name(answer),
        "question_license": question.get("content_license"),
        "answer_license": answer.get("content_license"),
        "tags": question["tags"],
        "question_score": question["score"],
        "answer_score": answer["score"],
        "search_term": term,
    }


def main():
    searches = json.loads(SEARCHES_PATH.read_text())
    api = StackExchange()
    candidates = collect_candidates(api, searches)
    answers = fetch_answers(api, candidates)
    chosen = choose_tickets(candidates, answers)
    add_answer_key_tickets(api, chosen)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_PATH.open("w") as file:
        for question_id in sorted(chosen):
            file.write(json.dumps(build_record(*chosen[question_id])) + "\n")
    print(f"Wrote {len(chosen)} tickets to {OUTPUT_PATH}.")
    print(f"Requests left today: {api.quota_remaining}")


if __name__ == "__main__":
    main()
