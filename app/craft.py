"""Networkless, disposable studio worker. Only fixed tools and parameterized geometry."""
import base64
import csv
import io
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile
from xml.etree import ElementTree as ET

MAX=5*1024*1024
OFFICE=("docx","xlsx","pptx")
CAD=("scad","stl","fcstd","step")


def value(x,n=40000):
    if not isinstance(x,str) or not x.strip() or len(x)>n or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]",x):
        raise ValueError()
    return x


class WorkbookFormula(ValueError):
    """Fixed refusal reason, without formula contents or cell data."""


def validate_package(raw,fmt):
    """Refuse remote relationships, active content, embedded objects and excessive expansion."""
    if fmt not in OFFICE or not 1<=len(raw)<=MAX:
        raise ValueError()
    main={"docx":"word/document.xml","xlsx":"xl/workbook.xml","pptx":"ppt/presentation.xml"}[fmt]
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        if (len(names)>1200 or len(names)!=len(set(names)) or main not in names or
                sum(f.file_size for f in z.infolist())>24*1024**2):
            raise ValueError()
        for name in names:
            # Exact printer metadata in the pinned python-pptx blank template.
            if (name=="ppt/printerSettings/printerSettings1.bin" and hashlib.sha256(z.read(name)).hexdigest()==
                    "d7768f87e07d29634782e448ece1cddd05a52b9499254222b1190bc8f6dc579e"):
                continue
            if (name.startswith("/") or ".." in name.split("/") or "\\" in name or
                    re.search(r"(?i)vba|activex|externallinks|embeddings|oleobject|connections|\.bin$|customui",name)):
                raise ValueError()
            if name.lower().endswith((".xml",".rels")):
                data=z.read(name)
                if b"\x00" in data or re.search(rb"(?i)<!DOCTYPE|<!ENTITY|macroenabled|DDEAUTO|INCLUDETEXT|INCLUDEPICTURE",data):
                    raise ValueError()
                for el in ET.fromstring(data).iter():
                    tag=el.tag.split("}")[-1].lower()
                    if tag=="relationship" and (el.get("TargetMode","").lower()=="external" or
                            re.search(r"^\s*(?:\w+:|//|\\)",el.get("Target",""))):
                        raise ValueError()
                    if fmt=="xlsx" and tag=="f":
                        raise WorkbookFormula()
                    if tag in ("oleobj","altchunk","script","instrtext","fldsimple") or fmt=="xlsx" and tag in (
                            "externalreference","ddelink","hyperlink") or (tag=="definedname" and
                            el.get("name")!="_xlnm._FilterDatabase"):
                        raise ValueError()


def document(q,folder):
    fmt=q["format"]
    if fmt not in OFFICE:
        raise ValueError()
    out=folder/("Dokument."+fmt)
    old=base64.b64decode(q.get("input",""),validate=True)
    if old:
        validate_package(old,fmt)
        src=io.BytesIO(old)
    else:
        src=None
    title=value(q["title"],140)
    text=value(q["body"])
    if fmt=="docx":
        from docx import Document
        from docx.shared import Pt,RGBColor
        doc=Document(src)
        if old:
            doc.add_page_break()
        heading=doc.add_heading(title,0)
        heading.runs[0].font.color.rgb=RGBColor(23,67,86)
        for line in text.splitlines()[:1001]:
            if line.startswith("## "):
                doc.add_heading(line[3:],1)
            else:
                para=doc.add_paragraph()
                para.add_run(line).font.size=Pt(11)
        if len(text.splitlines())>1000:
            raise ValueError()
    elif fmt=="xlsx":
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter
        doc=openpyxl.load_workbook(src,keep_links=False) if src else openpyxl.Workbook()
        ws=doc.create_sheet() if old else doc.active
        ws.title=re.sub(r"[\[\]:/\\?*]","-",title)[:31]
        widths={}
        for i,row in enumerate(csv.reader(io.StringIO(text),delimiter=";",strict=True),1):
            if i>1000 or len(row)>60:
                raise ValueError()
            for j,item in enumerate(row,1):
                if len(item)>4000:
                    raise ValueError()
                c=ws.cell(i,j)
                c.value=item
                c.data_type="s"
                c.alignment=Alignment(wrap_text=True,vertical="top")
                widths[j]=max(widths.get(j,12),min(55,len(item)+3))
                if i==1:
                    c.font=Font(name="Calibri",bold=True,color="FFFFFF")
                    c.fill=PatternFill("solid",fgColor="184B58")
        ws.freeze_panes="A2"
        ws.auto_filter.ref=ws.dimensions
        for j,w in widths.items():
            ws.column_dimensions[get_column_letter(j)].width=w
    else:
        from pptx import Presentation
        from pptx.util import Inches,Pt
        from pptx.dml.color import RGBColor
        doc=Presentation(src)
        if not old:
            doc.slide_width=Inches(13.333)
            doc.slide_height=Inches(7.5)
        sections=re.split(r"(?m)^\s*---\s*$",text)
        if not 1<=len(sections)<=30:
            raise ValueError()
        for i,body in enumerate(sections):
            lines=body.strip().splitlines()
            caption=title if not i else lines.pop(0).lstrip("# ")
            if len(caption)>80 or len(lines)>9 or any(len(line)>95 for line in lines):
                raise ValueError("Kürzere Folien verwenden")
            slide=doc.slides.add_slide(min(doc.slide_layouts,key=lambda layout:len(layout.placeholders)))
            w,h=doc.slide_width,doc.slide_height
            for y,dy,string,size,col in ((.05,.07,f"B1   /   {i+1:02d}",13,"12776B"),
                    (.14,.19,caption,28,"173F53"),(.35,.60,"\n".join(lines),17,"263C49")):
                shape=slide.shapes.add_textbox(int(w*.06),int(h*y),int(w*.88),int(h*dy))
                frame=shape.text_frame
                frame.word_wrap=True
                frame.text=string
                for para in frame.paragraphs:
                    para.font.size=Pt(size)
                    para.font.bold=size>20
                    para.font.color.rgb=RGBColor.from_string(col)
                    para.space_after=Pt(5)
    doc.save(out)
    result=out.read_bytes()
    validate_package(result,fmt)
    if not q.get("pdf"):
        return fmt,result
    # LibreOffice only gets a checked, freshly serialized package, never an arbitrary path.
    subprocess.run(["soffice","-env:UserInstallation="+(folder/"office").as_uri(),
                    "--headless","--norestore","--nodefault","--nolockcheck","--convert-to","pdf",
                    "--outdir",str(folder),str(out)],stdout=subprocess.DEVNULL,timeout=25,check=True)
    pdf=out.with_suffix(".pdf").read_bytes()
    if not pdf.startswith(b"%PDF-"):
        raise ValueError()
    return "pdf",pdf


