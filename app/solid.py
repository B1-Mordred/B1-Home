"""Only invoked with the distribution Python inside the networkless application worker."""
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).parent))
import assembly


def preview(folder, ext):
    """Emit only bounded, untextured triangles. Never load a user FreeCAD document."""
    import base64
    import math
    import struct

    if ext == ".step":
        import Part
        shape = Part.read(str(folder/"input.step"))
        solids = shape.Solids
        if not 1 <= len(solids) <= 64 or not shape.isValid():
            raise ValueError()
        surfaces = (s.tessellate(max(.05, s.BoundBox.DiagonalLength / 1200)) for s in solids)
    elif ext == ".stl":
        import Mesh
        mesh = Mesh.Mesh(str(folder/"input.stl"))
        if not 0 < mesh.CountFacets <= 150000:
            raise ValueError()
        # Connectivity is not an assembly tree. Only split separate closed shells.
        bodies = mesh.getSeparateComponents() if 1 < mesh.countComponents() <= 64 else [mesh]
        if len(bodies) > 1 and not all(s.isSolid() for s in bodies):
            bodies = [mesh]
        surfaces = (s.Topology for s in bodies)
    else:
        raise ValueError()

    parts = []
    total = 0
    for i, (points, faces) in enumerate(surfaces, 1):
        total += len(faces)
        if not faces or total > 150000:
            raise ValueError()
        coords = [tuple(p) for p in points]
        if not all(math.isfinite(x) and abs(x) <= 1e6 for p in coords for x in p):
            raise ValueError()
        if ext == ".step":
            # Use the actual solid. Chords of a tessellated curve can understate its extent.
            bounds = solids[i-1].optimalBoundingBox(False)
            lower = [bounds.XMin, bounds.YMin, bounds.ZMin]
            upper = [bounds.XMax, bounds.YMax, bounds.ZMax]
        else:
            lower = list(map(min, zip(*coords)))
            upper = list(map(max, zip(*coords)))
        verts = [struct.pack("<fff", *p) for p in coords]
        triangles = b"".join(verts[index] for face in faces for index in face)
        parts.append(dict(name=("Körper " if ext == ".step" else "Netz ") + str(i),
                          lower=lower, upper=upper, mesh=base64.b64encode(triangles).decode()))
    (folder/"preview.json").write_text(json.dumps(dict(parts=parts), allow_nan=False))


def main(folder):
    sys.path[:0]=[str(p.parent) for p in Path("/usr/lib").glob("freecad*/**/FreeCAD.so")]
    sys.path.extend(["/usr/lib/freecad/lib","/usr/lib/freecad-python3/lib"])
    import FreeCAD as App
    if len(sys.argv) == 3:
        return preview(folder, sys.argv[2])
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
