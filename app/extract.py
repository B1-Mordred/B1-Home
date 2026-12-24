"""Bounded file decoding and fixed command-line applications inside the offline worker."""
from html import escape
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import re
import resource
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET
import zipfile

MAX = 500000


def xml(archive, name):
    buf = archive.read(name)
    if (b"\x00" in buf or re.search(br"<!\s*(DOCTYPE|ENTITY)", buf, re.I)
            or re.search(br"encoding=['\"](?!utf-8)",buf,re.I)):
        raise ValueError()
    return ET.fromstring(buf.decode("utf-8-sig"))


def office(data, kind):
    with zipfile.ZipFile(io.BytesIO(data)) as book:
        infos = book.infolist()
        if (len(infos)>2000 or sum(f.file_size for f in infos)>24*1024**2
                or len(set(book.namelist()))!=len(infos)
                or any(f.flag_bits&1 or f.file_size>10*1024**2 or f.filename.endswith("vbaProject.bin")
                       for f in infos)):
            raise ValueError()
        if kind=="docx":
            for i, par in enumerate(xml(book,"word/document.xml").iterfind(".//{*}p"),1):
                yield f"Absatz {i}", "".join(t.text or "" for t in par.iterfind(".//{*}t"))
            return
        strings = []
        if "xl/sharedStrings.xml" in book.namelist():
            strings=["".join(n.text or "" for n in s.iterfind(".//{*}t"))
                     for s in xml(book,"xl/sharedStrings.xml")]
        rels={r.get("Id"):r.get("Target","") for r in xml(book,"xl/_rels/workbook.xml.rels")
              if r.get("TargetMode")!="External"}
        for sheet in xml(book,"xl/workbook.xml").iterfind(".//{*}sheet"):
            rid=next(v for k,v in sheet.attrib.items() if k.endswith("}id"))
            path=rels[rid].lstrip("/")
            if not path.startswith("xl/"):
                path="xl/"+path
            if not re.fullmatch(r"xl/worksheets/[\w.-]+\.xml",path):
                continue
            for i,row in enumerate(xml(book,path).iterfind(".//{*}sheetData/{*}row"),1):
                values=[]
                for cell in row.findall("{*}c"):
                    val=cell.findtext("{*}v","")
                    if cell.get("t")=="s":
                        val=strings[int(val)]
                    if cell.get("t")=="inlineStr":
                        val="".join(n.text or "" for n in cell.iterfind(".//{*}t"))
                    if val:
                        values.append(cell.get("r","")[:12]+"="+val[:2048])
                    if len(values)>128:
                        raise ValueError()
                yield f"Blatt {sheet.get('name','')[:64]} · Zeile {row.get('r',str(i))[:10]}", " | ".join(values)


class Article(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip=0
        self.parts=[]
        self.links=[]

    def handle_starttag(self,tag,attrs):
        if tag in {"script","style","iframe","svg","object","template","noscript"}:
            self.skip+=1
        if not self.skip and tag=="a" and len(self.links)<50:
            href=dict(attrs).get("href") or ""
            if href and len(href)<=300:
                self.links.append(href)

    def handle_endtag(self,tag):
        if tag in {"script","style","iframe","svg","object","template","noscript"}:
            self.skip=max(0,self.skip-1)

    def handle_data(self,data):
        if not self.skip and data.strip():
            self.parts.append(data.strip())


def parse_article(raw):
    page=Article()
    page.feed(raw.decode("utf-8-sig"))
    page.close()
    return page


def records(op, raw):
    if op in ("docx","xlsx"):
        yield from office(raw,op)
    elif op in ("html","htm"):
        yield "Artikel", "\n".join(parse_article(raw).parts)
    elif op in ("pdf","ocr","markdown","statistics"):
        args={
            "pdf":["pdftotext","-layout","-f","1","-l","300","-","-"],
            "ocr":["tesseract","stdin","stdout","-l","deu+eng"],
            "markdown":["pandoc","--sandbox","-f","markdown","-t","plain","--wrap=none"],
            "statistics":["wc","-l","-w","-c"]}[op]
        with tempfile.TemporaryFile() as output:
            subprocess.run(args,input=raw,stdout=output,stderr=subprocess.DEVNULL,check=True,timeout=22)
            output.seek(0)
            text=output.read(MAX*4).decode("utf-8","replace")
        for i,p in enumerate(text.split("\f"),1):
            yield f"Seite {i}" if op=="pdf" else op, p
    elif op=="text":
        for i,line in enumerate(raw.decode("utf-8-sig").splitlines(),1):
            yield f"Zeile {i}", line
    else:
        raise ValueError()


def decode(op, raw):
    out=[]
    total=0
    for where,text in records(op,raw):
        text=text.strip()
        if not text:
            continue
        total+=len(text)
        if total>MAX or len(out)>=8000:
            raise ValueError()
        out.append([where,text])
    return out


if __name__=="__main__":
    resource.setrlimit(resource.RLIMIT_CPU,(20,21))
    resource.setrlimit(resource.RLIMIT_FSIZE,(4*1024**2,4*1024**2))
    if sys.argv[1]!="markdown":
        resource.setrlimit(resource.RLIMIT_AS,(640*1024**2,640*1024**2))
    print(json.dumps(decode(sys.argv[1],sys.stdin.buffer.read()),ensure_ascii=False))
