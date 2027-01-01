"""JARVIS 5.5 local dashboard API. Session-bound previews are the only path to grants."""

from datetime import datetime, timedelta
import json
import secrets
import time
from .. import authority, flows, personal as pe, workspace
from . import evidence as ev, lessons, spec
from .runner import Runner, window
from .spec import ACTIVE, CLOSED, DAY, clean, dump, fields, cost

LABELS = {
    "create": "Projektauftrag übernehmen",
    "approve": "Geprüfte Kopie ablegen",
    "resume": "Erneut freigeben",
    "next": "Arbeitsschritt bestätigen",
    "abort": "Auftrag abbrechen",
    "quiet": "Nur bei Problemen melden",
    "undo": "Ausgabegruppe zurücknehmen",
    "remove": "Auftrag und dessen Verlauf löschen",
    "fact": "Projektangabe bestätigen",
    "forget": "Projektangabe löschen",
    "learn": "Geprüfte Auswertung speichern",
    "forgetLesson": "Auswertung entfernen",
    "erase": "Kontrollzentrum für dieses Projekt leeren",
    "take": "Manuell übernehmen",
}


def tomorrow():
    dt = datetime.now(pe.ZONE) + timedelta(days=1)
    return pe.wall(dt.replace(hour=8, minute=0, second=0, microsecond=0, tzinfo=None))


