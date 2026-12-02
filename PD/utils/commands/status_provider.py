#!/usr/bin/env python3
"""
CBflow Status Provider — SQLite-based status queries from RACE DB.
"""

import os

# Post cbflow_global utils-refactor: shared Python packages (core.*,
# logging_config, cbflow_config, …) live under global/utils/, not PD/utils/.
# Add both to sys.path so inner `from core.* import …` calls resolve even
# when the invoker didn't preset env.
import sys as _bootstrap_sys
_this = os.path.dirname(os.path.abspath(__file__))
_pd_utils = os.path.dirname(_this)
_umbrella = os.path.dirname(os.path.dirname(_pd_utils))
_global_utils = os.path.join(_umbrella, 'global', 'utils')
_global_cmds = os.path.join(_global_utils, 'commands')
if os.path.isdir(_global_cmds) and _global_cmds not in _bootstrap_sys.path:
    _bootstrap_sys.path.insert(0, _global_cmds)
if os.path.isdir(_global_utils) and _global_utils not in _bootstrap_sys.path:
    _bootstrap_sys.path.insert(0, _global_utils)
if _pd_utils not in _bootstrap_sys.path:
    _bootstrap_sys.path.insert(0, _pd_utils)

import hashlib
import sqlite3
from datetime import datetime
from pathlib import Path


class StageStatus:
    """Status constants."""
    READY = 'READY'
    PENDING = 'PENDING'
    RUNNING = 'RUNNING'
    DONE = 'DONE'
    FAIL = 'FAIL'
    SKIPPED = 'SKIPPED'
    INVALIDATED = 'INVALIDATED'


