"""Local persistent triggers. Schedules cannot approve actions or acquire credentials."""
import time
from . import memory, programs

FILE_EVENT="Dateiänderung"


class RuleBlocked(ValueError):
    """A rule needs an existing grant before activation."""


SCHEMA="""
CREATE TABLE IF NOT EXISTS timers(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,kind TEXT,body TEXT,period INTEGER,
 due INTEGER,event TEXT,program INTEGER,enabled INTEGER DEFAULT 1,last INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS timers_due ON timers(enabled,due);
CREATE TABLE IF NOT EXISTS alerts(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,created INTEGER,title TEXT,body TEXT,
 seen INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS alerts_scope ON alerts(project,id);
CREATE TABLE IF NOT EXISTS journal(
 id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,created INTEGER,action TEXT,outcome TEXT);
"""


class Agenda:
    def __init__(self,db,planner):
        self.db=db
        self.planner=planner
        self.policy=None
        self.db.executescript(SCHEMA)

    def log(self,p,action,outcome="OK"):
        with self.db:
            self.db.execute("INSERT INTO journal(project,created,action,outcome) VALUES(?,?,?,?)",
                      (p,int(time.time()),action,outcome))
            self.db.execute("""DELETE FROM journal WHERE project=? AND id NOT IN
                (SELECT id FROM journal WHERE project=? ORDER BY id DESC LIMIT 300)""",(p,p))

    def notify(self,p,title,body):
        with self.db:
            self.db.execute("INSERT INTO alerts(project,created,title,body) VALUES(?,?,?,?)",
                   (p,int(time.time()),title,body[:5000]))
            self.db.execute("""DELETE FROM alerts WHERE project=? AND id NOT IN
                  (SELECT id FROM alerts WHERE project=? ORDER BY id DESC LIMIT 100)""",(p,p))

    def index_issue(self,p):
        if self.policy and self.policy.limit(p,"files")<2:
            return "Für „Dateiänderung“ benötigt das Werkzeug „Dateien“ mindestens Stufe 2."
        if not self.planner.shelf.epoch(p):
            return "Für „Dateiänderung“ zuerst unter „Wissen“ auf „Ordner freigeben“ klicken."
        return ""

    def issue(self,p,event,kind,program):
        if event==FILE_EVENT and (issue:=self.index_issue(p)):
            return issue
        if kind in ("Analyse","Projektfrage") and self.policy and self.policy.limit(p,"plan")<2:
            return "Für diese Regel benötigt die Planung mindestens Stufe 2."
        if kind=="Python":
            if type(program) is not int or not 1<=program<2**63:
                return "Bitte eine gültige Programmversion auswählen."
            if self.policy and self.policy.limit(p,"python")<2:
                return "Python benötigt mindestens Stufe 2."
            try:
                programs.authorize(self.db,p,program,"timers")
                if programs.get(self.db,p,program)["status"]!="aktiv":
                    return "Programmversion ist nicht aktiv."
            except ValueError:
                return "Programmfreigabe fehlt. Bei dieser Version „In bestätigten Regeln“ prüfen."
        return ""

    def require_rule(self,p,event,kind,program):
        if issue:=self.issue(p,event,kind,program):
            raise RuleBlocked(issue)

    def validate(self,p,params):
        kind=params["kind"]
        body=params["body"]
        event=params.get("event","")
        due=params["due"]
        period=params["period"]
        program=params.get("program")
        if (kind not in ("Hinweis","Analyse","Projektfrage","Python") or not memory.safe(body,700)
                or event not in ("",FILE_EVENT,"Dienst ausgefallen","Auftrag beendet")
                or type(due)!=int or not 1<=due<4102444800
                or type(period)!=int or period and not 300<=period<=31536000
                or event=="Auftrag beendet" and kind in ("Analyse","Projektfrage")
                or self.db.execute("SELECT COUNT(*) FROM timers WHERE project=?",(p,)).fetchone()[0]>=60):
            raise ValueError()
        self.require_rule(p,event,kind,program)
        return (kind,body,period,0 if event else due,event,program if kind=="Python" else None)

    def add(self,p,params):
        with self.db:
            return self.db.execute("""INSERT INTO timers(project,kind,body,period,due,event,program)
                     VALUES(?,?,?,?,?,?,?)""",(p,*self.validate(p,params))).lastrowid

    def discard_file_events(self,p):
        # A queued change belongs to the old grant. Keep the owner's pause setting.
        self.db.execute("UPDATE timers SET due=0 WHERE project=? AND event=? AND due<>0",(p,FILE_EVENT))

    def event(self,p,event,now=None):
        now=now or int(time.time())
        if self.policy and self.policy.limit(p,"rules")<2:
            return
        if event==FILE_EVENT and self.index_issue(p):
            return
        with self.db:
            self.db.execute("""UPDATE timers SET due=? WHERE project=? AND event=? AND enabled=1
                  AND due=0 AND ?-last>=60""",(now,p,event,now))

    def pending(self,now):
        # Page past blocked rules. Never hold a cursor over a dispatch or use
        # OFFSET on rows whose due date changes as we claim them.
        after=(0,0)
        while True:
            rows=self.db.execute("""SELECT * FROM timers WHERE enabled=1 AND due>0
                AND due<=? AND (due,id)>(?,?) ORDER BY due,id LIMIT 32""",(now,*after)).fetchall()
            if not rows:
                return
            after=rows[-1]["due"],rows[-1]["id"]
            yield from rows
            if len(rows)<32:
                return

    async def tick(self,now=None,heavy=True):
        now=now or int(time.time())
        remaining=10
        for row in self.pending(now):
            if not remaining:
                break
            p,kind,body=row["project"],row["kind"],row["body"]
            if row["event"]==FILE_EVENT and self.index_issue(p):
                with self.db:
                    self.discard_file_events(p)
                continue
            if not heavy and kind!="Hinweis":
                continue
            tool={"Analyse":"plan","Projektfrage":"plan","Python":"python"}.get(kind,"rules")
            if self.policy and min(self.policy.limit(p,"rules"),self.policy.limit(p,tool))<2:
                continue
            if kind in ("Projektfrage","Analyse") and self.planner.executing:
                continue
            # Reserve once before dispatch. Collapse missed intervals on restart.
            period=row["period"]
            due=(0 if row["event"] or not period else row["due"]+((now-row["due"])//period+1)*period)
            with self.db:
                claim=self.db.execute("""UPDATE timers SET last=?,due=?,enabled=?
                       WHERE id=? AND due=? AND enabled=1""",
                       (now,due,int(bool(due or row["event"])),row["id"],row["due"]))
                if claim.rowcount!=1:
                    continue
                remaining-=1
            try:
                if kind in ("Projektfrage","Analyse"):
                    ident=self.planner.create(p,body,grounded=kind=="Projektfrage")
                    self.planner.start(p,ident)
                    result="Auftrag "+str(ident)+" gestartet"
                elif kind=="Python":
                    programs.authorize(self.db,p,row["program"],"timers")
                    result=await programs.apply(self.db,p,row["program"],body)
                    if not self.db.execute("SELECT id FROM timers WHERE id=?",(row["id"],)).fetchone():
                        continue
                else:
                    result=body
                self.notify(p,row["event"] or kind,result)
                self.log(p,"Regel "+str(row["id"]))
            except Exception:
                with self.db:
                    if self.db.execute("UPDATE timers SET enabled=0 WHERE id=?",(row["id"],)).rowcount:
                        self.notify(p,"Regel pausiert","Ausführung fehlgeschlagen. Berechtigungen prüfen.")

    def suggestions(self,p,stage):
        tips=[]
        if stage in ("error","degraded"):
            tips.append("Einrichtung unvollständig. Prüfe den lokalen Dienststatus und den letzten Abnahmetest.")
        if self.db.execute("SELECT 1 FROM docs WHERE project=? AND state<>'bereit'",(p,)).fetchone():
            tips.append("Einige Quellen sind nicht lesbar. Prüfe Format und Textschicht oder verwende die Texterkennung.")
        if self.db.execute("SELECT 1 FROM plans WHERE project=? AND status IN ('Unterbrochen','Prüfung offen','Belege fehlen')",(p,)).fetchone():
            tips.append("Ein Auftrag braucht Aufmerksamkeit. Prüfe Teilantworten und Quellen vor einem erneuten Lauf.")
        if self.db.execute("SELECT 1 FROM programs WHERE project=? AND status='Entwurf'",(p,)).fetchone():
            tips.append("Ein Python-Entwurf wartet auf den isolierten Test.")
        if self.db.execute("SELECT 1 FROM jobs WHERE project=? AND rating=-1 AND pending=1",(p,)).fetchone():
            tips.append("Eine Korrektur ist für die nächste Arbeitspause vorgemerkt.")
        return tips
