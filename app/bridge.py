"""Short-lived, single-use requests. Host polling only via an explicit terminal command."""
import base64
import json
import os
from pathlib import Path
import re
import secrets
import sys
import time
from . import authority, storage, personal

SERVICES=("studio","voice","encoder","skill-lab")
VERBS=("start","stop","restart","status","code","codex")


def validate(verb,service,prompt):
    if verb not in VERBS or not isinstance(prompt,str) or len(prompt.encode())>48000:
        raise ValueError()
    if verb in ("code","codex"):
        if service!="editor" or not prompt.strip() or "\0" in prompt:
            raise ValueError()
    elif service not in SERVICES or prompt:
        raise ValueError()
    if verb=="codex" and os.getenv("B1_CODEX_ENABLED")!="true":
        raise ValueError()


def ticket(db,p,epoch,verb,service,prompt):
    validate(verb,service,prompt)
    ident=secrets.token_hex(16)
    db.execute("INSERT INTO tickets VALUES(?,?,?,?,?,?,?,'pending')",
               (ident,p,epoch,int(time.time())+180,verb,service,prompt))
    return ident


def claim(db,ident,consume):
    if not re.fullmatch("[a-f0-9]{32}",ident):
        raise ValueError()
    rules=authority.Policy(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM tickets WHERE id=? AND state='pending' AND expires>?",
                       (ident,int(time.time()))).fetchone()
        if not row:
            raise ValueError()
        _,project,epoch,_,verb,service,prompt,_=row
        validate(verb,service,prompt)
        if epoch!=rules.view(project)["epoch"] or not db.execute(
            "SELECT 1 FROM tickets WHERE id=? AND epoch=coalesce((SELECT epoch FROM authority WHERE project=?),0)",
            (ident,project)).fetchone():
            raise ValueError()
        rules.require(project,"desktop" if verb in ("code","codex") else "docker")
        if consume:
            if db.execute("UPDATE tickets SET state='running',prompt='' WHERE id=? AND state='pending'",
                          (ident,)).rowcount!=1:
                raise ValueError()
            db.execute("INSERT INTO activity(project,kind,created,outcome,info,undo) VALUES(?,?,?,?,?,'')",
                    (project,"host",int(time.time()),"Gestartet",verb+" · "+service))
        return verb,service,prompt


def finish(db,ident,mode,body=b""):
    """Keep only a short-lived text response, never execute or index it."""
    if mode not in ("ok","failed"):
        raise ValueError()
    with db:
        row=db.execute("""DELETE FROM tickets WHERE id=? AND state='running'
                           RETURNING project,verb,service,epoch""",(ident,)).fetchone()
        if not row:
            raise ValueError()
        p,verb,service,epoch=row
        current=db.execute("SELECT epoch FROM authority WHERE project=?",(p,)).fetchone()
        if mode=="ok" and service=="editor" and epoch==(current[0] if current else 0):
            try:
                if not 0<len(body)<=48000:
                    raise ValueError()
                text=personal.clean(body.decode(),48000,lines=True)
            except ValueError:
                mode="failed"
            else:
                db.execute("INSERT INTO tickets VALUES(?,?,?,?,?,?,?,'result')",
                           (ident,p,epoch,int(time.time())+86400,verb,service,text))
        db.execute("INSERT INTO activity(project,kind,created,outcome,info,undo) VALUES(?,?,?,?,?,'')",
                   (p,"host",int(time.time()),mode,verb+" · "+service))
    return mode


def main():
    if os.getenv("B1_ENDPOINT_MODE","local")!="local" or os.getenv("B1_WORKBENCH_ENABLED")!="true":
        raise ValueError()
    db=storage.connect(Path("/state/memory.sqlite"))
    try:
        mode,ident=sys.argv[1:3]
        if mode in ("ok","failed"):
            body=sys.stdin.buffer.read(48001) if sys.argv[3:]==["result"] else b""
            if finish(db,ident,mode,body)=="failed":
                raise ValueError()
            return
        verb,service,prompt=claim(db,ident,mode=="claim")
        if mode=="show":
            print(verb,service)
            if prompt:
                print("Auftrag (JSON)",json.dumps(prompt,ensure_ascii=True))
        elif mode=="claim":
            print(verb,service,base64.b64encode(prompt.encode()).decode() or "-")
        else:
            raise ValueError()
    finally:
        db.close()


if __name__=="__main__":
    try:
        main()
    except Exception:
        sys.exit("Host-Auftrag fehlt, gesperrt oder abgelaufen.")
