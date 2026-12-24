"""Targeted OOXML updates. Work on a validated private copy, revalidate before PDF export."""
import base64
from copy import copy
import io
import math
import re

from . import craft

def style(change):
    s=change.get("style",{})
    if not isinstance(s,dict) or s.keys()-{"bold","italic","size","color"}:
        raise ValueError()
    if any(type(s[k])!=bool for k in ("bold","italic") if k in s):
        raise ValueError()
    if "size" in s and (type(s["size"])!=int or not 6<=s["size"]<=80):
        raise ValueError()
    if "color" in s and not re.fullmatch("[0-9a-fA-F]{6}",s["color"]):
        raise ValueError()
    return s


def paint(font,s,fmt):
    if fmt=="pptx":
        from pptx.util import Pt
        from pptx.dml.color import RGBColor
    elif fmt=="docx":
        from docx.shared import Pt,RGBColor
    for k in ("bold","italic"):
        if k in s:
            setattr(font,k,s[k])
    if "size" in s:
        font.size=s["size"] if fmt=="xlsx" else Pt(s["size"])
    if "color" in s:
        if fmt=="xlsx":
            font.color="FF"+s["color"].upper()
        else:
            font.color.rgb=RGBColor.from_string(s["color"].upper())


def replace_runs(paragraph,change,fmt):
    runs=list(paragraph.runs)
    old=craft.value(change["find"],500)
    new=change.get("value",old)
    if not isinstance(new,str) or len(new)>3000 or "\0" in new:
        raise ValueError()
    s=style(change)
    parts=[r.text for r in runs]
    text="".join(parts)
    hits=list(re.finditer(re.escape(old),text))
    if len(hits)>200:
        raise ValueError()
    # Work backwards to keep all preceding offsets stable even across more than one run.
    spans=[]
    start=0
    for t in parts:
        spans.append((start,start+len(t)))
        start+=len(t)
    for hit in reversed(hits):
        lo,hi=hit.span()
        first=True
        for run,(a,b) in zip(runs,spans):
            if a>=hi or b<=lo or a==b:
                continue
            before=run.text[:max(0,lo-a)]
            after=run.text[max(0,hi-a):]
            run.text=before+(new if first else "")+after
            if first:
                paint(run.font,s,fmt)
            first=False
    return len(hits)


def paragraphs(doc,fmt):
    if fmt=="docx":
        yield from ((0,p) for p in doc.paragraphs)
        for t in doc.tables:
            seen=set()
            for row in t.rows:
                for c in row.cells:
                    if c._tc not in seen:
                        seen.add(c._tc)
                        yield from ((0,p) for p in c.paragraphs)
    else:
        def walk(shapes):
            for shape in shapes:
                if hasattr(shape,"shapes"):
                    yield from walk(shape.shapes)
                if shape.has_text_frame:
                    yield from shape.text_frame.paragraphs
                if shape.has_table:
                    for cell in shape.table.iter_cells():
                        yield from cell.text_frame.paragraphs
        for i,slide in enumerate(doc.slides,1):
            yield from ((i,p) for p in walk(slide.shapes))


def update(q,folder):
    fmt=q["format"]
    raw=base64.b64decode(q["input"],validate=True)
    craft.validate_package(raw,fmt)
    src=io.BytesIO(raw)
    if fmt=="docx":
        from docx import Document
        doc=Document(src)
    elif fmt=="pptx":
        from pptx import Presentation
        doc=Presentation(src)
    else:
        import openpyxl
        doc=openpyxl.load_workbook(src,keep_links=False)
    changes=q["changes"]
    if not isinstance(changes,list) or not 1<=len(changes)<=100:
        raise ValueError()
    report=[]
    for c in changes:
        if not isinstance(c,dict):
            raise ValueError()
        if fmt=="xlsx":
            if c.keys()-{"sheet","cell","value","style","width","format"}:
                raise ValueError()
            sheet=doc[c["sheet"]] if c.get("sheet") else doc.active
            name=c["cell"].upper()
            if not re.fullmatch("[A-Z]{1,3}[1-9][0-9]{0,5}",name):
                raise ValueError()
            cell=sheet[name]
            if cell.column>16384:
                raise ValueError()
            old=str(cell.value or "")[:130]
            if "value" in c:
                v=c["value"]
                if isinstance(v,str) and len(v)<=8000 and "\0" not in v:
                    cell.value=v
                    cell.data_type="s"
                elif v is None or type(v) in (float,int,bool) and math.isfinite(v) and abs(v)<=1e15:
                    cell.value=v
                else:
                    raise ValueError()
            font=copy(cell.font)
            paint(font,style(c),fmt)
            cell.font=font
            if "width" in c:
                if type(c["width"])!=int or not 3<=c["width"]<=120:
                    raise ValueError()
                sheet.column_dimensions[cell.column_letter].width=c["width"]
            if "format" in c:
                if c["format"] not in ("0","0.00","#,##0.00","0%","0.00%","yyyy-mm-dd","General"):
                    raise ValueError()
                cell.number_format=c["format"]
            report.append(f"{sheet.title} {name} · {old} → {str(cell.value)[:130]}")
        else:
            if c.keys()-{"find","value","style","slide","paragraph"}:
                raise ValueError()
            count=0
            for index,(slide,p) in enumerate(paragraphs(doc,fmt),1):
                if ("slide" in c and c["slide"]!=slide) or ("paragraph" in c and c["paragraph"]!=index):
                    continue
                count+=replace_runs(p,c,fmt)
            if not count:
                raise ValueError("Suchtext fehlt")
            report.append(f"{c['find'][:80]} · {count} Treffer")
    target=folder/("Bearbeitet."+fmt)
    doc.save(target)
    result=target.read_bytes()
    craft.validate_package(result,fmt)
    return result,"\n".join(report)


def pdf(raw,fmt,folder):
    import subprocess
    target=folder/("Ausgabe."+fmt)
    target.write_bytes(raw)
    subprocess.run(["soffice","-env:UserInstallation="+(folder/"office").as_uri(),
                "--headless","--norestore","--nodefault","--nolockcheck","--convert-to","pdf",
                "--outdir",str(folder),str(target)],check=True,timeout=28,stdout=subprocess.DEVNULL)
    blob=target.with_suffix(".pdf").read_bytes()
    if not blob.startswith(b"%PDF-"):
        raise ValueError()
    return blob
