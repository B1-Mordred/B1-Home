"""Public and private draft labels never grant approval."""
import time
import unittest
from unittest.mock import patch

import test_jarvis11 as base
from app import webreports

P = base.P


class DraftChoices(unittest.IsolatedAsyncioTestCase):
    setUp = base.Orders.setUp
    grant = base.Orders.grant
    document = base.Orders.document
    req = base.Orders.req
    w = base.Orders.w

    async def test_public_subject_expires_with_its_own_draft(self):
        with patch.object(webreports, "report") as fetch:
            self.w.draft(P, base.RELEASE)
            self.w.draft(P, base.RELEASE.replace("FreeCAD", "Blender"))
            first, second = self.w.state(P)["drafts"]
            self.assertIn("FreeCAD", first["label"])
            self.assertIn("Blender", second["label"])
            self.assertEqual(second["expires"] - second["created"], 600)
            self.assertFalse(self.w.state("Anderes Projekt")["drafts"])
            token = first["token"]
            project, actor, _, epoch, data = self.w.drafts[token]
            self.w.drafts[token] = (project, actor, time.monotonic() - 1, epoch, data)
            self.assertEqual(self.w.state(P)["drafts"][0]["token"], second["token"])
            with self.assertRaises(ValueError):
                await self.req("watchPreview", dict(draft=token))
            plan = await self.req("watchPreview", dict(draft=second["token"]))
            self.assertIn("Blender", plan["text"])
            self.assertFalse(self.w.state(P)["orders"])
            self.f.research_enabled = False
            self.assertNotIn("Blender", str(self.w.state(P)["drafts"]))
            fetch.assert_not_awaited()

    async def test_personal_and_local_subjects_are_not_in_shared_labels(self):
        self.w.draft(P, base.RELEASE)
        token, = self.w.drafts
        project, _, end, epoch, data = self.w.drafts[token]
        self.w.drafts[token] = (project, "other", end, epoch, data)
        self.w.draft(P, "Behalte meinen Filamentvorrat im Auge.")
        choices = self.w.state(P)["drafts"]
        self.assertTrue(choices[0]["personal"])
        self.assertNotIn("FreeCAD", str(choices))
        self.assertNotIn("Filament", str(choices))
        self.assertFalse(self.w.state(P)["orders"])
