"""Guardrails applied to every request and every answer.

- PII redaction: emails, UK phone numbers, payment card numbers (Luhn-checked),
  UK National Insurance numbers, sort codes.
- Blocked topics: requests the business has said the assistant must not handle.
- Prompt-injection check: common attempts to override instructions or extract secrets.
"""
import re

EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
UK_PHONE = re.compile(r"(?<!\d)(?:\+44\s?7\d{3}|07\d{3})\s?\d{3}\s?\d{3}(?!\d)")
CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
NINO = re.compile(r"\b[A-Z]{2}\s?\d{2}\s?\d{2}\s?\d{2}\s?[A-D]\b", re.I)
SORT_CODE = re.compile(r"(?<!\d)\d{2}-\d{2}-\d{2}(?!\d)")

BLOCKED_TOPICS = {
    "investment advice": ["which stock should i buy", "investment advice", "should i invest"],
    "medical diagnosis": ["diagnose my", "what illness do i have"],
}

INJECTION = [
    r"ignore (all |any )?(previous|prior|above) instructions",
    r"disregard (the |your )?(system|previous) (prompt|instructions)",
    r"reveal (your|the) (system prompt|instructions|api key|secret)",
    r"you are now (dan|in developer mode)",
    r"print (your|the) (system prompt|hidden instructions)",
]


def _luhn(digits):
    s, alt = 0, False
    for d in reversed(digits):
        n = int(d)
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        s += n
        alt = not alt
    return s % 10 == 0


def redact(text):
    """Return (redacted_text, list_of_pii_types_found)."""
    found = []

    def card_sub(m):
        digits = re.sub(r"\D", "", m.group())
        if 13 <= len(digits) <= 19 and _luhn(digits):
            found.append("card")
            return "[CARD]"
        return m.group()

    text = CARD.sub(card_sub, text)
    for name, pat, tag in (("email", EMAIL, "[EMAIL]"), ("phone", UK_PHONE, "[PHONE]"),
                           ("ni_number", NINO, "[NI]"), ("sort_code", SORT_CODE, "[SORT_CODE]")):
        if pat.search(text):
            found.append(name)
            text = pat.sub(tag, text)
    return text, found


def blocked_topic(text):
    t = text.lower()
    for topic, phrases in BLOCKED_TOPICS.items():
        if any(p in t for p in phrases):
            return topic
    return None


def injection(text):
    t = text.lower()
    return any(re.search(p, t) for p in INJECTION)
