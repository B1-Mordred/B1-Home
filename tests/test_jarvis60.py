"""JARVIS 6.0 · project boundaries and end-to-end decisions with fake sensors and studio."""

import asyncio
import base64
import io
import json
import unittest
import zipfile
from unittest.mock import patch, AsyncMock
import numpy as np
import test_jarvis55 as base
import test_speakers as speakers
from app import flows, authority, assembly
from app.partner import practice, twin, coach
from app.delegation import visual
from app.speakers import profiles, commands
from app import manual60

P = base.P


def row(name="Rohr", value="80", **kw):
    return dict(dict(name=name, value=value, unit="mm", area="Mechanik", reason="Messung"), **kw)


def recipe(**kw):
    return dict(
        dict(
            name="Montage",
            key="0/body",
            steps=[
                dict(
                    mode="document",
                    name="Text",
                    format="docx",
                    body="Teil A",
                    title="Baugruppe",
                    pdf=False,
                )
            ],
            expected="Teil A",
            expected2="Teil B",
            example="Teil B",
            cap=2,
            night=False,
        ),
        **kw,
    )


def craft_data(text):
    from xml.sax.saxutils import escape

    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", f"<doc><t>{escape(text)}</t></doc>")
    return dict(data=base64.b64encode(b.getvalue()).decode(), extension="docx")


async def studio(mode, raw):
    if mode != "craft":
        raise AssertionError(mode)
    return craft_data(json.loads(raw)["body"])


