"""Opt-in local dialogue diagnostics. No recordings, raw tool data or automatic execution."""
import hashlib
import json
import re
import secrets
import time
from time import monotonic

from . import authority, browser_access, memory, public_lookup, storage
from . import dialog_coach as coach, dialog_runtime, dialog_detail
from .dialog_insights import ROUTES, master_state, project_allowed, stats, system_grant

DAY = 86400
DURATIONS = (1800, 7200, 28800, DAY, 7*DAY, 0)
TABLES = ("dialog_runs", "dialog_events", "dialog_examples", "dialog_pairs", "dialog_options", "dialog_traces", "dialog_changes", "dialog_rejections")
PENDING = ("dialogJobs","dialogPrevious","dialogAudio","dialogShadow","speechHint")
SYSTEM_ACTIONS = {"systemStart", "systemStartAll", "systemExpand", "systemStop", "systemReport", "systemErase"}
PROJECT_SCHEMA = """
CREATE TABLE IF NOT EXISTS dialog_system(id INTEGER PRIMARY KEY CHECK(id=1),
    revision TEXT NOT NULL, started INTEGER NOT NULL, reminded INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS dialog_system_scope(id INTEGER PRIMARY KEY CHECK(id=1),
    revision TEXT NOT NULL, since INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS dialog_system_windows(project TEXT PRIMARY KEY, revision TEXT NOT NULL,
    run TEXT NOT NULL, epoch INTEGER NOT NULL, first_event INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS dialog_runs(project TEXT PRIMARY KEY, run TEXT, epoch INTEGER,
    started INTEGER, duration INTEGER, active INTEGER, reminded INTEGER, auto_text INTEGER,
    review INTEGER, first_event INTEGER, coaching INTEGER NOT NULL DEFAULT 0, prior_event INTEGER);
CREATE TABLE IF NOT EXISTS dialog_events(id INTEGER PRIMARY KEY AUTOINCREMENT,
    project TEXT, stamp INTEGER, data TEXT);
CREATE INDEX IF NOT EXISTS dialog_scope ON dialog_events(project,id);
CREATE TABLE IF NOT EXISTS dialog_examples(id INTEGER PRIMARY KEY AUTOINCREMENT,
    project TEXT, event INTEGER UNIQUE REFERENCES dialog_events(id) ON DELETE CASCADE,
    text TEXT, origin TEXT);
CREATE TABLE IF NOT EXISTS dialog_pairs(project TEXT, event INTEGER PRIMARY KEY
    REFERENCES dialog_events(id) ON DELETE CASCADE, question TEXT, answer TEXT, expected TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS dialog_pair_scope ON dialog_pairs(project,event);
""" + dialog_detail.SCHEMA
SCHEMA = PROJECT_SCHEMA + """
CREATE TABLE IF NOT EXISTS dialog_master(id INTEGER PRIMARY KEY CHECK(id=1),
    enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), revision TEXT NOT NULL);
INSERT OR IGNORE INTO dialog_master VALUES(1,1,lower(hex(randomblob(16))));
"""
TOOLS = {"calendar","tasks","files","web","location","inventory","booking","nodes","world",
         "vacuum","wled","scene","nav","mission","why","timer","card","ptz","light","partner",
         "vent","departure","forecast","laundry","umbrella","research","desk","plan","dialog","info"}
OUTCOMES = {"answered","empty","denied","failed","timeout","cancelled","lost","partial","pause",
            "identity","short","transcript","replay","busy","switch","echo","other","unclear"}
CORRECTION = re.compile(r"(?i)^(?:nein\b|korrektur\b|verbesserung\b|ich (?:meine|meinte)\b|"
                        r"das (?:war|ist) (?:falsch|nicht richtig)\b|noch einmal\b|bitte (?:kürzer|ausführlicher)\b)")
IDENTIFIER = re.compile(r"(?i)\d{4}|(?:\d[ .-]?){5,}|[^\wäöüß .,!?\-:()+]|_|"
                        r"\b(?:b1k|bestätige ziel|code|plz|heiße|wohn\w*|kunde\w*|sprecher\w*|patient\w*|"
                        r"arzt\w*|geburt\w*|geheim\w*|gerät\w*|kredit\w*|kontakt\w*|namen?|adresse\w*|"
                        r"herr|frau|familie|strasse|straße|login|kennzeichnung|benutzer\w*|anmelde\w*|einmal\w*|zugangs\w*)\b")
ERRORS = (*storage.ERRORS, ValueError, TypeError, KeyError, AttributeError, OSError, OverflowError)


def clean(text, project, secret):
    """Reject the entire sample on a sensitive match, before any shortening."""
    if not isinstance(text,str) or not text.isprintable() or not (value:=memory.safe(text,200)):
        raise ValueError()
    if not coach.excerpt(text,secret,200) or IDENTIFIER.search(value) or re.search(r"\w{25,}",value):
        raise ValueError()
    return public_lookup.term(value,project)


def scope(db, p):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='dialog_runs'").fetchone():
        return ()
    row=db.execute("""SELECT run,(SELECT MAX(id) FROM dialog_events WHERE project=?),
        (SELECT MAX(id) FROM dialog_examples WHERE project=?) FROM dialog_runs WHERE project=?""",(p,p,p)).fetchone()
    result=tuple(row) if row else ()
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='dialog_system_windows'").fetchone():
        window=db.execute("""SELECT run,(SELECT MAX(id) FROM dialog_events WHERE project=?)
                             FROM dialog_system_windows WHERE project=?""",(p,p)).fetchone()
        if window:
            result+=tuple(window)
        elif not result and db.execute("SELECT 1 FROM dialog_events WHERE project=?",(p,)).fetchone():
            result=("previous",db.execute("SELECT MAX(id) FROM dialog_events WHERE project=?",(p,)).fetchone()[0])
    return result


