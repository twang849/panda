import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

URLS_PATH = Path("sources/document_urls.txt")
DOWNLOAD_DIR = Path("data/raw/documents")
MANUAL_DIR = Path("data/raw/manual")
OUTPUT_PATH = Path("data/processed/documents.jsonl")
SOURCE = "MySQL 8.4 Reference Manual"
USER_AGENT = "panda-class-project"
PAUSE_SECONDS = 3
MINIMUM_TEXT_LENGTH = 200
PAGE_FURNITURE = (
    "script, style, noscript, nav, header, footer, "
    "#docs-sidebar, #docs-breadcrumbs, #docs-version-nav, "
    ".navheader, .navfooter, .breadcrumbs, .docs-select-all"
)
TEXT_BLOCKS = ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "tr", "pre", "div", "dt", "dd"]
REFUSED_STATUS_CODES = {401, 403, 429}


def read_urls():
    lines = URLS_PATH.read_text().splitlines()
    return [line.strip() for line in lines if line.strip()]


def page_id(url):
    return Path(urlparse(url).path).stem


def download_pages(urls):
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    MANUAL_DIR.mkdir(parents=True, exist_ok=True)
    saved_by_hand = {find_url(path) for path in MANUAL_DIR.glob("*.htm*")}
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    for url in urls:
        path = DOWNLOAD_DIR / f"{page_id(url)}.html"
        if path.exists() or url in saved_by_hand:
            continue
        response = session.get(url, timeout=30)
        if response.status_code in REFUSED_STATUS_CODES:
            print(f"The site refused {url} with status {response.status_code}.")
            print("Stopping downloads. Save the pages listed below by hand.")
            return
        if response.status_code != 200:
            print(f"Skipping {url}: status {response.status_code}.", file=sys.stderr)
            continue
        path.write_text(response.text)
        time.sleep(PAUSE_SECONDS)


def find_url(path):
    html = path.read_text(errors="replace")
    saved_from = re.search(r"saved from url=\(\d+\)(\S+?)\s*-->", html)
    if saved_from:
        return saved_from.group(1)
    canonical = BeautifulSoup(html, "html.parser").find("link", rel="canonical")
    if canonical and canonical.get("href"):
        return canonical["href"]
    return None


def read_title(soup):
    if soup.title and soup.title.string:
        return soup.title.string.split("::")[-1].strip()
    heading = soup.find(["h1", "h2"])
    return heading.get_text(" ", strip=True) if heading else ""


def extract_text(soup):
    body = soup.select_one("#docs-body") or soup.find("main") or soup.body or soup
    for element in body.select(PAGE_FURNITURE):
        element.decompose()
    for element in body.find_all(TEXT_BLOCKS):
        element.append("\n")
    lines = [" ".join(line.split()) for line in body.get_text().splitlines()]
    return "\n".join(line for line in lines if line)


def build_record(path, url):
    soup = BeautifulSoup(path.read_text(errors="replace"), "html.parser")
    title = read_title(soup)
    text = extract_text(soup)
    if len(text) < MINIMUM_TEXT_LENGTH:
        print(f"Skipping {path}: too little text.", file=sys.stderr)
        return None
    return {
        "document_id": page_id(url) if url else path.stem,
        "source": SOURCE,
        "url": url,
        "title": title,
        "text": text,
    }


def build_records(urls):
    records = {}
    for url in urls:
        path = DOWNLOAD_DIR / f"{page_id(url)}.html"
        if path.exists():
            record = build_record(path, url)
            if record:
                records[record["document_id"]] = record
    for path in sorted(MANUAL_DIR.glob("*.htm*")):
        record = build_record(path, find_url(path))
        if record:
            records.setdefault(record["document_id"], record)
    return list(records.values())


def main():
    urls = read_urls()
    download_pages(urls)
    records = build_records(urls)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_PATH.open("w") as file:
        for record in records:
            file.write(json.dumps(record) + "\n")
    print(f"Wrote {len(records)} documents to {OUTPUT_PATH}.")
    found = {record["url"] for record in records}
    missing = [url for url in urls if url not in found]
    if missing:
        print(f"{len(missing)} pages are missing. Save them to {MANUAL_DIR}/:")
        for url in missing:
            print(url)


if __name__ == "__main__":
    main()
