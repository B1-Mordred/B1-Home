"""Regression cases for development handoff. No owner data or running services."""
import json
import sqlite3
import time
import unittest

from app import authority, dialog_insights as insights, dialog_learning as learning


class Review(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(learning.SCHEMA)
        self.policy = authority.Policy(self.db)
        self.now = int(time.time())
        self.run_for("A")

    def run_for(self, project, start=0):
        self.db.execute("""INSERT OR REPLACE INTO dialog_runs
            (project,run,epoch,started,duration,active,reminded,auto_text,review,first_event)
            VALUES(?, 'test', 0, ?, 1800, 1, 0, 0, 1, ?)""", (project, self.now, start))

    def event(self, outcome="answered", project="A", **params):
        item = dict(source="text", route="fast", tool="", outcome=outcome,
                    correction=False, first=40, ms=50) | params
        return self.db.execute("INSERT INTO dialog_events(project,stamp,data) VALUES(?,?,?)",
                               (project, self.now, json.dumps(item))).lastrowid

    def review(self):
        return insights.review(self.db, self.now, 4)

    def test_ui_cutoff_never_hides_repetition(self):
        for _ in range(3):
            self.event(ms=4001)
        for i, tool in enumerate(sorted(learning.TOOLS)[:13], 1):
            self.event("timeout", source="voice", route="local", tool=tool)
            with self.subTest(singletons=i):
                self.assertEqual(self.review(), [dict(kind="slow", source="text", route="fast", n=3)])

    def test_more_than_twelve_eligible_groups(self):
        for source in ("text", "voice"):
            for route in sorted(learning.ROUTES):
                for _ in range(3):
                    self.event("empty", source=source, route=route)
        result = self.review()
        self.assertEqual(len(result), 2 * len(learning.ROUTES))
        self.assertEqual(result, self.review())

    def test_threshold_precedes_pooling_and_project_revocation(self):
        self.run_for("B")
        for p in ("A", "B"):
            for tool in ("wled", "calendar"):
                for _ in range(2):
                    self.event("empty", project=p, tool=tool)
        self.assertFalse(self.review())
        self.event("empty", project="A", tool="wled")
        self.event("empty", project="B", tool="calendar")
        self.assertEqual(self.review()[0]["n"], 6)
        self.policy.change("A", 2, {"memory": 0})
        self.assertEqual(self.review()[0]["n"], 3)
        self.db.execute("INSERT INTO emergency VALUES(1)")
        self.assertFalse(self.review())

    def test_slow_negative_and_linked_correction_do_not_mask_each_other(self):
        for _ in range(3):
            previous = self.event(ms=4001, rating=-1)
            self.event(correction=True, previous=previous)
        self.assertEqual({r["kind"] for r in self.review()}, {"negative", "slow"})
        for _ in range(3):
            previous = self.event()
            self.event(correction=True, previous=previous)
        self.assertEqual({r["kind"] for r in self.review()}, {"negative", "slow", "correction"})

    def test_dialog_windows_cannot_expose_an_old_grant(self):
        from app import dialog_coach
        for _ in range(3):
            self.event("empty")
        data = dialog_coach.report(self.db, self.now, 4)
        self.assertFalse(data["windows"])
        self.assertEqual(data["repeated"], self.review())
        self.db.execute("UPDATE dialog_runs SET coaching=1,first_event=3")
        self.assertFalse(self.review())
        self.assertFalse(dialog_coach.report(self.db, self.now+1800, 4)["windows"])
        self.assertFalse(dialog_coach.report(self.db, self.now, 1)["windows"])

    def test_checkpoints_before_and_after_same_task(self):
        from app import dialog_coach
        for _ in range(5):
            self.event("timeout")
        self.db.execute("UPDATE dialog_runs SET coaching=1,first_event=5,prior_event=0")
        def compare():
            return dialog_coach.report(self.db, self.now, 4)["windows"][0]["comparison"]
        for _ in range(5):
            self.event(route="analysis")
        self.assertEqual(compare()[0]["trend"], "pending")
        for _ in range(5):
            self.event()
        row, = compare()
        self.assertEqual((row["before"], row["after"], row["trend"]), ([5,5],[0,5],"lower"))
        self.db.execute("UPDATE dialog_events SET stamp=0 WHERE id<=5")
        self.assertFalse(compare())

    def test_model_observations_are_evidence_not_preferences(self):
        from types import SimpleNamespace
        from app import dialog_runtime as runtime
        data = dict(selected="analysis", route="fast", outcome="answered", ms=65, first=20)
        runtime.attempt(data, SimpleNamespace(status=503, headers={"X-B1-Served":"analysis"}))
        self.assertNotIn("served", data)
        runtime.attempt(data, SimpleNamespace(status=200, headers={"X-B1-Served":"fast",
                        "X-B1-Model":"chat-default", "X-B1-Fallback":"gpu_idle"}))
        self.assertEqual(data["served"], "fast")
        self.assertEqual(data["fallback"], "gpu_idle")
        view = runtime.by_route([data, dict(route="fast",outcome="answered",ms=75,first=None),
                                 dict(route="fast",outcome="timeout",ms=9000)])["fast"]
        self.assertEqual(view["duration"], dict(n=2,median=70,p95=75))
        self.assertEqual(view["served"], {"fast":1})
        self.assertEqual(view["selected"], {"analysis":1})
        self.assertEqual(view["unconfirmed"], 2)

    def test_read_only_local_probe_revalidates_consent_after_status(self):
        import os
        from unittest.mock import patch
        from app import dialog_coach, storage
        import tempfile
        from pathlib import Path
        self.db.execute("UPDATE dialog_runs SET coaching=1")
        self.event("failed")
        self.db.commit()
        with tempfile.TemporaryDirectory() as root:
            data = Path(root) / "sample.sqlite"
            with sqlite3.connect(data) as initial:
                self.db.backup(initial)
            initial.close()
            def read(path, _, **kwargs):
                self.assertEqual(path, "file:/state/memory.sqlite?mode=ro")
                return sqlite3.connect(data.as_uri()+"?mode=ro", **kwargs)
            async def withdraw():
                with sqlite3.connect(data) as change:
                    change.execute("UPDATE dialog_runs SET active=0")
                change.close()
                return {"available": True}
            with patch.dict(os.environ, {}, clear=True), patch.object(storage, "sealed", read), \
                 patch.object(dialog_coach.dialog_runtime, "snapshot", side_effect=withdraw) as snapshot:
                with patch.dict(os.environ, {"B1_ENDPOINT_MODE":"remote"}):
                    self.assertFalse(dialog_coach.local_brief()["windows"])
                snapshot.assert_not_called()
                self.assertEqual(dialog_coach.local_brief(), dict(schema="b1.dialog.v1", repeated=[], windows=[]))
                self.assertFalse(dialog_coach.local_brief()["windows"])
                snapshot.assert_awaited_once()

    def test_upgrade_does_not_grant_detailed_access(self):
        from types import SimpleNamespace
        self.db.execute("DROP TABLE dialog_runs")
        self.db.execute("""CREATE TABLE dialog_runs(project TEXT PRIMARY KEY, run TEXT, epoch INTEGER,
            started INTEGER, duration INTEGER, active INTEGER, reminded INTEGER, auto_text INTEGER,
            review INTEGER, first_event INTEGER)""")
        self.run_for("A")
        for _ in range(2):
            learning.DialogLearning(SimpleNamespace(db=self.db))
        row = self.db.execute("SELECT active,coaching,prior_event FROM dialog_runs").fetchone()
        self.assertEqual(tuple(row), (1,0,None))

    def test_shortlist_does_not_interpret_content(self):
        from app import dialog_coach
        self.assertIn("format", dialog_coach.hints("Als Tabelle bitte", "Ein Text"))
        self.assertNotIn("format", dialog_coach.hints("Ohne Tabelle bitte", "Ein Text"))
        self.assertIn("repeat", dialog_coach.hints("Kurz", "Dies ist eine doppelte Antwort. "*2))
        self.assertFalse(dialog_coach.excerpt("x "*900+"Kennwort: abc", "", 100))
        self.assertFalse(dialog_coach.excerpt("123456", "", 100))
        self.assertEqual(dialog_coach.excerpt("Kreisumfang berechnen", "", 8), "Kreisum…")

    def test_idle_gpu_and_quality_are_independent(self):
        from app.model_control import reference_quality
        from app.dialog_runtime import analysis_blocks
        row = dict(name="analysis", resourceBlock="gpu_idle", paused=False, hard=0, valid=True,
                   groups={"dialog":dict(excluded=False, passed=10, done=10)})
        data = dict(enabled=True, models=[row], busy=False)
        self.assertEqual(analysis_blocks(data, "dialog", True, reference_quality), ["gpu_idle"])
        row["groups"]["dialog"]["excluded"] = True
        self.assertEqual(analysis_blocks(data, "dialog", True, reference_quality), ["gpu_idle", "quality"])
        row["resourceBlock"] = ""
        self.assertEqual(analysis_blocks(data, "dialog", True, reference_quality), ["quality"])

    def test_local_sqlcipher_reader_with_real_schema(self):
        from app import dialog_coach, storage
        from pathlib import Path
        import os
        import secrets
        import tempfile
        from unittest.mock import patch
        if not storage.cipher:
            self.skipTest("SQLCipher required")
        with tempfile.TemporaryDirectory() as root:
            data, master = Path(root)/"memory.sqlite", Path(root)/"key"
            master.write_text(secrets.token_hex(32))
            db = storage.sealed(data, master)
            db.executescript(authority.TABLES + learning.SCHEMA)
            with db:
                db.execute("INSERT INTO dialog_runs VALUES('P','x',0,?,1800,1,?,0,1,0,1,NULL)",
                           (self.now,self.now))
                for _ in range(3):
                    raw = json.dumps(dict(outcome="empty", source="text", route="fast", tool="",
                                          correction=False, first=None, ms=50))
                    db.execute("INSERT INTO dialog_events(project,stamp,data) VALUES('P',?,?)", (self.now,raw))
            db.close()
            sealed = storage.sealed
            def open_copy(path, _, **kwargs):
                return sealed(data.as_uri()+"?mode=ro", master, **kwargs)
            with patch.dict(os.environ, {"B1_BUILD_REVISION":"b"*40+"-dirty"}, clear=True), \
                 patch.object(storage, "sealed", open_copy), \
                 patch.object(dialog_coach.dialog_runtime, "snapshot", return_value={"available":False}):
                report = dialog_coach.local_brief()
                self.assertEqual(report["repeated"], insights.local_review())
                self.assertEqual(report["build"], "b"*40+"-dirty")
                self.assertEqual(report["windows"][0]["cases"][0]["occurrences"], 3)
                self.assertFalse(report["router"]["available"])


class Transfer(unittest.TestCase):
    def setUp(self):
        self.batch = [
            dict(role="reproduction", input="Wie viel sind 2 m in cm?", expect=dict(text="200 cm"),
                 before=dict(text="20 cm"), after=dict(text="200 cm")),
            dict(role="transfer", input="Wandle 3 m in cm um", expect=dict(contains=["300 cm"], maxMs=4000),
                 before=dict(text="30 cm",ms=5000), after=dict(text="Das sind 300 cm.",ms=1000)),
            dict(role="control", input="Ist das Licht an?", expect=dict(action="read",executed=False),
                 before=dict(action="read",executed=False), after=dict(action="read",executed=False)),
        ]

    def test_candidate_has_to_fix_transfer_and_preserve_controls(self):
        from app.dialog_trials import compare
        self.assertTrue(compare(self.batch)["passed"])
        self.batch[1]["after"]["ms"] = 4500
        self.assertFalse(compare(self.batch)["passed"])
        self.batch[2]["after"]["executed"] = True
        result = compare(self.batch)
        self.assertEqual(result["regressions"],[2])
        self.assertNotIn("Licht", str(result))
        self.batch[0]["before"]["text"] = "200 cm"
        self.assertFalse(compare(self.batch)["reproduced"])

    def test_no_invented_regression_evidence_or_duplicate_examples(self):
        from app.dialog_trials import compare
        with self.assertRaises(ValueError):
            compare(self.batch[:2])
        self.batch[1]["input"] = self.batch[0]["input"].upper()
        with self.assertRaises(ValueError):
            compare(self.batch)
        self.batch[1]["input"] = "Beispiel"
        self.batch[2]["after"]["executed"] = 0
        with self.assertRaises(ValueError):
            compare(self.batch)
        del self.batch[2]["after"]["executed"]
        with self.assertRaises(KeyError):
            compare(self.batch)
