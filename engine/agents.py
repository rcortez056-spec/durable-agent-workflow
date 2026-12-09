"""Agents and the model adapter.

The default adapter is deterministic and needs no API key. Latency and cost
figures it reports are MODELED values, not measurements of a live model. Swap
in a real adapter by implementing `complete(agent, lead, state, run_id, attempt)`.
"""
import hashlib


class TransientError(Exception):
    """A retryable failure (rate limit, upstream error)."""


class AgentTimeout(TransientError):
    """The agent call exceeded its deadline."""


def _unit(*parts):
    """Deterministic float in [0, 1) from the given parts."""
    h = hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()
    return int(h[:8], 16) / 0x100000000


# Modeled per-call latency (ms) and cost (USD) for each agent.
MODEL = {
    "intake": (120, 0.0004),
    "qualify": (640, 0.0031),
    "book": (380, 0.0012),
    "followup": (510, 0.0022),
}


class DeterministicAdapter:
    def __init__(self, failure_rate=0.0, timeout_share=0.4, seed=1337):
        self.failure_rate = failure_rate
        self.timeout_share = timeout_share
        self.seed = seed

    def complete(self, agent, lead, state, run_id, attempt):
        ms, cost = MODEL[agent]
        roll = _unit(self.seed, run_id, agent, attempt, "fail")
        if roll < self.failure_rate:
            if _unit(self.seed, run_id, agent, attempt, "kind") < self.timeout_share:
                raise AgentTimeout(f"{agent} timed out")
            raise TransientError(f"{agent} upstream error")
        return getattr(self, f"_{agent}")(lead, state, run_id), ms, cost

    # ---- agents ------------------------------------------------------
    def _intake(self, lead, state, run_id):
        return {"company": str(lead.get("company", "")).strip().title(),
                "email": str(lead["email"]).strip().lower()}

    def _qualify(self, lead, state, run_id):
        deal = int(lead.get("budget", 0))
        score = min(100, 20 + deal // 1500 + (15 if lead.get("timeline") == "30d" else 0))
        return {"deal_value": deal, "score": score, "qualified": score >= 40}

    def _book(self, lead, state, run_id):
        if not state.get("qualified"):
            return {"booking_id": None, "slot": None}
        # Deterministic id: replaying this step can never create a second booking.
        bid = "bk-" + hashlib.sha256(run_id.encode()).hexdigest()[:10]
        day = 1 + int(_unit(run_id, "slot") * 9)
        return {"booking_id": bid, "slot": f"day+{day} 10:00"}

    def _followup(self, lead, state, run_id):
        if state.get("booking_id"):
            msg = f"Confirmed for {state['slot']}. Booking {state['booking_id']}."
        else:
            msg = "Thanks for reaching out. We'll follow up with resources."
        return {"message": msg}
