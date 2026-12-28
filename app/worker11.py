"""Networkless phase 11 operations. File names here never refer to a host checkout."""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from . import assembly, craft, office


def cad_environment(root):
    env=dict(os.environ,HOME=str(root))
    if Path("/opt/b1-nss.so").is_file():
        user,group=root/"passwd",root/"group"
        user.write_text(f"studio:x:{os.getuid()}:{os.getgid()}:Studio:{root}:/bin/false\n")
        group.write_text(f"studio:x:{os.getgid()}:\n")
        env.update(LD_PRELOAD="/opt/b1-nss.so",NSS_WRAPPER_PASSWD=str(user),NSS_WRAPPER_GROUP=str(group))
    return env


def preview_mesh(op,root):
    ext={"stepMesh":".step","stlMesh":".stl"}[op]
    (root/("input"+ext)).write_bytes(sys.stdin.buffer.read())
    subprocess.run(["/usr/bin/python3","-I",str(Path(__file__).with_name("solid.py")),str(root),ext],
                   timeout=30,check=True,env=cad_environment(root),stdout=subprocess.DEVNULL)
    return (root/"preview.json").read_text()


def cad(q,root):
    spec=assembly.normalize(q["spec"])
    formats=set(q["formats"])
    if q.get("step"):
        if formats & {"scad","json"}:
            raise ValueError()
        (root/"input.step").write_bytes(base64.b64decode(q["step"],validate=True))
    env=cad_environment(root)
    subprocess.run(["/usr/bin/python3","-I",str(Path(__file__).with_name("solid.py")),str(root)],
                input=json.dumps(spec).encode(),timeout=32,check=True,env=env,stdout=subprocess.DEVNULL)
    metrics=json.loads((root/"metrics.json").read_bytes())
    summary=assembly.measure_text(spec,metrics)
    outputs={}
    for ext in formats.intersection({"step","fcstd","stl"}):
        outputs[ext]=(root/("model."+("FCStd" if ext=="fcstd" else ext))).read_bytes()
    if "scad" in formats:
        outputs["scad"]=assembly.scad(spec).encode()
    if "json" in formats:
        outputs["json"]=json.dumps(spec,indent=2,ensure_ascii=False).encode()
    lines=["Geprüfte Geometrie · Maße in mm · Volumen in mm³",
           "## Bauteile und Bearbeitung"]
    for row,m in zip(spec["parts"],metrics):
        holes=", ".join(f"Ø {h['diameter']} bei ({h['x']}, {h['y']})" for h in row["holes"])
        lines.extend([f"## {row['name']}",f"Position {row['at']} · Drehung XYZ {row['rotate']}°",
            f"Außenmaße {m['bounds']} · Volumen {m['volume']} · Oberfläche {m['area']} mm²",
            f"{len(row['add'])} Ergänzungen und {len(row['cuts'])} Ausschnitte. "
            +("Bohrungen · "+holes if holes else "Keine Bohrungen.")])
    lines.append("Einzelgeometrien geprüft. Kollisionen, Toleranzen und Belastbarkeit separat prüfen.")
    report="\n".join(lines)
    if "md" in formats:
        outputs["md"]=("# "+q["title"]+"\n\n"+report+"\n").encode()
    if "xlsx" in formats:
        outputs["xlsx"]=craft.document(dict(format="xlsx",title="Stückliste",body=summary),root)[1]
    if {"docx","pdf"}&formats:
        doc=craft.document(dict(format="docx",title=q["title"],body=report),root)[1]
        if not q.get("step"):
            from .manual60 import illustrated
            doc=illustrated(doc,spec)
        if "docx" in formats:
            outputs["docx"]=doc
        if "pdf" in formats:
            outputs["pdf"]=office.pdf(doc,"docx",root)
    return outputs,summary


def validate_sources(files):
    if not isinstance(files,dict) or not 1<=len(files)<=24 or len(json.dumps(files).encode())>340000:
        raise ValueError()
    for path,body in files.items():
        if (not re.fullmatch(r"(?:[a-zA-Z0-9][a-zA-Z0-9_-]*/){0,5}[a-zA-Z0-9_][a-zA-Z0-9_.-]*",path)
                or ".." in path or len(path)>225 or not isinstance(body,str) or "\0" in body):
            raise ValueError()


