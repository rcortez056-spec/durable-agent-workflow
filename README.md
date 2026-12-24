# Durable Agent Workflow

![tests](https://github.com/rcortez056-spec/durable-agent-workflow/actions/workflows/tests.yml/badge.svg)

A crash-safe multi-agent workflow engine. Every step is checkpointed to durable storage, failures are retried and escalated, risky actions are gated, and every decision is written to a tamper-evident audit log.

**Built by Ramon Cortez, AI Architect.**

**Live dashboard:** https://durable-agent-workflow-web.vercel.app

> **Honest scope.** The engine is real and tested. The agents use a deterministic adapter by default, so no live model is called and no API key is needed. Live model support is optional, uses your own key, and **has not yet been run against a live model**. Latency and cost figures are **modeled**, not measured against a live model. The data is synthetic. The dashboard is a **replay of a real engine run**, not live traffic.

## What it does

The demo workflow takes an inbound lead through four agents: **intake**, **qualify**, **book**, **follow-up**.

| Capability | How it works |
|---|---|
| Persistent state | Each step commits its result and its audit entry in one SQLite transaction. |
| Crash recovery | Kill the process at any point and a new one resumes from the last checkpoint. Completed steps are never redone. |
| No double effects | Booking IDs are derived from the run ID, so replaying a step cannot create a second booking. |
| Retries and escalation | Transient failures and timeouts retry with backoff. When retries run out, the run escalates to a human. |
| Guardrails | Input validation, prompt-injection blocking, a per-agent action allow-list, and a human approval gate on deals of $50,000 or more. |
| Audit log | Append-only and hash-chained: each record's SHA-256 covers the previous record. Edited, deleted or reordered rows are detected. An optional HMAC key stops forged rewrites, and an optional anchor catches records dropped from the end. The recorded demo run uses the plain SHA-256 chain. |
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

## Use your own model key

Optional. Set your own Gemini API key to add a model-based injection check and have the follow-up message written by a real model.

```bash
export GEMINI_API_KEY=your-key
python3 run_live.py                                   # measured timings in out/live.json
REDTEAM_LIVE=1 python3 redteam/run_redteam.py . live  # the 35 attacks with the classifier on
```

In a fork, you can instead add `GEMINI_API_KEY` as a repository secret and run the **live model run** workflow by hand. `GEMINI_MODEL` picks a different model.

- The classifier runs after the pattern screen. If it cannot be reached or its answer is unclear, the lead is escalated to a person, not passed.
- Company and note text are sent to Google. Check your key's data terms before using real lead data.
- Scoring, booking and the approval gate stay in plain code.

This code is tested with a stand-in for the network only. No live results are claimed: the red-team score below is for the pattern screen alone.

## Dashboard

`web/` is a static page that replays `trace.json`. It recomputes the SHA-256 audit chain **in your browser**, and lets you tamper with one record to see exactly where the chain breaks.

## Run it

Requires Python 3.9 or newer. There are no dependencies.

```bash
python3 -m unittest discover -s tests -v   # 28 tests, including real process-kill recovery
python3 run_demo.py                        # crash, restart, approve, verify, write out/trace.json
```

Serve `web/` with any static file server to view the dashboard.

## Tests

The suite covers the happy path, crash recovery by killing a real subprocess both after and before a checkpoint, flaky and always-failing agents, every guardrail, the approval gate, and audit tamper detection for edited and deleted records, plus the hardening tests (malformed input, obfuscated injection, split deals, HMAC and anchor).

## Red-team results

`redteam/run_redteam.py` fires 35 attacks at the engine: prompt-injection variants, malformed input, approval-gate evasion, action invariants and audit tampering. It ran against the original engine and again after hardening.

| | Defended |
|---|---|
| Before hardening | 14 / 35 |
| After hardening | 33 / 35 |

Before, four malformed inputs crashed the engine outright and eleven injection variants slipped past the screen. Hardening closed nine of those. It added Unicode and leetspeak normalization, base64 decode-and-scan, strict input schema checks, one bad lead never crashing a batch, an opt-in per-buyer exposure cap that catches split deals, an opt-in HMAC-keyed audit chain, and an anchor that detects dropped records.

**Still gets through:** two paraphrase attacks (`inj-12`, `inj-13`) that use no trigger words. Pattern screening cannot judge meaning, and I did not tune the patterns to those two strings, because that would only make the score look better. Catching them needs a model-based classifier; one is included as an option (above), not yet measured against a live model. The HMAC key and the anchor only help if they are stored outside the database. Run it: `python3 redteam/run_redteam.py . after`. Results are on the dashboard.

## Layout

```
engine/      store, runner, agents, guardrails, metrics
tests/       unit, crash-recovery and hardening tests
redteam/     35-attack harness
web/         replay dashboard and recorded trace
run_demo.py  end-to-end demo
```

## Limits

This is a single-process engine on SQLite. It is not a distributed system, and the audit chain proves tampering after the fact, not that the first write was honest. The live model path is optional and unmeasured.

## Roadmap

- Published results from a live model run
- Pluggable storage backend
- Multiple workflows per engine
- Signed audit checkpoints

## License

MIT. See [LICENSE](LICENSE).

## Author

**Ramon Cortez**, AI Architect, San Diego. [LinkedIn](https://www.linkedin.com/in/ramon-cortez-a227a2112)
