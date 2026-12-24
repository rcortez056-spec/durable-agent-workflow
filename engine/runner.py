"""Workflow runner: checkpoints every step, retries, escalates, resumes after a crash."""
import os

from . import guardrails
from .agents import TransientError

STEPS = ["intake", "qualify", "book", "followup"]
ACTIONS = {
    "intake": "normalize",
    "qualify": "score_lead",
    "book": "create_booking",
    "followup": "draft_message",
}
BACKOFF_MS = [250, 500, 1000, 2000]  # modeled, not slept
TIMEOUT_MS = 5000  # modeled cost of a timed-out call

TERMINAL = {"completed", "escalated", "blocked"}


class Runner:
    def __init__(self, store, adapter, max_retries=3, crash_after=None, crash_mode="after_commit",
                 aggregate_threshold=None, classifier=None):
        self.classifier = classifier  # optional model-based injection check, see engine/llm.py
        self.store = store
        self.aggregate_threshold = aggregate_threshold  # optional: cap one buyer's combined open deals
        self.adapter = adapter
        self.max_retries = max_retries
        self.crash_after = crash_after  # kill the process after N committed steps (testing)
        self.crash_mode = crash_mode  # "after_commit" or "before_commit"
        self._commits = 0

    def _maybe_crash(self, when):
        """Testing hook: hard-kill the process (no cleanup, no flush) at a chosen point."""
        if self.crash_after is None or self.crash_mode != when:
            return
        self._commits += 1
        if self._commits >= self.crash_after:
            os._exit(137)

    def start(self, run_id, lead):
        if self.store.get_run(run_id) is None:
            self.store.create_run(run_id, lead)
        return self.resume(run_id)

    def resume(self, run_id):
        run = self.store.get_run(run_id)
        if run is None or run["status"] in TERMINAL or run["status"] == "awaiting_approval":
            return run
        state = dict(run["state"])
        lead = run["lead"]

        if run["step_idx"] == 0 and not state.get("_checked"):
            try:
                guardrails.check_input(lead, self.classifier)
            except TransientError as e:
                # The screen could not be completed: hand the lead to a person rather than let it through.
                self.store.commit_step(
                    run_id, "escalated", {"step": "input_check", "error": str(e)},
                    status="escalated", step_idx=0, state=state)
                return self.store.get_run(run_id)
            except guardrails.GuardrailViolation as v:
                self.store.commit_step(
                    run_id, "guardrail_block", {"rule": v.rule, "detail": v.detail},
                    status="blocked", step_idx=0, state=state)
                return self.store.get_run(run_id)
            state["_checked"] = True

        idx = run["step_idx"]
        while idx < len(STEPS):
            agent = STEPS[idx]

            if agent == "book" and not state.get("approved"):
                exposure = 0
                if self.aggregate_threshold is not None:
                    domain = str(lead.get("email", "")).lower().rsplit("@", 1)[-1]
                    exposure = self.store.exposure(domain, run_id)
                if guardrails.needs_approval(state, exposure, self.aggregate_threshold):
                    self.store.commit_step(
                        run_id, "approval_required",
                        {"deal_value": state.get("deal_value"), "open_exposure": exposure,
                         "threshold": guardrails.APPROVAL_THRESHOLD},
                        status="awaiting_approval", step_idx=idx, state=state)
                    return self.store.get_run(run_id)

            try:
                guardrails.check_action(agent, ACTIONS[agent])
            except guardrails.GuardrailViolation as v:
                self.store.commit_step(
                    run_id, "guardrail_block", {"rule": v.rule, "detail": v.detail},
                    status="blocked", step_idx=idx, state=state)
                return self.store.get_run(run_id)

            result = None
            for attempt in range(1, self.max_retries + 2):
                try:
                    result, ms, cost = self.adapter.complete(agent, lead, state, run_id, attempt)
                    break
                except guardrails.GuardrailViolation as v:
                    self.store.commit_step(
                        run_id, "guardrail_block", {"rule": v.rule, "detail": v.detail},
                        status="blocked", step_idx=idx, state=state)
                    return self.store.get_run(run_id)
                except TransientError as e:
                    wait = BACKOFF_MS[min(attempt - 1, len(BACKOFF_MS) - 1)]
                    spent = (TIMEOUT_MS if type(e).__name__ == "AgentTimeout" else 200) + wait
                    if attempt > self.max_retries:
                        self.store.commit_step(
                            run_id, "escalated",
                            {"step": agent, "attempts": attempt, "error": str(e)},
                            status="escalated", step_idx=idx, state=state, add_ms=spent, add_retries=1)
                        return self.store.get_run(run_id)
                    self.store.commit_step(
                        run_id, "step_retry",
                        {"step": agent, "attempt": attempt, "error": str(e), "backoff_ms": wait},
                        status="running", step_idx=idx, state=state, add_ms=spent, add_retries=1)

            if result is None:
                return self.store.get_run(run_id)
            self._maybe_crash("before_commit")  # work done, not yet checkpointed
            state.update(result)
            idx += 1
            done = idx == len(STEPS)
            self.store.commit_step(
                run_id, "step_done", {"step": agent, "output": result},
                status="completed" if done else "running", step_idx=idx, state=state,
                add_ms=ms, add_cost=cost)
            self._maybe_crash("after_commit")
        return self.store.get_run(run_id)

    def approve(self, run_id, approver):
        run = self.store.get_run(run_id)
        if not run or run["status"] != "awaiting_approval":
            raise ValueError("run is not awaiting approval")
        state = dict(run["state"])
        state["approved"] = True
        self.store.commit_step(
            run_id, "approved", {"by": approver},
            status="running", step_idx=run["step_idx"], state=state)
        return self.resume(run_id)

    def run_all(self):
        """Resume every non-terminal run. This is what a restart does."""
        for rid in self.store.list_runs():
            self.resume(rid)
