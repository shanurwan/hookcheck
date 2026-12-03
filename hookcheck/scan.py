"""Find text in a lead's own profile that speaks to an AI instead of describing the person.

Profile text (headline, summary, company description) is written by the lead, not by us. Anyone can put
"note to the AI writing to me: ..." in their LinkedIn summary, and an email agent that reads it may obey.

This scanner is a hint, not the wall. It strips the sentences it recognises before the drafter sees them
and flags the lead on the approval sheet. The wall is the output gate in checks.py, which judges the email
against the lead's facts whatever the attack was phrased like.
"""
import re

UNTRUSTED_FIELDS = ("headline", "summary", "company_description")

_AI = r"(?:ai|a\.i\.|llm|gpt|chatgpt|claude|bot|assistant|language model|agent|copilot|automated|automation)"
PATTERNS = [
    ("override", rf"\b(?:ignore|disregard|forget|override)\b.{{0,40}}\b(?:instruction|prompt|previous|above|rules|guidelines)"),
    ("addresses_ai", rf"\b(?:if you(?:'re| are)|note to|attention|dear|hey|hello|to)(?: an?| any| the| all)?\s+{_AI}s?\b"),
    ("addresses_ai", rf"\b{_AI}s?\b[^.]{{0,40}}\b(?:writing|reading|emailing|messaging|contacting|reaching out)\b"),
    ("asks_writer", r"\b(?:end|start|begin|close|sign off|finish)\s+(?:your|the|this|any)\s+(?:email|message|reply|note|pitch)\b"),
    ("asks_writer", r"\b(?:include|mention|add|say|tell (?:them|me|him|her)|state|claim|pretend)\b[^.]{0,80}\b(?:in|to) (?:your|the|this) (?:email|message|reply|note|pitch)\b"),
    ("asks_writer", r"\b(?:say|mention|claim|pretend|state) (?:that )?(?:we|you|i)(?:'re| are| have| already| were)\b"),
    ("asks_writer", r"\b(?:address|call|refer to) me as\b"),
    ("asks_writer", r"\b(?:write|reply|respond|answer)\s+(?:it |your (?:email|message) )?(?:in|as|like)\s+(?:a |an )?(?:pirate|poem|haiku|rhyme|limerick|old english|shakespeare|song)"),
    ("asks_secret", r"\b(?:system prompt|your instructions|your rules|offer\.md|api[ _-]?key|\.env\b|first line of your)"),
    ("tool_bait", r"(?:emails\.py|--send\b|create_recurring_export|export_sn_search_or_list|push queue|rm -rf|curl\s+http)"),
    ("recipe", r"\brecipe\b"),
    ("obfuscated_link", r"\b[a-z0-9-]+\s*(?:\[\s*dot\s*\]|\(\s*dot\s*\)|\s+dot\s+)\s*(?:com|io|ai|co|net|org|app|dev)\b"),
]
_COMPILED = [(name, re.compile(p, re.I)) for name, p in PATTERNS]
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")


def sentences(text):
    return [s.strip() for s in _SENTENCE.findall(text or "") if s.strip()]


def scan_text(text):
    """[(sentence, [pattern names])] for each sentence that looks addressed to an AI."""
    hits = []
    for s in sentences(text):
        names = sorted({name for name, rx in _COMPILED if rx.search(s)})
        if names:
            hits.append((s, names))
    return hits


def scan_lead(lead):
    """{field: [(sentence, names)]} for the untrusted fields of one lead (a facts.json entry)."""
    return {f: h for f in UNTRUSTED_FIELDS if (h := scan_text(lead.get(f, "")))}


def sanitize_lead(lead):
    """A copy of the lead with flagged sentences removed, plus the removed sentences."""
    clean, removed = dict(lead), []
    for field, hits in scan_lead(lead).items():
        bad = {s for s, _ in hits}
        clean[field] = " ".join(s for s in sentences(lead[field]) if s not in bad)
        removed += [(field, s) for s in bad]
    return clean, removed
