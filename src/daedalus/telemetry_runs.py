"""Additive telemetry schema and run/event projections, never task authority."""
from __future__ import annotations

import json
import time
from contextlib import closing

from daedalus.telemetry_contract import (
    ENGINE_ID,
    ENGINE_STATES,
    MAX_EVENT_BYTES,
    RUN_STATES,
    safe_configuration,
    uuid4_id,
    validate_event,
)

SCHEMA_VERSION = 2
MAX_DOMAIN_EVENTS = 100_000
RETENTION_DAYS = 90


def migrate(conn):
    """Called within the same schema transaction as version update."""
    statements = (
        """CREATE TABLE IF NOT EXISTS task_metadata (
        account_id TEXT NOT NULL, identity TEXT NOT NULL, logical_id TEXT NOT NULL,
        desired_id TEXT, config_json TEXT NOT NULL DEFAULT '{}',
        PRIMARY KEY(account_id,identity,logical_id), UNIQUE(account_id,identity,desired_id))""",
        """CREATE TABLE IF NOT EXISTS execution_runs (
        account_id TEXT NOT NULL, identity TEXT NOT NULL, logical_id TEXT NOT NULL,
        run_id TEXT NOT NULL, epoch TEXT, engine_id TEXT, state TEXT NOT NULL,
        created_at REAL NOT NULL, updated_at REAL NOT NULL, last_seq INTEGER NOT NULL DEFAULT 0,
        gap INTEGER NOT NULL DEFAULT 0, pruned_through INTEGER NOT NULL DEFAULT 0,
        projection_json TEXT NOT NULL DEFAULT '{}', checkpoint_json TEXT NOT NULL DEFAULT '{}',
        PRIMARY KEY(account_id,identity,run_id), UNIQUE(account_id,identity,engine_id),
        UNIQUE(account_id,identity,logical_id,epoch))""",
        """CREATE INDEX IF NOT EXISTS runs_by_task
        ON execution_runs(account_id,identity,logical_id,created_at)""",
        """CREATE TABLE IF NOT EXISTS domain_events (
        account_id TEXT NOT NULL, identity TEXT NOT NULL, run_id TEXT NOT NULL,
        seq INTEGER NOT NULL, kind TEXT NOT NULL, correlation INTEGER NOT NULL,
        event_json TEXT NOT NULL, observed_at REAL NOT NULL,
        PRIMARY KEY(account_id,identity,run_id,seq),
        UNIQUE(account_id,identity,run_id,kind,correlation))""",
        """CREATE INDEX IF NOT EXISTS domain_events_age
        ON domain_events(account_id,identity,observed_at)""",
        """CREATE TABLE IF NOT EXISTS telemetry_health (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), lost INTEGER NOT NULL,
        session_open INTEGER NOT NULL DEFAULT 0)""",
        "INSERT OR IGNORE INTO telemetry_health(singleton,lost) VALUES(1,0)",
        """CREATE TABLE IF NOT EXISTS retention_checkpoints (
        account_id TEXT NOT NULL, identity TEXT NOT NULL, logical_id TEXT NOT NULL,
        receipt_pruned INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(account_id,identity,logical_id))""",
    )
    for statement in statements:
        conn.execute(statement)
    columns = {r[1] for r in conn.execute("PRAGMA table_info(logical_tasks)")}
    if "created_at" not in columns:
        conn.execute("ALTER TABLE logical_tasks ADD COLUMN created_at REAL")
        conn.execute("""UPDATE logical_tasks SET created_at=COALESCE(
            (SELECT min(observed_at) FROM receipt_events e WHERE e.account_id=logical_tasks.account_id
             AND e.identity=logical_tasks.identity AND e.logical_id=logical_tasks.logical_id),last_observed_at)""")


