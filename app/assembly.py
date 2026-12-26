"""Declarative, bounded CSG. Only validated numeric parameters reach the two CAD engines."""
import base64
import io
import json
import math
import re
from xml.etree import ElementTree as ET
import zipfile


def number(x,lo=-2000,hi=2000):
    if type(x) not in (int,float) or not math.isfinite(x) or not lo<=x<=hi:
        raise ValueError("Maß außerhalb des zulässigen Bereichs")
    return round(float(x),4)


def vector(x,lo=-2000,hi=2000):
    if not isinstance(x,list) or len(x)!=3:
        raise ValueError()
    return [number(v,lo,hi) for v in x]


def normalize(data):
    if (not isinstance(data,dict) or set(data)!={"parts"} or not isinstance(data["parts"],list)
            or not 1<=len(data["parts"])<=24):
        raise ValueError()
    rows=[]
    for i,r in enumerate(data["parts"]):
        if not isinstance(r,dict) or set(r)-{"name","at","rotate","shape","size","diameter","height","holes","cuts","add"}:
            raise ValueError()
        name=r.get("name","Teil "+str(i+1))
        if (not isinstance(name,str) or not re.fullmatch(r"[\w .()+-]{1,60}",name)
                or any(t["name"]==name for t in rows)):
            raise ValueError()
        row=dict(name=name,at=vector(r.get("at",[0]*3)),rotate=vector(r.get("rotate",[0]*3),-360,360))
        row.update(primitive(r))
        for mode in ("add","cuts"):
            additions=r.get(mode,[])
            if not isinstance(additions,list) or len(additions)>12:
                raise ValueError()
            row[mode]=[]
            for piece in additions:
                if not isinstance(piece,dict) or set(piece)-{"shape","size","diameter","height","at","rotate"}:
                    raise ValueError()
                row[mode].append(dict(primitive(piece),at=vector(piece["at"]),
                                     rotate=vector(piece.get("rotate",[0]*3),-360,360)))
        w,d,h=dimensions(row)
        holes=[]
        if not isinstance(r.get("holes",[]),list):
            raise ValueError()
        for hole in r.get("holes",[]):
            if not isinstance(hole,dict) or set(hole)-{"x","y","diameter","count","radius","angle"}:
                raise ValueError()
            size=number(hole["diameter"],.1,min(w,d))
            total=hole.get("count",1)
            if type(total)!=int or not 1<=total<=32:
                raise ValueError()
            radius=number(hole.get("radius",0),0,1000)
            for n in range(total):
                angle=math.radians(number(hole.get("angle",0),-360,360)+360*n/total)
                x=round(number(hole.get("x",0))+radius*math.cos(angle),4)
                y=round(number(hole.get("y",0))+radius*math.sin(angle),4)
                if (abs(x)+size/2>=w/2 or abs(y)+size/2>=d/2 or
                        row["shape"]=="cylinder" and math.hypot(x,y)+size/2>=w/2 or
                        any(math.hypot(x-a["x"],y-a["y"])<=(size+a["diameter"])/2 for a in holes)):
                    raise ValueError("Bohrungen überschneiden sich oder liegen außerhalb")
                holes.append(dict(x=x,y=y,diameter=size))
                if len(holes)>48:
                    raise ValueError()
        row["holes"]=holes
        rows.append(row)
    if sum(1+len(p["holes"])+len(p["add"])+len(p["cuts"]) for p in rows)>120:
        raise ValueError()
    return {"parts":rows}


def same_geometry(left, right):
    """Compare normalized assemblies. Through holes may be listed in any order."""
    def ordered(spec):
        return [dict(part, holes=sorted(part["holes"], key=lambda h: (h["x"], h["y"])))
                for part in spec["parts"]]

    return ordered(left) == ordered(right)


