"""Deterministic synthetic leads for demos and tests. No real customer data."""
import random

COMPANIES = ["northwind realty", "harbor sales group", "bluepeak marketing", "cedar clinic",
             "summit e-commerce", "oakline advisors", "pinecrest homes", "vector outbound"]
TIMELINES = ["30d", "60d", "90d"]


def make_leads(n, seed=7):
    rng = random.Random(seed)
    leads = []
    for i in range(n):
        co = rng.choice(COMPANIES)
        leads.append({
            "id": f"lead-{i:04d}",
            "company": co,
            "email": f"contact{i}@{co.replace(' ', '')}.example",
            "budget": rng.choice([2000, 6000, 15000, 32000, 48000, 75000, 120000]),
            "timeline": rng.choice(TIMELINES),
            "note": "Looking to automate intake.",
        })
    return leads
