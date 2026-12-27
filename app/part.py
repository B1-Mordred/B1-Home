"""Called by the isolated studio with the distribution Python linked to FreeCAD."""
import json
from pathlib import Path
import sys

if __name__=="__main__":
    sys.path[:0]=[str(p.parent) for p in Path("/usr/lib").glob("freecad*/**/FreeCAD.so")]
    sys.path.extend(["/usr/lib/freecad/lib","/usr/lib/freecad-python3/lib"])
    import FreeCAD as App
    import Part
    shape,a,b,h,d=json.load(sys.stdin)
    file=Path(sys.argv[1])
    doc=App.newDocument("B1")
    if shape=="ring":
        obj=doc.addObject("Part::Cylinder","Ring")
        obj.Radius=a/2
    else:
        obj=doc.addObject("Part::Box","Plate")
        obj.Length=a
        obj.Width=b
        obj.Placement.Base=App.Vector(-a/2,-b/2,0)
    obj.Height=h
    if d:
        hole=doc.addObject("Part::Cylinder","Bore")
        hole.Radius=d/2
        hole.Height=h+2
        hole.Placement.Base=App.Vector(0,0,-1)
        result=doc.addObject("Part::Cut","Result")
        result.Base=obj
        result.Tool=hole
        if hasattr(obj,"Visibility"):
            obj.Visibility=False
            hole.Visibility=False
        obj=result
    doc.recompute()
    if not obj.Shape.isValid() or obj.Shape.Volume<=0:
        raise ValueError()
    if file.suffix==".FCStd":
        # Match the B1 assembly metadata so previews never run a FreeCAD document.
        sys.path.insert(0,str(Path(__file__).parent))
        import assembly
        part = dict(shape="cylinder",diameter=a,height=h) if shape=="ring" else dict(shape="box",size=[a,b,h])
        part["holes"] = [dict(diameter=d)] if d else []
        obj.addProperty("App::PropertyString","B1Spec","B1")
        obj.B1Spec = assembly.pack(dict(parts=[part]))
        doc.recompute()
        doc.saveAs(str(file))
    else:
        obj.Shape.exportStep(str(file))
    App.closeDocument(doc.Name)
