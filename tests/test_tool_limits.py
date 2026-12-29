"""Function-specific policy checks. No devices, external calls or live model requests."""
from dataclasses import replace
from types import SimpleNamespace
import time
import unittest
from unittest.mock import patch

from app import authority, flows, model_control
from app.cameras import situations
from app.delegation import spec
from app.initiative.settings import DEFAULT
from app.speakers import capabilities
from app.speakers.hub import Access
import test_jarvis3 as actions
import test_self_help as help_cases
import test_speakers as speakers
import test_wled as lights


class Ceilings(unittest.TestCase):
    setUp = actions.Actions.setUp

    def test_each_tool_in_each_layer_and_project(self):
        policy, p = self.d.policy, self.p
        self.assertEqual(len(set(authority.TOOLS)), 41)
        self.assertEqual(set(authority.TOOL_NAMES), set(authority.TOOLS))
        self.assertEqual(len(set(authority.TOOL_NAMES.values())), 41)
        full = dict.fromkeys(authority.TOOLS, 4)
        other = policy.view("Beta")
        for tool in authority.TOOLS:
            for n in range(5):
                with self.subTest(tool=tool, ceiling=n):
                    policy.change(p, 4, {**full, tool:n})
                    self.assertEqual(policy.limit(p, tool), n)
                    policy.require(p, tool, n)
                    if n < 4:
                        with self.assertRaises(authority.Denied) as denied:
                            policy.require(p, tool, n+1)
                        self.assertIn(authority.TOOL_NAMES[tool], str(denied.exception))
                    self.assertTrue(all(policy.limit(p, k) == 4 for k in full if k != tool))
                    policy.change(p, n, full)
                    self.assertEqual(policy.limit(p, tool), n)
                    policy.change(p, 4, full)
                    self.assertEqual(policy.limit(p, tool, n), n)
                    policy.maximum = n
                    self.assertEqual(policy.limit(p, tool), n)
                    policy.maximum = 4
                    self.assertEqual(policy.view("Beta"), other)
        policy.stopped = True
        self.assertTrue(all(policy.limit(p, k) == 0 for k in full))

    def test_confirmed_flow_and_automatic_flow_have_different_thresholds(self):
        desk, p = self.d, self.p
        desk.writes = desk.automation = True
        for mode, tool, extra in (("office", "office", {}), ("cad", "cad", {"formats":["step"]}),
                                  ("virtual", "desktop", {}), ("interactive", "browser", {})):
            for auto, count, needed in ((False, 1, 2), (True, 1, 3), (True, 2, 4)):
                steps = [dict(mode=mode, **extra) for _ in range(count)]
                keys = {"plan", "files", tool}
                self.assertEqual(flows.requirements(steps, auto), (sorted(keys), needed))
                request = dict(kind="flow", steps=steps, auto=auto, cap=needed)
                with self.subTest(mode=mode, auto=auto, count=count):
                    limits = dict.fromkeys(keys, needed)
                    desk.policy.change(p, 4, limits)
                    permitted = desk.ops.intent(p, request, self.s)
                    self.assertEqual(permitted["level"], needed)
                    with self.assertRaises(ValueError):
                        desk.ops.intent(p, dict(request, cap=needed-1), self.s)
                    for key in keys:
                        desk.policy.change(p, 4, {**limits, key:needed-1})
                        with self.assertRaises(authority.Denied):
                            desk.ops.intent(p, request, self.s)
                    desk.policy.change(p, 4, limits)
                    with self.assertRaises(ValueError):
                        desk.ops.require(p, permitted)
        with self.assertRaises(ValueError):
            flows.requirements([dict(mode="develop")], True)

    def test_confirmed_actions_require_each_named_tool(self):
        desk, p = self.d, self.p
        for op, needed, names in (
            (dict(kind="host", verb="status"), 2, {"docker"}),
            (dict(kind="host", verb="linux"), 2, {"desktop"}),
            (dict(kind="pr"), 2, {"github", "git"}),
            (dict(kind="multiPR"), 2, {"github", "git", "files"}),
            (dict(kind="flow", steps=[dict(mode="develop")]), 2, {"git","python","files","plan"}),
            (dict(kind="morning", clock="08:30", workflow=False), 2, {"calendar","tasks","rules","mail"}),
            (dict(kind="morning", clock="08:30", workflow=True), 4, {"calendar","tasks","rules","mail","files"}),
            (dict(kind="workHours", settings=dict(refresh=True)), 4, {"calendar","tasks","rules","plan"}),
        ):
            with self.subTest(op=op["kind"], needed=needed):
                desk.writes = desk.python = True
                policy = dict.fromkeys(names, needed)
                desk.policy.change(p, 4, policy)
                request = dict(op, cap=needed)
                q = desk.ops.intent(p, request, self.s)
                self.assertEqual((q["level"], set(q["tools"])), (needed, names))
                for k in names:
                    desk.policy.change(p, 4, {**policy, k:needed-1})
                    with self.assertRaises(authority.Denied):
                        desk.ops.intent(p, request, self.s)

    def test_project_work_and_household_use_their_own_dependencies(self):
        desk, p = self.d, self.p
        desk.automation = desk.board.enabled = desk.writes = desk.python = True
        desk.world.enabled = desk.life.enabled = desk.partner.enabled = True
        desk.wled.enabled = desk.vacuum.enabled = True
        desk.initiative.enabled = True
        desk.cinema.enabled = True
        self.f.session_valid = lambda s: s is self.s
        mission = dict(kind="tests", trigger="object", target=situations.OBJECTS[0], paths=[], goal="", cap=4)
        self.assertEqual(set(spec.tools(mission)),
                         {"delegation","memory","plan","files","rules","python","cameras","vision"})
        view = dict(mode="auto", feeds=["weather"])
        cases = [
            (4, spec.tools(mission), lambda: desk.board.require(p, mission)),
            (2, ("memory","practice","world"), lambda: desk.world.require(p, 2, "practice")),
            (3, ("terminals","firmware","world","memory"), lambda: desk.world.require(p, 3, "terminals","firmware")),
            (2, ("memory","partner"), lambda: desk.partner.ensure(p, 2, self.s)),
            (2, ("inventory","memory"), lambda: desk.inventory.ensure(p, 2, self.s)),
            (2, ("cinema",), lambda: desk.cinema.access(self.s).check()),
            (4, ("location","research","rules"), lambda: desk.locations.allowed(p, view)),
        ]
        for n, tools, check in cases:
            with self.subTest(tools=tools):
                full = dict.fromkeys(tools, n)
                desk.policy.change(p, 4, full)
                check()
                for key in tools:
                    desk.policy.change(p, 4, {**full, key:n-1})
                    with self.assertRaises(ValueError):
                        check()
        for tools in (("initiative","habits","plan","rules"), ("repairs","home","nodes","rules"),
                      ("household","regulation","home","nodes","rules"), ("roomnet","terminals","home","nodes")):
            full = dict.fromkeys(("world","memory","journey", *tools), 3)
            desk.policy.change(p, 4, full)
            self.assertEqual(desk.life.level(p,*tools), 3)
            for k in full:
                desk.policy.change(p, 4, {**full, k:2})
                self.assertEqual(desk.life.level(p,*tools), 2)
        for key, device in (("wled",desk.wled), ("vacuum",desk.vacuum)):
            full = dict.fromkeys(("home","nodes","rules",key), 4)
            desk.policy.change(p, 4, full)
            self.assertEqual(device.level(p, {"cap":2}), 2)
            self.assertEqual(device.level(p, auto=True), 4)
            for k in full:
                desk.policy.change(p, 4, {**full, k:2})
                self.assertEqual(device.level(p, auto=True), 2)
                self.assertEqual(device.level(p), 4 if k=="rules" else 2)
        for key in ("calendar", "initiative", "rules", None):
            full = dict(calendar=2, initiative=3, rules=3)
            if key:
                full[key] -= 1
            desk.policy.change(p, 4, full)
            self.assertEqual(desk.initiative.allowed(p, dict(DEFAULT, cap=3)), key is None)

    def test_model_preference_never_licenses_a_b1_retest(self):
        desk, p = self.d, self.p
        desk.automation = True
        args = dict(action="modelRetest", config="test", version=0)
        report = dict(config="test", automatic=True, enabled=True, busy=False)
        for plan in range(5):
            desk.policy.change(p, 4, {"plan":plan})
            self.assertEqual(model_control.settings(desk,p)["effective"], (0, 1, 3, 3, 3)[plan])
            if plan < 3:
                with self.assertRaises(authority.Denied):
                    model_control.prepare(desk, p, args, report)
            else:
                self.assertIn("ganz B1", model_control.prepare(desk, p, args, report)[1])
        for bad in (dict(automatic=False), dict(busy=True), dict(enabled=False)):
            with self.assertRaises(ValueError):
                model_control.prepare(desk, p, args, {**report, **bad})
        desk.automation = False
        with self.assertRaises(authority.Denied):
            model_control.prepare(desk, p, args, report)

    def test_room_reading_active_query_and_house_automation(self):
        desk, p = self.d, self.p
        desk.automation = desk.house.enabled = desk.nodes.enabled = True
        desk.adapters.enabled = desk.discovery.enabled = True
        desk.plan.closing = False
        ceiling = dict.fromkeys(("nodes", "home", "house", "rules", "adapters", "plan", "speakers"), 3)
        hub = SimpleNamespace(front=self.f)
        self.f.desk = desk
        ctx = Access(hub, "sid", p, "browser", "test", cap=3, ident="test", rights=("nodes","adapterRead"))
        for low in (*ceiling, None):
            with self.subTest(low=low):
                desk.policy.change(p, 4, {**ceiling, **({low:2} if low else {})})
                desk.house.verify_session(p, self.s, 1)
                self.assertEqual(desk.house.level(p) >= 3, low not in {"nodes","home","house"})
                self.assertEqual(desk.house.auto(p) >= 3, low not in {"nodes","home","house","rules"})
                self.assertEqual(capabilities.permitted(ctx, "nodes"), low not in {"nodes","home","speakers"})
                self.assertEqual(capabilities.permitted(ctx, "adapterRead"), low not in {"nodes","home","speakers","plan","adapters"})
                self.assertEqual(desk.adapters.level(p) >= 3, low not in {"nodes","home","plan","adapters"})
                self.assertFalse(desk.adapters.automatic(p))
        self.assertFalse(capabilities.permitted(replace(ctx, rights=("adapterRead",)), "adapterRead"))
        self.assertFalse(capabilities.permitted(replace(ctx, cap=2), "nodes"))
        self.assertEqual(desk.nodes.level(p, {"cap":2}), 2)
        desk.automation = False
        self.assertEqual((desk.house.level(p), desk.house.auto(p)), (3,0))
        self.s["private"] = True
        with self.assertRaises(ValueError):
            desk.house.verify_session(p, self.s, 1)
        self.assertEqual(desk.nodes.level(p), 0)

    def test_goal_and_profile_previews_need_separate_tools(self):
        desk, p = self.d, self.p
        desk.life.enabled = desk.world.enabled = True
        goal = dict(title="Prüfstück", days=7, weekly=30, minutes=45, steps=["Länge messen"])
        profile = dict(style="neutral", rate=2, learn=False, days=7)
        for action, tool, data in (("goal", "plan", goal), ("profile", "habits", profile)):
            with self.subTest(action=action):
                full = dict.fromkeys(("journey", "world", "memory", tool), 2)
                # Withhold the other tool entirely, even on the allowed path.
                full["habits" if tool == "plan" else "plan"] = 0
                desk.policy.change(p, 4, full)
                preview = desk.life.proof(p, self.s, action, data, int(time.time()))[0]
                self.assertEqual(preview["kind"], action)
                for key in ("journey", "world", "memory", tool):
                    desk.policy.change(p, 4, {**full, key:1})
                    with self.assertRaises(ValueError):
                        desk.life.proof(p, self.s, action, data, int(time.time()))
                    self.assertEqual(desk.life.level(p, tool), 1)
                    desk.policy.change(p, 4, {**full, key:0})
                    self.assertEqual(desk.life.level(p, tool), 0)

    def test_sensor_speech_is_cache_only_even_when_monitoring_is_allowed(self):
        desk, p = self.d, self.p
        adapter = desk.adapters
        desk.automation = desk.discovery.enabled = adapter.enabled = adapter.background = True
        full = dict.fromkeys(("home", "nodes", "plan", "adapters", "rules", "house"), 4)
        for low in (*full, None):
            with self.subTest(low=low):
                desk.policy.change(p, 4, {**full, **({low:3} if low else {})})
                self.assertEqual(adapter.automatic(p), low in ("house", None))
                self.assertEqual(adapter.background_allowed(p), low is None)
        desk.policy.change(p, 4, full)
        row = dict(id="test", name="Messpunkt", room="Labor", active=7, values=["20 Grad"])
        note = {"rev":7, "at":time.monotonic()}
        with patch.object(adapter, "state", return_value={"devices":[row]}), patch.object(adapter, "read") as read:
            self.assertIn("keine frischen", adapter.spoken(p))
            adapter.notes[p, "test"] = note
            self.assertIn("20 Grad", adapter.spoken(p))
            note["at"] -= 91
            self.assertIn("keine frischen", adapter.spoken(p))
            note.update(at=time.monotonic(), rev=6)
            self.assertIn("keine frischen", adapter.spoken(p))
            read.assert_not_called()


