import json
import unittest
from unittest.mock import patch

import test_jarvis2 as base
from app import planner, webreports


class PlanGaps(unittest.IsolatedAsyncioTestCase):
    asyncSetUp=base.Flow.asyncSetUp
    goal="Bestimme die Ursache für Tau auf Linsen und dann leite Gegenmaßnahmen ab."
    missing="Ohne weitere Recherche ist das nicht lösbar."
    fact="Kühlt die Linse unter den Taupunkt, kondensiert Wasser."

    async def test_unanswered_dependency_stops_before_review_and_external_search(self):
        with patch.object(webreports,"report") as reader, patch.object(self.plan,"critique") as critic:
            for answer in (self.missing,"Mein Wissensstand reicht hierfür nicht aus.",
                           "Ich kenne die Antwort nicht.","Ich weiß es nicht."):
                self.assertFalse(planner.adequate(answer,0))
                ident=self.plan.create("A",self.goal,cap=4,fmt="xlsx")
                with patch.object(self.plan,"model",return_value=answer) as local:
                    await self.plan.run("A",ident)
                self.assertEqual(local.await_count,2)
                row=self.plan.get("A",ident)
                self.assertEqual(row["status"],"Prüfung offen")
                self.assertEqual([s["state"] for s in row["steps"]],["Information fehlt","offen"])
                self.assertIn("Schritt 1",row["result"])
                self.assertIn("/web",row["result"])
                self.assertFalse(row["artifact"])
                self.assertNotIn(answer,json.dumps(row["steps"],ensure_ascii=False))
            reader.assert_not_awaited()
            critic.assert_not_awaited()

    async def test_incomplete_summary_and_stale_answers_are_not_reused(self):
        ident=self.plan.create("A",self.goal,cap=4)
        with patch.object(self.plan,"answer",side_effect=[(self.fact,"fast"),(self.fact,"fast"),(self.missing,"fast")]):
            await self.plan.run("A",ident)
        row=self.plan.get("A",ident)
        self.assertEqual(row["status"],"Prüfung offen")
        self.assertIn("Zusammenfassung",row["review"])
        row["steps"][0]["answer"]=self.missing
        self.db.execute("UPDATE plans SET steps=? WHERE id=?",(json.dumps(row["steps"]),ident))
        with patch.object(self.plan,"answer",return_value=(self.fact,"fast")) as local, \
                patch.object(self.plan,"critique",return_value=("ok","geprüft")):
            await self.plan.run("A",ident)
        self.assertEqual(local.await_count,3)
        self.assertEqual(self.plan.get("A",ident)["status"],"Abgeschlossen")
