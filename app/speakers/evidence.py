"""Conservative local cross-checks for explicitly labelled specifications. No model or fetch."""
from decimal import Decimal
import re

# Compare the same attribute in the same unit only. Ignore model numbers and intervals.
SPECS = {
    "Betriebsspannung": r"betriebsspannung|versorgungsspannung",
    "Leistung": r"nennleistung",
    "Masse": r"eigengewicht|gewicht|masse",
    "Durchmesser": r"durchmesser",
    "Länge": r"länge",
    "Kapazität": r"akkukapazität",
}
VALUE = r"\s*(?:beträgt|von|ist|[:=])?\s*(\d{1,7}(?:[.,]\d{1,4})?)\s*(mAh|Ah|mV|V|kW|W|kg|g|mm|cm|m)\b(?!\s*(?:bis\b|[-–±/]))"


def facts(text):
    result={}
    for name,pattern in SPECS.items():
        for number,unit in re.findall(r"\b(?:"+pattern+r")\b"+VALUE,text,re.I):
            result.setdefault((name,unit.casefold()),set()).add(Decimal(number.replace(",",".")))
    return result


def compare(rows,properties=None):
    seen={}
    local=facts("\n".join(f"{k} = {v}" for k,v in (properties or {}).items()))
    for row in rows:
        for field,values in facts(row["excerpt"]).items():
            seen.setdefault(field,set()).update(values)
    discrepancies=sorted({k[0] for k,values in seen.items() if len(values)>1})
    different=sorted({k[0] for k,values in seen.items() if k in local and local[k]!=values})
    matching=sorted({k[0] for k,values in seen.items() if len(values)==1 and local.get(k)==values})
    parts=[]
    if discrepancies:
        parts.append("Quellen widersprechen sich bei "+", ".join(discrepancies)+".")
    if different:
        parts.append("Abweichung zum Artikelstamm bei "+", ".join(different)+".")
    if matching:
        parts.append("Übereinstimmung mit dem Artikelstamm bei "+", ".join(matching)+".")
    return " ".join(parts),bool(different or discrepancies)


def assess(report):
    rows=report["sources"]
    note,conflict=compare(rows)
    unique=[r for r in rows if not r.get("duplicate")]
    recent=sum(r.get("freshness")=="innerhalb von 30 Tagen" for r in unique)
    if conflict:
        check=note
    elif len(unique)<2:
        check="Nur ein eigenständiger Beleg erkennbar."
    elif recent<2:
        check="Weniger als zwei zeitlich belegte aktuelle Fundstellen."
    else:
        check="Mehrere aktuelle Fundstellen. Unabhängigkeit offen."
    report["crosscheck"]=check
    report["technicalConflict"]=conflict
    for row in rows:
        row["crosscheck"]=check
