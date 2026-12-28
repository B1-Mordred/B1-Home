"""Owner policy. Models, task descriptions and tools cannot modify these ceilings."""
import hmac
import json
import os
import time

TOOLS = ("plan","files","memory","python","rules","research","github","office","cad","browser",
         "git","desktop","docker","calendar","mail","tasks","home","vision","cameras","speakers","initiative","delegation","partner","practice","nodes","firmware","world","regulation","terminals","vacuum","wled","adapters","house","cinema",
         "inventory","journey","habits","repairs","household","roomnet","location")
TABLES = """
CREATE TABLE IF NOT EXISTS authority(project TEXT PRIMARY KEY, level INTEGER, tools TEXT, epoch INTEGER);
CREATE TABLE IF NOT EXISTS emergency(slot INTEGER PRIMARY KEY CHECK(slot=1));
"""
READ = {"inspect","find","ask","autoDocs","screen","context","discard","cancel","report","download"}
DRAFT = {"design","test","start","retry"}
GROUPS = {
    "files": {"write","patch","import","scan","enable","rescan","disable","note","unlink","tool","saveResult","undo"},
    "python": {"design","test","run","activate","pauseProgram","revert","deleteProgram","permit"},
    "rules": {"timer","pauseTimer","resumeTimer","removeTimer","clearAlerts","seen"},
    "research": {"report","monitor","unwatch"},
    "memory": {"share","unshare","clearPast"},
    "github": {"github","publish"},
}


def level(n):
    if type(n) is not int or not 0 <= n <= 4:
        raise ValueError("Stufe 0 bis 4 erforderlich")
    return n


def credentials(front, code):
    now = time.monotonic()
    while front.fails and front.fails[0] < now - 60:
        front.fails.popleft()
    if len(front.fails) >= 8 or not hmac.compare_digest(str(code).encode(),front.login_key.encode()):
        front.fails.append(now)
        raise ValueError("Lokalen Anmeldecode prüfen")


class Policy:
    def __init__(self,db):
        self.db=db
        self.maximum=level(int(os.getenv("B1_AUTONOMY_MAX","4")))
        db.executescript(TABLES)
        self.stopped=bool(db.execute("SELECT 1 FROM emergency").fetchone())
        self.rules={p:(n,json.loads(tools),epoch) for p,n,tools,epoch in db.execute("SELECT * FROM authority")}
        # Before sites existed, projects could not set a separate location ceiling.
        # Inherit only their existing public research scope. Never replace an explicit cap.
        for n,tools,_ in self.rules.values():
            tools.setdefault("location",max(2,min(n,tools.get("research",2))))
        db.create_function("can_learn",1,lambda p:int(self.limit(p,"memory")>=2))
        db.create_function("can_index",1,lambda p:int(self.limit(p,"files")>=2))

    def view(self,p):
        n,tools,epoch=self.rules.get(p,(2,{},0))
        return dict(maximum=self.maximum,level=0 if self.stopped else min(n,self.maximum),epoch=epoch,
                    tools={t:tools.get(t,2) for t in TOOLS})

    def limit(self,p,tool,task=4):
        if tool not in TOOLS:
            raise ValueError()
        n,tools,_=self.rules.get(p,(2,{},0))
        return min(0 if self.stopped else self.maximum,n,tools.get(tool,2),level(task))

    def require(self,p,tool,n=2,task=4):
        if self.limit(p,tool,task)<n:
            raise ValueError("Autonomiestufe oder Werkzeugfreigabe fehlt")

    def check(self,p,op):
        if op in READ or op in ("policy","halt","confirm"):
            return
        group=next((k for k,ops in GROUPS.items() if op in ops),"plan")
        self.require(p,group,1 if op in DRAFT else 2)

    def validate(self,n,tools):
        if self.stopped or level(n)>self.maximum or not isinstance(tools,dict) or not set(tools)<=set(TOOLS):
            raise ValueError()
        return {k:level(tools.get(k,2)) for k in TOOLS}

    def unchanged(self,p,n,tools):
        # Compare stored intent. A global cap may hide a higher project level.
        requested=self.validate(n,tools)
        current,stored,_=self.rules.get(p,(2,{},0))
        return current==n and requested=={k:stored.get(k,2) for k in TOOLS}

    def change(self,p,n,tools):
        limits=self.validate(n,tools)
        epoch=self.view(p)["epoch"]+1
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO authority VALUES(?,?,?,?)",(p,n,json.dumps(limits),epoch))
        self.rules[p]=(n,limits,epoch)
