"""Fixed response grammar shared by the local workflow planner and its router."""

FORMATS = {"step", "stl", "fcstd", "scad", "json", "docx", "pdf", "xlsx", "md"}


def record(required, **fields):
    return {"type": "object", "properties": fields, "required": required, "additionalProperties": False}


def array(item, maximum, minimum=0):
    return {"type": "array", "items": item, "minItems": minimum, "maxItems": maximum}


def choice(*values):
    return {"type": "string", "enum": list(values)}


def text(limit):
    return {"type": "string", "maxLength": limit}


NUMBER = {"type": "number"}
INTEGER = {"type": "integer"}
BOOL = {"type": "boolean"}
VECTOR = array(NUMBER, 3, 3)
SOLID = dict(shape=choice("box", "cylinder"), size=VECTOR, diameter=NUMBER,
             height=NUMBER, at=VECTOR, rotate=VECTOR)
FEATURE = record(["shape", "at"], **SOLID)
HOLE = record(["diameter"], diameter=NUMBER, x=NUMBER, y=NUMBER, angle=NUMBER,
              radius=NUMBER, count={"type": "integer", "minimum": 1, "maximum": 32})
PART = record(["shape"], **SOLID, name=text(60), holes=array(HOLE, 48),
              add=array(FEATURE, 12), cuts=array(FEATURE, 12))
# A complete spec is mandatory unless B1 already computed a targeted edit from the source.
CAD = record(["mode", "formats"], mode=choice("cad"), formats=array(choice(*sorted(FORMATS)), len(FORMATS), 1),
             spec=record(["parts"], parts=array(PART, 24, 1)))
DOCUMENT = record(["mode", "format", "body"], mode=choice("document"),
                  format=choice("docx", "xlsx", "pptx"), body=text(35000), pdf=BOOL)
STYLE = record([], bold=BOOL, italic=BOOL, size=INTEGER, color=text(6))
CHANGE = {"anyOf": [
    record(["find"], find=text(500), value=text(3000), style=STYLE, paragraph=INTEGER, slide=INTEGER),
    record(["cell"], cell=text(9), sheet=text(31), value={"anyOf": [text(8000), NUMBER, BOOL, {"type": "null"}]},
           style=STYLE, width=INTEGER, format=text(20)),
]}
OFFICE = record(["mode", "changes"], mode=choice("office"), changes=array(CHANGE, 100, 1), pdf=BOOL)
ORGANIZE = record(["mode", "by"], mode=choice("organize"),
                  by=choice("type", "year", "month", "type-month", "extension"))
SCHEMA = record(["steps"], steps=array({"anyOf": [CAD, DOCUMENT, OFFICE, ORGANIZE]}, 8, 1))


def order_schema(ids):
    """Only existing task IDs, no intent labels, workflow steps or free text."""
    if (not 1<=len(ids)<=24 or any(type(i) is not int or not 1<=i<2**63 for i in ids)
            or len(set(ids))!=len(ids)):
        raise ValueError()
    return record(["order"], order=array({"type":"integer","enum":list(ids)},len(ids),len(ids)))
