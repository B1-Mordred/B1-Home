"""Bounded local worker. File writes use the B1 new-file transaction and a recovery journal."""

import asyncio
import base64
from datetime import datetime
import io
import json
import os
import re
import secrets
import shutil
import time
import zipfile
import aiohttp
from .. import flows, personal as pe, storage, workspace
from ..cameras import situations
from ..initiative import signals
from . import evidence as ev
from .spec import SCHEMA, TABLES, ACTIVE, CLOSED, cost, dump, tools, DAY

ERRORS = (
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    OverflowError,
    OSError,
    TimeoutError,
    RecursionError,
    ArithmeticError,
    zipfile.BadZipFile,
    aiohttp.ClientError,
    *storage.ERRORS,
)


def workbook(result, refs):
    import xlsxwriter

    buf = io.BytesIO()
    with xlsxwriter.Workbook(
        buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
    ) as x:
        header = x.add_format({"bold": True, "bg_color": "#133E50", "font_color": "white"})
        wrap = x.add_format({"text_wrap": True, "valign": "top"})
        tables = [
            (
                "Prüfung",
                ["Stand", "Ergebnis"],
                [("Offen", s) for s in result["issues"]] + [("Befund", s) for s in result["lines"]],
            ),
            ("Auswertung", ["Rechenweg", "Ergebnis"], result["values"]),
            (
                "Varianten",
                ["Option", "Kosten (EUR)", "Zeit (h)", "Risiko", "Nutzen", "Punkte"],
                [
                    [r[k] for k in ("name", "cost", "hours", "risk", "benefit", "points")]
                    for r in result["variants"]
                ],
            ),
            (
                "Belege",
                ["Datei", "Fundstelle", "Version"],
                [(r["name"], r["location"], r["hash"]) for r in refs],
            ),
        ]
        for name, labels, rows in tables:
            if not rows:
                continue
            sheet = x.add_worksheet(name)
            sheet.freeze_panes(1, 0)
            sheet.set_column(0, len(labels) - 1, 26)
            if name == "Prüfung":
                sheet.set_column(1, 1, 86)
            for i, record in enumerate([labels, *rows]):
                for j, v in enumerate(record):
                    if type(v) in (float, int):
                        sheet.write_number(i, j, v)
                    else:
                        sheet.write_string(i, j, v, wrap if i else header)
                sheet.set_row(
                    i, 24 if not i else min(390, 19 * (1 + max(len(str(v)) for v in record) // 38))
                )
            sheet.autofilter(0, 0, len(rows), len(labels) - 1)
    raw = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if z.testzip() or "xl/worksheets/sheet1.xml" not in z.namelist():
            raise ValueError()
    return raw


def window(q, now):
    h = datetime.fromtimestamp(now, pe.ZONE).hour
    a, b = q["fromHour"], q["toHour"]
    return a == b or (a <= h < b if a < b else h >= a or h < b)


def observation(front, p, q):
    rooms = getattr(front, "rooms", None)
    if not rooms or not rooms.enabled:
        return ""
    for stream in tuple(rooms.live):
        g = stream.grant
        if g.scope.project != p or g.cap != 4 or g.device != q["device"]:
            continue
        try:
            stream.check("events")
            stream.check("detect")
        except ValueError:
            continue
        if time.monotonic() - stream.updated > situations.STALE:
            continue
        if any(o["label"] == q["target"] and o["hits"] >= 3 and o["score"] >= 0.65 for o in stream.seen):
            return g.device
    return ""


class Runner:
    def __init__(self, d):
        self.d, self.db = d, d.db
        self.enabled = os.getenv("B1_DELEGATION_ENABLED", "true") == "true" and not d.front.remote
        self.running = {}
        self.status = {}
        self.voices = {}
        self.index = 0
        self.db.executescript(SCHEMA)
        from ..standing import Standing
        self.standing=Standing(self)
        with self.db:
            # Even a power loss between fsync and the SQL commit may not cause an automatic rerun.
            for row in self.db.execute(
                "SELECT id,state,spec FROM mandates WHERE state IN ('Bereit','Wartet','Läuft')"
            ).fetchall():
                q = json.loads(row["spec"])
                if row["state"] == "Läuft" or not (
                    q["cap"] == 4
                    and q["restart"]
                    and self.enabled
                    and d.automation
                    and not d.policy.stopped
                ):
                    self.db.execute(
                        "UPDATE mandates SET state='Pausiert',rev=rev+1,last='Neustart. Bitte prüfen.' WHERE id=?",
                        (row["id"],),
                    )
            self.db.execute("UPDATE mandate_runs SET status='Ablage prüfen' WHERE status='Vorgemerkt'")

    def get(self, p, i):
        row = self.db.execute(
            "SELECT * FROM mandates WHERE id=? AND project=?", (pe.integer(i, 1), p)
        ).fetchone()
        if not row:
            raise ValueError()
        row = dict(row)
        row["spec"] = json.loads(row["spec"])
        row["steps"] = json.loads(row["steps"])
        return row

    def log(self, p, i, text):
        self.db.execute(
            "INSERT INTO mandate_log(project,job,stamp,detail) VALUES(?,?,?,?)",
            (p, i, int(time.time()), text[:900]),
        )
        self.db.execute(
            """DELETE FROM mandate_log WHERE project=? AND id NOT IN
            (SELECT id FROM mandate_log WHERE project=? ORDER BY id DESC LIMIT 300)""",
            (p, p),
        )

    def stop(self, p, i=None, state="Pausiert", until=0):
        if i is None:
            self.standing.stop(p)
        ids = (
            [i]
            if i
            else [r[0] for r in self.db.execute("SELECT id FROM mandates WHERE project=?", (p,))]
        )
        for j in ids:
            task = self.running.get(j)
            if task and not task.done():
                task.cancel()
            self.status.pop(j, None)
            row = self.get(p, j)
            if row["state"] in CLOSED:
                continue
            target = "Wartet" if until and row["state"] in ACTIVE else state
            self.db.execute(
                "UPDATE mandates SET rev=rev+1,state=?,after=?,last=? WHERE project=? AND id=?",
                (target, until, target + (" bis " + pe.stamp(until) if until else ""), p, j),
            )
            self.log(p, j, target + (" bis " + pe.stamp(until) if until else ""))
        for s in self.d.front.sessions.values():
            if s.get("project") == p:
                s.pop("demo55", None)
                if s.get("deskPending") and s["deskPending"][3] == "mission":
                    s.pop("deskPending", None)
        self.voices.pop(p, None)
        self.d.revision[p] = self.d.revision.get(p, 0) + 1

    def erase(self, p):
        self.stop(p)
        self.standing.erase(p)
        for t in TABLES:
            self.db.execute(f"DELETE FROM {t} WHERE project=?", (p,))
        self.db.execute("DELETE FROM alerts WHERE project=? AND title='Kontrollzentrum'", (p,))

    def require(self, p, q, draft=False, *, copy=False):
        if (
            not self.enabled
            or self.d.policy.stopped
            or self.d.initiative.private(p)
            or self.d.front.remote
        ):
            raise ValueError()
        level = 1 if draft else q["cap"]
        if not draft and (level < 2 or level >= 3 and not (self.d.automation and self.d.writes)):
            raise ValueError()
        confirmed_copy = copy and q["cap"] == 2 and q["kind"] != "routine"
        require = self.d.policy.manual_require if draft or confirmed_copy else self.d.policy.require
        for k in tools(q):
            require(p, k, level)
        if q["kind"] == "routine":
            from ..partner import practice

            practice.check(self.d, p, q)
        if q["kind"] == "tests" and not self.d.python:
            raise ValueError()
        if q["trigger"] == "object" and q["target"] not in situations.OBJECTS:
            raise ValueError()
        if q["goal"]:
            ev.goal(self.d, p, q["goal"])

    def pressure(self, q, now, manual=False, written=False):
        if not window(q, now):
            return "Außerhalb des Arbeitsfensters"
        if not manual and (
            not self.d.front.governor.idle()
            or self.d.plan.executing
            or self.d.issuing
            or getattr(getattr(self.d.front, "speakers", None), "busy", False)
        ):
            return "Bedienung, Sprache oder anderer Auftrag hat Vorrang"
        view = self.d.front.governor.view()
        if view.get("cpu") is None or view["cpu"] > q["cpu"]:
            return "CPU-Auslastung prüfen"
        if (view.get("gpu", {}).get("busy") or 0) > q["gpu"]:
            return "GPU-Auslastung"
        if (view.get("free") or 0) < q["ram"]:
            return "RAM-Reserve"
        if (
            shutil.disk_usage(self.d.files.root).free
            < (q["reserve"] + (0 if written else q["output"])) * 1024**2
        ):
            return "Speicherreserve"
        return ""

    def event(self, p, q, now):
        day = signals.local(now).date().isoformat()
        mode = q["trigger"]
        if mode in ("once", "change"):
            return mode
        if mode == "daily":
            return day
        if mode == "service":
            missing = signals.service_state(self.d.front)
            return (
                "service/" + day
                if any(missing.get(k) is False for k in self.d.initiative.failed_twice)
                else ""
            )
        if mode == "meeting":
            rows = self.db.execute(
                "SELECT * FROM cards WHERE project=? AND kind='event' AND done=0 LIMIT 500", (p,)
            )
            from .. import calendar12

            events = calendar12.events([pe.unpack(r) for r in rows], now, now + DAY)
            return next((f"termin/{e['id']}/{e['due']}" for e in events if now < e["due"]), "")
        if mode == "object":
            return "object/" + day if observation(self.d.front, p, q) else ""
        raise ValueError()

    def plan(self, p, row, source):
        previous = self.db.execute(
            "SELECT hashes FROM mandate_runs WHERE project=? AND job=? ORDER BY id DESC LIMIT 1",
            (p, row["id"]),
        ).fetchone()
        return ev.assess(
            row["spec"], source, row["steps"], json.loads(previous[0]) if previous else None
        )

    def verify(self, p, row, now, source, event, written=False):
        current = self.get(p, row["id"])
        q = current["spec"]
        self.require(p, q)
        if (
            current["state"] != "Läuft"
            or current["rev"] != row["rev"]
            or current["epoch"] != self.d.policy.view(p)["epoch"]
            or now >= q["due"]
            or current["used"] > q["limit"]
            or self.pressure(q, now, written=written)
            or self.event(p, q, now) != event
            or ev.capture(self.d, p, q)["signature"] != source["signature"]
        ):
            raise ValueError("Voraussetzungen geändert")

    def publish(self, p, row, source, result, outputs, token, now, repeat, manual=False):
        """Reserve a version in SQL before any new file. No existing file is replaced."""
        i = row["id"]
        q = row["spec"]
        deadline = time.monotonic() + q["seconds"] if manual else row["deadline"]

        def recheck(written=False):
            stamp = int(time.time())
            if manual:
                self.require(p, q, copy=True)
                self.d.policy.manual_require(p, "files", 2)
                if (
                    q["due"] <= stamp
                    or self.pressure(q, stamp, True, written)
                    or source["signature"] != ev.capture(self.d, p, q)["signature"]
                ):
                    raise ValueError()
            else:
                self.verify(p, row, stamp, source, row["event"], written)
            if time.monotonic() >= deadline or time.time() >= q["due"]:
                raise TimeoutError()

        text = ev.summary(result)
        issues = result["issues"]
        if not issues and (
            result.get("pending") or q["kind"] == "cad" and set(outputs) != {"step", "xlsx"}
        ):
            raise ValueError()
        if issues:
            outputs = {}
        if not issues:
            outputs["txt"] = text.encode()
            if q["kind"] in ("compare", "sheet"):
                outputs["xlsx"] = workbook(result, source["refs"])
        if (
            any(not 0 < len(blob) <= workspace.LIMIT for blob in outputs.values())
            or sum(map(len, outputs.values())) > q["output"] * 1024**2
        ):
            raise ValueError()
        if not self.d.writes or any(
            x not in ("txt", "xlsx", "step")
            and (
                q["kind"] != "routine"
                or not re.fullmatch(
                    r"(?:[1-9]|10)\.(?:txt|xlsx|docx|pptx|pdf|step|stl|scad|fcstd|json|md)", x
                )
            )
            for x in outputs
        ):
            raise ValueError()
        base = f"Ergebnisse/Projekt-{i}-{secrets.token_hex(8)}"
        files = {base + ("-" if "." in fmt else ".") + fmt: blob for fmt, blob in outputs.items()}
        changes = [dict(path=k, sha=workspace.digest(v)) for k, v in files.items()]
        with self.db:
            rid = self.db.execute(
                """INSERT INTO mandate_runs(project,job,stamp,status,report,hashes,files,actions,token)
                VALUES(?,?,?,'Vorgemerkt',?,?,?,?,?)""",
                (p, i, now, text, dump(source["signature"]), dump(changes), cost(q), token),
            ).lastrowid
        written = []
        try:
            recheck()
            if files:
                plan = dict(
                    sources=source["signature"]["files"], moves=[], jobs=[({}, dict(enumerate(files)))]
                )
                written = flows.publish(self.d.files, p, plan, files)
                if written != changes:
                    raise ValueError()
                flows.check_undo(self.d.files, p, written)
                recheck(True)
            outcome = "Prüfung offen" if issues else "Geprüft"
            state = (
                "Wartet"
                if repeat and row["used"] + cost(q) <= q["limit"]
                else ("Prüfen" if issues else "Erledigt")
            )
            detail = (
                outcome + " · " + (issues[0] if issues else f"Neue Dateien {len(files)} · Stand #{rid}")
            )
            with self.db:
                self.db.execute("UPDATE mandate_runs SET status=? WHERE id=?", (outcome, rid))
                self.db.execute(
                    """UPDATE mandates SET state=?,last=?,rev=rev+1,seen=?,after=?,failures=0,used=? WHERE project=? AND id=?""",
                    (state, detail, token, now + 300, row["used"], p, i),
                )
                self.log(p, i, detail + " · " + str(row["used"]) + "/" + str(q["limit"]) + " Aktionen")
                if issues or not q["quiet"]:
                    self.notify(p, now)
        except Exception:
            if written:
                flows.revert(self.d.files, p, written)
            with self.db:
                self.db.execute("DELETE FROM mandate_runs WHERE id=?", (rid,))
            raise
        self.d.revision[p] = self.d.revision.get(p, 0) + 1
        self.status.pop(i, None)

    def notify(self, p, now):
        if not self.db.execute(
            "SELECT 1 FROM alerts WHERE project=? AND title='Kontrollzentrum' AND seen=0", (p,)
        ).fetchone():
            self.db.execute(
                "INSERT INTO alerts(project,created,title,body) VALUES(?,?,'Kontrollzentrum',?)",
                (p, now, "Ein Projektbericht liegt zur Prüfung auf B1 vor."),
            )
            self.db.execute(
                "DELETE FROM alerts WHERE project=? AND id NOT IN (SELECT id FROM alerts WHERE project=? ORDER BY id DESC LIMIT 100)",
                (p, p),
            )

    async def perform(self, p, row, source, result):
        q = row["spec"]
        if result["issues"]:
            return {}
        if q["kind"] == "routine":
            from ..partner import practice

            return await practice.execute(
                self.d,
                p,
                row,
                result,
                lambda: self.verify(p, row, int(time.time()), source, row["event"]),
            )
        if q["kind"] == "tests":
            data = {k: v.decode("utf-8-sig") for k, v in source["docs"].items()}
            response = await flows.worker(dict(mode="checkTests", files=data))
            result["pending"] = False
            if response["ok"] is not True:
                result["issues"].append(
                    "Test fehlgeschlagen. Betroffene Tests und den letzten geprüften Stand vergleichen."
                )
            result["lines"].append(
                "Isolierter Testlauf · " + ("bestanden" if response["ok"] is True else "fehlgeschlagen")
            )
            for line in response["report"].splitlines()[:24]:
                if not ev.blocked(line):
                    result["lines"].append(line[:145])
        elif q["kind"] == "cad":
            model, _ = ev.cad_plan(next(iter(source["docs"].values())), q)
            response = await flows.worker(
                dict(mode="cad", spec=model, formats=["step", "xlsx"], title="CAD-Variante")
            )
            data = {k: base64.b64decode(v, validate=True) for k, v in response["outputs"].items()}
            if (
                set(data) != {"step", "xlsx"}
                or not data["step"].startswith(b"ISO-10303-21")
                or not zipfile.is_zipfile(io.BytesIO(data["xlsx"]))
            ):
                raise ValueError()
            result["lines"].append(
                "Geometrie in FreeCAD geprüft. Belastbarkeit und Toleranzen separat verifizieren."
            )
            result["pending"] = False
            result["lines"] = [
                s.replace(" · Laufprüfung erforderlich", " · Geometrie geprüft")
                if s.startswith("Kriterium · ")
                else s
                for s in result["lines"]
            ]
            return data
        if q["kind"] == "tests" and not result["issues"]:
            result["lines"] = [
                s.replace(" · Laufprüfung erforderlich", " · Testlauf bestanden")
                if s.startswith("Kriterium · ")
                else s
                for s in result["lines"]
            ]
        return {}

    def update(self, p, row, state, reason, delay=0, failures=None):
        with self.db:
            self.db.execute(
                """UPDATE mandates SET state=?,last=?,rev=rev+1,after=?,failures=?
                     WHERE id=? AND project=?""",
                (
                    state,
                    reason,
                    int(time.time()) + delay,
                    row["failures"] if failures is None else failures,
                    row["id"],
                    p,
                ),
            )
            self.log(p, row["id"], reason)
            if state in ("Fehler", "Abgelaufen", "Pausiert"):
                self.notify(p, int(time.time()))
        self.d.revision[p] = self.d.revision.get(p, 0) + 1
        self.status.pop(row["id"], None)

    async def evaluate(self, p, i):
        row = self.get(p, i)
        now = int(time.time())
        q = row["spec"]
        if row["state"] not in ACTIVE or row["state"] == "Läuft":
            return
        if now >= q["due"]:
            self.update(p, row, "Abgelaufen", "Frist erreicht. Keine weitere Ausführung.")
            return
        if now < max(q["start"], row["after"]):
            return
        if self.d.initiative.private(p):
            self.status[i] = "Privates Gespräch"
            return
        try:
            self.require(p, q)
            if q["cap"] < 3 or row["epoch"] != self.d.policy.view(p)["epoch"]:
                raise ValueError()
        except ERRORS:
            self.update(p, row, "Pausiert", "Freigabe erneut prüfen.")
            return
        if row["used"] + cost(q) > q["limit"]:
            self.update(p, row, "Prüfen", "Aktionsgrenze erreicht.")
            return
        clock = time.monotonic()
        try:
            reason = self.pressure(q, now)
            if reason:
                self.status[i] = reason
                return
            event = self.event(p, q, now)
            if not event:
                self.status[i] = "Wartet auf das vereinbarte Ereignis"
                return
            source = ev.capture(self.d, p, q)
            if q["kind"] == "tests" and ev.fingerprint(source["signature"]["files"]) != q["pinned"]:
                self.update(p, row, "Pausiert", "Testquellen geändert. Neuen Auftrag freigeben.")
                return
            reason = ""
            linked = source["signature"]["goal"]
            if source["missing"]:
                reason = "Wartet auf Datei oder Index · " + ", ".join(source["missing"])
            elif linked and linked["todo"]:
                reason = "Zielschritt offen · " + linked["todo"][0]
            elif len(row["steps"]) < len(q["milestones"]):
                reason = "Rückmeldung fehlt · " + q["milestones"][len(row["steps"])]
            if reason:
                self.status.pop(i, None)
                if reason[:500] != row["last"] or row["state"] != "Wartet":
                    self.update(p, row, "Wartet", reason[:500])
                    with self.db:
                        self.notify(p, now)
                return
            if q["trigger"] == "once" and q.get("baseline") != ev.baseline(source):
                self.update(p, row, "Pausiert", "Grundlage geändert. Aktuellen Stand erneut freigeben.")
                return
            token = ev.fingerprint(
                [event, source["signature"] if q["trigger"] in ("change", "once") else "", row["steps"]]
            )
            if self.db.execute(
                "SELECT id FROM mandate_runs WHERE project=? AND job=? AND token=?", (p, i, token)
            ).fetchone():
                self.status[i] = "Dieser Stand wurde bereits bearbeitet"
                return
            row.update(used=row["used"] + cost(q), rev=row["rev"] + 1, state="Läuft", event=event)
            with self.db:
                self.db.execute(
                    "UPDATE mandates SET state='Läuft',rev=?,used=? WHERE project=? AND id=?",
                    (row["rev"], row["used"], p, i),
                )
                self.log(
                    p,
                    i,
                    "Gestartet · Stufe " + str(q["cap"]) + " · " + q["trigger"] + " · " + token[:12],
                )
            self.status.pop(i, None)
            async with asyncio.timeout(q["seconds"]):
                result = self.plan(p, row, source)
                self.verify(p, row, int(time.time()), source, event)
                outputs = await self.perform(p, row, source, result)
                await asyncio.sleep(0)
                self.verify(p, row, int(time.time()), source, event)
                if time.monotonic() - clock >= q["seconds"]:
                    raise TimeoutError()
                row["deadline"] = clock + q["seconds"]
                self.publish(
                    p, row, source, result, outputs, token, int(time.time()), q["trigger"] != "once"
                )
                self.d.partner.measure(p, "Auftrag · " + q["kind"], clock, not result["issues"])
        except asyncio.CancelledError:
            if self.db.execute(
                "SELECT 1 FROM mandates WHERE project=? AND id=? AND state='Läuft'", (p, i)
            ).fetchone():
                self.update(p, row, "Pausiert", "Unterbrochen. Freigabe prüfen.")
            raise
        except ERRORS:
            self.d.partner.measure(p, "Auftrag · " + q["kind"], clock, False)
            latest = self.get(p, i)
            if latest["rev"] != row["rev"] or latest["state"] not in ACTIVE:
                return
            n = latest["failures"] + 1
            final = n >= 3 or latest["used"] + cost(q) > q["limit"]
            self.update(
                p,
                latest,
                "Fehler" if final else "Wartet",
                f"Prüfung {n} fehlgeschlagen. Quellen, Zeitbudget und Dienst kontrollieren."
                + (
                    " Ausführung gestoppt." if final else " Erneuter Versuch frühestens in fünf Minuten."
                ),
                0 if final else 300,
                n,
            )

    async def tick(self):
        for p, (until, *_) in list(self.voices.items()):
            if time.monotonic() >= until:
                self.voices.pop(p, None)
        if not self.enabled or self.d.policy.stopped or self.running:
            return
        now = int(time.time())
        if now - getattr(self, "cleaned", 0) > 3600:
            with self.db:
                self.db.execute(
                    "UPDATE mandate_runs SET files='[]' WHERE stamp<? AND files<>'[]'", (now - 7 * DAY,)
                )
            self.cleaned = now
        for i, p, data in self.db.execute(
            "SELECT id,project,spec FROM mandates WHERE state IN ('Prüfen','Fehler','Pausiert')"
        ).fetchall():
            if json.loads(data)["due"] <= now:
                self.update(p, self.get(p, i), "Abgelaufen", "Frist erreicht. Keine weitere Ausführung.")
        if not self.d.automation:
            return
        rows = self.db.execute(
            """SELECT id,project FROM mandates WHERE state IN ('Wartet','Bereit')
               ORDER BY id<=?,id LIMIT 8""",
            (self.index,),
        ).fetchall()
        for i, p in rows:
            self.index = i
            if self.d.policy.stopped:
                return
            job = asyncio.create_task(self.evaluate(p, i))
            self.running[i] = job
            try:
                await job
            except asyncio.CancelledError:
                if asyncio.current_task().cancelling():
                    raise
            finally:
                self.running.pop(i, None)
            await asyncio.sleep(0)

    async def loop(self):
        while True:
            await asyncio.sleep(15)
            try:
                await self.tick()
            except ERRORS:
                self.d.error = "Kontrollzentrum prüfen."
