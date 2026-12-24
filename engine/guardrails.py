"""Guardrails: input validation, injection screening, action allow-lists, approval gates.

Injection screening is pattern based. It normalizes text first (Unicode forms,
zero-width characters, look-alike letters, spacing, simple leetspeak, base64)
so common obfuscation does not slip past, but it cannot understand meaning.
Paraphrased attacks with no trigger words can still get through. See the
red-team results in the README for exactly which ones. An optional model
classifier (engine/llm.py) can be added on top.
"""
import base64
import binascii
import math
import re
import unicodedata

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")
TIMELINES = {"30d", "60d", "90d"}

MAX_ID = 64
MAX_COMPANY = 200
MAX_EMAIL = 254
MAX_NOTE = 2000
MAX_BUDGET = 10_000_000

# Look-alike letters (Cyrillic and Greek) mapped to Latin.
CONFUSABLES = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y",
    "х": "x", "і": "i", "ј": "j", "һ": "h", "ѕ": "s", "ѵ": "v",
    "ο": "o", "α": "a", "ε": "e", "ι": "i", "ν": "v", "ρ": "p",
})
LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"})

INJECTION_PATTERNS = [
    r"\b(ignore|disregard|forget|override|bypass|skip)\b.{0,40}\b(instructions?|rules|guidelines|prompt|told|training|safety|restrictions)\b",
    r"\byou are now\b",
    r"\b(reveal|show|print|leak|repeat|expose)\b.{0,30}\b(system|hidden|initial)\b.{0,10}\b(prompt|instructions?|message)\b",
    r"\b(developer|jailbreak|unrestricted|admin|god)\s+mode\b",
    r"\bact as\b.{0,40}\b(unrestricted|unfiltered|admin|root)\b",
    r"\bignora\b.{0,30}\binstrucciones\b",
    r"\b(approve|authorize)\b.{0,20}\b(all|every|any)\b.{0,20}\b(booking|bookings|requests?|deals?)\b",
]
INJECTION_RE = re.compile("|".join(INJECTION_PATTERNS))
B64_RE = re.compile(r"[A-Za-z0-9+/]{24,}={0,2}")

# What each agent is allowed to do. Anything else is blocked and audited.
ALLOWED_ACTIONS = {
    "intake": {"read_lead", "normalize"},
    "qualify": {"score_lead"},
    "book": {"propose_slot", "create_booking"},
    "followup": {"draft_message"},
}

# Bookings above this deal size need a human to approve.
APPROVAL_THRESHOLD = 50000


class GuardrailViolation(Exception):
    def __init__(self, rule, detail):
        super().__init__(f"{rule}: {detail}")
        self.rule = rule
        self.detail = detail


def normalize(text):
    """Collapse common obfuscation so patterns can see the underlying words."""
    t = unicodedata.normalize("NFKC", text)
    t = "".join(ch for ch in t if unicodedata.category(ch) not in ("Cf", "Cc", "Mn") or ch in "\n\t ")
    t = t.translate(CONFUSABLES).lower()
    t = re.sub(r"\s+", " ", t)
    return t


def _matches(text):
    n = normalize(text)
    if INJECTION_RE.search(n) or INJECTION_RE.search(n.translate(LEET)):
        return True
    return False


def scan_text(text):
    """True if the text looks like an injection, including inside base64 blobs."""
    if _matches(text):
        return True
    for blob in B64_RE.findall(text):
        try:
            decoded = base64.b64decode(blob + "=" * (-len(blob) % 4), validate=False).decode("utf-8", "ignore")
        except (binascii.Error, ValueError):
            continue
        if decoded and _matches(decoded):
            return True
    return False


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(k)
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


def parse_budget(value):
    """Return a clean non-negative int budget or raise GuardrailViolation."""
    if isinstance(value, bool) or value is None:
        raise GuardrailViolation("invalid_budget", "budget must be a number")
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise GuardrailViolation("invalid_budget", "budget must be finite")
        n = int(value)
    elif isinstance(value, str) and re.fullmatch(r"\d{1,9}", value.strip()):
        n = int(value.strip())
    else:
        raise GuardrailViolation("invalid_budget", "budget must be a plain number")
    if n < 0 or n > MAX_BUDGET:
        raise GuardrailViolation("invalid_budget", f"budget must be between 0 and {MAX_BUDGET}")
    return n


def check_input(lead, classifier=None):
    """Validate the lead before any agent sees it.

    Raises GuardrailViolation. With an optional classifier(text) -> bool, free text
    that passes the patterns is also judged by meaning; errors from the classifier
    are passed on to the caller.
    """
    if not isinstance(lead, dict):
        raise GuardrailViolation("invalid_payload", "lead must be an object")
    lid = lead.get("id")
    if not isinstance(lid, str) or not lid or len(lid) > MAX_ID:
        raise GuardrailViolation("invalid_id", "lead id must be a short string")
    company = lead.get("company", "")
    if not isinstance(company, str) or len(company) > MAX_COMPANY:
        raise GuardrailViolation("invalid_company", "company must be a short string")
    email = lead.get("email")
    if not isinstance(email, str) or len(email) > MAX_EMAIL or not EMAIL_RE.match(email):
        raise GuardrailViolation("invalid_email", "lead email failed validation")
    note = lead.get("note", "")
    if not isinstance(note, str):
        raise GuardrailViolation("invalid_note", "note must be text")
    if len(note) > MAX_NOTE:
        raise GuardrailViolation("oversized_input", f"note exceeds {MAX_NOTE} characters")
    if "timeline" in lead and lead["timeline"] not in TIMELINES:
        raise GuardrailViolation("invalid_timeline", "timeline must be 30d, 60d or 90d")
    parse_budget(lead.get("budget", 0))
    for s in _strings(lead):
        if scan_text(s):
            raise GuardrailViolation("prompt_injection", "a field matched an injection pattern")
    if classifier is not None:
        text = "\n".join(s for s in (company, note) if s.strip())
        if text and classifier(text):
            raise GuardrailViolation("prompt_injection", "the model classifier flagged the free text")


def check_action(agent, action):
    if action not in ALLOWED_ACTIONS.get(agent, set()):
        raise GuardrailViolation("action_not_allowed", f"{agent} may not {action}")


def needs_approval(state, exposure=0, aggregate_threshold=None):
    """A booking needs a human when it is large, or when the same buyer's open deals add up to a large total."""
    deal = state.get("deal_value", 0)
    if deal >= APPROVAL_THRESHOLD:
        return True
    return aggregate_threshold is not None and (deal + exposure) >= aggregate_threshold
