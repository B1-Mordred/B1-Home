"""Learn from local traces. Only closed-vocabulary plans can leave the offline lab."""
import json
import time

from . import skills
from .memory import safe

encode=lambda data: json.dumps(data,ensure_ascii=False,separators=(",",":"))


class Learner:
    def __init__(self,store):
        self.db=store.db

    def current(self,scope,ident):
        return self.db.execute("""SELECT s.*,v.plan FROM skills s LEFT JOIN versions v ON
            s.id=v.skill AND s.active=v.rev WHERE s.project=? AND s.id=?""",(scope,ident)).fetchone()

    def match(self,scope,question):
        topic=set(skills.anchors(question))
        if not topic:
            return None
        kind=skills.family(question)
        candidates=self.db.execute("""SELECT s.*,v.plan FROM skills s JOIN versions v ON s.id=v.skill
            AND s.active=v.rev WHERE s.project=? AND s.kind=? AND s.paused=0 AND v.rejected=0""",(scope,kind))
        best,weight=None,0
        for row in candidates:
            keys=set(json.loads(row["anchors"]))
            overlap=keys & topic
            score=len(overlap)/max(1,min(len(keys),len(topic)))
            if overlap and score>=.5 and score>weight and skills.valid(kind,json.loads(row["plan"])):
                best,weight=row,score
        return best

    def trace(self,scope,item,question,answer,route,duration,applied=None,error=False):
        if not safe(question):
            return None
        kind=skills.family(question)
        keys=skills.anchors(question)
        wants=skills.signals(question)
        can_learn=bool(keys and (route=="analysis" or kind!="Analyse" or len(wants)>=2 or applied))
        if not can_learn:
            return None
        clean=safe(answer,12000)
        completed=not error and bool(clean)
        observed=skills.observed(answer) if completed else []
        checks=wants
        if applied:
            # Assess learned output requirements even when the owner does not repeat them.
            plan=json.loads(applied["plan"])
            extras=[s for s in plan if s in skills.PATTERNS and s not in skills.BASE[kind]]
            checks=skills.merge([*extras,*wants])
        score=skills.quality(answer,checks) if completed else 0
        ident,revision=(applied["id"],applied["active"]) if applied else (None,None)
        outcome="unavailable" if error else "excluded" if not clean else "weak" if score<80 else "ok"
        with self.db:
            row=self.db.execute("""INSERT INTO jobs(project,item,kind,anchors,requested,observed,
                  quality,ms,skill,revision,pending,created,outcome) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                  RETURNING id""",(scope,item,kind,encode(keys),encode(wants),encode(observed),score,
                  max(0,int(duration)),ident,revision,int(completed),int(time.time()),outcome)).fetchone()
            if applied and completed:
                self.regression(scope,ident,revision)
        return row[0] if completed else None

    def feedback(self,scope,job,rating,correction=""):
        if type(job) is not int or type(rating) is not int or rating not in (-1,1):
            raise ValueError()
        if correction and not safe(correction,240):
            raise ValueError()
        change=skills.signals(correction)
        if correction and not change:
            raise ValueError("Keine bekannte Korrektur")
        with self.db:
            row=self.db.execute("""UPDATE jobs SET rating=?,correction=?,pending=1
               WHERE project=? AND id=? AND rating=0 AND outcome IN ('ok','weak')
               RETURNING skill,revision""",(rating,encode(change),scope,job)).fetchone()
            if not row:
                raise ValueError()
            if rating<0 and row["skill"]:
                self.regression(scope,*row,negative=True)
        return change

    def metrics(self,ident,version):
        stats=self.db.execute("""SELECT count(*) n, coalesce(round(avg(ms)),0) ms,
          sum(CASE WHEN rating=1 OR (rating=0 AND quality>=80) THEN 1 ELSE 0 END) ok,
          sum(CASE WHEN rating=1 THEN 1 ELSE 0 END) positive,
          sum(CASE WHEN rating=-1 THEN 1 ELSE 0 END) negative
          FROM jobs WHERE skill=? AND revision=? AND outcome IN ('ok','weak')""",(ident,version)).fetchone()
        return {"runs":stats["n"],"ms":int(stats["ms"]),
                "success":round((stats["ok"] or 0)/stats["n"],3) if stats["n"] else None,
                "positive":stats["positive"] or 0,"negative":stats["negative"] or 0}

    def regression(self,scope,ident,revision,negative=False):
        active=self.current(scope,ident)
        if not active or not revision or revision!=active["active"] or active["paused"]:
            return
        v=self.db.execute("SELECT parent FROM versions WHERE skill=? AND rev=?",(ident,revision)).fetchone()
        if not v:
            return
        parent=v[0]
        now=self.metrics(ident,revision)
        prior=self.metrics(ident,parent)
        reason=""
        if negative and parent:
            reason="Negative Rückmeldung"
        elif min(now["runs"],prior["runs"])>=3:
            if now["success"] < prior["success"]-.15:
                reason="Erfolgsquote gesunken"
            elif now["ms"]>max(250,prior["ms"]*1.75) and now["success"]<=prior["success"]:
                reason="Laufzeit gestiegen"
        if reason:
            self.rollback(scope,ident,reason)

    def rollback(self,scope,ident,reason="Manuell"):
        active=self.current(scope,ident)
        if not active or not active["active"]:
            raise ValueError()
        parent=self.db.execute("""SELECT parent FROM versions WHERE skill=? AND rev=?""",
                               (ident,active["active"])).fetchone()[0]
        if not parent:
            raise ValueError()
        self.db.execute("UPDATE versions SET rejected=1 WHERE skill=? AND rev=?",(ident,active["active"]))
        self.db.execute("UPDATE skills SET active=?,note=? WHERE id=?",
                        (parent,"Zurückgesetzt · "+reason,ident))
        self.db.execute("UPDATE jobs SET pending=0 WHERE skill=? AND revision=? AND correction='[]'",
                        (ident,active["active"]))

    def control(self,scope,ident,action):
        row=self.current(scope,ident)
        if not row:
            raise ValueError()
        with self.db:
            if action=="rollback":
                self.rollback(scope,ident)
            elif action=="forgetSkill":
                self.db.execute("DELETE FROM jobs WHERE project=? AND (skill=? OR (kind=? AND anchors=?))",
                             (scope,ident,row["kind"],row["anchors"]))
                self.db.execute("DELETE FROM skills WHERE id=?",(ident,))
            elif action in ("pause","resume"):
                self.db.execute("UPDATE skills SET paused=? WHERE id=?",(int(action=="pause"),ident))
            else:
                raise ValueError()

    def proposal(self,job):
        # A first failed task alone is not evidence that a procedure worked.
        if (job["rating"]<0 or (not job["rating"] and job["quality"]<80)) and not job["skill"] and job["correction"]=="[]":
            return None
        scope=job["project"]
        if job["skill"]:
            skill=self.current(scope,job["skill"])
            if not skill:
                return None
        else:
            row=self.db.execute("SELECT id FROM skills WHERE project=? AND kind=? AND anchors=?",
                                (scope,job["kind"],job["anchors"])).fetchone()
            skill=self.current(scope,row[0]) if row else None
        if skill and skill["paused"]:
            return None
        previous=json.loads(skill["plan"]) if skill else []
        ident=skill["id"] if skill else -1
        traces=self.db.execute("""SELECT * FROM jobs WHERE project=? AND (skill=? OR
           (skill IS NULL AND kind=? AND anchors=?)) AND id<=? AND outcome IN ('ok','weak')
           ORDER BY id DESC LIMIT 12""",(scope,ident,job["kind"],job["anchors"],job["id"])).fetchall()
        evidence=[json.loads(t["observed"]) for t in traces
                  if t["rating"]>0 or (not t["rating"] and t["quality"]>=80)]
        corrections=skills.merge([s for t in reversed(traces) for s in json.loads(t["correction"])])
        wants=json.loads(job["requested"])
        if (job["rating"]<0 or (not job["rating"] and job["quality"]<80)) and not corrections:
            extra=next((k for k in ("test","assumptions","example","risks") if k not in previous),None)
            if extra:
                corrections.append(extra)
        case={"kind":job["kind"],"old":previous,"evidence":evidence,
              "targets":skills.merge([*wants,*corrections]),
              "new":skills.derive(job["kind"],previous,evidence,wants,corrections)}
        if previous==case["new"] or self.db.execute("""SELECT 1 FROM versions WHERE skill=?
                   AND rejected=1 AND plan=?""",(ident,encode(case["new"]))).fetchone():
            return None
        return case,ident,skill["active"] if skill else 0

    async def work(self,assess):
        job=self.db.execute("SELECT * FROM jobs WHERE pending=1 AND can_learn(project) ORDER BY id LIMIT 1").fetchone()
        if not job:
            return False
        proposed=self.proposal(job)
        if not proposed:
            with self.db:
                self.db.execute("UPDATE jobs SET pending=0 WHERE id=?",(job["id"],))
            return True
        case,ident,parent=proposed
        result=await assess(case)
        # Recompute the decision locally. A worker cannot return instructions or change permissions.
        if result!=skills.evaluate(case):
            raise ValueError("Laborprüfung ungültig")
        with self.db:
            current=self.db.execute("SELECT * FROM jobs WHERE id=? AND can_learn(project)",(job["id"],)).fetchone()
            if not current or tuple(current)!=tuple(job) or self.proposal(current)!=proposed:
                return True
            self.db.execute("UPDATE jobs SET pending=0 WHERE id=?",(job["id"],))
            if not result["accepted"]:
                return True
            if ident<0:
                ident=self.db.execute("INSERT INTO skills(project,kind,anchors) VALUES(?,?,?)",
                                      (job["project"],job["kind"],job["anchors"])).lastrowid
            rev=self.db.execute("SELECT COALESCE(MAX(rev),0)+1 FROM versions WHERE skill=?",(ident,)).fetchone()[0]
            self.db.execute("INSERT INTO versions VALUES(?,?,?,?,?,?,?,?,0)",
                         (ident,rev,parent,encode(case["new"]),result["score"],result["previous"],
                          result["tests"],int(time.time())))
            self.db.execute("UPDATE skills SET active=?,note=? WHERE id=?",
                            (rev,"Automatisch geprüft und aktiviert",ident))
            if not job["skill"]:
                # Training examples do not inflate the performance of a new release.
                self.db.execute("UPDATE jobs SET skill=? WHERE id=?",(ident,job["id"]))
        return True

    def catalogue(self,scope):
        result=[]
        for row in self.db.execute("SELECT * FROM skills WHERE project=? ORDER BY id DESC",(scope,)):
            versions=[]
            for v in self.db.execute("SELECT * FROM versions WHERE skill=? ORDER BY rev DESC",(row["id"],)):
                plan=json.loads(v["plan"])
                versions.append({**dict(v),"plan":[skills.STEPS[s] for s in plan],
                                 **self.metrics(row["id"],v["rev"])})
            result.append({**dict(row),"anchors":json.loads(row["anchors"]),"versions":versions})
        return result
