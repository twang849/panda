import re

INSTRUCTIONS = (
    "After each fix that you recommend, add a line that starts with 'Expected impact:'. "
    "On that line, name one metric from the telemetry that the fix should change, and "
    "state the usual change that the documents report for the same fix on similar "
    "databases. If the documents do not state the impact, write that the documents do "
    "not state it. Do not invent numbers."
)
RISKS = [
    (
        "DROP",
        r"\bdrop(?:ping|s)?\s+(?:the\s+|an?\s+|unused\s+)*(?:table|database|schema|index|column|partition)",
        "It removes a table, index or other object permanently.",
    ),
    ("TRUNCATE", r"\btruncat(?:e|es|ing)\s+(?:the\s+|a\s+)?table\b|\bTRUNCATE\b", "It removes every row of a table permanently."),
    ("DELETE", r"\bDELETE\s+FROM\b|\bdelet(?:e|es|ing)\s+(?:the\s+|old\s+|all\s+)*(?:rows|records|data)\b", "It removes rows permanently."),
    (
        "Isolation level change",
        r"\bisolation[\s_-]+level|\btransaction_isolation\b|\bREAD[\s-]+(?:UN)?COMMITTED\b",
        "Transactions can then read data that other transactions are changing.",
    ),
    ("KILL", r"\bKILL\s+(?:QUERY\s+|CONNECTION\s+)?(?:<|\d|\[|the\b)|\bkill(?:ing)?\s+(?:the\s+|a\s+|long-running\s+|blocking\s+)*(?:session|connection|query|thread|transaction)", "It stops a session, and its unfinished work is rolled back."),
    (
        "Weaker durability setting",
        r"\binnodb_flush_log_at_trx_commit\b|\bsync_binlog\b|\binnodb_doublewrite\b",
        "A crash can then lose transactions that were already committed.",
    ),
    ("Forced recovery", r"\binnodb_force_recovery\b", "It can leave data in a damaged state."),
    (
        "Server restart",
        r"\brestart(?:ing)?\s+(?:the\s+)?(?:mysql|mysqld|server|database|instance)",
        "The database is not available during the restart, and open sessions are closed.",
    ),
    ("Global read lock", r"\bFLUSH\s+TABLES\s+WITH\s+READ\s+LOCK\b", "It blocks all writes until the lock is released."),
    ("Binary log removal", r"\bPURGE\s+BINARY\s+LOGS\b|\bRESET\s+(?:MASTER|BINARY\s+LOGS)\b", "It removes logs that replicas and point-in-time recovery need."),
]
PATTERNS = [(name, re.compile(pattern, re.IGNORECASE), reason) for name, pattern, reason in RISKS]


def risks(answer):
    return [(name, reason) for name, pattern, reason in PATTERNS if pattern.search(answer)]


def format_risks(found):
    if not found:
        return ""
    lines = ["High-risk actions in this answer. Make sure that you understand them before you apply them:"]
    lines.extend(f"! {name}: {reason}" for name, reason in found)
    return "\n".join(lines)


def warn(answer):
    return format_risks(risks(answer))