def primitive(p):
    if p["shape"]=="box" and not {"diameter","height"}&p.keys():
        return dict(shape="box",size=vector(p["size"],.1,1000))
    if p["shape"]=="cylinder" and "size" not in p:
        return dict(shape="cylinder",diameter=number(p["diameter"],.1,1000),height=number(p["height"],.1,1000))
    raise ValueError()


def dimensions(p):
    return p["size"] if "size" in p else [p["diameter"],p["diameter"],p["height"]]


def feature_list(part):
    yield "base",part,[0,0,0],[0,0,0]
    for k in ("add","cuts"):
        for feature in part[k]:
            yield k,feature,feature["at"],feature["rotate"]
    h=dimensions(part)[2]
    for hole in part["holes"]:
        yield "cuts",dict(shape="cylinder",diameter=hole["diameter"],height=h+.04),[hole["x"],hole["y"],-.02],[0,0,0]


def pack(spec):
    return base64.b64encode(json.dumps(spec,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).decode()


def scad(spec):
    lines=["// B1-ASSEMBLY "+pack(spec),"$fn=96;"]
    for p in spec["parts"]:
        lines+=[f"// {p['name']}",f"translate({p['at']}) rotate({p['rotate']}) difference() {{","  union() {"]
        cut=False
        for mode,f,xyz,angles in feature_list(p):
            if mode=="cuts" and not cut:
                lines+=["  }"]
                cut=True
            w,d,h=dimensions(f)
            solid=(f"translate([{-w/2},{-d/2},0]) cube([{w},{d},{h}]);" if f["shape"]=="box"
                   else f"cylinder(d={w},h={h});")
            lines+=[f"    translate({xyz}) rotate({angles}) "+solid]
        if not cut:
            lines+=["  }"]
        lines+=["}"]
    return "\n".join(lines)+"\n"


def load(blob,ext):
    if ext==".json":
        return normalize(json.loads(blob))
    if ext==".fcstd":
        # Parse inert metadata only. Never open a supplied FreeCAD project or run its macros.
        try:
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                if z.getinfo("Document.xml").file_size>2000000:
                    raise ValueError()
                xml=z.read("Document.xml")
                if b"<!" in xml.replace(b"<!--",b"") or b"\0" in xml:
                    raise ValueError()
                prop=ET.fromstring(xml).find(".//Property[@name='B1Spec']/String")
                if prop is None:
                    raise ValueError()
                return normalize(json.loads(base64.b64decode(prop.attrib["value"],validate=True)))
        except (ET.ParseError,zipfile.BadZipFile,RuntimeError) as err:
            raise ValueError() from err
    if ext!=".scad" or len(blob)>150000:
        raise ValueError()
    text=blob.decode()
    if text.startswith("// B1-ASSEMBLY "):
        spec=normalize(json.loads(base64.b64decode(text.splitlines()[0][15:],validate=True)))
        if scad(spec)!=text:
            raise ValueError()
        return spec
    from .craft import geometry
    m=re.search(r"w=([\d.]+); l=([\d.]+); h=([\d.]+); bore=([\d.]+);",text)
    if not m:
        raise ValueError()
    w,d,h,bore=map(json.loads,m.groups())
    ring="cylinder(d=w" in text
    if geometry(dict(shape="ring" if ring else "plate",width=w,depth=d,height=h,hole=bore))[1]!=text:
        raise ValueError()
    part=dict(shape="cylinder",diameter=w,height=h) if ring else dict(shape="box",size=[w,d,h])
    return normalize({"parts":[dict(part,holes=[dict(diameter=bore)] if bore else [])]})


def measure_text(spec,metrics=None):
    rows=["Teil;Breite mm;Tiefe mm;Höhe mm;Bohrungen;Volumen mm³"]
    for i,p in enumerate(spec["parts"]):
        rows.append(";".join(map(str,[p["name"],*dimensions(p),len(p["holes"]),
                             metrics[i]["volume"] if metrics else "offen"])))
    return "\n".join(rows)
