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


async def phase11():
    async def job(mode,**params):
        return await shelf.application("flow",json.dumps(dict(params,mode=mode)).encode())
    spec={"parts":[{"shape":"box","size":[80,80,5],"holes":[{"diameter":5,"count":4,"radius":22}]},
                   {"shape":"cylinder","diameter":25,"height":10,"holes":[{"diameter":10}],"at":[0,0,5]}]}
    data=await job("cad",spec=spec,formats=["step","scad","fcstd","xlsx","docx","pdf"],title="Projekt")
    from . import assembly
    from .partner import practice
    manual=base64.b64decode(data["outputs"]["docx"])
    require("Montageprüfung 02" in practice.content(manual,"docx"))
    with zipfile.ZipFile(io.BytesIO(manual)) as z:
        require(len([n for n in z.namelist() if n.startswith("word/media/")])>=2)
    print("JARVIS 6.0 · Montagebericht mit zwei Maßskizzen geprüft",flush=True)
    require(assembly.load(base64.b64decode(data["outputs"]["fcstd"]),".fcstd")==assembly.normalize(spec))
    plate=await job("cad",title="Teil",spec={"parts":[{"shape":"box","size":[55,42,5]}]},formats=["step"])
    revised=await job("cad",title="Teil",step=plate["outputs"]["step"],formats=["step","fcstd","stl"],
        spec={"parts":[{"shape":"box","size":[55,42,5],"holes":[{"diameter":5}]}]})
    require(abs(float(revised["report"].split(";")[-1])-11451.825)<.01)
    print("Phase 11 · CAD, STEP-Import, Bohrvolumen, Stückliste, bearbeitete Office-Dateien und PDF OK",flush=True)
    before={"src/mod.py":"def plus(n): return n\n","tests/test_mod.py":"import unittest\nfrom src.mod import plus\n"
            "class T(unittest.TestCase):\n def test_valid(self): self.assertEqual(plus(1),2)\n"
            " def test_isolation(self):\n  with self.assertRaises(PermissionError): open('/etc/hosts')\n"}
    after={**before,"src/mod.py":"def plus(n): return n+1\n","docs/info.md":"Beispiel\n"}
    data=await job("develop",before=before,after=after)
    require(set(data["outputs"])=={"bundle","patch"} and "Ran 2 tests" in data["report"])
    print("Phase 11 · Git, Python-Tests und Prozessisolation OK",flush=True)
    failing=await job("checkTests",files=before)
    passing=await job("checkTests",files=after)
    require(failing["ok"] is False and passing["ok"] is True and "Ran 2 tests" in passing["report"])
    print("JARVIS 5.5 · isolierter Testauftrag mit Fehler und Korrektur OK",flush=True)
    from .delegation import runner as delegated, lessons as demo
    table=delegated.workbook(dict(issues=[],lines=["Prüfung"],variants=[
        dict(name=name,cost=cost,hours=1,risk=3,benefit=4,points=50)
        for name,cost in [("A",10),("B",15)]],values=[]),[])
    raw=await shelf.application("xlsx",table)
    rows=[dict(location=where,body=body) for where,body in raw["parts"]]
    require(demo.replay(rows,dict(sheet="Varianten",steps=[demo.parse("Summe B2:B3")]))==[("Summe B2:B3","25")])
    print("JARVIS 5.5 · XLSX erstellt, im Studio gelesen und mit Lernvorlage geprüft OK",flush=True)
    clicked=await job("desktop",editor="",notes="",events=[
        dict(op="click",x=600,y=240),dict(op="type",text="Notiz"),
        dict(op="type",window="editor",text="Projekt")])
    require(clicked["texts"]==dict(editor="Projekt",notes="Notiz"))
    desk=await job("desktop",editor="",notes="",events=[
        dict(op="window",window="notes",x=420,y=75,w=540,h=510),dict(op="focus",window="editor"),
        dict(op="click",x=64,y=130),dict(op="type",text="Orion"),dict(op="key",key="Return")])
    require("Orion" in desk["texts"]["editor"] and len(desk["image"])>500)
    print("Phase 11 · X11-Fenster, Maus, Tastatur und Bild OK",flush=True)
    page=dict(url="https://offline.invalid/",html="""<select id="group"><option>A</option><option>B</option></select>
        <input id="agree" type="checkbox"><input id="city">
        <button id="next" onclick="if(document.querySelector('#group').value=='B' && document.querySelector('#agree').checked) document.body.innerText=document.querySelector('#city').value">OK</button>""",
        events=[dict(op="select",target="#group",value="B"),dict(op="check",target="#agree"),
          dict(op="fill",target="#city",value="Berlin"),dict(op="click",target="#next"),dict(op="expect",target="Berlin")])
    result=await shelf.application("interact",json.dumps(page).encode())
    require(result["text"]=="Berlin" and result["count"]==5)
    print("Phase 11 · Interaktive Seite und Formular offline OK",flush=True)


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
        scan=await shelf.application("raster",json.dumps(dict(pdf=base64.b64encode(sample_pdf()).decode(),page=1)).encode())
        verified=await shelf.application("pixels",json.dumps(scan).encode())
        require("Orion" in verified["ocr"])
        from . import visual_store
        store.db.executescript(visual_store.SCHEMA)
        store.db.create_function("vision_allowed",1,lambda p:int(p=="Demo"))
        with store.db:
            key=visual_store.save(store.db,"Demo",dict(verified,category="scan",caption="Projekt Orion"),"Notiz",1)
        await visual_store.embed_batch(store.db)
        require(store.db.execute("SELECT COUNT(vector) FROM frames").fetchone()[0]==1)
        require(visual_store.detail(store.db,"Demo",key)["ocr"]==verified["ocr"])
        print("Phase 13 · PDF page, isolated pixels, local OCR and E5 visual index OK",flush=True)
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
            if fmt in ("docx","xlsx","pptx"):
                edit={"cell":"A1","value":"Sirius"} if fmt=="xlsx" else {"find":"Orion","value":"Sirius"}
                edit["style"]={"bold":True,"color":"365183"}
                edited=await shelf.application("flow",json.dumps(dict(mode="office",input=result["data"],
                                  format=fmt,changes=[edit],pdf=False)).encode())
                require("Sirius" in edited["report"] or "Treffer" in edited["report"])
        await phase11()
        from types import SimpleNamespace
        from .partner import practice
        step=dict(mode="document",name="Protokoll",title="Baugruppe",format="docx",body="Teil A")
        demo=dict(recipe=dict(steps=[step],key="0/body"),tests=[["Teil A","Teil A"],["Teil B","Teil B"]],sources={})
        original=list(folder.files("Demo"))
        proof=await practice.trial(SimpleNamespace(files=folder),"Demo",demo,lambda:None)
        require(proof.count("Bestanden")==2 and original==list(folder.files("Demo")))
        print("JARVIS 6.0 · Lernprobe mit zwei echten DOCX-Ausgaben ohne Ablage OK",flush=True)
        from . import mailbox12, personal, dayplan, knowledge
        store.db.executescript(personal.SCHEMA+mailbox12.SCHEMA+dayplan.SCHEMA)
        store.db.create_function("mail_allowed",1,lambda p:int(p=="Demo"))
        with store.db:
            message=mailbox12.parse(b"Subject: Orion\nFrom: a@example.org\n\nBitte die Montage morgen vorbereiten.")
            mid=mailbox12.add(store.db,"Demo",message)
            dayplan.cache_leads(store.db,"Demo",mid)
        await mailbox12.embed_batch(store.db)
        vector=await knowledge.embed(["Montage vorbereiten"],"query")
        require(mailbox12.stats(store.db,"Demo")["embedded"]==1)
        require(mailbox12.find(store.db,"Demo","Orion",vector) and not mailbox12.find(store.db,"Andere","Orion",vector))
        require(store.db.execute("SELECT COUNT(*) FROM leads").fetchone()[0]==1)
        print("Phase 12 · lokaler E5-Mailindex, Projektschutz und Zusagenerkennung OK",flush=True)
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