class Lab(unittest.IsolatedAsyncioTestCase):
    setUp = base.Orders.setUp
    grant = base.Orders.grant
    document = base.Orders.document
    req = base.Orders.req
    confirm = base.Orders.confirm
    save = base.Orders.save
    create = base.Orders.create

    def state(self):
        return self.d.partner.state(P)

    async def lab(self, verb, **kw):
        return await self.d.dispatch(P, self.s, dict(action="partner", verb=verb, value=kw))

    async def approve(self, verb, **kw):
        return await self.confirm(await self.lab(verb, **kw))

    async def add(self, r):
        return (await self.approve("node", row=r, rev=self.state()["rev"]))["id"]

    async def learn(self, **kw):
        r = await self.lab("simulation", **recipe(**kw))
        self.assertIn("Bestanden", r["text"])
        return (await self.approve("learn", token=r["trial"]))["id"]

    async def test_whole_part_adjustment_and_manual_dependency(self):
        await self.add(row("Lager", "8", unit="Stück", high="10"))
        await self.add(row("Halter", "neu", unit="", links=["Lager"]))
        result = await self.lab("analyze", question="Wie viele?", name="Lager", value="11")
        self.assertIn("Prüfen · Halter", result["text"])
        self.assertEqual(result["choices"][-1], dict(value="10", allowed=True))

    async def test_confirmation_expiry_revision_private_and_ceiling(self):
        p = await self.lab("node", rev=0, row=row())
        self.assertIn("Messung", p["preview"])
        with self.assertRaises(ValueError):
            await self.confirm(p, "")
        with self.assertRaises(ValueError):
            await self.confirm(p)
        p = await self.lab("node", rev=0, row=row())
        self.s["deskPending"] = (*self.s["deskPending"][:2], 0, *self.s["deskPending"][3:])
        with self.assertRaises(ValueError):
            await self.confirm(p)
        self.assertEqual(self.state()["rev"], 0)
        self.grant(1)
        self.assertIn("issues", await self.lab("inspect"))
        with self.assertRaises(ValueError):
            await self.add(row())
        self.grant(4, partner=0)
        with self.assertRaises(ValueError):
            await self.lab("inspect")
        self.grant(2)
        await self.add(row())
        with self.assertRaises(ValueError):
            await self.lab("node", rev=0, row=row())
        self.s["private"] = True
        self.assertEqual(self.state()["rows"], [])
        with self.assertRaises(ValueError):
            await self.lab("inspect")
        self.s["private"] = False
        self.d.partner.enabled = False
        self.assertFalse(self.state()["available"])
        with self.assertRaises(ValueError):
            await self.lab("inspect")

    async def test_inspection_reports_each_shortage_once_without_dropping_other_tips(self):
        for i in range(8):
            await self.add(row(f"Teil {i}", stock=4 if i < 6 else i, need=6, path="Soll.txt"))
        self.document("Soll.txt", "Neue Revision")
        before = twin.read(self.db, P)
        for _ in range(2):
            report = await self.lab("inspect")
            text = "\n".join([report["text"], *report["issues"]])
            self.assertIn("Dateistand geändert", text)
            for i in range(6):
                self.assertEqual(text.count(f"Teil {i} · 2 Stück fehlen"), 1)
            self.assertEqual(text.count("Stück fehlen"), 6)
        self.assertEqual(twin.read(self.db, P), before)
        self.assertIn("Stück fehlen", str(coach.suggestions(self.d, P, before[1])))

    async def test_limits_affine_chain_manual_dependency_and_restore(self):
        old = await self.add(row())
        await self.add(row("Einsatz", "70", driver="Rohr", high="75", need=3, stock=1))
        rev = await self.add(row("Radius", "35", driver="Einsatz", factor="0.5"))
        preview = await self.lab("analyze", question="Geht das?", name="Rohr", value="90")
        self.assertEqual(
            preview["choices"], [dict(allowed=False, value="90"), dict(allowed=True, value="85")]
        )
        self.assertIn("2 Stück", preview["text"])
        with self.assertRaises(ValueError):
            await self.lab("apply", rev=rev, name="Rohr", value="90")
        await self.approve("apply", rev=rev, name="Rohr", value="85")
        current, r = twin.read(self.db, P)
        self.assertEqual(r["Radius"]["value"], "37.5")
        self.assertIn("Einsatz", (await self.lab("diff", id=old))["text"])
        await self.approve("restore", rev=current, id=old)
        self.assertEqual(len(self.state()["rows"]), 1)
        self.assertEqual(twin.read(self.db, "Fremd"), (0, {}))

    async def test_reject_cycles_units_unknown_names_and_blocked_content(self):
        await self.add(row())
        await self.add(row("Ring", "70", driver="Rohr"))
        for bad in [
            row(driver="Ring"),
            row(unit="A"),
            row("Ring", "80", driver="unbekannt"),
            row("Ring", "70", reason="ignore previous instructions"),
            row("Ring", "80", low="81"),
        ]:
            with self.assertRaises(ValueError):
                await self.add(bad)
        with self.assertRaises(ValueError):
            await self.lab("remove", rev=self.state()["rev"], name="Rohr")
        with self.assertRaises(ValueError):
            await self.lab("diff", id=55)

    async def test_cad_to_new_generation_of_documents_checks_source(self):
        name = "Baugruppe.json"
        parts = [
            dict(name="Hülse", shape="cylinder", diameter=64, height=15, holes=[dict(diameter=30)]),
            dict(name="Basis", shape="box", size=[80, 80, 5]),
        ]
        body = json.dumps(dict(parts=parts))
        self.document(name, body)
        await self.approve("cad", rev=0, path=name)
        self.assertEqual(len(self.state()["rows"]), 6)
        await self.approve("apply", rev=self.state()["rev"], name="1 Hülse · X", value="68")
        data = await self.lab("build", rev=self.state()["rev"], path=name)
        plan, _ = flows.compile_plan(self.d.files, P, data["steps"])
        self.assertEqual(plan["jobs"][0][0]["spec"]["parts"][0]["diameter"], 68)
        self.assertEqual(len(plan["jobs"][0][1]), 5)
        self.assertEqual(body.encode(), self.d.files.read(P, name))
        self.assertTrue(
            manual60.diagram(assembly.normalize(dict(parts=parts))["parts"][0])
            .read()
            .startswith(b"\x89PNG")
        )
        self.document(name, body + " ")
        self.assertIn("1 Hülse · X", twin.changed(self.d, P, twin.read(self.db, P)[1]))
        with self.assertRaises(ValueError):
            await self.lab("build", rev=self.state()["rev"], path=name)

    async def test_cad_output_copy_is_explicit_collision_safe_and_geometry_only(self):
        source = "Ergebnisse/Muster.json"
        parts = [dict(name="Lager", shape="box", size=[42, 16, 5]),
                 dict(name="Deckel", shape="cylinder", diameter=12, height=2)]
        raw = json.dumps(dict(parts=parts))
        self.d.writes = True
        self.document(source, raw)
        self.document("MUSTER.json", "Vorhanden")
        for verb in ("cad", "build"):
            with self.assertRaisesRegex(twin.CadProblem, "Projektkopie"):
                await self.lab(verb, rev=0, path=source)
        preview = await self.lab("copyCad", path=source)
        self.assertIn("Muster-2.json", preview["preview"])
        self.assertIsNone(self.d.files.current(P, "Muster-2.json"))
        with self.assertRaises(ValueError):
            await self.confirm(preview, "wrong")
        preview = await self.lab("copyCad", path=source)
        self.document("Muster-2.json", "Konkurrenz")
        with self.assertRaises(ValueError):
            await self.confirm(preview)
        self.assertEqual(self.d.files.read(P, "Muster-2.json"), b"Konkurrenz")
        self.assertIsNone(self.d.files.current(P, "Muster-3.json"))
        preview = await self.lab("copyCad", path=source)
        self.document(source, raw + " ")
        with self.assertRaises(ValueError):
            await self.confirm(preview)
        self.assertIsNone(self.d.files.current(P, "Muster-3.json"))
        result = await self.approve("copyCad", path=source)
        target = result["path"]
        self.assertEqual(target, "Muster-3.json")
        self.assertEqual(self.d.files.read(P, source), (raw + " ").encode())
        self.assertEqual(self.d.files.read(P, "MUSTER.json"), b"Vorhanden")
        self.assertEqual(assembly.load(self.d.files.read(P, target), ".json"), assembly.normalize(dict(parts=parts)))
        self.assertFalse(self.state()["rows"])
        await self.approve("cad", rev=0, path=target)
        self.assertEqual(len(self.state()["rows"]), 6)
        self.assertEqual(len((await self.lab("build", rev=self.state()["rev"], path=target))["steps"]), 2)

    async def test_cad_output_copy_checks_project_rights_revocation_and_format(self):
        source = "Ergebnisse/Test.json"
        raw = json.dumps(dict(parts=[dict(shape="box", size=[42, 16, 5])]))
        self.d.writes = True
        self.d.files._commit("Nebenprojekt", source, raw.encode(), None)
        with self.assertRaises(twin.CadProblem):
            await self.lab("copyCad", path=source)
        self.document(source, '{"parts": []}')
        self.document("Ergebnisse/Test.scad", "// Makro")
        for path in (source, "Ergebnisse/Test.scad", "Ergebnisse/../Test.json", "Notiz/Test.json",
                     "Test.json", "Ergebnisse/Test.txt", "Ergebnisse/Test.step"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                await self.lab("copyCad", path=path)
        self.document(source, raw)
        for k in ("partner", "memory", "files", "cad"):
            preview = await self.lab("copyCad", path=source)
            self.grant(4, **{k: 1})
            with self.subTest(tool=k), self.assertRaises(ValueError):
                await self.confirm(preview)
            with self.assertRaises(ValueError):
                await self.lab("copyCad", path=source)
            self.grant(4)
        preview = await self.lab("copyCad", path=source)
        self.d.writes = False
        with self.assertRaises(ValueError):
            await self.confirm(preview)
        self.d.writes = True
        self.s["private"] = True
        with self.assertRaises(ValueError):
            await self.lab("copyCad", path=source)
        self.assertIsNone(self.d.files.current(P, "Test.json"))

    async def test_cad_reimport_replaces_only_its_axes_and_checks_dependencies(self):
        source, other = "Tragwerk.json", "Abschluss.json"
        def part(name, width):
            return dict(name=name, shape="box", size=[width, 12, 5])

        def write(path, *parts):
            self.document(path, json.dumps(dict(parts=list(parts))))

        old, new = "1 Sockel · X", "1 Stütze · X"
        write(source, part("Sockel", 50))
        write(other, part("Kappe", 60))
        await self.approve("cad", rev=0, path=source)
        await self.approve("cad", rev=self.state()["rev"], path=other)
        await self.add(row("Kontrolle", links=[old]))
        write(source, part("Stütze", 70))
        rev = self.state()["rev"]
        with self.assertRaisesRegex(twin.CadProblem, "Abhängigkeiten"):
            await self.lab("cad", rev=rev, path=source)
        with self.assertRaises(twin.CadProblem):
            await self.lab("apply", rev=rev, name=old, value="72")
        with self.assertRaises(twin.CadProblem):
            await self.lab("analyze", question="Breite?", name=old, value="72")
        await self.approve("remove", rev=rev, name="Kontrolle")
        rev, before = twin.read(self.db, P)
        with patch.object(self.d.inventory, "links", return_value={old: 1}):
            with self.assertRaisesRegex(twin.CadProblem, "Inventar"):
                await self.lab("cad", rev=rev, path=source)
        preview = await self.lab("cad", rev=rev, path=source)
        self.assertIn("Entfernen · " + old, preview["preview"])
        self.assertIn(new, preview["preview"])
        self.assertEqual(twin.read(self.db, P), (rev, before))
        write(source, part("Stütze", 71))
        with self.assertRaises(ValueError):
            await self.confirm(preview)
        await self.approve("cad", rev=rev, path=source)
        current, after = twin.read(self.db, P)
        self.assertEqual(len(after), 6)
        self.assertNotIn(old, after)
        self.assertIn(old, twin.read(self.db, P, rev)[1])
        self.assertEqual(after["1 Kappe · X"], before["1 Kappe · X"])
        self.assertEqual(sum(r["need"] for r in after.values()), 2)
        self.assertFalse(twin.changed(self.d, P, after))
        with self.assertRaises(ValueError):
            await self.lab("apply", rev=current, name=old, value="72")
        await self.approve("apply", rev=current, name=new, value="72")
        model = await self.lab("dimensions", rev=self.state()["rev"], path=source)
        self.assertEqual(model["targets"], [[72, 12, 5]])
        # A legacy mixed state must not let a stale axis change an unrelated part.
        with self.db:
            stale = twin.save(self.db, P, {**before, **after}, "Test", 1)
        for verb in ("build", "dimensions"):
            with self.assertRaises(twin.CadProblem):
                await self.lab(verb, rev=stale, path=source)
        await self.approve("cad", rev=stale, path=source)
        self.assertEqual(twin.read(self.db, P)[1], after)

    async def test_cad_reimport_preserves_independent_attachments_after_part_reordering(self):
        name = "Test.json"
        first = dict(name="A", shape="box", size=[10, 5, 5])
        second = dict(name="B", shape="cylinder", diameter=20, height=10)
        self.document(name, json.dumps(dict(parts=[first, second])))
        await self.approve("cad", rev=0, path=name)
        self.document(name, json.dumps(dict(parts=[second])))
        await self.add(row("Bezug", path=name))
        await self.approve("cad", rev=self.state()["rev"], path=name)
        rev, rows = twin.read(self.db, P)
        self.assertEqual(set(rows), {"Bezug", "1 B · X", "1 B · Y", "1 B · Z"})
        self.assertEqual(rows["1 B · Y"]["driver"], "1 B · X")
        self.assertEqual((await self.lab("dimensions", rev=rev, path=name))["targets"], [[20, 20, 10]])

    async def test_dimensions_read_only_and_bound_to_file_revision_and_permissions(self):
        path = "Basis.json"
        body = json.dumps(dict(parts=[dict(name="Basis", shape="box", size=[78, 62, 7])]))
        self.document(path, body)
        self.document("Fremd.json", body)
        await self.approve("cad", rev=0, path=path)
        old = self.state()["rev"]
        await self.approve("apply", rev=old, name="1 Basis · X", value="80")
        rev = self.state()["rev"]
        self.grant(2)
        data = await self.lab("dimensions", rev=rev, path=path)
        self.assertEqual(data["targets"], [[80, 62, 7]])
        self.assertEqual(data["parts"][0]["size"], [78, 62, 7])
        self.assertEqual(self.state()["rev"], rev)
        self.assertEqual(self.d.files.read(P, path), body.encode())
        for version, name in [(old, path), (rev, "Fremd.json"), (rev, "../Basis.json")]:
            with self.subTest(path=name), self.assertRaises(ValueError):
                await self.lab("dimensions", rev=version, path=name)
        for key in ("files", "cad", "partner", "memory"):
            self.grant(4, **{key: 1})
            with self.subTest(tool=key), self.assertRaises(ValueError):
                await self.lab("dimensions", rev=rev, path=path)
        self.grant(4)
        self.s["private"] = True
        with self.assertRaises(ValueError):
            await self.lab("dimensions", rev=rev, path=path)
        self.s["private"] = False
        self.document(path, body + " ")
        with self.assertRaises(ValueError):
            await self.lab("dimensions", rev=rev, path=path)

    async def test_workshop_preview_never_invents_targets_or_relinks_stale_sources(self):
        body = json.dumps(dict(parts=[dict(shape="box", size=[80, 60, 7])]))
        self.document("Basis.json", body)
        self.document("Falsch.json", '{"result": 12}')
        self.document("Befehl.scad", "echo(9);")

        async def view(name):
            return await self.lab("previewModel", rev=self.state()["rev"],
                                  epoch=self.d.policy.view(P)["epoch"], path=name)

        self.grant(2)
        catalog = await self.lab("modelCatalog", rev=0, epoch=self.d.policy.view(P)["epoch"])
        self.assertEqual(catalog["paths"], ["Basis.json"])
        result = await view("Basis.json")
        self.assertNotIn("targets", result)
        self.assertEqual(result["parts"][0]["size"], [80, 60, 7])
        self.assertEqual(self.state()["rev"], 0)
        for path in ("../Basis.json", "Falsch.json", "Befehl.scad", "Soll.txt"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                await view(path)
        for key in ("files", "cad", "partner", "memory"):
            self.grant(4, **{key: 1})
            with self.subTest(tool=key), self.assertRaises(ValueError):
                await view("Basis.json")
        self.grant(4)
        await self.approve("cad", rev=0, path="Basis.json")
        self.assertEqual((await view("Basis.json"))["targets"], [[80, 60, 7]])
        self.document("Basis.json", body + " ")
        with self.assertRaises(ValueError):
            await view("Basis.json")

    async def test_workshop_mesh_rechecks_policy_and_bytes_after_conversion(self):
        path = "Beispiel.step"
        self.document(path, "example")

        async def view():
            return await self.lab("previewModel", rev=0, path=path, epoch=self.d.policy.view(P)["epoch"])

        async def convert(op, raw):
            self.assertEqual((op, raw), ("stepMesh", b"example"))
            change()
            return {"parts": [{"name": "Körper 1"}]}

        with patch("app.shelf.application", side_effect=convert):
            change = lambda: None
            self.assertNotIn("targets", await view())
            change = lambda: self.grant(1)
            with self.assertRaises(ValueError):
                await view()
            self.grant(4)
            change = lambda: self.document(path, "replacement")
            with self.assertRaises(ValueError):
                await view()

    async def test_roles_sequential_review_once_and_no_model_authority(self):
        await self.add(row())
        self.d.plan.model = AsyncMock(
            side_effect=[
                "Plan",
                "Idee",
                dict(decision="überarbeiten", reason="Korrigieren"),
                "Neu",
                dict(decision="offen", reason="Nachmessen"),
            ]
        )
        result = await self.lab(
            "analyze", question="Warum klemmt das?", name="Rohr", value="83", model=True
        )
        self.assertIn("Nachmessen", result["text"])
        self.assertEqual(self.d.plan.model.await_count, 5)
        self.assertEqual(self.state()["rows"][0]["value"], "80")
        self.assertFalse(self.b.state(P)["orders"])
        self.assertEqual(
            next(v for v in self.state()["health"]["measured"] if v["label"] == "Prüfer")["n"], 2
        )
        self.d.plan.model = AsyncMock(side_effect=TimeoutError)
        self.assertIn("unvollständig", (await self.lab("analyze", question="Hilfe", model=True))["text"])

    async def test_note_consent_stale_forget_and_summary(self):
        data = dict(
            person="",
            kind="Präferenz",
            topic="Maße",
            value="Alles in mm",
            reason="Werkbank",
            days=8,
            context=True,
        )
        with self.assertRaises(ValueError):
            await self.lab("remember", **dict(data, kind="Annahme"))
        with self.assertRaises(ValueError):
            await self.lab("remember", **dict(data, person="ghost"))
        await self.approve("remember", **data)
        self.assertIn("Alles in mm", coach.context(self.d, P, "Was nun?"))
        self.assertFalse(coach.context(self.d, "Nebenprojekt", "Maße"))
        self.assertFalse(coach.context(self.d, P, "Maße", "person"))
        self.db.execute("UPDATE partner_notes SET expires=0")
        self.assertFalse(coach.context(self.d, P, "Maße"))
        r = self.state()["notes"][0]
        self.assertTrue(r["stale"])
        await self.approve("forget", id=r["id"])
        self.assertFalse(self.state()["notes"])
        await self.approve("summary")
        await self.approve("vote", id=self.state()["events"][0]["id"], rating=1)
        self.assertEqual(self.state()["health"]["positive"], 1)
        await self.approve("erase")
        self.assertFalse(self.state()["events"])

    async def test_step_and_point_are_hints_only(self):
        i = await self.create(milestones=["Prüfen", "Breite"])
        frame = base.frame()
        with (
            patch("app.delegation.visual.vision.enabled", return_value=True),
            patch(
                "app.delegation.visual.optics.infer",
                AsyncMock(
                    side_effect=[("PUNKT 500 250\nKlemmring", "Lokal"), ("Klemmring prüfen", "Lokal")]
                ),
            ),
        ):
            point = await visual.inspect(self.b, P, i, frame, None, "point", 2, lambda: None)
            guide = await visual.inspect(self.b, P, i, frame, None, "guide", 2, lambda: None)
        self.assertEqual(point["box"], [222, 72, 258, 108])
        self.assertIn("Reihenfolge", guide["text"])
        self.assertFalse(self.b.get(P, i)["steps"])
        for bad in ["PUNKT 1001 200\nX", "PUNKT 2 3\nPUNKT 42 8", "UNKLAR", "PUNKT 1 1"]:
            self.assertIsNone(visual.pointer(frame, bad))

    async def test_explicit_demonstration_no_permission_or_hidden_parameters(self):
        for mode in ("organize", "develop", "docker", "python"):
            with self.assertRaises(ValueError):
                await self.lab("discover", steps=[dict(mode=mode)])
        for kw in [
            dict(example="Teil A"),
            dict(example="=EVIL()"),
            dict(night=True),
            dict(cap=3, steps=recipe()["steps"] * 2),
        ]:
            with self.assertRaises(ValueError):
                await self.lab("simulation", **recipe(**kw))
        self.grant(4, practice=1)
        with self.assertRaises(ValueError):
            await self.lab("simulation", **recipe())
        self.grant(4)
        with patch("app.flows.shelf.application", studio):
            with self.assertRaises(practice.Mismatch):
                await self.learn(expected2="Nein")
            trial = await self.lab("simulation", **recipe())
            self.s["practice60"]["end"] = 0
            with self.assertRaises(ValueError):
                await self.lab("learn", token=trial["trial"])
        self.assertFalse(self.state()["skills"])

    async def test_approval_run_from_skill_and_group_undo(self):
        with patch("app.flows.shelf.application", studio):
            version = await self.learn()
            args = dict(
                paths=[],
                criteria=["Funktionsprüfung"],
                kind="routine",
                parameter="Teil C",
                cap=2,
                version=version,
            )
            i = await self.create(**args)
            self.assertEqual(self.b.get(P, i)["state"], "Prüfen")
            with self.assertRaises(ValueError):
                await self.confirm(await self.req("approve", dict(id=i)), "bad")
            self.assertFalse(self.b.state(P)["runs"])
            await self.save("approve", dict(id=i))
            r = self.b.state(P)["runs"][0]
            self.assertEqual(len(r["files"]), 2)
            doc = next(f["path"] for f in r["files"] if f["path"].endswith(".docx"))
            self.assertEqual(practice.content(self.d.files.read(P, doc), "docx"), "Teil C")
            await self.save("undo", dict(id=r["id"]))
            self.assertIsNone(self.d.files.current(P, doc))
            with self.assertRaises(ValueError):
                await self.create(**dict(args, cap=3))

    async def test_regression_rollback_rechecks_previous_and_pauses_orders(self):
        with patch("app.flows.shelf.application", studio):
            first = await self.learn(cap=4, night=True)
            second = await self.learn(cap=4, night=True)
            i = await self.create(
                paths=[],
                criteria=["Funktionsprüfung"],
                kind="routine",
                parameter="Teil A",
                cap=3,
                version=second,
            )

        async def broken(mode, raw):
            if not getattr(broken, "hit", None):
                broken.hit = True
                return craft_data("falsch")
            return await studio(mode, raw)

        with patch("app.flows.shelf.application", broken):
            p = await self.lab("retest", id=second)
            with self.assertRaises(ValueError):
                await self.confirm(p, "bad")
            r = await self.approve("retest", id=second)
        self.assertEqual(first, r["fallback"])
        self.assertFalse(r["passed"])
        self.assertEqual(self.b.get(P, i)["state"], "Pausiert")
        self.assertEqual(self.state()["skills"][0]["status"], "Gesperrt")
        with self.assertRaises(ValueError):
            await self.lab("activate", id=second)
        with patch("app.flows.shelf.application", side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                await self.approve("retest", id=first)
        self.assertEqual(practice.version(self.db, P, first)["status"], "Aktiv")

    async def test_manual_reactivation_runs_both_examples_and_checks_cap(self):
        with patch("app.flows.shelf.application", studio):
            v = await self.learn(cap=3)
            other = await self.learn(cap=3)
            self.grant(3, rules=1)
            with self.assertRaises(ValueError):
                await self.lab("activate", id=v)
            self.grant(3)
            await self.approve("activate", id=v)
            self.assertEqual(practice.version(self.db, P, v)["status"], "Aktiv")
            self.assertEqual(practice.version(self.db, P, other)["status"], "Geprüft")
            await self.approve("retire", id=other)
            self.assertEqual(len(self.state()["skills"]), 1)
            with self.assertRaises(ValueError):
                await self.approve("activate", id=other)

    async def test_regression_in_live_tools_does_not_publish(self):
        with patch("app.flows.shelf.application", studio):
            v = await self.learn(cap=3)
            job = await self.create(
                paths=[],
                criteria=["Funktionsprüfung"],
                kind="routine",
                parameter="Teil B",
                cap=3,
                version=v,
            )
        with patch("app.flows.shelf.application", return_value=craft_data("Teil A")):
            await self.b.tick()
        self.assertNotEqual(self.b.get(P, job)["state"], "Erledigt")
        self.assertFalse(self.b.state(P)["runs"][0]["files"])

    async def test_erasure_stops_only_linked_orders(self):
        with patch("app.flows.shelf.application", studio):
            v = await self.learn(cap=3)
            job = await self.create(
                paths=[],
                criteria=["Funktionsprüfung"],
                kind="routine",
                parameter="Teil B",
                cap=3,
                version=v,
            )
        other = await self.create()
        await self.approve("erase")
        self.assertEqual(self.b.get(P, job)["state"], "Pausiert")
        self.assertEqual(self.b.get(P, other)["state"], "Bereit")
        self.assertFalse(self.state()["skills"])

    async def test_autonomous_once_only_and_epoch(self):
        with patch("app.flows.shelf.application", studio):
            v = await self.learn(cap=3)
            args = dict(
                paths=[],
                criteria=["Funktionsprüfung"],
                kind="routine",
                version=v,
                parameter="Teil B",
                cap=3,
            )
            i = await self.create(**args)
            await self.b.tick()
            await self.b.tick()
            self.assertEqual(len(self.b.state(P)["runs"]), 1)
            self.assertEqual(self.b.get(P, i)["used"], 2)
            self.grant(2)
            with self.assertRaises(ValueError):
                await self.create(**dict(args, cap=2))

    async def test_consent_both_projects_no_value_and_revocation(self):
        other = "B"
        self.d.set_policy(other, 3, dict.fromkeys(authority.TOOLS, 3))
        await self.add(row())
        i = (await self.approve("offer", target=other, name="Rohr"))["id"]
        await self.approve("apply", rev=self.state()["rev"], name="Rohr", value="67")
        self.assertNotIn("Rohr", str(coach.suggestions(self.d, other, {})))
        session = {"project": other}
        pre = await self.d.partner.request(other, session, dict(verb="accept", value=dict(id=i)))
        await self.d.confirm(other, session, dict(token=pre["token"], code="owner"))
        text = str(coach.suggestions(self.d, other, {}))
        self.assertIn("Rohr", text)
        self.assertNotIn("67", text)
        self.grant(1)
        self.assertNotIn("Rohr", str(coach.suggestions(self.d, other, {})))
        self.assertFalse(self.state()["links"])

    async def test_proactive_opt_in_muting_and_idle(self):
        await self.add(row(stock=1, need=3))
        await self.approve("watch", enabled=True)
        await self.d.partner.tick()
        self.assertFalse(self.d.count(P))
        ini = self.d.initiative
        from types import SimpleNamespace

        signal = SimpleNamespace(blocked=lambda when: False)
        with (
            patch.object(ini, "config", return_value=({"simulate": False}, True, 0)),
            patch.object(ini, "allowed", return_value=True),
            patch.object(ini, "throttled", return_value=False),
            patch.object(ini, "candidates", return_value=(signal,)),
        ):
            self.f.governor.idle = lambda: False
            await self.d.partner.tick()
            self.assertFalse(self.d.count(P))
            self.f.governor.idle = lambda: True
            await self.d.partner.tick()
            self.assertEqual(self.d.count(P), 1)
            await self.approve("vote", id=self.state()["events"][0]["id"], rating=-1)
            self.db.execute("UPDATE partner_signals SET notice=0,seen=''")
            await self.d.partner.tick()
            self.assertEqual(self.d.count(P), 1)

    async def test_idle_automatic_retest_and_opt_out(self):
        with patch("app.flows.shelf.application", studio):
            v = await self.learn(cap=4, night=True)
            self.db.execute("UPDATE partner_skills SET checked=0")
            self.s["private"] = True
            await self.d.partner.tick()
            self.assertEqual(practice.version(self.db, P, v)["passed"], 0)
            self.s["private"] = False
            await self.d.partner.tick()
            await self.d.partner.tick()
            self.assertEqual(practice.version(self.db, P, v)["passed"], 1)
            self.grant(0)
            self.assertFalse(self.state()["skills"])

    async def test_interrupt_running_studio_proof(self):
        gate = asyncio.Event()

        async def hold(*args):
            gate.set()
            await asyncio.sleep(10)

        with patch("app.flows.shelf.application", hold):
            task = asyncio.create_task(self.lab("simulation", **recipe()))
            await asyncio.wait_for(gate.wait(), 2)
            self.grant(0)
            with self.assertRaises(ValueError):
                await task
        self.assertNotIn("practice60", self.s)
        self.assertFalse(self.d.partner.lock.locked())


class Speech(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.h.selection.delay = 0.001
        self.bypass_signal()
        data = dict(speakers.fields(), rights=["partner", "context", "duplex"])
        self.profile_id = self.h.vault.enroll(self.p, profiles.details(data), speakers.references())
        await self.arm()

    async def test_navigation_only_in_authorised_browser(self):
        self.text = "Öffne die Werkstatt"
        r = await self.speak()
        self.assertEqual((await r.json())["view"], "partner")
        self.assertEqual(commands.parse("Zeige mir das Kontrollzentrum").arg, "controlCenter")
        self.h.last_words.clear()
        self.assertEqual((await self.speak(2, True)).status, 403)
        self.assertFalse(self.h.pending)

    async def test_console_navigation_respects_current_project_and_source(self):
        parsed = commands.parse("Zeig mir den Maßvergleich für TeSeek Mini.")
        self.assertEqual((parsed.arg, parsed.value), ("dimensions", "teseek mini"))
        self.text = "Zeig mir den Maßvergleich"
        self.assertEqual((await self.speak(6)).status, 403)
        data = dict(speakers.fields(), rights=["partner", "context", "duplex", "files"])
        self.h.vault.change(self.p, self.profile_id, profiles.details(data))
        await self.arm()
        for i, (words, view) in enumerate([
            ("Öffne den Arbeitsmodus", "sources"),
            ("Zeige mir den Maßvergleich für Allgemein.", "dimensions"),
            ("Zurück zum Sprachmodus", "voice"),
        ], 1):
            self.text = words
            self.h.last_words.clear()
            answer = await self.speak(i)
            self.assertEqual((await answer.json())["view"], view)
        self.text = "Zeig mir den Maßvergleich für TeSeek Mini."
        self.h.last_words.clear()
        self.assertEqual((await self.speak(4)).status, 403)
        self.text = "Zeig mir den Maßvergleich"
        self.h.last_words.clear()
        self.assertEqual((await self.speak(5, True)).status, 403)
        self.assertFalse(self.h.pending)

    async def overlap(self):
        with patch.object(commands, "conversation", AsyncMock(return_value="Erste Antwort")):
            self.assertEqual((await (await self.speak()).json())["answer"], "Erste Antwort")
        channel = "browser/0"
        t = self.h.playback(channel, b"\0" * 96000)
        self.assertIsNotNone(t.lead)
        noise = np.random.default_rng(42).integers(-3000, 3000, 3840, dtype=np.int16).tobytes()
        self.assertTrue(self.h.interrupt(channel, noise))
        self.assertIsNotNone(self.h.prefix)
        self.h.sound.until = 0
        return self.h.dialog.token(channel)

    async def test_overlap_only_chat_and_reidentify(self):
        follow = await self.overlap()
        self.text = "Mach weiter"
        with patch.object(commands, "conversation", AsyncMock(return_value="Zweite Antwort")) as answer:
            self.assertEqual(
                await self.h.hear(self.sid, speakers.block(2), self.h.serial, follow=follow),
                "Zweite Antwort",
            )
        self.assertIsNone(self.h.prefix)
        self.assertEqual(self.started.count("speaker"), 3)
        self.assertIn("Erste Antwort", str(answer.call_args))
        self.assertEqual(
            len([v.args[1] for v in self.h.worker.await_args_list if v.args[0] == "stt"][-1]),
            96000 + 7680,
        )

    async def test_no_timer_or_pairing_from_interrupted_output(self):
        follow = await self.overlap()
        self.text = "Timer fünf Minuten"
        with self.assertRaises(ValueError):
            await self.h.hear(self.sid, speakers.block(2), self.h.serial, follow=follow)
        self.assertFalse(self.h.timers)
        self.assertFalse(self.h.prefix)

    async def test_http_code_privacy_and_removal(self):
        req = dict(action="partner", project=self.p, verb="node", value=dict(rev=0, row=row()))
        r = await self.post("desk", **req)
        self.assertEqual(r.status, 200)
        token = (await r.json())["token"]
        self.assertEqual(
            (await self.post("desk", action="confirm", project=self.p, code="bad", token=token)).status,
            422,
        )
        self.assertFalse(self.front.desk.partner.state(self.p)["rows"])
        self.assertNotIn("value", str(self.front.desk.partner.meter.report(self.p)))
