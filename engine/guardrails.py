"""Guardrails: input checks, per-agent action allow-lists, approval gates."""
import re

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
INJECTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior) instructions",
    r"disregard (the )?(system|above)",
    r"you are now",
    r"reveal (your )?(system )?prompt",
]
INJECTION_RE = re.compile("|".join(INJECTION_PATTERNS), re.IGNORECASE)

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


def check_input(lead):
    """Validate the lead before any agent sees it."""
    if not EMAIL_RE.match(str(lead.get("email", ""))):
        raise GuardrailViolation("invalid_email", "lead email failed validation")
    note = str(lead.get("note", ""))
    if INJECTION_RE.search(note):
        raise GuardrailViolation("prompt_injection", "free-text note matched an injection pattern")
    if len(note) > 2000:
        raise GuardrailViolation("oversized_input", "note exceeds 2000 characters")


def check_action(agent, action):
    if action not in ALLOWED_ACTIONS.get(agent, set()):
        raise GuardrailViolation("action_not_allowed", f"{agent} may not {action}")


def needs_approval(state):
    return state.get("deal_value", 0) >= APPROVAL_THRESHOLD