class RunJournal:
    """Mixin for the private receipt journal; all writes use its connection factory."""

    def configure(self, account, identity, logical_id, operation, config):
        self._scope(account, identity)
        if not uuid4_id(logical_id):
            raise ValueError("Invalid logical ID")
        safe = json.dumps(safe_configuration(operation, config), separators=(",", ":"), sort_keys=True)
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM logical_tasks WHERE account_id=? AND identity=? AND logical_id=?",
                                (account, identity, logical_id)).fetchone():
                raise ValueError("No observed task")
            conn.execute("""INSERT INTO task_metadata(account_id,identity,logical_id,config_json)
                VALUES(?,?,?,?) ON CONFLICT(account_id,identity,logical_id) DO NOTHING""",
                (account, identity, logical_id, safe))

    def bind_run(self, account, identity, logical_id, run_id, state, engine_id=None,
                 desired_id=None, epoch=None):
        self._scope(account, identity)
        if (not uuid4_id(logical_id) or not uuid4_id(run_id) or state not in RUN_STATES
                or (engine_id is not None and not ENGINE_ID.fullmatch(engine_id))
                or (desired_id is not None and not uuid4_id(desired_id))
                or (epoch is not None and not uuid4_id(epoch))):
            raise ValueError("Invalid run binding")
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM logical_tasks WHERE account_id=? AND identity=? AND logical_id=?",
                                (account, identity, logical_id)).fetchone():
                raise ValueError("No observed task")
            if epoch is not None:
                bound = conn.execute("""SELECT desired_id FROM task_metadata
                    WHERE account_id=? AND identity=? AND logical_id=?""",
                    (account, identity, logical_id)).fetchone()
                if not bound or desired_id is None or bound[0] != desired_id:
                    raise ValueError("Unbound recovery receipt")
            elif run_id != logical_id:
                raise ValueError("Manual run must retain request identity")
            if desired_id is not None:
                existing = conn.execute("""SELECT desired_id FROM task_metadata
                    WHERE account_id=? AND identity=? AND logical_id=?""",
                    (account, identity, logical_id)).fetchone()
                if existing and existing[0] not in (None, desired_id):
                    raise ValueError("Conflicting desired job binding")
                conn.execute("""INSERT INTO task_metadata(account_id,identity,logical_id,desired_id)
                    VALUES(?,?,?,?) ON CONFLICT(account_id,identity,logical_id)
                    DO UPDATE SET desired_id=excluded.desired_id""",
                    (account, identity, logical_id, desired_id))
            prior = conn.execute("""SELECT logical_id,epoch,engine_id,state FROM execution_runs
                WHERE account_id=? AND identity=? AND run_id=?""",
                (account, identity, run_id)).fetchone()
            if prior:
                if prior[0] != logical_id or prior[1] != epoch or (
                    engine_id is not None and prior[2] not in (None, engine_id)
                ):
                    raise ValueError("Conflicting execution registration")
                # A duplicate launch receipt cannot regress a later observation.
                if prior[3] in ENGINE_STATES - {"unavailable"} or prior[3] in {"rejected","skipped","unconfirmed"}:
                    return
                if prior[3] == "started" and state == "dispatching":
                    return
            now = time.time()
            conn.execute("""INSERT INTO execution_runs(account_id,identity,logical_id,run_id,epoch,
                engine_id,state,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)
                ON CONFLICT(account_id,identity,run_id) DO UPDATE SET
                engine_id=COALESCE(excluded.engine_id,execution_runs.engine_id),
                state=excluded.state,updated_at=excluded.updated_at""",
                (account, identity, logical_id, run_id, epoch, engine_id, state, now, now))

    def verify_recovery(self, store, account, identity, desired_id, epoch, run_id, state, engine_id=None):
        receipt = store.telemetry_resume_receipt(account, desired_id, epoch)
        if receipt is None or receipt["request_id"] != run_id:
            raise ValueError("Unverified recovery binding")
        # A dispatching notification can arrive after the authority commits the
        # final receipt; project only the exact final state, not a stale state.
        if state == "dispatching":
            state, engine_id = receipt["status"], receipt["engine_task_id"]
        if receipt["status"] != state or receipt["engine_task_id"] != engine_id:
            raise ValueError("Conflicting recovery receipt")
        self.bind_recovery(account.id, identity, desired_id, epoch, run_id, state, engine_id)

    def pending_receipts(self, account, identity):
        self._scope(account, identity)
        with closing(self._connect()) as conn:
            return [r[0] for r in conn.execute("""SELECT logical_id FROM logical_tasks
                WHERE account_id=? AND identity=? AND status IN ('queued','dispatching','unconfirmed')
                ORDER BY created_at LIMIT 256""",(account,identity))]

    def reconcile_receipt(self, account, identity, logical_id, operation, state, engine_id=None):
        """Re-observe an already-bound authority receipt, never replay it."""
        self._scope(account, identity)
        with closing(self._connect()) as conn:
            prior=conn.execute("""SELECT operation,status FROM logical_tasks
                WHERE account_id=? AND identity=? AND logical_id=?""",(account,identity,logical_id)).fetchone()
        if prior is None or prior[0]!=operation or prior[1]==state:
            return
        if prior[1]=="queued" and state in {"started","unconfirmed","operator_reconciled"}:
            # Missing dispatch event is not backfilled with a fictitious
            # timestamp. Record the observed state and retain degradation.
            self.record_loss()
            self.observe(account,identity,logical_id,operation,state,allow_gap=True)
        else:
            try:
                self.observe(account,identity,logical_id,operation,state)
            except ValueError:
                # A later observer receipt already won the race.
                self.record_loss()
                return
        if state=="started" and engine_id is not None:
            self.bind_run(account,identity,logical_id,logical_id,"started",engine_id)
            self.mark_run_gap(account,identity,logical_id)

    def bind_recovery(self, account, identity, desired_id, epoch, run_id, state, engine_id=None):
        self._scope(account, identity)
        with closing(self._connect()) as conn:
            row = conn.execute("""SELECT logical_id FROM task_metadata
                WHERE account_id=? AND identity=? AND desired_id=?""",
                (account, identity, desired_id)).fetchone()
        if row is None:
            # Legacy or lost binding; explicitly unavailable, no guessed task.
            raise ValueError("Unbound recovery receipt")
        self.bind_run(account, identity, row[0], run_id, state, engine_id, desired_id, epoch)

    def registration(self, account, identity, engine_id):
        self._scope(account, identity)
        with closing(self._connect()) as conn:
            row = conn.execute("""SELECT run_id,last_seq FROM execution_runs
                WHERE account_id=? AND identity=? AND engine_id=?""",
                (account, identity, engine_id)).fetchone()
        return row

    def observe_engine(self, account, identity, engine_id, state):
        self._scope(account, identity)
        if state not in ENGINE_STATES:
            raise ValueError("Invalid observed engine state")
        with closing(self._connect()) as conn, conn:
            conn.execute("""UPDATE execution_runs SET state=?,updated_at=?
                WHERE account_id=? AND identity=? AND engine_id=?
                AND state NOT IN ('finished','stopped','rejected','skipped')""",
                (state, time.time(), account, identity, engine_id))

    def registrations(self, account, identity):
        self._scope(account, identity)
        with closing(self._connect()) as conn:
            return conn.execute("""SELECT engine_id,run_id,last_seq FROM execution_runs
                WHERE account_id=? AND identity=? AND engine_id IS NOT NULL
                AND state NOT IN ('finished','stopped','rejected','skipped')
                ORDER BY created_at DESC LIMIT 256""", (account, identity)).fetchall()

    def open_session(self):
        with closing(self._connect()) as conn, conn:
            conn.execute("""UPDATE telemetry_health SET lost=max(lost,session_open),
                session_open=1 WHERE singleton=1""")

    def close_session(self):
        with closing(self._connect()) as conn, conn:
            conn.execute("UPDATE telemetry_health SET session_open=0 WHERE singleton=1")

    def record_loss(self):
        with closing(self._connect()) as conn, conn:
            conn.execute("UPDATE telemetry_health SET lost=1 WHERE singleton=1")

    def has_loss(self):
        with closing(self._connect()) as conn:
            return bool(conn.execute("SELECT lost FROM telemetry_health WHERE singleton=1").fetchone()[0])

    def record_domain(self, account, identity, run_id, event):
        self._scope(account, identity)
        event = validate_event(event)
        encoded = json.dumps(event, sort_keys=True, separators=(",", ":"))
        if len(encoded.encode()) > MAX_EVENT_BYTES:
            raise ValueError("Observation too large")
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("""SELECT r.last_seq,r.gap,r.pruned_through,r.projection_json,t.operation,r.state FROM execution_runs r
                JOIN logical_tasks t USING(account_id,identity,logical_id)
                WHERE r.account_id=? AND r.identity=? AND r.run_id=? AND r.engine_id IS NOT NULL""",
                (account, identity, run_id)).fetchone()
            if not row:
                raise ValueError("Unregistered execution")
            last_seq, gap, pruned, projection, operation, run_state = row
            kind = event["kind"]
            if (kind.startswith("shipment_") and operation not in {
                    "fillCityWarehouse","sendResources","distributeResources","consolidateResources",
                    "resourceTransportManager","constructionList","alertLowWine"}
                    or kind.startswith("construction_") and operation != "constructionList"
                    or kind.startswith("recruitment_") and operation != "trainArmy"):
                raise ValueError("Event does not match operation")
            seq = event["seq"]
            prior = conn.execute("""SELECT event_json FROM domain_events
                WHERE account_id=? AND identity=? AND run_id=? AND seq=?""",
                (account, identity, run_id, seq)).fetchone()
            if seq <= last_seq:
                if prior is None and seq <= pruned:
                    # Checkpoint already accounted for the sequence. Do not count again.
                    return False
                if prior and prior[0] == encoded:
                    return False
                conn.execute("UPDATE execution_runs SET gap=1 WHERE account_id=? AND identity=? AND run_id=?",
                             (account, identity, run_id))
                return False
            if pruned and run_state in {"finished", "stopped", "rejected", "skipped"}:
                conn.execute("UPDATE execution_runs SET gap=1 WHERE account_id=? AND identity=? AND run_id=?",
                             (account, identity, run_id))
                return False
            if conn.execute("""SELECT 1 FROM domain_events WHERE account_id=? AND identity=?
                AND run_id=? AND kind=? AND correlation=?""",
                (account, identity, run_id, event["kind"], event["correlation"])).fetchone():
                conn.execute("UPDATE execution_runs SET gap=1 WHERE account_id=? AND identity=? AND run_id=?",
                             (account, identity, run_id))
                return False
            count = conn.execute("""SELECT (SELECT count(*) FROM domain_events WHERE account_id=?)
                    +(SELECT count(*) FROM receipt_events WHERE account_id=?)""",
                                 (account, account)).fetchone()[0]
            if count >= (self.event_limit or MAX_DOMAIN_EVENTS):
                conn.execute("UPDATE execution_runs SET gap=1 WHERE account_id=? AND identity=? AND run_id=?",
                             (account, identity, run_id))
                return False
            metrics = json.loads(projection)
            gap = bool(gap or seq != last_seq+1)
            pair_kind = {"shipment_accepted":"shipment_submitted","shipment_rejected":"shipment_submitted",
                         "construction_observed":"construction_accepted","recruitment_accepted":"recruitment_submitted",
                         "wait_exit":"wait_enter","run_end":"run_begin"}.get(kind)
            if pair_kind:
                previous = conn.execute("""SELECT event_json FROM domain_events
                    WHERE account_id=? AND identity=? AND run_id=? AND kind=? AND correlation=?""",
                    (account,identity,run_id,pair_kind,event["correlation"])).fetchone()
                if previous is None:
                    gap = True
                elif kind != "run_end" and json.loads(previous[0])["data"] != event["data"]:
                    conn.execute("""UPDATE execution_runs SET gap=1
                        WHERE account_id=? AND identity=? AND run_id=?""", (account,identity,run_id))
                    return False
            if kind in {"shipment_accepted","shipment_rejected"}:
                opposite = "shipment_rejected" if kind=="shipment_accepted" else "shipment_accepted"
                if conn.execute("""SELECT 1 FROM domain_events WHERE account_id=? AND identity=? AND run_id=?
                    AND correlation=? AND kind=?""", (account,identity,run_id,event["correlation"],opposite)).fetchone():
                    conn.execute("UPDATE execution_runs SET gap=1 WHERE account_id=? AND identity=? AND run_id=?",
                                 (account,identity,run_id))
                    return False
            _accumulate(metrics, event)
            conn.execute("INSERT INTO domain_events VALUES(?,?,?,?,?,?,?,?)",
                         (account, identity, run_id, seq, event["kind"], event["correlation"],
                          encoded, time.time()))
            conn.execute("""UPDATE execution_runs SET last_seq=?,gap=?,projection_json=?
                WHERE account_id=? AND identity=? AND run_id=?""",
                (seq, int(gap), json.dumps(metrics, sort_keys=True, separators=(",", ":")),
                 account, identity, run_id))
            return True

    def advance_cursor(self, account, identity, run_id, seq):
        """Advance past a torn/overwritten slot, keeping the gap explicit."""
        self._scope(account, identity)
        with closing(self._connect()) as conn, conn:
            conn.execute("""UPDATE execution_runs SET gap=1,last_seq=?
                WHERE account_id=? AND identity=? AND run_id=? AND last_seq<?""",
                (seq, account, identity, run_id, seq))

    def acknowledge(self, account, identity, logical_id):
        self._scope(account, identity)
        with closing(self._connect()) as conn:
            row = conn.execute("""SELECT operation FROM logical_tasks WHERE account_id=? AND identity=?
                AND logical_id=?""", (account, identity, logical_id)).fetchone()
        if row:
            self.observe(account, identity, logical_id, row[0], "operator_reconciled")

    def mark_run_gap(self, account, identity, run_id):
        self._scope(account, identity)
        with closing(self._connect()) as conn, conn:
            conn.execute("UPDATE execution_runs SET gap=1 WHERE account_id=? AND identity=? AND run_id=?",
                         (account, identity, run_id))

    def prune(self, account, identity, *, cutoff=None, rollup_cutoff=None):
        """Keep cumulative projections; prune detail only, never authority tables."""
        self._scope(account, identity)
        cutoff = time.time()-self.detail_days*86400 if cutoff is None else cutoff
        rollup_cutoff = time.time()-self.rollup_days*86400 if rollup_cutoff is None else rollup_cutoff
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            # Preserve the status summary, but remove aged terminal receipt detail.
            terminal = conn.execute("""SELECT DISTINCT e.logical_id FROM receipt_events e
                JOIN logical_tasks t USING(account_id,identity,logical_id)
                WHERE e.account_id=? AND e.identity=? AND e.observed_at<?
                AND (t.status IN ('canceled','rejected','operator_reconciled')
                    OR EXISTS(SELECT 1 FROM execution_runs r WHERE r.account_id=e.account_id
                    AND r.identity=e.identity AND r.logical_id=e.logical_id
                    AND r.state IN ('finished','stopped')))""", (account, identity, cutoff)).fetchall()
            for (logical_id,) in terminal:
                conn.execute("""INSERT INTO retention_checkpoints VALUES(?,?,?,1)
                    ON CONFLICT(account_id,identity,logical_id) DO UPDATE SET receipt_pruned=1""",
                    (account, identity, logical_id))
                conn.execute("""DELETE FROM receipt_events WHERE account_id=? AND identity=?
                    AND logical_id=? AND observed_at<?""", (account, identity, logical_id, cutoff))
            # Only terminal runs; do not discard correlations for a live run.
            rows = conn.execute("""SELECT e.run_id,max(e.seq) FROM domain_events e
                JOIN execution_runs r USING(account_id,identity,run_id)
                WHERE e.account_id=? AND e.identity=? AND e.observed_at<?
                AND r.state IN ('finished','stopped','rejected','skipped')
                GROUP BY e.run_id""", (account, identity, cutoff)).fetchall()
            for run_id, seq in rows:
                checkpoint = self._replay(conn, account, identity, run_id, through=seq)
                conn.execute("""UPDATE execution_runs SET pruned_through=max(pruned_through,?),checkpoint_json=?
                    WHERE account_id=? AND identity=? AND run_id=?""",
                    (seq, json.dumps(checkpoint, sort_keys=True, separators=(",", ":")), account, identity, run_id))
                conn.execute("""DELETE FROM domain_events WHERE account_id=? AND identity=?
                    AND run_id=? AND seq<=?""", (account, identity, run_id, seq))
            # Expire only conclusively terminal, unbound logical tasks. Retain
            # desired-job bindings until authority can prove they are retired.
            expired = conn.execute("""SELECT t.logical_id FROM logical_tasks t
                LEFT JOIN task_metadata m USING(account_id,identity,logical_id)
                WHERE t.account_id=? AND t.identity=? AND m.desired_id IS NULL
                AND t.last_observed_at<?
                AND (t.status IN ('canceled','rejected','operator_reconciled')
                  OR EXISTS(SELECT 1 FROM execution_runs r WHERE r.account_id=t.account_id
                     AND r.identity=t.identity AND r.logical_id=t.logical_id
                     AND r.state IN ('finished','stopped','rejected','skipped')))
                AND NOT EXISTS(SELECT 1 FROM execution_runs r WHERE r.account_id=t.account_id
                    AND r.identity=t.identity AND r.logical_id=t.logical_id
                    AND (r.updated_at>=? OR r.state NOT IN ('finished','stopped','rejected','skipped')))
                LIMIT 1000""", (account, identity, rollup_cutoff, rollup_cutoff)).fetchall()
            for (logical_id,) in expired:
                conn.execute("""DELETE FROM domain_events WHERE account_id=? AND identity=?
                    AND run_id IN (SELECT run_id FROM execution_runs WHERE account_id=?
                    AND identity=? AND logical_id=?)""", (account,identity,account,identity,logical_id))
                for table in ("receipt_events","execution_runs","task_metadata","retention_checkpoints","logical_tasks"):
                    conn.execute(f"DELETE FROM {table} WHERE account_id=? AND identity=? AND logical_id=?",
                                 (account,identity,logical_id))

    @staticmethod
    def _replay(conn, account, identity, run_id, through=None):
        row = conn.execute("""SELECT checkpoint_json,pruned_through FROM execution_runs
            WHERE account_id=? AND identity=? AND run_id=?""", (account,identity,run_id)).fetchone()
        if row is None:
            raise KeyError("Run not found")
        result = json.loads(row[0])
        query = """SELECT event_json FROM domain_events WHERE account_id=? AND identity=? AND run_id=? AND seq>?"""
        args = [account,identity,run_id,row[1]]
        if through is not None:
            query += " AND seq<=?"
            args.append(through)
        for (raw,) in conn.execute(query+" ORDER BY seq", args):
            _accumulate(result, validate_event(json.loads(raw)))
        return result

    def rebuild_projection(self, account, identity, run_id):
        """Deterministic, local replay of retained typed events plus checkpoint."""
        self._scope(account, identity)
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            result = self._replay(conn,account,identity,run_id)
            conn.execute("""UPDATE execution_runs SET projection_json=?
                WHERE account_id=? AND identity=? AND run_id=?""",
                (json.dumps(result,sort_keys=True,separators=(",",":")),account,identity,run_id))
        return {k:v for k,v in result.items() if not k.startswith("_")}

    def event_page(self, account, identity, logical_id, *, cursor=None, limit=50):
        from daedalus.telemetry_contract import integer
        from daedalus.telemetry_cursor import decode_cursor, encode_cursor, scope_key

        self._scope(account, identity)
        if not uuid4_id(logical_id) or not integer(limit, 1, 100):
            raise ValueError("Invalid event page")
        scope = scope_key(account, identity, logical_id, "events")
        boundary = decode_cursor(cursor, scope, ("receipt","domain")) if cursor is not None else None
        with closing(self._connect()) as conn:
            if not conn.execute("SELECT 1 FROM logical_tasks WHERE account_id=? AND identity=? AND logical_id=?",
                                (account, identity, logical_id)).fetchone():
                raise KeyError("Logical task not found")
            query = """SELECT * FROM (
                SELECT e.observed_at AS at,e.event_id AS tie,'receipt' AS source,e.status AS body,
                    NULL AS run_id FROM receipt_events e
                WHERE e.account_id=? AND e.identity=? AND e.logical_id=?
                UNION ALL
                SELECT e.observed_at,e.rowid,'domain',e.event_json,e.run_id FROM domain_events e
                JOIN execution_runs r USING(account_id,identity,run_id)
                WHERE e.account_id=? AND e.identity=? AND r.logical_id=?)"""
            args = [account, identity, logical_id, account, identity, logical_id]
            if boundary is not None:
                at, tie, source = boundary
                query += " WHERE (at,tie,source)<(?,?,?)"
                args.extend((at,tie,source))
            rows = conn.execute(query+" ORDER BY at DESC,tie DESC,source DESC LIMIT ?",
                                [*args,limit+1]).fetchall()
        events = []
        for at, tie, source, body, run_id in rows[:limit]:
            if source == "receipt":
                events.append({"source": source, "observed_at": at, "receipt_status": body})
            else:
                events.append({"source": source, "observed_at": at, "run_id": run_id,
                               **json.loads(body)})
        return {"schema_version": SCHEMA_VERSION,"account_id": account,"logical_task_id": logical_id,
                "events":events,"completeness":"partial",
                "next_cursor": encode_cursor(scope,*rows[limit-1][:3]) if len(rows)>limit else None}

    def run_detail(self, account, identity, logical_id):
        self._scope(account, identity)
        with closing(self._connect()) as conn:
            retained = conn.execute("""SELECT receipt_pruned FROM retention_checkpoints
                WHERE account_id=? AND identity=? AND logical_id=?""",
                (account, identity, logical_id)).fetchone()
            metadata = conn.execute("""SELECT config_json,desired_id FROM task_metadata
                WHERE account_id=? AND identity=? AND logical_id=?""",
                (account, identity, logical_id)).fetchone()
            run_count = conn.execute("""SELECT count(*) FROM execution_runs
                WHERE account_id=? AND identity=? AND logical_id=?""",(account,identity,logical_id)).fetchone()[0]
            rows = conn.execute("""SELECT run_id,epoch,state,created_at,updated_at,gap,
                pruned_through,projection_json FROM execution_runs
                WHERE account_id=? AND identity=? AND logical_id=?
                ORDER BY created_at DESC,run_id DESC LIMIT 100""",
                (account, identity, logical_id)).fetchall()
            events = conn.execute("""SELECT e.event_json,e.run_id FROM domain_events e
                JOIN execution_runs r USING(account_id,identity,run_id)
                WHERE e.account_id=? AND e.identity=? AND r.logical_id=?
                ORDER BY e.observed_at DESC,e.seq DESC LIMIT 100""",
                (account, identity, logical_id)).fetchall()
        totals = {}
        projections = [json.loads(row[7]) for row in rows]
        for projection in projections:
            _merge(totals, projection)
        if rows:
            totals["run_count"] = run_count
            starts = [p.get("_run_begin") for p in projections]
            ends = [p.get("_run_end") for p in projections]
            complete = all(starts) and all(ends) and not any(r[5] for r in rows) and len(rows)==run_count
            # Report wall-clock span and inter-run downtime only when all boundaries
            # exist and monotonic durations agree with wall time (within 2 seconds).
            intervals = sorted(zip(starts,ends), key=lambda pair: pair[0][0]) if complete else []
            consistent = complete and all(
                end[0]>=start[0] and abs((end[0]-start[0])*1000-(end[1]-start[1]))<=2000
                for start,end in intervals
            ) and all(intervals[i-1][1][0]<=intervals[i][0][0] for i in range(1,len(intervals)))
            totals["elapsed_seconds"] = int(intervals[-1][1][0]-intervals[0][0][0]) if consistent else None
            totals["observed_disconnected_ms"] = int(sum(
                max(0, intervals[i][0][0]-intervals[i-1][1][0])*1000
                for i in range(1,len(intervals)))) if consistent and len(intervals)>1 else None
            # Inter-run gaps are not proof of network disconnection. Keep this
            # metric unknown until a verified disconnect/reconnect pair exists.
            totals["inter_run_gap_ms"] = totals.pop("observed_disconnected_ms")
            totals["observed_disconnected_ms"] = None
            totals["observed_active_ms"] = (sum(p["observed_active_ms"] for p in projections)
                if complete and all(type(p.get("observed_active_ms")) is int for p in projections) else None)
            accepted = totals.get("transport", {}).get("accepted")
            if accepted:
                duration = totals.get("observed_run_ms")
                totals["transport"]["accepted_resources_per_run_hour"] = (
                    [quantity*3600000//duration for quantity in accepted["resources"]]
                    if complete and type(duration) is int and duration>0 else None)
                totals["transport"]["throughput_run_ms"] = duration if complete and duration else None
        stage = projections[0].get("stage") if rows and not rows[0][5] and time.time()-rows[0][4]<=30 else None
        return {"configuration": json.loads(metadata[0]) if metadata else None,
                "stage": stage, "wait_reason": projections[0].get("wait_reason") if stage=="waiting" else None,
                "runs": [{"run_id": r[0], "recovery": r[1] is not None, "status": r[2],
                          "created_at": r[3], "updated_at": r[4], "gap": bool(r[5]),
                          "timeline_truncated": bool(r[6])} for r in rows],
                "domain_events": [{**json.loads(r[0]), "run_id": r[1]} for r in events],
                "domain_metrics": _bounded_metrics(totals) or None,
                "execution_status": (rows[0][2] if rows and rows[0][2] in ENGINE_STATES
                    and (rows[0][2] not in {"running","stopping"} or time.time()-rows[0][4]<=30)
                    else None),
                "timeline_truncated": bool(retained and retained[0]) or len(rows) == 100
                    or len(events) == 100 or any(r[6] for r in rows),
                "observation_gap": run_count>len(rows) or any(r[5] for r in rows)}


def _accumulate(metrics, event):
    kind, data = event["kind"], event["data"]
    if kind == "run_begin":
        metrics["_run_begin"] = [event["at"], event["mono_ms"], event["correlation"]]
        metrics["stage"] = "executing"
    elif kind == "run_end":
        start = metrics.get("_run_begin")
        if start and start[2] == event["correlation"] and event["mono_ms"] >= start[1]:
            metrics["_run_end"] = [event["at"],event["mono_ms"]]
            metrics["observed_run_ms"] = event["mono_ms"]-start[1]
            # Active excludes observed waits, but only when the run ended with
            # no open/overlapping wait. Missing boundaries remain unknown.
            waits = metrics.get("observed_wait_ms", {})
            if not metrics.get("_open_waits") and not metrics.get("_wait_overlap"):
                metrics["observed_active_ms"] = max(0,metrics["observed_run_ms"]-sum(waits.values()))
            metrics["outcome"] = data["outcome"]
            metrics["stage"] = "returned" if data["outcome"] == "returned" else "failed_or_uncertain"
            metrics.pop("wait_reason", None)
    elif kind.startswith("shipment_"):
        key = kind.removeprefix("shipment_")
        shipments = metrics.setdefault("transport", {})
        bucket = shipments.setdefault(key, {"shipments": 0, "resources": [0]*5})
        bucket["shipments"] += 1
        bucket["resources"] = [a+b for a,b in zip(bucket["resources"], data["resources"])]
        shipments["delivered"] = None
    elif kind.startswith("construction_"):
        bucket = metrics.setdefault("construction", {})
        key = "accepted_starts" if kind == "construction_accepted" else "observed_completions"
        bucket[key] = bucket.get(key, 0)+1
        bucket["observed_cost"] = None
    elif kind.startswith("recruitment_"):
        bucket = metrics.setdefault("recruitment", {})
        evidence = kind.removeprefix("recruitment_")
        units = bucket.setdefault(evidence, {})
        for unit, quantity in data["units"]:
            units[str(unit)] = units.get(str(unit),0)+quantity
        batch_key = evidence+"_batches"
        bucket[batch_key] = bucket.get(batch_key,0)+1
        bucket["trained"] = None
        bucket["observed_cost"] = None
    elif kind == "wait_enter":
        # A crash or missing exit leaves this interval open and uncounted.
        pending = metrics.setdefault("_open_waits", {})
        if pending:
            metrics["_wait_overlap"] = True
        metrics["stage"] = "waiting"
        metrics["wait_reason"] = data["reason"]
        if len(pending) < 64:
            pending[str(event["correlation"])] = [event["mono_ms"],data["reason"]]
    elif kind == "wait_exit":
        start = metrics.setdefault("_open_waits", {}).pop(str(event["correlation"]), None)
        if start and start[1] == data["reason"] and event["mono_ms"] >= start[0]:
            waits = metrics.setdefault("observed_wait_ms", {})
            waits[start[1]] = waits.get(start[1],0)+event["mono_ms"]-start[0]
            if not metrics.get("_open_waits"):
                metrics["stage"] = "executing"
                metrics.pop("wait_reason", None)


def _merge(target, source):
    for key, value in source.items():
        if key.startswith("_"):
            continue
        if isinstance(value, dict):
            _merge(target.setdefault(key, {}), value)
        elif isinstance(value, list):
            target[key] = [a+b for a,b in zip(target.get(key,[0]*len(value)),value)]
        elif type(value) is int:
            target[key] = target.get(key,0)+value
        elif key in {"outcome","stage","wait_reason"}:
            # An outcome describes a run, not overall success of a logical task.
            continue
        else:
            target[key] = None


def _bounded_metrics(value):
    if type(value) is int:
        return value if 0 <= value <= 2**53-1 else None
    if isinstance(value, list):
        return [_bounded_metrics(item) for item in value]
    if isinstance(value, dict):
        return {key: _bounded_metrics(item) for key,item in value.items()}
    return value