def test_code(files,root):
    validate_sources(files)
    for path,body in files.items():
        if path.endswith(".py"):
            compile(body,path,"exec",dont_inherit=True)
        if path.endswith(".json"):
            json.loads(body)
    py={k:v for k,v in files.items() if k.endswith(".py")}
    if not any(Path(k).name.startswith("test_") for k in py):
        raise ValueError("Mindestens eine test_*.py wählen")
    with (root/"result").open("w+b") as output:
        run=subprocess.run([sys.executable,"-I","-B",str(Path(__file__).with_name("utbox.py").resolve())],
                   cwd=root,env={"LANG":"C.UTF-8"},timeout=9,input=json.dumps(py).encode(),
                   stdout=output,stderr=subprocess.STDOUT,close_fds=True)
        output.seek(0)
        log=output.read(12000).decode("utf-8","replace")
        if run.returncode or not re.search(r"Ran [1-9]\d* tests? in ",log) or not re.search(r"(?m)^OK\b",log):
            return False,log or "Testprozess abgebrochen"
        return True,log


def develop(q,root):
    before=q["before"]
    after=q["after"]
    validate_sources(before)
    validate_sources(after)
    if not before.keys()<=after.keys() or before==after:
        raise ValueError()
    ok,log=test_code(after,root)
    if not ok:
        return {},log
    repo=root/"project"
    repo.mkdir()
    def git(*args):
        return subprocess.check_output(["git","-c","core.hooksPath=/dev/null","-c","user.name=B1 Home",
                  "-c","user.email=local@b1.invalid",*args],cwd=repo,timeout=8,
                  env={"PATH":"/usr/bin:/bin","HOME":str(root),"GIT_CONFIG_NOSYSTEM":"1",
                       "GIT_TERMINAL_PROMPT":"0","LC_ALL":"C.UTF-8"})
    git("init","-q","-b","main","--template=")
    for title,items in (("Basis",before),("Änderung",after)):
        if items is after:
            git("switch","-qc","b1-proposal")
        for path,body in items.items():
            dest=repo/path
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_text(body,encoding="utf-8")
        git("add","--all","--",".")
        git("commit","-qm",title)
    git("diff","--check","main","HEAD")
    result=git("format-patch","--stdout","-1")
    git("bundle","create",str(root/"change.bundle"),"--all")
    git("bundle","verify",str(root/"change.bundle"))
    return {"patch":result,"bundle":(root/"change.bundle").read_bytes()},log


def desktop(q,root):
    from .interaction import desktop_job
    job=desktop_job(q)
    proc=subprocess.run(["xvfb-run","-a","-s","-screen 0 1024x688x24 -nolisten tcp",
            "/usr/bin/python3","-I",str(Path(__file__).with_name("virtual.py")),str(root)],
            check=True,input=json.dumps(job).encode(),timeout=25,stdout=subprocess.PIPE)
    # Compare visible pixel data, independently of scrot's PNG metadata.
    import hashlib
    from .pixels import load
    result=json.loads(proc.stdout)
    frame=load(result["image"])
    result["pixels"]=hashlib.sha256(frame.tobytes()).hexdigest()
    return result


def work(q,root):
    if q["mode"]=="checkWorkbook":
        try:
            craft.validate_package(base64.b64decode(q["input"],validate=True),"xlsx")
        except craft.WorkbookFormula:
            return {"formula":True}
        return {"formula":False}
    if q["mode"]=="checkTests":
        validate_sources(q["files"])
        ok,report=test_code(q["files"],root)
        return dict(ok=ok,report=report)
    if q["mode"]=="cad":
        outputs,report=cad(q,root)
    elif q["mode"]=="office":
        raw,report=office.update(q,root)
        outputs={q["format"]:raw}
        if q["pdf"]:
            outputs["pdf"]=office.pdf(raw,q["format"],root)
    elif q["mode"]=="develop":
        outputs,report=develop(q,root)
    elif q["mode"]=="desktop":
        return desktop(q,root)
    else:
        raise ValueError()
    if any(not 0<len(b)<=craft.MAX for b in outputs.values()) or sum(map(len,outputs.values()))>12*1024**2:
        raise ValueError()
    return dict(outputs={k:base64.b64encode(v).decode() for k,v in outputs.items()},report=report[:12000])


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d:
        if sys.argv[-1] in ("stepMesh","stlMesh"):
            print(preview_mesh(sys.argv[-1],Path(d)))
        else:
            print(json.dumps(work(json.load(sys.stdin),Path(d))))
