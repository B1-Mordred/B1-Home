"""Owner policy. Models, task descriptions and tools cannot modify these ceilings."""
import hmac
import json
import os
import time

TOOLS = ("plan","files","memory","python","rules","research","github","office","cad","browser",
         "git","desktop","docker","calendar","mail","tasks","home","vision","cameras","speakers","initiative","delegation","partner","practice","nodes","firmware","world","regulation","terminals","vacuum","wled","adapters","house","cinema",
         "inventory","journey","habits","repairs","household","roomnet","location")
TOOL_NAMES = {
    "plan": "Aufträge",
    "files": "Dateien",
    "memory": "Gedächtnis",
    "python": "Python-Skills",
    "rules": "Regeln",
    "research": "Webbeobachtung",
    "github": "GitHub",
    "office": "Office",
    "cad": "CAD",
    "browser": "Browser",
    "git": "Git",
    "desktop": "Desktop",
    "docker": "Docker",
    "calendar": "Kalender",
    "mail": "E-Mail",
    "tasks": "Aufgaben und Entscheidungen",
    "home": "Smart Home",
    "vision": "Sehen",
    "cameras": "Kameras und Räume",
    "speakers": "Sprachbefehle",
    "initiative": "Eigeninitiative",
    "delegation": "Projektaufträge",
    "partner": "Werkstatt",
    "practice": "Lernabläufe",
    "nodes": "Geräte und Räume",
    "firmware": "Firmware und USB",
    "world": "Arbeitsplatz",
    "regulation": "Zielregelung",
    "terminals": "Übergabe und Terminal-USB",
    "vacuum": "Valetudo · Saugroboter",
    "wled": "WLED · Licht (unkritisch)",
    "adapters": "Lokale Sensoradapter",
    "house": "Hausautomation",
    "cinema": "Mediathek · Plex und NAS",
    "inventory": "Zentrales Inventar",
    "journey": "Persönliche Autonomie",
    "habits": "Profil und Gewohnheiten",
    "repairs": "Sensor-Selbsttest",
    "household": "Haushalt",
    "roomnet": "Raumdaten am Terminal",
    "location": "Standort",
}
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


class Denied(ValueError):
    """Fixed labels and numeric ceilings for the authenticated project desk."""


def level(n):
    if type(n) is not int or not 0 <= n <= 4:
        raise ValueError("Stufe 0 bis 4 erforderlich")
    return n


def credentials(front, code):
    from .device_admin import PinConfirmation
    if isinstance(code, PinConfirmation):
        code.consume(front)
        return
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

    def manual_limit(self, p, tool, task=4):
        """For an explicit local control. Keep the requested action/device cap."""
        from . import manual
        limit = self.limit(p, tool, task)
        selected = manual.selection(self, p)
        if selected is None:
            return limit
        # A pending action cannot change its operator while it is waiting.
        # This also applies if ordinary tool permissions would have sufficed.
        return task if selected and not self.stopped else 0

    def manual_require(self, p, tool, n=2, task=4):
        if self.manual_limit(p, tool, task) < n:
            self.require(p, tool, n, task)
            raise Denied("Adminzugang beendet. Bitte erneut prüfen.")

    def require(self,p,tool,n=2,task=4):
        if self.limit(p,tool,task)<n:
            view=self.view(p)
            reasons=[]
            if self.stopped:
                reasons.append("Notstopp aktiv")
            else:
                if self.maximum<n:
                    reasons.append(f"globale Obergrenze auf {self.maximum}")
                if view["level"]<min(self.maximum,n):
                    reasons.append(f"Projektstufe auf {view['level']}")
                if view["tools"][tool]<n:
                    reasons.append(f"{TOOL_NAMES[tool]} auf {view['tools'][tool]}")
                if task<n:
                    reasons.append(f"Auftragsgrenze auf {task}")
            raise Denied(f"{TOOL_NAMES[tool]} · Stufe {n} erforderlich, wirksam ist {self.limit(p,tool,task)}. "
                         + ", ".join(reasons) + ".")

    def check(self,p,op,*,manual=False):
        if op in READ or op in ("policy","halt","confirm"):
            return
        # Preserve ordinary policy checks outside explicit user administration.
        # Changing a preference never grants inference or background permissions.
        if op=="modelPolicy" and self.view(p)["level"]==4:
            return
        require = self.manual_require if manual else self.require
        if op=="modelRetest":
            return require(p,"plan",3)
        group=next((k for k,ops in GROUPS.items() if op in ops),"plan")
        require(p,group,1 if op in DRAFT else 2)

    def validate(self,n,tools):
        if self.stopped or level(n)>self.maximum or not isinstance(tools,dict) or not set(tools)<=set(TOOLS):
            raise ValueError()
        return {k:level(tools.get(k,2)) for k in TOOLS}

    def unchanged(self,p,n,tools):
        # Compare stored intent. A global cap may hide a higher project level.
        requested=self.validate(n,tools)
        current,stored,_=self.rules.get(p,(2,{},0))
        return current==n and requested=={k:stored.get(k,2) for k in TOOLS}

    def pure_increase(self,p,n,tools):
        """Check stored ceilings, including changes hidden by the effective limit."""
        requested=self.validate(n,tools)
        current,stored,_=self.rules.get(p,(2,{},0))
        changed={k for k in TOOLS if requested[k]!=stored.get(k,2)}
        return (n==current and n>=2 and bool(changed)
                and all(requested[k]>stored.get(k,2) for k in changed))

    def change(self,p,n,tools):
        limits=self.validate(n,tools)
        epoch=self.view(p)["epoch"]+1
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO authority VALUES(?,?,?,?)",(p,n,json.dumps(limits),epoch))
        self.rules[p]=(n,limits,epoch)
