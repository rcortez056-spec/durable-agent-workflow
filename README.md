# Durable Agent Workflow

A crash-safe multi-agent workflow engine. Every step is checkpointed to durable storage, failures are retried and escalated, risky actions are gated, and every decision is written to a tamper-evident audit log.

**Built by Ramon Cortez, AI Architect.**

**Live dashboard:** https://durable-agent-workflow-web.vercel.app

> **Honest scope.** The engine is real and tested. The agents use a deterministic adapter, so no live model is called and no API key is needed. Latency and cost figures are **modeled**, not measured against a live model. The data is synthetic. The dashboard is a **replay of a real engine run**, not live traffic.

## What it does

The demo workflow takes an inbound lead through four agents: **intake**, **qualify**, **book**, **follow-up**.

| Capability | How it works |
|---|---|
| Persistent state | Each step commits its result and its audit entry in one SQLite transaction. |
| Crash recovery | Kill the process at any point and a new one resumes from the last checkpoint. Completed steps are never redone. |
| No double effects | Booking IDs are derived from the run ID, so replaying a step cannot create a second booking. |
| Retries and escalation | Transient failures and timeouts retry with backoff. When retries run out, the run escalates to a human. |
| Guardrails | Input validation, prompt-injection blocking, a per-agent action allow-list, and a human approval gate on deals of $50,000 or more. |
| Audit log | Append-only and hash-chained: each record's SHA-256 covers the previous record. Edited, deleted or reordered rows are detected. |
| Metrics | Completion, escalation and booking rates, retries, p50/p95 time, and cost per completed workflow. |

## The recorded run

`run_demo.py` processes 120 synthetic leads with a 35% agent failure rate, three hostile or malformed leads, and a **hard process kill** partway through (exit code 137). A fresh process then resumes from the database.

| Result | Value |
|---|---|
| Runs | 120 |
| Completed | 115 |
| Blocked by guardrails | 3 |
| Escalated to a human | 2 |
| Retries | 225 |
| Audit records | 871, chain verified intact |

Latency and cost in the dashboard are modeled values.

## Dashboard

`web/` is a static page that replays `trace.json`. It recomputes the SHA-256 audit chain **in your browser**, and lets you tamper with one record to see exactly where the chain breaks.

## Run it

Requires Python 3.9 or newer. There are no dependencies.

```bash
python3 -m unittest discover -s tests -v   # 11 tests, including real process-kill recovery
python3 run_demo.py                        # crash, restart, approve, verify, write out/trace.json
```

Serve `web/` with any static file server to view the dashboard.

## Tests

The suite covers the happy path, crash recovery by killing a real subprocess both after and before a checkpoint, flaky and always-failing agents, every guardrail, the approval gate, and audit tamper detection for edited and deleted records.

## Layout

```
engine/      store, runner, agents, guardrails, metrics
tests/       unit and crash-recovery tests
web/         replay dashboard and recorded trace
run_demo.py  end-to-end demo
```

## Limits

This is a single-process engine on SQLite. It is not a distributed system, and the audit chain proves tampering after the fact, not that the first write was honest. The adapter interface is where a live model would plug in.

## Roadmap

- Live model adapter
- Pluggable storage backend
- Multiple workflows per engine
- Signed audit checkpoints

## License

MIT. See [LICENSE](LICENSE).

## Author

**Ramon Cortez**, AI Architect, San Diego. [LinkedIn](https://www.linkedin.com/in/ramon-cortez-a227a2112)