class Board(Runner):
    def local(self, p, s):
        if (
            not self.enabled
            or self.d.front.remote
            or s.get("private")
            or s.get("project") != p
            or self.d.initiative.private(p)
        ):
            raise ValueError()

    def detail(self, p, i):
        row = self.get(p, i)
        q = row["spec"]
        latest = self.db.execute(
            "SELECT id,status,report,hashes,files,stamp FROM mandate_runs WHERE project=? AND job=? ORDER BY id DESC LIMIT 1",
            (p, i),
        ).fetchone()
        source = ev.capture(self.d, p, q)
        assessment = self.plan(p, row, source)
        done = row["steps"]
        changed = bool(latest and json.loads(latest["hashes"]) != source["signature"])
        checked = bool(latest and not changed and latest["status"] == "Geprüft")
        if checked:
            assessment["pending"] = False
        steps = [
            {
                "title": "Quellen und Freigabe prüfen",
                "done": not source["missing"] and not source["signature"]["skipped"],
            }
        ]
        if changed:
            steps.append(dict(title="Geänderte Grundlagen neu abgleichen", done=False))
        if linked := source["signature"]["goal"]:
            steps.extend(dict(title="Ziel · " + v, done=False) for v in linked["todo"])
        for issue in assessment["issues"]:
            if not issue.startswith(("Rückmeldung fehlt", "Zielschritt offen")):
                steps.append(dict(title=issue, done=False))
        steps.extend(dict(title=v, done=j in done) for j, v in enumerate(q["milestones"]))
        steps.append(dict(title=spec.KINDS[q["kind"]], done=checked))
        steps.append(
            dict(
                title="Erfolgskriterien abgleichen",
                done=not assessment["issues"] and checked,
            )
        )
        return dict(
            text=ev.summary(assessment),
            steps=steps,
            options=assessment["variants"],
            relations=assessment["edges"],
            latest=latest["report"] if latest else "",
            changed=changed,
            question=(assessment["issues"] or ["Keine offene Rückfrage."])[0],
        )

    def overview(self, p):
        self.d.policy.manual_require(p, "delegation", 1)
        rows = self.db.execute(
            "SELECT id,state,last,spec FROM mandates WHERE project=? ORDER BY id DESC LIMIT 40", (p,)
        ).fetchall()
        pending = [r for r in rows if r["state"] not in CLOSED]
        return "\n".join(
            [self.briefing(p), "", f"{len(pending)} offene Projektaufträge."]
            + [
                f"#{r['id']} · {json.loads(r['spec'])['title']} · {r['state']} · {self.status.get(r['id']) or r['last']}"
                for r in pending[:10]
            ]
        )

    def briefing(self, p):
        start = int(time.time()) - DAY
        recent = self.db.execute(
            """SELECT job,status,stamp FROM mandate_runs WHERE project=? AND stamp>=?
               ORDER BY id DESC""",
            (p, start),
        ).fetchall()
        good = sum(r["status"] == "Geprüft" for r in recent)
        text = [f"Letzte 24 Stunden · Läufe {len(recent)} · Geprüfte Ergebnisse {good}"]
        text.extend(f"{pe.stamp(r['stamp'])} · #{r['job']} · {r['status']}" for r in recent[:5])
        for r in self.db.execute(
            """SELECT id,state,last,spec,steps FROM mandates WHERE project=? AND
               state IN ('Prüfen','Fehler','Pausiert','Wartet') ORDER BY id DESC""",
            (p,),
        ):
            q = json.loads(r["spec"])
            pending = q["milestones"][len(json.loads(r["steps"])) :]
            if pending:
                tip = "Schritt prüfen · " + pending[0]
            elif r["state"] == "Wartet" and not r["last"].startswith(
                ("Prüfung", "Zielschritt", "Wartet auf Datei")
            ):
                continue
            elif r["state"] == "Prüfen" and q["cap"] == 2:
                tip = "Belege und Ablage prüfen"
            else:
                tip = r["last"]
            text.append(f"#{r['id']} · {q['title']} · {tip}")
            if len(text) >= 14:
                break
        return "\n".join(text)

    def approvals(self, p):
        """Count only offers shown as "Ablage prüfen" in this project's queue."""
        if not self.enabled or self.d.policy.stopped or self.d.initiative.private(p):
            return 0
        recent = self.db.execute(
            "SELECT state,spec FROM mandates WHERE project=? ORDER BY id DESC LIMIT 40", (p,)
        )
        return sum(state == "Prüfen" and json.loads(spec)["cap"] == 2 for state, spec in recent)

    def state(self, p):
        result = dict(
            available=self.enabled,
            orders=[],
            facts=[],
            runs=[],
            lessons=[],
            history=[],
            draft="",
            handoff=0,
            recipe=0,
            goals=[],
            busy=False,
            briefing="",
        )
        if not self.enabled:
            return result
        result["standing"]=self.standing.state(p)
        result["briefing"] = self.briefing(p)
        ids = [
            r[0]
            for r in self.db.execute(
                "SELECT id FROM mandates WHERE project=? ORDER BY id DESC LIMIT 40", (p,)
            )
        ]
        for i in ids:
            row = self.get(p, i)
            row["wait"] = self.status.get(i, "")
            result["orders"].append(row)
        result["busy"] = any(i in self.running for i in ids)
        result["history"] = [
            dict(r)
            for r in self.db.execute(
                "SELECT stamp,job,detail FROM mandate_log WHERE project=? ORDER BY id DESC LIMIT 60",
                (p,),
            )
        ]
        result["facts"] = [dict(r, links=json.loads(r["links"])) for r in ev.facts(self.db, p)]
        result["runs"] = [
            dict(r, files=json.loads(r["files"]))
            for r in self.db.execute(
                "SELECT id,job,stamp,status,files,actions FROM mandate_runs WHERE project=? ORDER BY id DESC LIMIT 60",
                (p,),
            )
        ]
        result["lessons"] = [
            dict(r, spec=json.loads(r["spec"]))
            for r in self.db.execute("SELECT * FROM mandate_lessons WHERE project=? ORDER BY id", (p,))
        ]
        result["goals"] = [
            dict(id=i, title=r["title"])
            for i, k, r, n in self.d.initiative.rules(p)
            if k == "goal" and n < len(r["steps"])
        ]
        if p in self.voices:
            if self.voices[p][0] > time.monotonic():
                _, result["draft"], result["handoff"], result["recipe"] = self.voices[p]
            else:
                self.voices.pop(p, None)
        return result

    def build(self, p, a, now, draft=False):
        q = spec.parse(a, now)
        if q["kind"] == "routine":
            from ..partner import practice

            practice.bind(self.d, p, q)
        self.require(p, q, draft)
        source = ev.capture(self.d, p, q)
        result = ev.assess(q, source, [])
        if q["cap"] >= 3 and q["trigger"] == "once":
            q["baseline"] = ev.baseline(source)
        test_preview = ""
        if q["kind"] == "routine":
            test_preview = "\nGelerntes Verfahren · " + dump(practice.check(self.d, p, q)["recipe"])
        if q["kind"] == "tests":
            if source["missing"] or sum(len(b) for b in source["docs"].values()) > 180000:
                raise ValueError()
            q["pinned"] = ev.fingerprint(source["signature"]["files"])
            for name, b in source["docs"].items():
                body = b.decode("utf-8-sig")
                if ev.blocked(body):
                    raise ValueError()
                test_preview += "\n" + name + "\n" + body
        if q["kind"] == "sheet":
            test_preview += "\nRezept · " + dump(source["signature"]["recipe"])
        detail = (
            spec.description(q) + "\n\nVorschau · keine Ausführung\n" + ev.summary(result) + test_preview
        )
        return q, detail + "\nPrüfstand · " + ev.fingerprint(source["signature"])[:16], result

    def check_run(self, p, i):
        r = self.db.execute(
            "SELECT * FROM mandate_runs WHERE id=? AND project=?", (pe.integer(i, 1), p)
        ).fetchone()
        if not r:
            raise ValueError()
        return r

    def validate(self, p, s, op, a):
        now = int(time.time())
        if op == "erase":
            return (
                "Einstellungen, Aufträge, Lernvorlagen, Angaben und Verlauf entfernen. Ausgabedateien bleiben bestehen.",
                None,
            )
        self.d.policy.manual_require(p, "delegation", 2)
        if op == "create":
            if (
                self.db.execute("SELECT COUNT(*) FROM mandates WHERE project=?", (p,)).fetchone()[0]
                >= 40
            ):
                raise ValueError()
            q, preview, result = self.build(p, a, now)
            return preview, (q, result)
        if op == "fact":
            self.d.policy.manual_require(p, "memory", 2)
            v = ev.make_fact(self.d, p, a)
            return " · ".join(v[1:]), v
        if op == "learn":
            self.teachable(p)
            v = lessons.finalize(self.d, p, s, a)
            proof = lessons.test_spec(json.loads(v[2]))
            lessons.require_active(self.d, p, s)
            return "\n".join((*v[1:], proof)), v
        fields(a, ("id",))
        i = pe.integer(a["id"], 1)
        if op in ("forget", "forgetLesson"):
            table = "mandate_facts" if op == "forget" else "mandate_lessons"
            row = self.db.execute(f"SELECT * FROM {table} WHERE project=? AND id=?", (p, i)).fetchone()
            if not row:
                raise ValueError()
            return dump(dict(row)) + "\nAbhängige Aufträge prüfen.", (table, i)
        if op == "undo":
            r = self.check_run(p, i)
            self.d.policy.manual_require(p, "files", 2)
            changes = json.loads(r["files"])
            if (
                not self.d.writes
                or not changes
                or now - r["stamp"] > 7 * DAY
                or r["status"] != "Geprüft"
            ):
                raise ValueError()
            flows.check_undo(self.d.files, p, changes)
            return "Unveränderte Ausgaben entfernen\n" + "\n".join(
                c["path"] + " · " + c["sha"] for c in changes
            ), changes
        row = self.get(p, i)
        q = row["spec"]
        msg = f"#{i} · {q['title']} · Stand {row['rev']}\n"
        if op == "remove":
            if i in self.running or row["state"] in ACTIVE:
                raise ValueError()
            return msg + "Die Ausgabedateien bleiben erhalten. Die Rücknahme entfällt.", row
        if row["state"] in CLOSED:
            raise ValueError()
        if op in ("abort", "take"):
            return msg + "Die automatische Arbeit endet.", row
        if row["state"] == "Läuft" or now >= q["due"]:
            raise ValueError()
        if op == "quiet":
            return msg + "Stille Hinweise nur bei Problemen.", row
        self.require(p, q, copy=op == "approve")
        source = ev.capture(self.d, p, q)
        if q["kind"] == "tests" and ev.fingerprint(source["signature"]["files"]) != q["pinned"]:
            raise ValueError()
        if op == "next":
            n = len(row["steps"])
            if n >= len(q["milestones"]):
                raise ValueError()
            return msg + q["milestones"][n], row
        if row["used"] + cost(q) > q["limit"]:
            raise ValueError()
        if op == "resume":
            if row["state"] in ACTIVE:
                raise ValueError()
            if q["trigger"] == "once":
                if q["cap"] >= 3:
                    q["baseline"] = ev.baseline(source)
                token = ev.fingerprint(["once", source["signature"], row["steps"]])
                if self.db.execute(
                    "SELECT 1 FROM mandate_runs WHERE project=? AND job=? AND token=?", (p, i, token)
                ).fetchone():
                    raise ValueError("Gleicher Stand bereits geprüft")
            return msg + spec.description(q) + "\n" + ev.summary(
                self.plan(p, row, source)
            ) + "\nAktueller Stand · " + ev.fingerprint(source["signature"]), row
        if op == "approve" and q["cap"] == 2 and row["state"] == "Prüfen" and self.d.writes:
            self.d.policy.manual_require(p, "files", 2)
            result = self.plan(p, row, source)
            if result["issues"] or not window(q, now) or row["after"] > now:
                raise ValueError()
            return msg + ev.summary(result) + "\nNeue Ausgabe · " + spec.KINDS[
                q["kind"]
            ] + "\n" + ev.fingerprint(source["signature"]), (row, source, result)
        raise ValueError()

    def teachable(self, p):
        if not self.d.front.mind.learn:
            raise ValueError()
        for t in ("delegation", "memory", "files", "office"):
            self.d.policy.manual_require(p, t, 2)

    def request(self, p, s, data):
        self.local(p, s)
        op = data["verb"]
        a = data.get("value", {})
        if not isinstance(a, dict):
            raise ValueError()
        from ..standing import VERBS
        if op in VERBS:
            return self.standing.request(p,s,op,a)
        if op == "dry":
            _, text, result = self.build(p, a, int(time.time()), True)
            return dict(text=text, options=result["variants"])
        if op == "end":
            lessons.check_operator(self.d, p, s)
            s.pop("demo55", None)
            return dict(text="Lernen beendet.")
        if op in ("begin", "show"):
            self.teachable(p)
            return (lessons.begin if op == "begin" else lessons.show)(self.d, p, s, a)
        if op in ("detail", "impact", "report"):
            self.d.policy.manual_require(p, "delegation", 1)
            if op == "report":
                return dict(text=self.check_run(p, a["id"])["report"])
            i = pe.integer(a["id"], 1)
            self.require(p, self.get(p, i)["spec"], True)
            r = self.detail(p, i)
            if op == "detail":
                return r
            term = clean(a["term"], 80)
            reasons = [
                f"{f['kind']} · {f['topic']} · {f['value']} · {f['reason']} · {f['source'] or 'Eigene Angabe'} {f['location']}"
                for f in ev.facts(self.db, p)
                if term.casefold() in (f["topic"] + " " + f["value"]).casefold()
            ]
            return dict(
                text="\n".join(reasons + ev.impact(r["relations"], term))
                or "Keine belegte Abhängigkeit gefunden."
            )
        if op not in LABELS:
            raise ValueError()
        detail, _ = self.validate(p, s, op, a)
        token = secrets.token_hex(20)
        payload = dict(
            op=op,
            value=json.loads(dump(a)),
            epoch=self.d.policy.view(p)["epoch"],
            proof=ev.fingerprint(detail),
        )
        s["deskPending"] = (
            p,
            token,
            time.monotonic() + 90,
            "mission",
            payload,
            self.d.revision.get(p, 0),
        )
        return dict(token=token, preview=p + "\n" + LABELS[op] + "\n" + detail, sensitive=True)

    def undo(self, p, r, changes):
        # Keep a bounded, in-memory copy until both the deletion and the journal are committed.
        fs = self.d.files
        backup = {c["path"]: fs.read(p, c["path"]) for c in changes}
        if any(workspace.digest(backup[c["path"]]) != c["sha"] for c in changes):
            raise ValueError()
        try:
            with self.db:
                self.stop(p, r["job"])
                flows.revert(fs, p, changes)
                self.db.execute(
                    "UPDATE mandate_runs SET files='[]',status='Zurückgenommen' WHERE id=? AND project=?",
                    (r["id"], p),
                )
                self.log(p, r["job"], LABELS["undo"] + " · am Gerät bestätigt")
        except Exception:
            for name, blob in backup.items():
                if fs.current(p, name) is None:
                    fs._commit(p, name, blob, None)
            raise

    def commit(self, p, s, payload, data):
        self.local(p, s)
        if self.d.policy.view(p)["epoch"] != payload["epoch"]:
            raise ValueError()
        authority.credentials(self.d.front, data.get("code", ""))
        if payload["op"] in {"watchCreate","watchResume","watchDelete"}:
            return self.standing.confirm(p,payload)
        op, a = payload["op"], payload["value"]
        detail, value = self.validate(p, s, op, a)
        if ev.fingerprint(detail) != payload["proof"]:
            raise ValueError("Vorschau überholt")
        now = int(time.time())
        i = 0
        if op == "approve":
            row, source, result = value
            if row["spec"]["kind"] == "routine":
                return self.d.partner.manual(p, s, row, source, result)
            row["used"] += cost(row["spec"])
            self.publish(p, row, source, result, {}, "owner", now, False, manual=True)
            return dict(text="Überprüft und abgelegt.")
        if op == "undo":
            r = self.check_run(p, a["id"])
            self.undo(p, r, value)
            return dict(text=LABELS[op] + " · bestätigt.", id=r["job"])
        with self.db:
            if op == "erase":
                self.erase(p)
            elif op == "create":
                q, result = value
                state = "Prüfen" if q["cap"] == 2 else "Bereit"
                i = self.db.execute(
                    """INSERT INTO mandates(project,spec,epoch,state,created,last)
                    VALUES(?,?,?,?,?,?)""",
                    (p, dump(q), payload["epoch"], state, now, (result["issues"] or ["Freigegeben"])[0]),
                ).lastrowid
                self.voices.pop(p, None)
            elif op == "fact":
                self.db.execute(
                    """INSERT INTO mandate_facts(project,topic,value,kind,reason,source,sha,location,links,stamp)
                     VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (*value, now),
                )
            elif op == "learn":
                lessons.require_active(self.d, p, s)
                self.db.execute(
                    "INSERT INTO mandate_lessons(project,name,spec,sample,stamp) VALUES(?,?,?,?,?)",
                    (*value, now),
                )
                s.pop("demo55", None)
            elif op in ("forget", "forgetLesson"):
                table, j = value
                self.db.execute(f"DELETE FROM {table} WHERE project=? AND id=?", (p, j))
                self.stop(p)
            else:
                row = value
                i = row["id"]
                if op in ("abort", "take"):
                    self.stop(p, i, "Abgebrochen" if op == "abort" else "Übernommen")
                elif op == "remove":
                    for table in ("mandate_log", "mandate_runs"):
                        self.db.execute(f"DELETE FROM {table} WHERE project=? AND job=?", (p, i))
                    self.db.execute("DELETE FROM mandates WHERE project=? AND id=?", (p, i))
                elif op == "quiet":
                    self.db.execute(
                        "UPDATE mandates SET spec=?,rev=rev+1 WHERE id=?",
                        (dump(dict(row["spec"], quiet=True)), i),
                    )
                elif op == "next":
                    row["steps"].append(len(row["steps"]))
                    self.db.execute(
                        "UPDATE mandates SET steps=?,rev=rev+1,last='Schritt bestätigt' WHERE id=?",
                        (dump(row["steps"]), i),
                    )
                elif op == "resume":
                    state = "Prüfen" if row["spec"]["cap"] == 2 else "Bereit"
                    self.db.execute(
                        """UPDATE mandates SET rev=rev+1,epoch=?,state=?,spec=?,failures=0,after=0,last='Erneut freigegeben'
                          WHERE project=? AND id=?""",
                        (payload["epoch"], state, dump(row["spec"]), p, i),
                    )
                else:
                    raise ValueError()
            if op in ("resume", "remove"):
                self.voices.pop(p, None)
            if op not in ("erase", "remove"):
                self.log(p, i, LABELS[op] + " · am Gerät bestätigt")
        self.d.revision[p] = self.d.revision.get(p, 0) + 1
        return dict(text=LABELS[op] + " · bestätigt.", id=i)

    def pause(self, p, s, a):
        self.local(p, s)
        i = pe.integer(a["id"], 1)
        row = self.get(p, i)
        if row["state"] in CLOSED:
            raise ValueError()
        until = tomorrow() if a.get("tomorrow") is True else 0
        with self.db:
            self.stop(p, i, until=until)
        return {"text": "Auftrag angehalten."}

    async def suggest(self, p, s, data):
        self.local(p, s)
        for t in ("delegation", "plan"):
            self.d.policy.require(p, t, 1)
        epoch = self.d.policy.view(p)["epoch"]
        title = clean(data["title"], 240)
        draft = await self.d.plan.decompose(title)
        self.local(p, s)
        if epoch != self.d.policy.view(p)["epoch"]:
            raise ValueError()
        steps = list(dict.fromkeys(clean(r["question"][:120], 120) for r in draft))[:12]
        return dict(
            text="Entwurf aus dem lokalen Planer. Schritte vor der Übernahme prüfen.", steps=steps
        )

    def draft(self, p, title, *, handoff=0, recipe=0):
        if not self.enabled or self.d.initiative.private(p) or self.d.front.remote:
            raise ValueError()
        self.d.policy.manual_require(p, "delegation", 1)
        self.voices[p] = (time.monotonic() + 300, clean(title, 240), handoff, recipe)
        return "Entwurf für fünf Minuten unter Projekte → Kontrollzentrum. Quellen, Frist und Freigabe am Gerät prüfen."
