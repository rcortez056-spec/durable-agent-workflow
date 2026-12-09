"""Business metrics computed from durable state. Latency and cost are MODELED."""


def compute(store):
    rows = store.db.execute(
        "SELECT status, sim_ms, sim_cost, retries, state FROM runs"
    ).fetchall()
    total = len(rows)
    by_status = {}
    for status, *_ in rows:
        by_status[status] = by_status.get(status, 0) + 1
    done = [r for r in rows if r[0] == "completed"]
    import json

    booked = sum(1 for r in done if json.loads(r[4]).get("booking_id"))
    lat = sorted(r[1] for r in done)

    def pct(p):
        return lat[min(len(lat) - 1, int(len(lat) * p))] if lat else 0

    cost_done = sum(r[2] for r in done)
    return {
        "runs": total,
        "by_status": by_status,
        "completion_rate": round(len(done) / total, 4) if total else 0,
        "escalation_rate": round(by_status.get("escalated", 0) / total, 4) if total else 0,
        "blocked_by_guardrails": by_status.get("blocked", 0),
        "booking_rate": round(booked / total, 4) if total else 0,
        "total_retries": sum(r[3] for r in rows),
        "modeled_p50_ms": pct(0.5),
        "modeled_p95_ms": pct(0.95),
        "modeled_cost_per_completed_usd": round(cost_done / len(done), 5) if done else 0,
    }