class StatusProvider:
    """Reads RACE SQLite database for job status.
    Provides: status, runtime, exit codes, LSF job IDs, hostname, error messages.

    DB found at:
      1. Structured: $project(engine,db_path)/$project/$domain/$flow/$user_$run_$uid.db
      2. Local: $run_dir/.race_$uid.db
    """

    DB_PREFIX = '.race_'

    def __init__(self, run_dir: str, db_path: str = None):
        self.run_dir = run_dir
        self.db_path = db_path or self._find_db(run_dir)

    def _find_db(self, run_dir: str) -> str:
        """Find the engine DB for this run directory via the shared
        resolver (`core.db.find_race_db_from_run_dir`: `.race_db_pointer`,
        then a legacy `.race_*.db` in the run dir). When none exists yet,
        return the legacy expected path so db_exists() reports absence.
        """
        from core.db import find_race_db_from_run_dir
        found = find_race_db_from_run_dir(run_dir)
        if found:
            return found
        uid = hashlib.md5(os.path.abspath(run_dir).encode()).hexdigest()[:6]
        return os.path.join(run_dir, f'{self.DB_PREFIX}{uid}.db')

    def _connect(self):
        if not os.path.exists(self.db_path):
            return None
        return sqlite3.connect(self.db_path)

    def get_stage_status(self, stage: str) -> dict:
        conn = self._connect()
        if not conn:
            return {'status': StageStatus.READY, 'timestamp': '', 'runtime': 0, 'exit_code': -1}
        try:
            cur = conn.execute(
                'SELECT status, start_time, end_time, runtime_sec, exit_code, lsf_job_id '
                'FROM jobs WHERE job_name = ? ORDER BY rowid DESC LIMIT 1', (stage,))
            row = cur.fetchone()
            if row:
                return {
                    'status': row[0], 'timestamp': row[2] or row[1] or '',
                    'runtime': row[3] or 0, 'exit_code': row[4] or 0,
                    'lsf_job_id': row[5] or '',
                }
            return {'status': StageStatus.READY, 'timestamp': '', 'runtime': 0, 'exit_code': -1}
        finally:
            conn.close()

    def get_all_status(self) -> dict:
        conn = self._connect()
        if not conn:
            return {}
        try:
            result = {}
            cur = conn.execute(
                "SELECT job_name, status, end_time, start_time, runtime_sec "
                "FROM jobs WHERE job_type = 'stage' "
                "AND id IN (SELECT MAX(id) FROM jobs GROUP BY job_name) "
                "ORDER BY id")
            for name, status, end, start, runtime in cur:
                result[name] = {
                    'status': status,
                    'timestamp': end or start or '',
                    'runtime': runtime or 0,
                }
            return result
        finally:
            conn.close()

    def get_subnode_status(self, stage: str, subnode: str) -> dict:
        conn = self._connect()
        if not conn:
            return {'status': StageStatus.READY, 'timestamp': ''}
        try:
            job_name = f'{stage}_{subnode}'
            cur = conn.execute(
                'SELECT status, end_time, start_time, runtime_sec FROM jobs '
                'WHERE job_name = ? ORDER BY rowid DESC LIMIT 1', (job_name,))
            row = cur.fetchone()
            if row:
                return {'status': row[0], 'timestamp': row[1] or row[2] or '', 'runtime': row[3] or 0}
            return {'status': StageStatus.READY, 'timestamp': ''}
        finally:
            conn.close()

    def get_failed_subnodes(self, stage: str) -> list:
        """Subnode jobs of <stage> whose latest attempt failed (the stage row
        itself stays READY when its run job fails)."""
        conn = self._connect()
        if not conn:
            return []
        try:
            cur = conn.execute(
                "SELECT job_name FROM jobs WHERE stage = ? AND job_type = 'subnode' AND status = 'FAIL' "
                "AND id IN (SELECT MAX(id) FROM jobs GROUP BY job_name) ORDER BY id", (stage,))
            return [row[0] for row in cur]
        finally:
            conn.close()

    def get_completed_stages(self) -> list:
        conn = self._connect()
        if not conn:
            return []
        try:
            cur = conn.execute(
                "SELECT job_name FROM jobs "
                "WHERE job_type = 'stage' AND status IN ('DONE','BYPASSED','FORCE_VALIDATED','BYPASSED_BY_DECISION') "
                "AND id IN (SELECT MAX(id) FROM jobs GROUP BY job_name) "
                "ORDER BY id")
            return [row[0] for row in cur]
        finally:
            conn.close()

    def get_stage_runtime(self, stage: str) -> float:
        info = self.get_stage_status(stage)
        return info.get('runtime', 0)

    def db_exists(self) -> bool:
        return os.path.exists(self.db_path)

    # Shared definition (also used by race_engine scheduling).
    from core.db import COMPLETED_STATES

    def get_all_subnodes(self) -> dict:
        """Return {job_name: {stage, subnode, status, timestamp, runtime}}
        for every subnode in the CURRENT DAG.

        The subnode set comes from `dag_structure` (rewritten on every DAG
        build), with status from the latest `jobs` row. Reading `jobs`
        alone would also return subnodes of scenarios that are no longer
        part of the run — e.g. after a scenario rename or an
        override_config change — and they would be listed forever as not
        done. A subnode with no job row yet is READY.

        `stage` and `subnode` are DB columns, so callers attribute a
        subnode to its parent without guessing from the job_name prefix
        (`timing1_fix_*` is NOT a child of `timing1`). Note the engine
        writes job_type='subnode' for static wrappers
        (setup/run/validate/finish) as well as per-scenario fan-out.
        """
        conn = self._connect()
        if not conn:
            return {}
        try:
            result = {}
            cur = conn.execute(
                "SELECT d.job_name, d.stage, d.subnode, j.status, "
                "       j.end_time, j.start_time, j.runtime_sec "
                "FROM dag_structure d "
                "LEFT JOIN jobs j ON j.id = ("
                "    SELECT MAX(id) FROM jobs WHERE job_name = d.job_name) "
                "WHERE d.job_type = 'subnode' "
                "ORDER BY d.rowid")
            for name, stage, subnode, status, end, start, runtime in cur:
                result[name] = {
                    'stage': stage,
                    'subnode': subnode,
                    'status': status or StageStatus.READY,
                    'timestamp': end or start or '',
                    'runtime': runtime or 0,
                }
            return result
        except sqlite3.OperationalError:
            # DB predates dag_structure — no current-DAG source to read.
            return {}
        finally:
            conn.close()


def get_status_provider(run_dir: str = None) -> StatusProvider:
    """Return status provider for this run directory."""
    if run_dir is None:
        run_dir = os.getcwd()
    return StatusProvider(run_dir)