def wipe(db,p):
    if scope(db,p):
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='dialog_system_windows'").fetchone():
            db.execute("DELETE FROM dialog_system_windows WHERE project=?",(p,))
        for table in reversed(TABLES):
            db.execute(f"DELETE FROM {table} WHERE project=?",(p,))


class DialogLearning:
    def __init__(self,desk):
        self.d,self.db=desk,desk.db
        # Initialize only on installation or migration. A lost row must not lift a pause.
        existing=self.db.execute("SELECT 1 FROM sqlite_master WHERE name='dialog_master'").fetchone()
        self.db.executescript(PROJECT_SCHEMA if existing else SCHEMA)
        # Existing runs retain exactly their original permission, including after restore.
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(dialog_runs)")}
        with self.db:
            if "coaching" not in columns:
                self.db.execute("ALTER TABLE dialog_runs ADD COLUMN coaching INTEGER NOT NULL DEFAULT 0")
            if "prior_event" not in columns:
                self.db.execute("ALTER TABLE dialog_runs ADD COLUMN prior_event INTEGER")
        self.deadlines={}
        # A memory backup alone cannot restore the separate browser grant.
        self.prune()

    def prune(self):
        now=int(time.time())
        with self.db:
            self.db.execute("DELETE FROM dialog_events WHERE stamp<=?",(now-30*DAY,))
            for table in ("dialog_examples", "dialog_pairs", "dialog_changes"):
                self.db.execute(f"DELETE FROM {table} WHERE event NOT IN (SELECT id FROM dialog_events)")
            self.db.execute("DELETE FROM dialog_rejections WHERE day<=?", (now//DAY-30,))
            self.db.execute("DELETE FROM dialog_traces WHERE event NOT IN (SELECT event FROM dialog_pairs)")
            self.db.execute("""UPDATE dialog_runs SET active=0
                WHERE active=1 AND (started>? OR (duration>0 AND started+duration<=?))""",(now,now))

    def allowed(self,p,grant=None):
        return bool(self.d.front.mind.learn and not self.d.front.remote and not self.d.initiative.private(p)
                    and project_allowed(self.d.policy,p,grant))

    def master(self,p,s):
        # A pause does not change run eligibility, deadlines or browser consent.
        enabled,revision=master_state(self.db)
        return dict(enabled=enabled,revision=revision,
                    canManage=bool(revision and self.d.manual_setup_eligible(p,s)))

    def change_master(self,p,s,a):
        if (set(a)!={"action","verb","project","revision","enabled","code","confirm"}
                or a["action"]!="dialogLearning" or type(a["enabled"]) is not bool
                or a["confirm"] is not True or not isinstance(a["code"],str)
                or not isinstance(a["revision"],str) or not self.master(p,s)["canManage"]
                or system_grant(self.db)):
            raise ValueError()
        authority.credentials(self.d.front,a["code"])
        with self.db:
            changed=self.db.execute("""UPDATE dialog_master SET enabled=?,revision=?
                WHERE id=1 AND revision=? AND enabled=?""",
                (a["enabled"],secrets.token_hex(16),a["revision"],not a["enabled"]))
            if changed.rowcount!=1:
                raise ValueError()
        # Invalidate pending diagnostics in every project, even across a quick off/on.
        for session in self.d.front.sessions.values():
            if "dialogConsent" in session or any(key in session for key in PENDING):
                self.interrupt(session)
        return dict(project=p,master=self.master(p,s))

    def system_action(self,p,s,a):
        """Only a confirmed local owner can enable, end or inspect the installation run."""
        master=self.master(p,s)
        verb=a["verb"]
        keys={"action","verb","project","revision","code","confirm"}
        if verb in ("systemReport","systemErase"):
            keys.add("systemVersion")
        if (set(a)!=keys
                or a["action"]!="dialogLearning" or a["confirm"] is not True
                or verb not in SYSTEM_ACTIONS
                or not isinstance(a["code"],str) or not master["canManage"]
                or a["revision"]!=master["revision"]):
            raise ValueError()
        authority.credentials(self.d.front,a["code"])
        grant=system_grant(self.db)
        if "systemVersion" in keys and a["systemVersion"]!=self.system_version(p):
            raise ValueError()
        self.prune()
        if verb=="systemReport":
            if not self.system_active(p):
                raise ValueError()
            return self.system_report(p,s)
        if verb=="systemErase":
            with self.db:
                self.db.execute("DELETE FROM dialog_system_windows WHERE project=?",(p,))
                self.db.execute("DELETE FROM dialog_events WHERE project=? AND json_extract(data,'$.system')=1",(p,))
                self.db.execute("DELETE FROM dialog_rejections WHERE project=? AND run LIKE 'system-%'",(p,))
            return self.state(p,s,True)
        # The old systemStart confirmation only covered projects eligible for personal learning.
        starting=verb in ("systemStart","systemStartAll")
        expand=verb=="systemExpand"
        enable=starting or expand
        now=int(time.time())
        if starting != (grant is None) or (enable and not self.d.front.mind.learn):
            raise ValueError()
        if expand and (grant["allLevelsSince"] is not None or grant["started"]>now):
            raise ValueError()
        revision=secrets.token_hex(16)
        with self.db:
            # A stop also pauses old personal grants. They can never resume as a side effect.
            if self.db.execute("""UPDATE dialog_master SET enabled=?,revision=?
                    WHERE id=1 AND revision=?""",(enable,revision,a["revision"])).rowcount!=1:
                raise ValueError()
            if expand:
                # Preserve the original reporting ranges. The new revision invalidates pending turns.
                self.db.execute("UPDATE dialog_system_windows SET revision=? WHERE revision=?",
                                (revision,grant["revision"]))
            else:
                self.db.execute("DELETE FROM dialog_system_windows")
            self.db.execute("DELETE FROM dialog_system")
            self.db.execute("DELETE FROM dialog_system_scope")
            if enable:
                started=grant["started"] if expand else now
                self.db.execute("INSERT INTO dialog_system VALUES(1,?,?,?)",(revision,started,now))
                if expand or verb=="systemStartAll":
                    self.db.execute("INSERT INTO dialog_system_scope VALUES(1,?,?)",(revision,now))
        for session in self.d.front.sessions.values():
            self.interrupt(session)
        return self.state(p,s,True)

    def system_window(self,p,*,create=False):
        grant=system_grant(self.db)
        if not grant or not self.system_active(p,grant):
            return None
        epoch=self.d.policy.view(p)["epoch"]
        row=self.db.execute("""SELECT run,first_event FROM dialog_system_windows
            WHERE project=? AND revision=? AND epoch=?""",(p,grant["revision"],epoch)).fetchone()
        if not row:
            if not create:
                return None
            row=("system-"+secrets.token_hex(16),self.db.execute(
                "SELECT coalesce(max(id),0) FROM dialog_events").fetchone()[0])
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO dialog_system_windows VALUES(?,?,?,?,?)",
                                (p,grant["revision"],row[0],epoch,row[1]))
        # A diagnostic grant must never make an additional model call possible.
        return dict(project=p,run=row[0],first_event=row[1],system=True,epoch=epoch,
                    master=grant,review=True,autoText=True,coaching=True,detail=True,
                    shadow=project_allowed(self.d.policy,p))

    def system_active(self,p,grant=None):
        if grant is None:
            grant=system_grant(self.db)
        return bool(grant and (grant["allLevelsSince"] or grant["started"])<=int(time.time())
                    and self.allowed(p,grant))

    def leave_project(self,p,s):
        if system_grant(self.db) or self.browsers and self.browsers.has_learning(project=p):
            self.detach(s)
        else:
            self.revoke(p)

    def system_version(self,p):
        """A display change marker, never the internal turn identifier."""
        window=self.system_window(p)
        return hashlib.sha256(window["run"].encode()).hexdigest() if window else ""

    def policy_changed(self,p,previous):
        # Retain this administrator's reporting range only while access is continuous.
        # Rotate the turn identifier so work begun under obsolete rights cannot finish.
        if self.system_active(p):
            self.db.execute("""UPDATE dialog_system_windows SET run=?,epoch=?
                WHERE project=? AND epoch=? AND revision=(SELECT revision FROM dialog_system WHERE id=1)""",
                ("system-"+secrets.token_hex(16),self.d.policy.view(p)["epoch"],p,previous))
        else:
            self.db.execute("DELETE FROM dialog_system_windows WHERE project=?",(p,))

    def system_report(self,p,s):
        result=self.state(p,s,True)
        window=self.system_window(p)
        rows=[]
        pairs={}
        if window:
            rows=[dict(id=i,stamp=t,**json.loads(raw)) for i,t,raw in self.db.execute(
                """SELECT id,stamp,data FROM dialog_events WHERE project=? AND id>?
                   AND json_extract(data,'$.system')=1 ORDER BY id DESC LIMIT 500""",(p,window["first_event"]))]
            pairs=coach.examples(self.db,window)
        result.update(count=len(rows),summary=stats(rows),events=rows,examples=[],
                      pairs=[dict(event=i,**data) for i,data in pairs.items()],
                      cases=len(coach.cases(rows,pairs)),issues=coach.ISSUES,systemReport=True)
        return result

    @property
    def browsers(self):
        # A standalone desk has no browser login. Its local stop and revocation still work.
        return getattr(self.d.front,"browsers",None)

    def revoke(self,p):
        self.db.execute("UPDATE dialog_runs SET active=0 WHERE project=?",(p,))
        self.deadlines.pop(p,None)
        if self.browsers:
            self.browsers.forget_learning(project=p)
        for s in self.d.front.sessions.values():
            if s.get("project")==p:
                self.detach(s)

    @staticmethod
    def interrupt(s):
        s["dialogGeneration"]=s.get("dialogGeneration",0)+1
        for key in PENDING:
            s.pop(key,None)

    def detach(self,s):
        if s.pop("learningSaved",False):
            s["voiceMemory"]=False
        s.pop("dialogConsent",None)
        self.interrupt(s)

    def disconnect(self,browser,p=None):
        if not browser:
            raise ValueError()
        self.browsers.forget_learning(browser=browser,project=p)
        for other in self.d.front.sessions.values():
            if other.get("learningBrowser")==browser and (p is None or other["project"]==p):
                self.detach(other)
                if p is None:
                    other.pop("learningBrowser",None)

    def forget_all(self):
        for s in self.d.front.sessions.values():
            self.detach(s)
        if self.browsers:
            self.browsers.forget_learning()

    def eligible_run(self,row):
        return bool(row.get("active") and row["duration"]==0 and row["auto_text"]
                    and all(dialog_detail.options(self.db,row)))

    def restore(self,s):
        browser=s.get("learningBrowser")
        if not browser or not self.browsers or s["private"] or self.d.front.remote:
            return
        p=s["project"]
        row=self.current(p)
        if (self.eligible_run(row)
                and self.browsers.remembers(browser,p,row["run"])):
            s.update(dialogConsent=row["run"],learningSaved=True,voiceMemory=True)

    def validate(self,s):
        p=s["project"]
        row=self.current(p)
        if (s["private"] or not self.browsers or not self.eligible_run(row) or row["run"]!=s.get("dialogConsent")
                or not self.browsers.remembers(s.get("learningBrowser"),p,row["run"])):
            self.detach(s)

    @staticmethod
    def cookie(response,token):
        response.set_cookie(browser_access.LEARNING_COOKIE,token,httponly=True,samesite="Strict",
                            max_age=browser_access.LEARNING_TTL,path="/api")

    def resume(self,s,req,response):
        # Called only after normal authentication. This cookie never logs anyone in.
        token=req.cookies.get(browser_access.LEARNING_COOKIE,"")
        browsers=self.browsers
        browser=browsers.learning_id(req.host,token)
        if browser and browsers.has_learning(browser=browser):
            s["learningBrowser"]=browser
            self.restore(s)
            self.cookie(response,token)

    def response(self,req,p,s,data):
        from aiohttp import web
        token=None
        browser=None
        if data.get("verb")=="remember":
            browser=s.get("learningBrowser")
            if not browser or not self.browsers.has_learning(browser=browser):
                token=secrets.token_hex(32)
                browser=self.browsers.learning_id(req.host,token)
        state=self.request(p,s,data,browser)
        response=web.json_response(state,headers={"Cache-Control":"no-store"})
        if token:
            self.cookie(response,token)
        return response

    def current(self,p):
        row=self.db.execute("SELECT * FROM dialog_runs WHERE project=?",(p,)).fetchone()
        if not row:
            return {}
        row=dict(row)
        if row["active"]:
            now=int(time.time())
            limit=row["duration"]
            remaining=limit-(now-row["started"])
            if limit:
                self.deadlines.setdefault(p,monotonic()+remaining)
            if (not self.allowed(p) or row["epoch"]!=self.d.policy.view(p)["epoch"]
                    or now<row["started"] or limit and (remaining<=0 or monotonic()>=self.deadlines[p])):
                with self.db:
                    self.db.execute("UPDATE dialog_runs SET active=0 WHERE project=?",(p,))
                self.deadlines.pop(p,None)
                row["active"]=0
        return row

    def state(self,p,s,details=False):
        row=self.current(p)
        master=self.master(p,s)
        grant=system_grant(self.db)
        allowed=self.allowed(p,grant)
        if grant:
            # Collection is independent of permission to read the project history.
            from .dialog_shadow import blocked
            active=self.system_active(p,grant)
            shadow_block=blocked(self.d,p) if active else ""
            if active and not shadow_block and not project_allowed(self.d.policy,p):
                shadow_block="scope"
            result=dict(project=p,master=master,system=True,active=active,allowed=allowed,
                        diagnosticsReady=bool(self.d.front.mind.learn),
                        allLevelsSince=grant["allLevelsSince"],
                        browserSpeechAllowed=active and self.d.policy.limit(p,"speakers")>=2,
                        run="",joined=False,remembered=False,canRemember=False,projectActive=False,
                        started=grant["started"],duration=0,autoText=True,review=True,coaching=True,
                        detail=True,shadow=True,voice=active,shadowBlock=shadow_block,
                        reminder=time.time()-grant["reminded"]>=DAY)
            if active and master["canManage"]:
                window=self.system_window(p)
                result["systemVersion"]=self.system_version(p)
                result["currentCount"],result["currentVoiceCount"]=self.db.execute(
                    """SELECT count(*),count(CASE WHEN json_extract(data,'$.source')='voice' THEN 1 END)
                       FROM dialog_events WHERE project=? AND id>? AND json_extract(data,'$.system')=1""",
                    (p,window["first_event"])).fetchone() if window else (0,0)
            return result
        run=row.get("run","")
        project_active=bool(row.get("active"))
        consent=bool(run and allowed and s.get("dialogConsent")==run)
        active=project_active and master["enabled"]
        joined=consent and master["enabled"]
        result=dict(project=p,run=run,master=master,projectActive=project_active,
                    diagnosticsReady=bool(self.d.front.mind.learn),
                    active=active,joined=joined,allowed=allowed,
                    duration=row.get("duration"),started=row.get("started"),autoText=bool(row.get("auto_text")),
                    review=bool(row.get("review")),coaching=bool(row.get("coaching")),voice=bool(s.get("voiceMemory")),reminder=bool(active and not row["duration"]
                    and time.time()-row["reminded"]>=DAY))
        result["detail"],result["shadow"] = dialog_detail.options(self.db, row)
        if master["canManage"]:
            result["hasSystemData"]=bool(self.db.execute("""SELECT 1 FROM dialog_events
                WHERE project=? AND json_extract(data,'$.system')=1 LIMIT 1""",(p,)).fetchone())
        result["remembered"]=bool(project_active and consent and s.get("learningSaved"))
        result["canRemember"]=bool(master["enabled"] and self.browsers and allowed
                                   and (not active or self.eligible_run(row)))
        if active and joined and result["shadow"]:
            from .dialog_shadow import blocked
            result["shadowBlock"]=blocked(self.d,p)
            result["shadowQueue"]=len(s.get("dialogShadow",{}))
        if details:
            result["count"]=0
            if joined:
                events=[dict(id=i,stamp=t,**json.loads(raw)) for i,t,raw in self.db.execute(
                    "SELECT id,stamp,data FROM dialog_events WHERE project=? AND json_extract(data,'$.system') IS NULL ORDER BY id DESC",(p,))]
                samples=[dict(r) for r in self.db.execute(
                    """SELECT x.id,event,text,origin FROM dialog_examples x JOIN dialog_events e ON e.id=x.event
                       WHERE x.project=? AND e.project=x.project AND json_extract(data,'$.system') IS NULL
                       ORDER BY x.id DESC""",(p,))]
                result.update(events=events,examples=samples,count=len(events),summary=stats(events))
                current = [r for r in events if r["id"] > row["first_event"]]
                result["currentCount"] = len(current)
                if row["coaching"]:
                    pairs = coach.examples(self.db, row)
                    result["cases"] = len(coach.cases(current, pairs))
                    result["issues"] = coach.ISSUES
                    result["pairs"] = [dict(event=i, **data) for i, data in pairs.items()]
                    if row["prior_event"] is not None:
                        previous = [r for r in events if row["prior_event"] < r["id"] <= row["first_event"]]
                        result["comparison"] = coach.trends(previous, current)
        return result

    def request(self,p,s,a,browser=None):
        if (not any(session is s and sid!="device" for sid,session in self.d.front.sessions.items())
                or s["project"]!=p or a.get("project")!=p or self.d.front.remote or s["private"]
                or not self.d.front.session_valid(s)):
            raise ValueError()
        verb=a["verb"]
        if verb in SYSTEM_ACTIONS:
            return self.system_action(p,s,a)
        if verb=="master":
            return self.change_master(p,s,a)
        if verb=="playback":
            return self.playback(p,s,a)
        self.prune()
        st=self.state(p,s)
        if verb=="status":
            return st if st.get("system") else self.state(p,s,True)
        if st.get("system"):
            if verb=="ack" and st["reminder"] and st["master"]["canManage"] and a.get("revision")==st["master"]["revision"]:
                with self.db:
                    self.db.execute("UPDATE dialog_system SET reminded=? WHERE id=1",(int(time.time()),))
                return self.state(p,s)
            raise ValueError()
        if a["run"]!=st["run"] or (not st["run"] and verb not in ("start","remember")):
            raise ValueError()
        if verb in ("start","join","erase","example","remember"):
            authority.credentials(self.d.front,a.get("code",""))
        remember=verb=="remember"
        if remember:
            if not browser or a.get("confirm") is not True or not st["canRemember"]:
                raise ValueError()
            verb="join" if st["active"] else "start"
            a=dict(duration=0,autoText=True,review=True,coaching=True,detail=True,shadow=True)
        with self.db:
            if verb=="stop":
                self.db.execute("UPDATE dialog_runs SET active=0 WHERE project=?",(p,))
                if self.browsers:
                    self.browsers.forget_learning(project=p)
                self.deadlines.pop(p,None)
                for other in self.d.front.sessions.values():
                    if other.get("dialogConsent")==st["run"]:
                        if other.get("learningSaved"):
                            self.detach(other)
                        other.pop("dialogAudio",None)
                        other.pop("dialogShadow",None)
            elif verb=="disconnect" and st["remembered"]:
                self.disconnect(s["learningBrowser"],p)
            elif verb=="erase":
                self.revoke(p)
                self.db.execute("DELETE FROM dialog_runs WHERE project=?",(p,))
                self.db.execute("DELETE FROM dialog_options WHERE project=?",(p,))
                self.db.execute("DELETE FROM dialog_rejections WHERE project=? AND run NOT LIKE 'system-%'",(p,))
                self.db.execute("DELETE FROM dialog_events WHERE project=? AND json_extract(data,'$.system') IS NULL",(p,))
            elif not st["master"]["enabled"] or not st["allowed"] or s["busy"]:
                raise ValueError()
            elif verb=="start":
                duration=a["duration"]
                auto=a.get("autoText",False)
                review=a.get("review",False)
                coaching=a.get("coaching",False)
                detail=a.get("detail",False)
                shadow=a.get("shadow",False)
                if (type(detail) is not bool or type(shadow) is not bool or detail and not coaching
                        or shadow and not detail or st["active"] or type(duration) is not int or duration not in DURATIONS
                        or type(auto) is not bool or type(review) is not bool
                        or type(coaching) is not bool or coaching and not review):
                    raise ValueError()
                now=int(time.time())
                run=secrets.token_hex(16)
                last=self.db.execute("SELECT coalesce(max(id),0) FROM dialog_events").fetchone()[0]
                epoch = self.d.policy.view(p)["epoch"]
                previous = self.current(p)
                prior = (previous["first_event"] if coaching and previous.get("coaching")
                         and previous.get("epoch") == epoch else None)
                self.db.execute("""INSERT OR REPLACE INTO dialog_runs
                    (project,run,epoch,started,duration,active,reminded,auto_text,review,first_event,coaching,prior_event)
                    VALUES(?,?,?,?,?,1,?,?,?,?,?,?)""",
                    (p,run,epoch,now,duration,now,int(auto),int(review),last,int(coaching),prior))
                self.deadlines.pop(p,None)
                self.db.execute("INSERT OR REPLACE INTO dialog_options VALUES(?,?,?,?)",
                                (p,run,int(detail),int(shadow)))
                self.db.execute("DELETE FROM dialog_rejections WHERE project=?", (p,))
            elif verb=="join":
                run=st["run"]
            elif not st["joined"]:
                raise ValueError()
            elif verb=="ack" and st["reminder"]:
                self.db.execute("UPDATE dialog_runs SET reminded=? WHERE project=?",(int(time.time()),p))
            elif verb in ("diagnose", "forgetPair"):
                i = a["event"]
                row = self.current(p)
                if (not row["coaching"] or type(i) is not int or i <= row["first_event"]
                        or not self.db.execute("""SELECT 1 FROM dialog_pairs q JOIN dialog_events e ON e.id=q.event
                            WHERE q.project=? AND event=? AND json_extract(e.data,'$.system') IS NULL""",
                                               (p,i)).fetchone()):
                    raise ValueError()
                record = self.db.execute("SELECT data FROM dialog_events WHERE project=? AND id=?",
                                         (p,i)).fetchone()
                item = json.loads(record[0])
                if verb == "forgetPair":
                    self.db.execute("DELETE FROM dialog_pairs WHERE project=? AND event=?", (p,i))
                    for other in self.d.front.sessions.values():
                        other.get("dialogShadow",{}).pop(i,None)
                    item.pop("issue", None)
                else:
                    issue = a["issue"]
                    wanted = a["expected"]
                    expected = coach.excerpt(wanted, self.d.front.login_key, coach.MAX_EXPECTED)
                    if (not row["active"] or issue not in coach.ISSUES or not isinstance(wanted, str)
                            or len(wanted) > coach.MAX_EXPECTED or wanted and not expected):
                        raise ValueError()
                    item["issue"] = issue
                    self.db.execute("UPDATE dialog_pairs SET expected=? WHERE project=? AND event=?",
                                    (expected,p,i))
                self.db.execute("UPDATE dialog_events SET data=? WHERE project=? AND id=?",
                                (json.dumps(item,separators=(",",":")),p,i))
            elif verb=="remove":
                if type(a["example"]) is not int or self.db.execute(
                        """DELETE FROM dialog_examples WHERE project=? AND id=? AND event IN
                            (SELECT id FROM dialog_events WHERE json_extract(data,'$.system') IS NULL)""",(p,a["example"])).rowcount!=1:
                    raise ValueError()
            elif verb=="example":
                if a["reviewed"] is not True or type(a["event"]) is not int:
                    raise ValueError()
                row=self.db.execute("SELECT data FROM dialog_events WHERE id=? AND project=?",(a["event"],p)).fetchone()
                if not row or json.loads(row[0]).get("system") or not json.loads(row[0])["markable"]:
                    raise ValueError()
                self.example(p,a["event"],clean(a["text"],p,self.d.front.login_key),"manual")
            else:
                raise ValueError()
            if remember:
                self.browsers.remember(browser,p,run)
        if verb in ("start","join"):
            s["dialogConsent"]=run
        if remember:
            from . import knowledge
            knowledge.reset(s)
            s.update(learningBrowser=browser,learningSaved=True,voiceMemory=True)
        return self.state(p,s,True)

    def playback(self,p,s,a):
        # The browser can report only bounded measurements for its own recent output.
        key, index, result = a["trace"], a["index"], a["result"]
        times = [a["synthesisMs"],a["playMs"]]
        st=self.capture_state(p,s)
        ref=s.get("dialogAudio",{}).get(key)
        if (not st["active"] or not st["joined"] or not st["detail"] or not ref
                or ref[0]!=st["run"] or monotonic()-ref[2]>600 or not 0<=index<32 or type(index)!=int
                or ref[3] and not st["voice"]
                or result not in ("played","cancelled","tts_error","playback_error")
                or any(type(t)!=int or not 0<=t<=600000 for t in times)):
            raise ValueError()
        row=self.db.execute("SELECT data FROM dialog_traces WHERE project=? AND event=?", (p,ref[1])).fetchone()
        if not row:
            raise ValueError()
        data=json.loads(row[0])
        audio=data.setdefault("audio",[])
        if data["trace"]!=key or any(r["index"]==index for r in audio):
            raise ValueError()
        info=dict(index=index, result=result, synthesisMs=times[0], playMs=times[1])
        if "start" in a or "length" in a:
            start,length=a["start"],a["length"]
            if not all(type(v) is int and 0<=v<=16000 for v in (start,length)):
                raise ValueError()
            info.update(start=start,length=length)
        audio.append(info)
        with self.db:
            self.db.execute("UPDATE dialog_traces SET data=? WHERE project=? AND event=?",
                            (json.dumps(data,ensure_ascii=False),p,ref[1]))
        return {"ok":True}

    def example(self,p,event,text,origin):
        self.db.execute("INSERT INTO dialog_examples(project,event,text,origin) VALUES(?,?,?,?)",
                        (p,event,text,origin))
        self.db.execute("""DELETE FROM dialog_examples WHERE project=? AND id NOT IN
            (SELECT id FROM dialog_examples WHERE project=? ORDER BY id DESC LIMIT 100)""",(p,p))

    def rate(self,s,job,rating,change):
        """Use the authenticated rating. Never copy a correction string from a job."""
        try:
            p=s["project"]
            event=s.get("dialogJobs",{}).get(job)
            if not event or not self.d.front.session_valid(s):
                return
            state=self.capture_state(p,s)
            run=state["run"]
            if not state["active"] or not state["joined"] or event[0]!=run:
                return
            row=self.db.execute("SELECT data FROM dialog_events WHERE project=? AND id=?",(p,event[1])).fetchone()
            if row:
                item=json.loads(row[0])
                item["rating"]=rating
                item["wish"]=change if rating<0 and change in (
                    "Kürzer","Ausführlicher","Tabelle","Nummerierte Liste","Beispiel",
                    "Risiken","Test","Annahmen","Rollback") else ""
                with self.db:
                    self.db.execute("UPDATE dialog_events SET data=? WHERE project=? AND id=?",
                                    (json.dumps(item,separators=(",",":")),p,event[1]))
        except ERRORS:
            return

    def capture_state(self,p,s):
        """Internal check for an existing browser turn. Never return this as a status response."""
        state=self.state(p,s)
        if state.get("system") and state["active"] and not s.get("private") and s.get("project")==p:
            if window:=self.system_window(p):
                state.update(joined=True,run=window["run"],shadow=window["shadow"])
        return state

    def begin_input(self,p,source,check,*,voice=True):
        """Short-lived diagnostic context for an already authorized non-browser input."""
        try:
            if source not in ("station","camera","terminal") or not self.system_active(p):
                return
            check()
            state=self.system_window(p,create=True)
            if state:
                return Turn(self,None,dict(project=p,history=[]),state,voice,source,check)
        except ERRORS:
            return

    def begin(self,sid,voice=False):
        s=self.d.front.sessions.get(sid)
        if not s or sid=="device" or s.get("private"):
            return
        try:
            p=s["project"]
            if system_grant(self.db):
                if self.d.front.session_valid(s) and (window:=self.system_window(p,create=True)):
                    return Turn(self,sid,s,window,voice)
                return
            if not s.get("dialogConsent") or voice and not s["voiceMemory"]:
                return
            state=self.state(p,s)
            if state["active"] and state["joined"]:
                return Turn(self,sid,s,state,voice)
        except ERRORS:
            return


class Turn:
    def __init__(self,owner,sid,session,state,voice,source="browser",check=None):
        self.owner,self.sid,self.session=owner,sid,session
        self.system=state.get("system",False)
        self.check_input=check
        self.generation=session.get("dialogGeneration",0)
        self.master_revision=state["master"]["revision"]
        self.p,self.run=state["project"],state["run"]
        self.started=monotonic()
        self.auto=state["autoText"]
        self.coaching=state["coaching"] and state["review"]
        self.detail=None
        self.shadow=state.get("shadow",False)
        self.voice_grant=None
        self.prompt=self.reply=""
        self.first=None
        self.example=""
        self.job=None
        self.markable=False
        self.phase={}
        self.data=dict(source="voice" if voice else "text",route="local",tool="",action="dialog",
                       model="",correction=False,received=False,complete=False,follow=False,phase=self.phase)
        if self.system:
            self.data.update(system=True,entry=source)
        g=owner.d.front.governor.view()
        gpu=g.get("gpu",{})
        self.data["load"]={k:v for k,v in (("ram",g.get("free")),("cpu",g.get("cpu")),
                            ("vram",gpu.get("free")),("busy",gpu.get("busy"))) if type(v) is int}
        if type(gpu.get("total")) is int and type(gpu.get("used")) is int:
            self.data["load"]["vram"]=max(0,gpu["total"]-gpu["used"])
        if gpu.get("mode") in ("idle","ready","loading","stopped","draining","waiting"):
            self.data["load"]["gpu"]=gpu["mode"]

        if self.coaching and state.get("detail"):
            self.detail=dialog_detail.Detail(self,g)
            self.data["revision"]=dialog_runtime.revision()

    def observe(self, method, *args):
        if self.detail:
            try:
                return getattr(self.detail,method)(*args)
            except (*ERRORS,IndexError,ArithmeticError,RecursionError):
                self.detail.record["incomplete"]=True

    def elapsed(self):
        return max(0,round((monotonic()-self.started)*1000))

    def packet(self,data):
        if isinstance(data,bytes):
            self.data["complete"]=data==b"[DONE]"
            return
        if not isinstance(data,dict):
            return
        info=data.get("memory")
        if isinstance(info,dict) and type(info.get("job")) is int:
            self.job=info["job"]
        route=data.get("route")
        if isinstance(route,str) and route in ROUTES:
            self.data["route"]=route
        if "sources" in data:
            self.observe("sources",data["sources"])
        if data.get("error"):
            self.data["outcome"]="partial"
        if data.get("text"):
            if self.coaching and isinstance(data["text"],str) and len(self.reply)<=16000:
                self.reply+=data["text"][:16001]
            self.data["received"]=True
            if self.first is None:
                self.first=self.elapsed()

    def question(self,prompt):
        if self.coaching:
            self.prompt=prompt
        self.observe("question",prompt)
        self.data["correction"]=bool(CORRECTION.match(prompt))
        self.data["length"]="short" if len(prompt)<80 else "medium" if len(prompt)<360 else "long"
        previous=self.session.get("dialogPrevious")
        if (previous and previous[:2]==(self.run,self.data["source"]) and self.started-previous[3]<180):
            if self.data["correction"]:
                self.data["previous"]=previous[2]
            if self.coaching:
                self.data["preceding"]=previous[2]

    def rejection(self, reason):
        # No identity, score, timestamp within the day or speech from a failed proof.
        if self.detail and reason in ("no_profile","threshold","ambiguous","references","segments",
                                      "short","conflict","empty","replay","level"):
            try:
                if not self.current():
                    return
                with self.owner.db:
                    self.owner.db.execute("""INSERT INTO dialog_rejections VALUES(?,?,?,?,1)
                        ON CONFLICT(project,run,day,reason) DO UPDATE SET n=min(n+1,100000)""",
                        (self.p,self.run,int(time.time())//DAY,reason))
            except ERRORS:
                return

    def terminal(self,outcome,reply):
        self.reply=reply
        self.data.update(route="room",received=bool(reply),complete=bool(reply),action="command")
        self.finish(outcome)

    def voice(self,ctx,outcome,follow,reply=""):
        try:
            answered=outcome=="answered"
            if self.coaching and answered:
                self.reply=reply
                if (self.shadow and ctx.cap>=4 and "deep" in ctx.rights and ctx.intent
                        and ctx.intent.name=="dialog" and ctx.ident and ctx.source=="browser"):
                    self.voice_grant=(ctx.ident,ctx.serial)
            route=ctx.route if ctx.route in ROUTES else "local"
            name=getattr(ctx,"dialog_model","")
            if name and name not in ("analysis","fast"):
                name="extra"
            model=("fast" if route=="fallback" else "analysis" if route=="deep" else
                   name or "fast" if route=="fast" else "")
            self.data.update(route=route,received=answered,complete=answered,follow=bool(follow),model=model)
            if getattr(ctx,"dialog_target",None):
                self.target(*ctx.dialog_target)
            elif ctx.intent and ctx.intent.name not in ("dialog","info","capabilities"):
                self.target("command",ctx.intent.name)
            self.finish(outcome)
        except ERRORS:
            return

    def target(self,action,name=""):
        self.data.update(action=action,tool=name if name in TOOLS else "desk")
        self.observe("tool",action,self.data["tool"])

    def attempt(self,response):
        dialog_runtime.attempt(self.data,response)
        self.observe("attempt",response)

    def model(self,selected,engine):
        if self.coaching:
            self.data["selected"]=selected.name if selected else engine
            self.data["reason"]=getattr(selected,"reason","explicit")
            self.data["revision"]=dialog_runtime.revision()
        self.data["model"]=("extra" if selected and selected.name not in ("analysis","fast")
                            else selected.name if selected else engine)
        self.phase["routing"]=self.elapsed()

    def typed(self,prompt,answer,ordinary):
        self.markable=ordinary
        if not self.auto or not ordinary:
            return
        try:
            question=clean(prompt,self.p,self.owner.d.front.login_key)
            # Never persist arbitrary replies with a history, a retrieval or a tool source.
            if answer and not self.session["history"] and not self.session.get("summary"):
                reply=clean(answer,self.p,self.owner.d.front.login_key)
                self.example=question+"\n"+reply
            else:
                self.example=question
        except ValueError:
            self.example=""

    def current(self):
        front=self.owner.d.front
        s=self.session
        if self.check_input:
            self.check_input()
        elif (front.sessions.get(self.sid) is not s or not front.session_valid(s)
              or self.generation!=s.get("dialogGeneration",0) or s["project"]!=self.p or s.get("private")):
            return False
        if self.system:
            window=self.owner.system_window(self.p)
            return bool(window and window["run"]==self.run and window["master"]["revision"]==self.master_revision)
        if s.get("dialogConsent")!=self.run or self.data["source"]=="voice" and not s.get("voiceMemory"):
            return False
        state=self.owner.state(self.p,self.session)
        return (state["active"] and state["joined"] and state["run"]==self.run
                and state["master"]["revision"]==self.master_revision)

    def finish(self,outcome,status=0):
        """Revalidate after every asynchronous operation. Diagnostics cannot break the dialogue."""
        d=self.owner.d
        s=self.session
        try:
            if not self.current():
                return
            item=self.data
            if outcome=="answered" and "outcome" in item:
                outcome=item["outcome"]
            if outcome=="answered" and not item["received"]:
                outcome="empty"
            item.update(outcome=outcome if outcome in OUTCOMES else "other",status=status,
                        ms=self.elapsed(),first=self.first,markable=self.markable and outcome=="answered"
                        and item["source"]=="text" and item["route"] in ("fast","analysis") and not item["tool"])
            if self.detail and outcome=="denied":
                grammar=self.detail.record.get("grammar",{})
                item["blockedBy"]=("personal" if grammar.get("personal") is False else
                    "level" if grammar.get("effective") is not None and grammar["effective"]<grammar["required"]
                    else "route_or_policy")
            pair=coach.capture(self,item)
            with d.db:
                event=d.db.execute("INSERT INTO dialog_events(project,stamp,data) VALUES(?,?,?)",
                                   (self.p,int(time.time()),json.dumps(item,separators=(",",":")))).lastrowid
                if pair:
                    d.db.execute("INSERT INTO dialog_pairs(project,event,question,answer) VALUES(?,?,?,?)",
                                 (self.p,event,*pair))
                    if self.detail and (raw:=self.observe("finish",item,pair)):
                        d.db.execute("INSERT INTO dialog_traces VALUES(?,?,?)",(self.p,event,raw))
                        audio=s.setdefault("dialogAudio",{})
                        audio[self.detail.id]=(self.run,event,monotonic(),item["source"]=="voice")
                        if len(audio)>32:
                            audio.pop(next(iter(audio)))
                        if (self.shadow and item["outcome"]=="answered" and not item["tool"]
                                and item["action"]=="dialog" and item.get("served") and pair[1]
                                and (item["source"]=="text" or self.voice_grant)
                                and self.detail.record["requests"]
                                and len(self.prompt)<=coach.MAX_QUESTION and len(self.reply)<=coach.MAX_REPLY):
                            queue=s.setdefault("dialogShadow",{})
                            queue[event]=(self.run,monotonic(),self.voice_grant)
                            if len(queue)>12:
                                queue.pop(next(iter(queue)))
                    d.db.execute("""DELETE FROM dialog_pairs WHERE project=? AND event NOT IN
                        (SELECT event FROM dialog_pairs WHERE project=? ORDER BY event DESC LIMIT 100)""",
                        (self.p,self.p))
                if self.job:
                    jobs=s.setdefault("dialogJobs",{})
                    jobs[self.job]=(self.run,event)
                    if len(jobs)>500:
                        jobs.pop(next(iter(jobs)))
                if item["received"]:
                    s["dialogPrevious"]=(self.run,item["source"],event,monotonic())
                else:
                    s.pop("dialogPrevious",None)
                useful=(item["correction"] or outcome in ("failed","partial","timeout","unclear","empty")
                        or item["ms"]>4000)
                if (self.example and (not self.system or pair) and useful and not item["tool"] and item["route"] not in ("desk","web")
                        and outcome not in ("denied","cancelled")):
                    self.owner.example(self.p,event,self.example,"auto")
                d.db.execute("""DELETE FROM dialog_events WHERE project=? AND id NOT IN
                    (SELECT id FROM dialog_events WHERE project=? ORDER BY id DESC LIMIT 500)""",(self.p,self.p))
        except ERRORS:
            return
