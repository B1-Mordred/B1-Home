"""Only invoked with the distribution Python inside the networkless application worker."""
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).parent))
import assembly

def main(folder):
    sys.path[:0]=[str(p.parent) for p in Path("/usr/lib").glob("freecad*/**/FreeCAD.so")]
    sys.path.extend(["/usr/lib/freecad/lib","/usr/lib/freecad-python3/lib"])
    import FreeCAD as App
    import Part
    doc=App.newDocument("Assembly")
    V=App.Vector
    spec=assembly.normalize(json.load(sys.stdin))
    original=folder/"input.step"
    shapes=[]
    metrics=[]
    def place(s,position,angles):
        rotation=App.Rotation(*reversed(angles))
        s.Placement=App.Placement(V(*position),rotation).multiply(s.Placement)
        return s

    for idx,part in enumerate(spec["parts"]):
        result=None
        for mode,feature,xyz,angles in assembly.feature_list(part):
            w,d,h=assembly.dimensions(feature)
            if original.exists() and not idx and mode=="base":
                item=Part.read(str(original))
                if not item.Solids or not item.isValid():
                    raise ValueError()
                b=item.BoundBox
                if max(b.XLength,b.YLength,b.ZLength)>1000 or any(
                        abs(x-y)>.01 for x,y in zip((b.XLength,b.YLength,b.ZLength),(w,d,h))):
                    raise ValueError("Grundmaße stimmen nicht mit der STEP-Datei überein")
                item.translate(V(-(b.XMin+b.XMax)/2,-(b.YMin+b.YMax)/2,-b.ZMin))
            elif feature["shape"]=="box":
                item=Part.makeBox(w,d,h,V(-w/2,-d/2,0))
            else:
                item=Part.makeCylinder(w/2,h)
            place(item,xyz,angles)
            if mode=="base":
                result=item
            else:
                old=result.Volume
                result=result.fuse(item) if mode=="add" else result.cut(item)
                if abs(old-result.Volume)<1e-7:
                    raise ValueError("Formelement ohne Wirkung")
        result=place(result,part["at"],part["rotate"])
        if result.Volume<=0 or not result.isValid() or not result.Solids:
            raise ValueError()
        obj=doc.addObject("Part::Feature","Component")
        obj.Label=part["name"]
        obj.Shape=result
        if not idx and not original.exists():
            obj.addProperty("App::PropertyString","B1Spec","B1")
            obj.B1Spec=assembly.pack(spec)
        box=result.BoundBox
        metrics.append(dict(volume=round(result.Volume,3),area=round(result.Area,3),
                         bounds=[round(x,3) for x in (box.XLength,box.YLength,box.ZLength)],
                         solids=len(result.Solids)))
        shapes.append(result)
    doc.recompute()
    doc.saveAs(str(folder/"model.FCStd"))
    compound=Part.Compound([s for r in shapes for s in r.Solids])
    compound.exportStep(str(folder/"model.step"))
    compound.exportStl(str(folder/"model.stl"))
    (folder/"metrics.json").write_text(json.dumps(metrics))
    App.closeDocument(doc.Name)

if __name__=="__main__":
    main(Path(sys.argv[1]))