class ScheduledLighting(unittest.IsolatedAsyncioTestCase):
    # Reuse the simulated controller and local session from the WLED tests.
    setUp = lights.Lights.setUp
    grant = lights.Lights.grant
    document = lights.Lights.document
    confirm = lights.Lights.confirm
    pair = lights.Lights.pair
    req = lights.Lights.req

    async def test_auto_off_and_timed_scenes_need_different_grants(self):
        await self.pair(cap=4, auto=True)
        self.sim.state["on"] = True  # A saved scene needs an illuminated controller.
        await self.confirm(await self.req("capture", name="abend"))
        for level in (2, 3, 4):
            self.grant(4, rules=level)
            if level < 3:
                with self.assertRaises(ValueError):
                    await self.req("timer", minutes=2)
            else:
                await self.req("timer", minutes=2)
                self.assertIn("ecke", self.l.jobs)
                await self.req("cancel")
            if level < 4:
                with self.assertRaises(ValueError):
                    await self.req("schedule", name="abend", minutes=2)
            else:
                self.assertIn("preview", await self.req("schedule", name="abend", minutes=2))
            self.assertFalse(self.l.jobs)
        self.assertFalse(self.sim.writes)


class ViewAndVoice(speakers.Rig, unittest.IsolatedAsyncioTestCase):
    say = help_cases.Help.say
    chat = help_cases.Help.chat

    async def compare_paths(self, memory):
        self.bypass_signal()
        self.h.selection.delay = .001
        self.i = 0
        desk = self.front.desk
        self.register(rights=["partner", "context", "preferences"])
        desk.set_policy(self.p, 4, {"partner":2, "memory":memory, "speakers":3})
        await self.arm("browser")
        for ask in (self.chat, self.say):
            page = await ask("Zeig mir die Modellwahl")
            self.assertEqual(page.get("setting"), dict(project=self.p, topic="models"))
        db = self.h.vault.db
        self.assertFalse(db.execute("SELECT 1 FROM voice_preferences").fetchone())
        response = await self.say("Antworte mir kurz")
        self.assertFalse(self.up.requests)
        return response["answer"], [r[0] for r in db.execute("SELECT source FROM voice_preferences")]

    # Separate sessions keep the repeated-utterance guard active in both cases.
    async def test_view_only_at_two(self):
        answer, sources = await self.compare_paths(2)
        self.assertIn("Gedächtnis auf 2", answer)
        self.assertEqual(sources, [])

    async def test_only_the_personal_request_saves_a_preference_at_three(self):
        answer, sources = await self.compare_paths(3)
        self.assertIn("kurze antworten", answer)
        self.assertEqual(sources, ["browser"])
