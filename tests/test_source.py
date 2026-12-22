"""临时库仅含合成数据，测试不依赖本机 Codex。"""

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from agentdesk_local.source import load


class SourceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="desk # ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.state = self.home / "state_5.sqlite"
        self.history = self.home / "thread_history_1.sqlite"

    @staticmethod
    def sql(path, script):
        with closing(sqlite3.connect(path)) as db:
            db.executescript(script)

    def test_latest_turn_by_ordinal_and_no_body_queries(self):
        self.sql(self.state, """
            CREATE TABLE threads (
                id, cwd, thread_source, agent_role, name, agent_nickname, archived,
                updated_at_ms, updated_at, sandbox_policy, approval_mode,
                title DEFAULT 'PRIVATE', first_user_message DEFAULT 'PRIVATE',
                preview DEFAULT 'PRIVATE', rollout_path DEFAULT 'PRIVATE'
            );
            INSERT INTO threads (
                id, cwd, thread_source, agent_role, name, agent_nickname, archived,
                updated_at_ms, updated_at, sandbox_policy, approval_mode
            ) VALUES
                ('p','/demo','cli',NULL,'Parent',NULL,0,11000,9,'{}','never'),
                ('s','/demo','subagent','worker',NULL,'Worker',0,12000,8,NULL,NULL);
            INSERT INTO threads(id, archived, thread_source) VALUES
                ('hidden',1,'cli'), ('review',0,'guardian_review'),
                ('setup',0,'onboarding_checklist');
            CREATE TABLE thread_spawn_edges(parent_thread_id, child_thread_id);
            INSERT INTO thread_spawn_edges VALUES ('p', 's');
        """)
        self.sql(self.history, """
            CREATE TABLE thread_turns (
                thread_id, turn_id, rollout_ordinal, status, started_at, completed_at, error_json
            );
            INSERT INTO thread_turns VALUES
                ('p','latest',2,'inProgress',10,NULL,'PRIVATE'),
                ('p','old',1,'failed',25,30,'PRIVATE'),
                ('s','other',1,'completed',12,13,'PRIVATE');
            CREATE TABLE thread_items(thread_id, turn_id, created_at_ms, completed_at_ms, item_json);
            INSERT INTO thread_items VALUES
                ('p','latest',14000,16999,'PRIVATE'), ('p','latest',15000,NULL,'PRIVATE'),
                ('p','old',81000,82000,'PRIVATE'), ('s','latest',73000,74000,'PRIVATE');
        """)
        before = {p: p.read_bytes() for p in self.home.iterdir()}
        reads = set()
        connect = sqlite3.connect

        def audit(action, table, column, *_):
            if action == sqlite3.SQLITE_READ:
                reads.add((table, column))
            return sqlite3.SQLITE_OK

        def checked_connect(address, **options):
            self.assertTrue(address.endswith("?mode=ro"))
            self.assertTrue(options["uri"])
            db = connect(address, **options)
            db.set_authorizer(audit)
            return db

        with patch("agentdesk_local.source.sqlite3.connect", checked_connect):
            anonymous, _ = load(self.home)
            self.assertFalse(any(row["name"] for row in anonymous))
            self.assertNotIn(("threads", "name"), reads)
            self.assertNotIn(("threads", "agent_nickname"), reads)
            rows, warnings = load(self.home, names=True)
        self.assertIn(("threads", "name"), reads)
        self.assertIn(("threads", "agent_nickname"), reads)
        self.assertEqual(anonymous, [dict(row, name="") for row in rows])
        self.assertEqual(warnings, [])
        self.assertEqual(rows, [
            dict(id="p", parent=None, cwd="/demo", role="main", name="Parent",
                 policy="{}", approval="never", status="inProgress", updated=16),
            dict(id="s", parent="p", cwd="/demo", role="worker", name="Worker",
                 policy="", approval="", status="completed", updated=13),
        ])
        self.assertIn(("threads", "id"), reads)
        forbidden = {"title", "first_user_message", "preview", "rollout_path", "item_json", "error_json"}
        self.assertFalse({column for _, column in reads} & forbidden)
        self.assertEqual(before, {p: p.read_bytes() for p in self.home.iterdir()})

    def test_optional_columns_and_no_history(self):
        self.sql(self.state, """
            CREATE TABLE threads(id, thread_source, updated_at, title);
            INSERT INTO threads VALUES ('x','subagent',123,'PRIVATE');
        """)
        rows, warnings = load(self.home)
        self.assertEqual(warnings, ["edges_unavailable", "history_unavailable"])
        self.assertEqual(rows, [
            dict(id="x", parent=None, cwd="", role="assistant", name="",
                 policy="", approval="", status="unknown", updated=123)
        ])
        self.assertFalse(self.history.exists())

    def test_orphan_and_conflicting_parents_are_not_main_sessions(self):
        self.sql(self.state, """
            CREATE TABLE threads(id, thread_source, agent_role);
            INSERT INTO threads VALUES ('a','cli',NULL), ('b','cli',NULL),
                ('child','subagent','worker'), ('orphan','subagent','main'),
                ('ambiguous',NULL,NULL);
            CREATE TABLE thread_spawn_edges(parent_thread_id, child_thread_id);
            INSERT INTO thread_spawn_edges VALUES ('a','child'), ('a','child');
        """)
        rows, warnings = load(self.home)
        self.assertNotIn("edges_unavailable", warnings)
        self.assertEqual(next(r["parent"] for r in rows if r["id"] == "child"), "a")
        self.sql(self.state, """
            INSERT INTO thread_spawn_edges VALUES
                ('a','ambiguous'), ('b','ambiguous'), ('a','ambiguous');
        """)
        rows, warnings = load(self.home)
        self.assertEqual(warnings.count("edges_unavailable"), 1)
        self.assertEqual({r["id"]: (r["parent"], r["role"]) for r in rows}, {
            "a": (None, "main"), "b": (None, "main"), "child": ("a", "worker"),
            "orphan": (None, "assistant"), "ambiguous": (None, "assistant"),
        })

    def test_sparse_turns_and_unknown_status(self):
        self.sql(self.state, """
            CREATE TABLE threads(id, updated_at_ms);
            INSERT INTO threads VALUES ('a', 'invalid'), ('b', NULL), ('c', 20000), ('d', 30000);
        """)
        self.sql(self.history, """
            CREATE TABLE thread_turns(thread_id, rollout_ordinal, status, started_at);
            INSERT INTO thread_turns VALUES
                ('a',1,'interrupted',1700000000000), ('b',1,'failed',NULL),
                ('c',1,'completed',10), ('c',2,'unsupported',18);
        """)
        rows, warnings = load(self.home)
        self.assertEqual(warnings, ["edges_unavailable"])
        self.assertEqual({r["id"]: (r["status"], r["updated"]) for r in rows}, {
            "a": ("interrupted", 1700000000), "b": ("failed", 0),
            "c": ("unknown", 20), "d": ("unknown", 30),
        })

    def test_incompatible_history_keeps_unknown(self):
        self.sql(self.state, "CREATE TABLE threads(id); INSERT INTO threads VALUES ('a');")
        self.sql(self.history, """
            CREATE TABLE thread_turns(thread_id, status);
            INSERT INTO thread_turns VALUES ('a','completed');
        """)
        rows, warnings = load(self.home)
        self.assertIn("history_unavailable", warnings)
        self.assertEqual(rows[0]["status"], "unknown")

    def test_bad_state_fails_without_creating_files(self):
        with self.assertRaisesRegex(ValueError, "state_5.sqlite"):
            load(self.home)
        self.assertFalse(self.state.exists())
        self.sql(self.state, "CREATE TABLE threads(title);")
        with self.assertRaisesRegex(ValueError, "threads.id"):
            load(self.home)
        self.state.write_bytes(b"invalid SQLite database")
        with self.assertRaisesRegex(ValueError, "state_5.sqlite"):
            load(self.home)
