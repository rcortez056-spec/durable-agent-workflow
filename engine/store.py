"""Durable state: runs, checkpoints and a hash-chained audit log in SQLite."""
import hashlib
import json
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    lead TEXT NOT NULL,
    status TEXT NOT NULL,
    step_idx INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT '{}',
    sim_ms INTEGER NOT NULL DEFAULT 0,
    sim_cost REAL NOT NULL DEFAULT 0,
    retries INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    prev TEXT NOT NULL,
    hash TEXT NOT NULL,
    ts REAL NOT NULL
);
"""

GENESIS = "0" * 64


def _hash(prev, run_id, kind, payload):
    raw = "|".join([prev, run_id, kind, payload])
    return hashlib.sha256(raw.encode()).hexdigest()


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(SCHEMA)

    # ---- audit chain -------------------------------------------------
    def _last_hash(self):
        row = self.db.execute("SELECT hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
        return row[0] if row else GENESIS

    def _append(self, run_id, kind, payload):
        body = json.dumps(payload, sort_keys=True)
        prev = self._last_hash()
        h = _hash(prev, run_id, kind, body)
        self.db.execute(
            "INSERT INTO audit (run_id, kind, payload, prev, hash, ts) VALUES (?,?,?,?,?,?)",
            (run_id, kind, body, prev, h, time.time()),
        )
        return h

    def verify_chain(self):
        """Return (ok, first_bad_seq). Detects edited, deleted or reordered rows."""
        prev = GENESIS
        for seq, run_id, kind, payload, p, h in self.db.execute(
            "SELECT seq, run_id, kind, payload, prev, hash FROM audit ORDER BY seq"
        ):
            if p != prev or _hash(prev, run_id, kind, payload) != h:
                return False, seq
            prev = h
        return True, None

    def audit_rows(self, run_id=None):
        q = "SELECT seq, run_id, kind, payload, hash, ts, prev FROM audit"
        args = ()
        if run_id:
            q += " WHERE run_id=?"
            args = (run_id,)
        q += " ORDER BY seq"
        return [
            {"seq": s, "run_id": r, "kind": k, "payload": json.loads(p), "raw": p,
             "prev": pv, "hash": h, "ts": t}
            for s, r, k, p, h, t, pv in self.db.execute(q, args)
        ]

    # ---- runs --------------------------------------------------------
    def create_run(self, run_id, lead):
        now = time.time()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute(
                "INSERT INTO runs (id, lead, status, created, updated) VALUES (?,?,?,?,?)",
                (run_id, json.dumps(lead, sort_keys=True), "running", now, now),
            )
            self._append(run_id, "run_created", {"lead_id": lead.get("id")})
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def get_run(self, run_id):
        row = self.db.execute(
            "SELECT id, lead, status, step_idx, state, sim_ms, sim_cost, retries FROM runs WHERE id=?",
            (run_id,),
        ).fetchone()
        if not row:
            return None
        return {
            "id": row[0], "lead": json.loads(row[1]), "status": row[2], "step_idx": row[3],
            "state": json.loads(row[4]), "sim_ms": row[5], "sim_cost": row[6], "retries": row[7],
        }

    def list_runs(self, status=None):
        q = "SELECT id FROM runs"
        args = ()
        if status:
            q += " WHERE status=?"
            args = (status,)
        q += " ORDER BY created, id"
        return [r[0] for r in self.db.execute(q, args)]

    def commit_step(self, run_id, kind, payload, *, status, step_idx, state, add_ms=0, add_cost=0.0, add_retries=0):
        """Atomically checkpoint a step and append its audit entry."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute(
                "UPDATE runs SET status=?, step_idx=?, state=?, sim_ms=sim_ms+?, sim_cost=sim_cost+?, "
                "retries=retries+?, updated=? WHERE id=?",
                (status, step_idx, json.dumps(state, sort_keys=True), add_ms, add_cost, add_retries,
                 time.time(), run_id),
            )
            self._append(run_id, kind, payload)
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def log(self, run_id, kind, payload):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self._append(run_id, kind, payload)
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def close(self):
        self.db.close()
