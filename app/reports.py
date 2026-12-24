"""Reproducible, text-only output. No automatic formula or hyperlink conversion."""
import datetime
import io
import re

from . import verification


def render(row,fmt):
    refs=row["refs"]
    tables={
        "Ergebnis":[("Auftrag","Antwort","Prüfung"),(row["goal"],row["result"],row["review"])],
        "Vergleich":[("Merkmal","Angaben","Befund"),*verification.compare(refs)],
        "Quellen":[("Nr.","Quelle","Fundstelle","Auszug","SHA-256"),
             *((i,r["name"],r["location"],r["body"],r["hash"]) for i,r in enumerate(refs,1))],
        "Schritte":[("Nr.","Teilfrage","Modell","Ergebnis","Stand"),
             *((i,s["question"],s.get("used",""),s.get("answer",""),s["state"]) for i,s in enumerate(row["steps"],1))]}
    if fmt=="md":
        import html
        return "\n\n".join("## "+title+"\n\n"+ "\n".join(
            " · ".join(html.escape(re.sub(r"([\\\[\]<>*_#!|])",r"\\\1",str(c))) for c in line)
            for line in entries) for title,entries in tables.items()).encode()
    if fmt!="xlsx":
        raise ValueError()
    import xlsxwriter
    buf=io.BytesIO()
    with xlsxwriter.Workbook(buf,{"in_memory":True,"strings_to_formulas":False,"strings_to_urls":False}) as book:
        book.set_properties({"created":datetime.datetime.fromtimestamp(row["created"],datetime.timezone.utc).replace(tzinfo=None)})
        header=book.add_format({"bold":True,"bg_color":"#203557","font_color":"white","valign":"vcenter"})
        cell=book.add_format({"text_wrap":True,"valign":"top"})
        for title,entries in tables.items():
            ws=book.add_worksheet(title)
            ws.freeze_panes(1,0)
            ws.set_column(0,len(entries[0])-1,35)
            for i,line in enumerate(entries):
                ws.set_row(i,24 if not i else min(400,18*(2+max(len(str(v)) for v in line)//34)))
                for j,v in enumerate(line):
                    ws.write_string(i,j,str(v)[:32767],cell if i else header)
            if len(entries)>1:
                ws.autofilter(0,0,len(entries)-1,len(entries[0])-1)
    return buf.getvalue()
