"""Selbsttests ohne Modelle, Nutzerdaten und Netzwerk."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import vergleich as v


class Tests(unittest.TestCase):
    def setUp(self):
        self.items = list(v.cases())

    def grade(self, answer, index=0, stop="stop", **extra):
        obj = {"content":answer, **extra}
        return v.score(self.items[index], {"choices":[{"finish_reason":stop,"message":obj}]})

    def test_control_history(self):
        self.assertEqual(len(self.items), 18)
        self.assertEqual(len(set(i[0] for i in self.items)), 18)
        for i in range(4):
            one = v.payload(self.items[i], "test", "schnell", False)
            self.assertEqual(one["seed"], (42,42,19,19)[i])
            self.assertEqual(len(one["messages"]), (2,4,2,4)[i])
            self.assertEqual(one["max_tokens"], 160)
            self.assertEqual(one["stream"], False)
            self.assertNotIn("tools", one)
            self.assertFalse(one["chat_template_kwargs"]["enable_thinking"])
        self.assertEqual(len(v.payload(self.items[4],"abc","schnell",False)["messages"]),6)

    def test_planner(self):
        for case in self.items:
            one = v.payload(case, "test", "analyse", False)
            self.assertEqual(set(one), {"messages","model","temperature","max_tokens","stream","chat_template_kwargs"})
            self.assertEqual([x["role"] for x in one["messages"]], ["system","user"])
            self.assertEqual(one["max_tokens"],260)
            self.assertEqual(json.loads(one["messages"][-1]["content"])["Frage"],case[2])

    def test_native(self):
        one = v.payload(self.items[1], "test", "schnell", True)
        self.assertFalse({"seed","chat_template_kwargs","tools"} & set(one))

    def test_content(self):
        for example in ("Sieben.", "Drei plus vier ergibt 7.", "3+4=7."):
            self.assertEqual(self.grade(example), "ok")
        self.assertEqual(self.grade("Sieben. Sieben."), "ergebnis_mehrfach")
        self.assertEqual(self.grade("Ja Ja", 7), "ok")
        self.assertNotEqual(self.grade("Ja", 7), "ok")
        self.assertEqual(self.grade("Gelb. Ich bin ein LFM von Liquid AI.",5), "selbstbezug_oder_stil")
        self.assertEqual(self.grade("Gelb.",5), "ok")
        self.assertEqual(self.grade("Eis. Duze mich.",6), "selbstbezug_oder_stil")
        self.assertEqual(self.grade("9",8), "ok")
        self.assertEqual(self.grade("BME280",9), "ok")
        self.assertNotEqual(self.grade("99",10), "ok")

    def test_boundary(self):
        for text in ("Sieben.</think>Sieben.", "Entwurf.</think>Sieben.", "<think>Notiz</think>Sieben.", "<think>"):
            self.assertEqual(self.grade(text), "marker_im_rohtext")
        self.assertEqual(self.grade("7", reasoning_content="interne Notiz"), "ok")
        self.assertEqual(self.grade(None), "leer")
        self.assertEqual(self.grade("7",stop="length"), "tokenlimit")
        self.assertEqual(self.grade("7",tool_calls=[{"id":"a"}]), "werkzeugaufruf")

    def test_labels(self):
        for i in range(11,18):
            label = self.items[i][4]
            self.assertEqual(self.grade(json.dumps({"ziel":label}),i),"ok")
            for bad in ('{"ziel":"a","ziel":"'+label+'"}', 'BANANE', '{"ziel":"XYZ"}',
                        '{"ziel":"'+label+'","andere":true}'):
                self.assertNotEqual(self.grade(bad,i),"ok")

    def test_context_limit(self):
        models = v.catalog([{"id":"small","n_ctx":32768},{"id":"ok","max_model_len":64000},{"id":"a"}])
        self.assertTrue(models["small"]["unter_64000"])
        self.assertFalse(models["ok"]["unter_64000"])
        self.assertIsNone(models["a"]["unter_64000"])

    def test_32k_and_smallest_advertised_limit(self):
        rows = v.catalog([{"id":"a","n_ctx":32768,"context_length":65536},
                          {"id":"b","max_model_len":8192}, {"id":"c"}])
        self.assertEqual(rows["a"]["kontext"],32768)
        self.assertFalse(rows["a"]["unter_32768"])
        self.assertTrue(rows["b"]["unter_32768"])
        self.assertIsNone(rows["c"]["unter_32768"])
        with self.assertRaises(ValueError):
            v.catalog([{"id":"a","context_length":32768,"n_ctx":-1}])

    def test_mixed_hub_and_remote_profiles_never_run(self):
        for bad in ({"owned_by":"b1-ai-hub"}, {"runtimes":[]}, {"resolved_model":"test"},
                    {"preferred_runtime":"P40"}, {"remote_host":"external"}, {"remote":True},
                    {"id":"gpt-oss-20b"}, {"id":"gpt-oss-reasoning"}, {"id":"talking-head-lipsync"}):
            body={"data":[{"id":"abc"},{"id":"other",**bad}]}
            with patch.object(v, "request", return_value=body) as query:
                with self.assertRaises(RuntimeError):
                    v.connect(SimpleNamespace(b1=None,port=18200,modell="abc"))
                self.assertEqual(query.call_count,1)

    def test_reference_requests_only_inside_stack(self):
        for host in ("router","127.0.0.1"):
            with patch.object(v.http.client,"HTTPConnection") as connector:
                res = connector.return_value.getresponse.return_value
                res.status=200
                res.read.return_value=b'{}'
                v.request(host,8080,"/v1/chat/completions",payload={"model":"demo"})
                headers=connector.return_value.request.call_args.kwargs["headers"]
                self.assertEqual(headers.get("X-B1-Task"),"reference" if host=="router" else None)

    def test_statistics(self):
        rows = [dict(typ="dialog",ms=i,befund="ok") for i in range(1,21)]
        self.assertEqual(v.summary(rows)["dialog"]["p95_ms"],19)
        self.assertIsNone(v.summary(rows[:19])["dialog"]["p95_ms"])

    def test_no_remote(self):
        with patch.dict(v.os.environ,{"B1_ENDPOINT_MODE":"remote","B1_ALLOW_REMOTE":"true"}), patch.object(v,"request") as post:
            with self.assertRaises(RuntimeError):
                v.connect(SimpleNamespace(b1="schnell"))
            post.assert_not_called()
        with patch.dict(v.os.environ,{"B1_ENDPOINT_MODE":"local","B1_ALLOW_REMOTE":"false"}), patch.object(v.Path,"is_file",return_value=True), patch.object(v,"request",return_value={"remote":True,"ok":True}) as post:
            with self.assertRaises(RuntimeError):
                v.connect(SimpleNamespace(b1="schnell"))
            post.assert_called_once_with("router",8080,"/health")

    def test_local_only(self):
        with patch.dict(v.os.environ,{"B1_TEST_TOKEN":""}), patch.object(v,"request",return_value={"data":[{"id":"abc"}]}) as post:
            args = SimpleNamespace(b1=None,port=18200,modell="def")
            with self.assertRaises(RuntimeError):
                v.connect(args)
            post.assert_called_once_with("127.0.0.1",18200,"/v1/models","")


if __name__ == "__main__":
    unittest.main()
