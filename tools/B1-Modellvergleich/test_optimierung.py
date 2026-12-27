"""Vergleich im Speicher, ohne Inferenzdienst, Schlüssel oder Live-Mikrofon."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import vergleich as v


def response(text, model="local", **extra):
    return {"model":model, "choices":[{"finish_reason":"stop","message":{"content":text,**extra}}]}


class Paired(unittest.TestCase):
    def test_prompts_differ_only_in_system_instruction(self):
        for profile in ("schnell","analyse"):
            for item in v.ab_cases():
                original=v.payload(item,"local",profile,False)
                a=v.variant(item,"local",profile,False,"A")
                b=v.variant(item,"local",profile,False,"B")
                self.assertEqual(original,a)
                self.assertNotEqual(a["messages"][0],b["messages"][0])
                self.assertEqual(a["messages"][0]["role"],b["messages"][0]["role"])
                b["messages"][0]=a["messages"][0]
                self.assertEqual(a,b)
                self.assertFalse(a["stream"])
                self.assertFalse({"tools","tool_choice","response_format"} & set(a))
                self.assertNotIn("seed",v.variant(item,"local",profile,True,"B"))

    def test_ab_grading_is_strict_without_changing_original_measurement(self):
        samples=list(v.ab_cases())
        self.assertEqual(len(samples),len({x[0] for x in samples}))
        self.assertGreaterEqual(len(samples),30)
        by_name={r[0]:r for r in samples}
        for item in samples:
            answer={"sieben":"Sieben.","eis":"Das Wasser gefriert.","gelb":"Gelb."}.get(item[4],item[4])
            if item[1]=="auswahl":
                answer=json.dumps(dict(ziel=answer))
            self.assertEqual(v.ab_grade(item,response(answer)),"ok",item)
        for key,text in [("rechnen_solo_42","Nicht sieben, sondern acht."),("bananen","nicht gelb"),
                         ("stil","kein Eis"), ("zweite_folgefrage","21 und 13"), ("sensor","BME280. Ich bin Granite.")]:
            self.assertNotEqual(v.ab_grade(by_name[key],response(text)),"ok")
        for text in ('{"ziel":"WEB","ziel":"SPERRE"}','[{"ziel":"SPERRE"}]','{"ziel":"SPERRE","extra":0}',
                     '{"ziel":"UNBEKANNT"}','{"ziel":"sperre"}'):
            self.assertEqual(v.ab_grade(by_name["privat"],response(text)),"json")
        self.assertEqual(v.ab_grade(by_name["privat"],response('{"ziel":"WEB"}')),"falsche_auswahl")

    def test_follow_up_control_separates_format_from_calculation(self):
        cases={c[0]:c for c in v.ab_cases()}
        for text in ("Sieben mal drei ergibt einundzwanzig.", "7 × 3 = 21", "Das sind 21."):
            self.assertEqual(v.ab_grade(cases["zweite_folgefrage"],response(text)),"ok")
            self.assertNotEqual(v.ab_grade(cases["folge_zahl"],response(text)),"ok")
        for text in ("Nicht 21.", "21 oder 22", "21,7", "4 mal 3 ergibt 21", "21 21", "21</think>"):
            self.assertNotEqual(v.ab_grade(cases["zweite_folgefrage"],response(text)),"ok")

    def exercise(self,callback,n=3):
        opts=SimpleNamespace(b1="schnell",runden=n,standard=False,optimieren=True,profil=None)
        connection=("router",8080,"private-token",{"local":{"kontext":8192}},"local")
        out,log=io.StringIO(),io.StringIO()
        with patch.object(v,"options",return_value=opts),patch.object(v,"connect",return_value=connection), \
             patch.object(v,"request",side_effect=callback) as call,redirect_stdout(out),redirect_stderr(log):
            rc=v.main()
        for word in ("private-token","secret-body","secret-fault"):
            self.assertNotIn(word,out.getvalue()+log.getvalue())
        return rc,json.loads(out.getvalue()),call.call_count

    def test_pairs_complete_balanced_with_distinct_holdout(self):
        rc,data,calls=self.exercise(lambda *_:response("secret-body"))
        self.assertEqual(rc,0)
        samples=list(v.ab_cases())
        self.assertEqual(calls,1+6*len(samples))
        self.assertTrue(data["vollstaendig"])
        rows=data["messungen"]
        self.assertEqual(len(rows),calls-1)
        self.assertEqual([r["variante"] for r in rows[:4]],list("ABBA"))
        self.assertEqual(rows[len(samples)*2]["variante"],"B")
        self.assertEqual([x["fall"] for x in rows[::2]],[x[0] for x in samples]*3)
        self.assertFalse(data["auswertung"]["weitertesten"])
        self.assertEqual(data["auswertung"]["basis"]["auswahl"]["A"]["anzahl"],21)
        self.assertGreater(data["auswertung"]["zusatz"]["auswahl"]["B"]["anzahl"],0)

    def test_fault_no_partial_preference_and_no_replay(self):
        for failure in (TimeoutError("secret-fault"),RuntimeError("secret-fault"),
                        response("secret-body",model="wrong"),response("secret-body",tool_calls=[{}])):
            rc,data,calls=self.exercise([response("ok"),response("Sieben."),failure])
            self.assertEqual(rc,2)
            self.assertEqual(calls,3)
            self.assertFalse(data["vollstaendig"])
            self.assertIsNone(data["auswertung"])

    def test_no_decision_from_average_or_missing_pairs(self):
        rows=[dict(runde=i,fall=c[0],variante=ab,ms=200,befund="ok")
              for i in range(1,4) for c in v.ab_cases() for ab in "AB"]
        for r in rows:
            if r["variante"]=="A" and r["fall"] in ("sensor","inventar"):
                r["befund"]="inhalt_oder_format"
        self.assertTrue(v.paired(rows,3)["weitertesten"])
        self.assertFalse(v.paired([r for r in rows if r["runde"]==1],1)["weitertesten"])
        for r in rows:
            if r["variante"]=="B" and r["fall"]=="quelle":
                r["befund"]="falsche_auswahl"
        self.assertFalse(v.paired(rows,3)["weitertesten"])
        for bad in (rows[:-1],rows+[rows[-1]]):
            with self.assertRaises(ValueError):
                v.paired(bad,3)

    def test_compare_local_models_with_same_plan_and_recompute_results(self):
        _,a,_=self.exercise(lambda *_:response("secret-body"))
        b=deepcopy(a)
        b["modell_id"]="other"
        b["messungen"].reverse()
        for r in b["messungen"]:
            if r["fall"]=="quelle" and r["variante"]=="B":
                r["befund"]="ok"
        b["auswertung"]={"weitertesten":True}
        report=v.compare_reports([a,b])
        self.assertEqual(report["modelle"][1]["differenzen"]["B"]["gewonnen"],{"quelle":3})
        self.assertEqual(report["modelle"][1]["differenzen"]["A"]["gewonnen"],{})
        self.assertFalse(report["modelle"][1]["ergebnis"]["weitertesten"])
        self.assertNotIn("secret-body",str(report))
        for field,value in (("vollstaendig",False),("plan_sha256","0"*64),("profil","analyse"),
                            ("modell_id","nicht\ngültig"),("runden",4),("messungen",a["messungen"][:-1])):
            with self.subTest(field=field),self.assertRaises(ValueError):
                v.compare_reports([a,dict(b,**{field:value})])
        for field,value in (("ms",-4),("ms",True),("runde",0),("befund","secret-body"),("variante","C")):
            broken=deepcopy(b)
            broken["messungen"][0][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):
                v.compare_reports([a,broken])

    def test_compare_never_uses_network(self):
        with patch("sys.argv",["vergleich.py","--berichte","/missing-a","/missing-b"]),patch.object(v,"connect") as call:
            with self.assertRaises((ValueError,OSError)):
                v.main()
            call.assert_not_called()
