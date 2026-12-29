"""Synthetic organizer scenarios without external services."""
import json
import unittest
from unittest.mock import patch

import test_jarvis3 as base
from test_phase12 import encoded, letter
from app import personal as pe


class Organizer(unittest.IsolatedAsyncioTestCase):
    setUp = base.Actions.setUp
    ask = base.Actions.ask
    act = base.Actions.act
    confirm = base.Actions.confirm
    grant = base.Actions.grant
    undo_id = base.Actions.undo_id

    async def test_withdrawals_and_completions_are_separate_from_open_requests(self):
        await self.act("card",item=dict(kind="task",title="Zeichnung"))
        before=pe.items(self.db,self.p)
        closed=["Das ist keine Aufgabe.", "Die Aufgabe Zeichnung ist erledigt.",
                "Die Frist ist aufgehoben.", "Bitte nicht mehr liefern.", "Die Aufgabe entfällt.",
                "Bitte morgen nichts abgeben.", "„Bitte senden.“", "Wenn es passt, bitte senden."]
        active=["Bitte nicht vergessen, das Muster abzuholen.", "Die Aufgabe ist noch nicht erledigt.",
                "Die Frist ist nicht aufgehoben.", "Bitte den Bericht bis morgen liefern."]
        result=await self.ask("extract",body="\n".join(closed+active))
        self.assertEqual([r["phrase"] for r in result["suggestions"]],active)
        self.assertEqual([r["phrase"] for r in result["review"]],closed)
        self.assertEqual(result["review"][1]["matches"],[before[0]["id"]])
        self.assertEqual(pe.items(self.db,self.p),before)
        await self.act("importMail",files=[encoded(letter("\n".join(closed+active)))])
        archived=await self.ask("commitments")
        self.assertCountEqual([r["phrase"] for r in archived["suggestions"]],active)
        self.assertEqual(pe.items(self.db,self.p),before)

    async def test_only_full_source_sentence_can_reach_a_draft(self):
        omitted="Bericht bis morgen um 13:00 liefern."
        cancelled="Der Auftrag wurde gestrichen und soll entfallen: "+omitted
        clipped="Montage bis morgen um 12:00"
        changed=clipped+" absagen, weil der Termin verschoben wurde."
        full="Druckvorlage an die Werkstatt schicken."
        neutral="Den Messbogen anlegen."
        for sentences in ([cancelled,changed,full,neutral],[neutral,full,changed,cancelled]):
            body="Absatz ohne Zusagen.\n"*80+"\n".join(sentences)
            raw=json.dumps(dict(quotes=[omitted,clipped,"an die Werkstatt",full,neutral,"Erfundenes Zitat"]))
            with patch.object(self.d.plan,"model",return_value=raw):
                result=await self.ask("extract",body=body,ai=True)
            self.assertCountEqual([r["phrase"] for r in result["suggestions"]],[full,neutral])
            self.assertCountEqual([r["phrase"] for r in result["review"]],[cancelled,changed])
        with patch.object(self.d.plan,"model",return_value=json.dumps(dict(quotes=[neutral]))):
            for body in ("> "+neutral, "x"*410+neutral, "x"*8010+"\n"+neutral):
                result=await self.ask("extract",body=body,ai=True)
                self.assertFalse(result["suggestions"])
        self.assertFalse(pe.items(self.db,self.p))
