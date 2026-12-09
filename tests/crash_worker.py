"""Subprocess used by tests: runs leads and hard-kills itself mid-workflow."""
import json
import sys

sys.path.insert(0, sys.argv[1])
from engine.agents import DeterministicAdapter
from engine.runner import Runner
from engine.store import Store

db, crash_after, mode, leads_json = sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5]
store = Store(db)
runner = Runner(store, DeterministicAdapter(failure_rate=0.0), crash_after=crash_after, crash_mode=mode)
for lead in json.loads(leads_json):
    runner.start("run-" + lead["id"], lead)
