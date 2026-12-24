"""Synthetic checks of actual local services. Does not read the owner's databases or project files."""
import asyncio
import base64
import json
import io
import os
from pathlib import Path
import struct
import tempfile
import zipfile
import zlib

from . import memory, programs, shelf, workspace, agenda, planner


def require(ok):
    if not ok:
        raise RuntimeError("Arbeitsbereich konnte nicht vollständig geprüft werden")


def archive(parts):
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,"w") as f:
        for name,xml in parts.items():
            f.writestr(name,xml)
    return buffer.getvalue()


def sample_pdf():
    text=b"BT /F1 14 Tf 50 130 Td (Projekt Orion) Tj ET"
    blocks=[b"<< /Type /Catalog /Pages 2 0 R >>",b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
       b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
       b"<< /Length %d >>\nstream\n"%len(text)+text+b"\nendstream",
       b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    pdf=b"%PDF-1.4\n"
    offsets=[]
    for i,chunk in enumerate(blocks,1):
        offsets.append(len(pdf))
        pdf+=b"%d 0 obj\n"%i+chunk+b"\nendobj\n"
    start=len(pdf)
    pdf+=b"xref\n0 6\n0000000000 65535 f \n"+b"".join(b"%010d 00000 n \n"%n for n in offsets)
    return pdf+b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"%start


def blank():
    def chunk(name,payload):
        return struct.pack(">I",len(payload))+name+payload+struct.pack(">I",zlib.crc32(name+payload))
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",400,120,8,0,0,0,0))+
            chunk(b"IDAT",zlib.compress((b"\0"+b"\xff"*400)*120))+chunk(b"IEND",b""))


async def run(path):
    store=memory.Store(path)
    try:
        folder=workspace.Workspace(path)
        shelfdb=shelf.Shelf(store.db,folder)
        folder.write("Demo","Atlas.md","Atlas nutzt Orion.\nOrion enthält Kupfer.",None)
        shelfdb.enable("Demo")
        await shelfdb.scan("Demo")
        require(shelfdb.find("Demo","Kupfer") and not shelfdb.find("Anders","Kupfer"))
        require(len(shelfdb.graph("Demo","Atlas"))==2)
        pdf=await shelf.application("pdf",sample_pdf())
        require(pdf["parts"][0][0]=="Seite 1" and "Orion" in pdf["parts"][0][1])
        doc=archive({"word/document.xml":"<doc><p><r><t>Orion</t></r></p></doc>"})
        require((await shelf.application("docx",doc))["parts"]==[["Absatz 1","Orion"]])
        xls=archive({"xl/workbook.xml":'<b xmlns:r="urn:id"><sheet name="Orion" r:id="r1"/></b>',
           "xl/_rels/workbook.xml.rels":'<r><ref Id="r1" Target="worksheets/sheet1.xml"/></r>',
           "xl/worksheets/sheet1.xml":'<x><sheetData><row r="7"><c r="A7"><v>42</v></c></row></sheetData></x>'})
        require((await shelf.application("xlsx",xls))["parts"]==[["Blatt Orion · Zeile 7","A7=42"]])
        print("PDF, DOCX, XLSX, lokaler Index, Quellen und Graph OK",flush=True)
        require("Orion" in str(await shelf.application("markdown",b"# Orion")))
        require("parts" in await shelf.application("ocr",blank()))
        result=await shelf.application("browser",
          b'<p>Orion</p><script>window.alert("unsafe")</script><a href="Test.html">Info</a>',"Orion")
        require(result["text"]=="Orion" and result["links"]==["Test.html"])
        filled=await shelf.application("fill",json.dumps({"name":"B1","q":"Orion"}).encode())
        require("Orion" in filled["text"])
        print("Pandoc, OCR und isolierter Chromium-Lauf OK",flush=True)
        for fmt in ("docx","xlsx","pptx","pdf","scad","stl","fcstd","step","bundle","patch"):
            q=dict(kind="office" if fmt in ("docx","xlsx","pptx","pdf") else
                   "cad" if fmt in ("fcstd","stl","scad","step") else "git",
                   format="docx" if fmt=="pdf" else fmt,pdf=fmt=="pdf",
                   title="B1",body="Atlas;Prüfung\nOrion;123",shape="plate",width=40,depth=25,height=3,
                   hole=5,path="demo.txt",old="Alt")
            result=await shelf.application("craft",json.dumps(q).encode())
            raw=base64.b64decode(result["data"],validate=True)
            require(result["extension"]==fmt and len(raw)>100)
            if fmt in ("docx","xlsx","pptx","fcstd"):
                require(zipfile.is_zipfile(io.BytesIO(raw)))
            if fmt=="pdf":
                require(raw.startswith(b"%PDF-"))
            print("Studio geprüft",fmt,flush=True)
        if os.getenv("B1_PYTHON_ENABLED","true")==os.getenv("B1_SKILLS_ENABLED","true")=="true":
            store.db.executescript(programs.TABLES)
            ident=programs.draft(store.db,"Demo","Liste",["unique","sort"],"B\nA\nB","A\nB")
            await programs.test(store.db,"Demo",ident)
            programs.change(store.db,"Demo",ident,"activate")
            require(await programs.apply(store.db,"Demo",ident,"c\nb\nc")=="b\nc")
            print("Isolierter Python-Skill und Referenztests OK",flush=True)
        plan=planner.Planner(None,shelfdb,None)
        tim=agenda.Agenda(store.db,plan)
        tim.add("Demo",{"kind":"Hinweis","body":"Kontrolle","period":300,"due":100})
        await tim.tick(350)
        await tim.tick(360)
        require(store.db.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]==1)
        require(len(planner.split("Plane die Montage und dann prüfe das Ergebnis"))==2)
        print("Lokaler Zeitplan und Aufgabenzerlegung OK",flush=True)
    finally:
        store.close()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as root:
        asyncio.run(run(Path(root)))
