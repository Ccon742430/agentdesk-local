import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from agentdesk_local.__main__ import html, main
from agentdesk_local.demo import sample
from agentdesk_local.model import access, classify, report, workspace


NOW = 2_000_000_000


class ModelTests(unittest.TestCase):
    def test_age_boundary_and_clock_skew(self):
        for delta, state in [(600, "active"), (601, "stale"), (-30, "active"), (-31, "unknown")]:
            self.assertEqual(classify("inProgress", NOW - delta, NOW), state)
        self.assertEqual(classify("inProgress", 0, NOW), "unknown")
        self.assertEqual(classify("completed", 0, NOW), "ended")

    def test_workspace(self):
        self.assertEqual(workspace(r"\\?\D:\demo\Nested"), workspace("d:/demo/nested/"))
        self.assertEqual(workspace(r"\\?\UNC\server\share\repo"), workspace(r"\\server\share\REPO"))
        self.assertNotEqual(workspace("/path/demo"), workspace("/path/Demo"))
        self.assertNotEqual(workspace("/x/y"), workspace("/x/z"))

    def test_policy_and_unsupported_fields(self):
        entries = [{"access": "read"}]
        policy = {"type": "managed", "network": "restricted",
                  "file_system": {"type": "restricted", "entries": entries}}
        self.assertEqual(access(policy, "never"), {"fs": "read", "net": "restricted", "approval": "never"})
        entries.append({"access": "write", "path": {"path": "example"}})
        self.assertEqual(access(json.dumps(policy), "")["fs"], "limited")
        entries.append({"access": "write", "path": {"value": {"kind": "root"}}})
        self.assertEqual(access(policy, "")["fs"], "full")
        for js in ("{}", "not-json", None, [], 0, {"type": [], "unsafe": "hidden"}):
            self.assertEqual(set(access(js, "arbitrary").values()), {"unknown"})

    def test_overlap_requires_distinct_groups(self):
        rows = sample(NOW)
        self.assertFalse(any(r["flags"] for r in report(rows[:3], [], NOW)["agents"]))
        agents = report(rows, [], NOW)["agents"]
        self.assertEqual([a["id"] for a in agents if "overlap" in a["flags"]], ["A01", "A02", "A04"])
        rows[3]["status"] = "completed"
        self.assertFalse(any("overlap" in r["flags"] for r in report(rows, [], NOW)["agents"]))

    def test_incomplete_links_and_cycles(self):
        rows = sample(NOW)[:4]
        rows[0]["parent"] = rows[1]["id"]
        payload = report(rows, [], NOW)
        self.assertIn("broken_tree", payload["warnings"])
        self.assertEqual(len({a["root"] for a in payload["agents"]}), 2)
        self.assertFalse(any(a["flags"] for a in payload["agents"]))
        for p in ("missing", None):
            rows[0].update(parent=p, role="assistant")
            self.assertIn("broken_tree", report(rows, [], NOW)["warnings"])
        payload = report(sample(NOW), ["edges_unavailable"], NOW)
        self.assertFalse(any("overlap" in a["flags"] for a in payload["agents"]))

    def test_reviewer_scope(self):
        row = dict(sample(NOW)[0], role="reviewer", policy={"type":"disabled"})
        self.assertIn("scope", report([row], [], NOW)["agents"][0]["flags"])

    def test_allowlist_and_template_escaping(self):
        row = dict(sample(NOW)[0], id="PRIVATE-ID", role="PRIVATE-ROLE",
                   approval="PRIVATE-MODE", cwd="/PRIVATE-WORK", text="PRIVATE-COMMAND",
                   name="PRIVATE-NAME</script><img onerror=alert(1)>{{css}}")
        payload = report([row], ["PRIVATE-WARNING"], NOW)
        self.assertNotIn("PRIVATE", json.dumps(payload))
        self.assertNotIn("PRIVATE-", html(payload))
        page = html(report([row], [], NOW, names=True))
        self.assertNotIn("</script><img", page)
        self.assertIn("PRIVATE-NAME", page)
        self.assertNotIn("PRIVATE-WORK", page)
        self.assertNotIn("PRIVATE-COMMAND", page)

    def test_demo_does_not_touch_home_or_overwrite(self):
        with tempfile.TemporaryDirectory() as d, patch("agentdesk_local.__main__.load") as load:
            target = Path(d) / "new report.json"
            args = ["-o", str(target)]
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                main(args)
                self.assertTrue(json.loads(target.read_text(encoding="utf-8"))["demo"])
                target.write_bytes(b"preserve")
                with self.assertRaises(SystemExit):
                    main(args)
                self.assertEqual(target.read_bytes(), b"preserve")
                with self.assertRaises(SystemExit):
                    main(["--names"])
            load.assert_not_called()
