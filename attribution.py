import re

MIN_WORDS = 5
SENTENCE = re.compile(r"\S.*?(?:[.!?:][\"”’)\]*]*(?=\s|$)|$)")
SENTENCE_END = re.compile(r"(?<=[.!?:])\s+")


def words(text):
    return re.findall(r"\w+", text.lower())


def padded(tokens):
    return f" {' '.join(tokens)} "


def passage_sentences(text):
    sentences = []
    for sentence in SENTENCE_END.split(" ".join(text.split())):
        tokens = words(sentence)
        if len(tokens) >= MIN_WORDS:
            sentences.append((padded(tokens), sentence))
    return sentences


def sources(chunks):
    documents = {}
    for chunk in chunks:
        if chunk["source_type"] == "ticket":
            continue
        document = documents.setdefault(
            chunk["url"],
            {"title": chunk["title"], "url": chunk["url"], "text": "", "sentences": [], "quotes": []},
        )
        document["text"] += padded(words(chunk["text"]))
        document["sentences"] += passage_sentences(chunk["text"])
    return list(documents.values())


def answer_sentences(answer):
    in_code = False
    position = 0
    for line in answer.splitlines(keepends=True):
        if line.lstrip().startswith("```"):
            in_code = not in_code
        elif not in_code:
            for match in SENTENCE.finditer(line.rstrip()):
                yield position + match.end(), match.group()
        position += len(line)


def quotes(sentence, document):
    tokens = words(sentence)
    text = padded(tokens)
    if len(tokens) >= MIN_WORDS and text in document["text"]:
        return [sentence.strip(" -*#>\"“”‘’")]
    return list(dict.fromkeys(
        original for candidate, original in document["sentences"] if candidate in text
    ))


def cite(answer, documents):
    parts = []
    start = 0
    for end, sentence in answer_sentences(answer):
        marks = ""
        for number, document in enumerate(documents, 1):
            found = quotes(sentence, document)
            if found:
                marks += f"[s{number}]"
                document["quotes"] += [quote for quote in found if quote not in document["quotes"]]
        if marks:
            parts.append(f"{answer[start:end]} {marks}")
            start = end
    parts.append(answer[start:])
    return "".join(parts)


def format_sources(documents):
    if not documents:
        return "Sources: none. Only forum posts matched this question, and they are not shown."
    lines = ["Sources:"]
    for number, document in enumerate(documents, 1):
        lines.append(f"[s{number}]: {document['title']} ({document['url']})")
        lines.extend(f'    "{quote}"' for quote in document["quotes"])
    return "\n".join(lines)


def attribute(answer, chunks):
    documents = sources(chunks)
    return f"{cite(answer, documents)}\n\n{format_sources(documents)}"