def geometry(q):
    shape=q["shape"]
    if shape not in ("plate","ring"):
        raise ValueError()
    dims=[q[k] for k in ("width","depth","height","hole")]
    if any(type(n) not in (int,float) or not math.isfinite(n) or not 0<=n<=1000 for n in dims):
        raise ValueError()
    a,b,h,d=[round(n,3) for n in dims]
    if min(a,b,h)<.1 or d>=min(a,b) or shape=="ring" and (a!=b or d<.1):
        raise ValueError()
    solid="cylinder(d=w,h=h);" if shape=="ring" else "translate([-w/2,-l/2,0]) cube([w,l,h]);"
    scad=f"""// B1-Home · Maße in Millimetern
$fn=128;
w={a}; l={b}; h={h}; bore={d};
difference() {{
  {solid}
  if (bore>0) translate([0,0,-0.01]) cylinder(d=bore,h=h+0.02);
}}
"""
    return (shape,a,b,h,d),scad


def cad(q,folder):
    spec,scad=geometry(q)
    fmt=q["format"]
    if fmt not in CAD:
        raise ValueError()
    if fmt=="scad":
        return fmt,scad.encode()
    if fmt=="stl":
        src=folder/"part.scad"
        src.write_text(scad)
        path=folder/"part.stl"
        subprocess.run(["openscad","-o",str(path),str(src)],check=True,timeout=22,stdout=subprocess.DEVNULL)
    else:
        path=folder/("part.FCStd" if fmt=="fcstd" else "part.step")
        # FreeCAD 0.20 uses getpwuid even when HOME is set. Compose runs with the owner's
        # numeric UID, which need not exist in the image. Keep identity data per job.
        env=dict(os.environ,HOME=str(folder))
        if Path("/opt/b1-nss.so").is_file():
            user=folder/"passwd"
            group=folder/"group"
            user.write_text(f"studio:x:{os.getuid()}:{os.getgid()}:Studio:{folder}:/bin/false\n")
            group.write_text(f"studio:x:{os.getgid()}:\n")
            env.update(LD_PRELOAD="/opt/b1-nss.so",NSS_WRAPPER_PASSWD=str(user),NSS_WRAPPER_GROUP=str(group))
        subprocess.run(["/usr/bin/python3","-I",str(Path(__file__).with_name("part.py")),str(path)],
                       input=json.dumps(spec).encode(),timeout=26,check=True,env=env,stdout=subprocess.DEVNULL)
    data=path.read_bytes()
    if len(data)<100:
        raise ValueError()
    return fmt,data


def git_change(q,folder):
    """A portable, independent two-commit repository. Never open a host .git or run hooks."""
    path=value(q["path"],240)
    if any(not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._ -]{0,80}",c) for c in path.split("/")):
        raise ValueError()
    source=folder/path
    source.parent.mkdir(parents=True,exist_ok=True)
    def git(*args):
        return subprocess.check_output(["git","-c","core.hooksPath=/dev/null","-c","user.name=B1 Home",
                  "-c","user.email=local@b1.invalid",*args],cwd=folder,timeout=6,
                  env={"PATH":"/usr/bin:/bin","HOME":str(folder),"GIT_CONFIG_NOSYSTEM":"1",
                       "GIT_TERMINAL_PROMPT":"0","LC_ALL":"C.UTF-8"})
    git("init","-q","-b","main","--template=")
    for label,key in [("Ausgangsstand","old"),("Änderung","body")]:
        source.write_text(value(q[key],120000),encoding="utf-8")
        git("add","--",path)
        git("commit","-qm",label)
    if q["format"]=="patch":
        return "patch",git("format-patch","-1","--stdout")
    if q["format"]!="bundle":
        raise ValueError()
    target=folder/"_update.bundle"
    git("bundle","create",str(target),"main")
    git("bundle","verify",str(target))
    return "bundle",target.read_bytes()


def produce(q,folder):
    kind=q["kind"]
    if kind=="office":
        fmt,data=document(q,folder)
    elif kind=="cad":
        fmt,data=cad(q,folder)
    elif kind=="git":
        fmt,data=git_change(q,folder)
    else:
        raise ValueError()
    if not 1<=len(data)<=MAX:
        raise ValueError()
    return {"extension":fmt,"data":base64.b64encode(data).decode()}


if __name__=="__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        print(json.dumps(produce(json.load(sys.stdin),Path(d))))
