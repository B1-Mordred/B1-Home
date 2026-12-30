"""Independent, bounded checks. No execution of model-generated code or expressions."""
import ast
import operator
import re
from decimal import Decimal, DecimalException, localcontext

REVIEW={"type":"object","properties":{
    "finding":{"type":"string","enum":["ok","Lücke","Widerspruch","unklar"]},
    "reason":{"type":"string","maxLength":240},
    "source":{"type":"integer","minimum":0,"maximum":120},
    "quote":{"type":"string","maxLength":220},
    "claim":{"type":"string","maxLength":220}},
    "additionalProperties":False,"required":["finding","reason","source","quote","claim"]}
OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}
NUMBER=r"-?\d{1,15}(?:[.,]\d{1,12})?"
MEASURE=re.compile(rf"(?<![\w.,])({NUMBER})\s*(kg|mm|cm|mA|mAh|W|V|GB|GiB|MHz|€|EUR|%)(?!\w)",re.I)
CLAIM=re.compile(r"(?im)^\s*([\w][\w /()+.-]{1,55}?)\s*(?:[:=]|\bist\b|\bbeträgt\b)\s*([^\n;]{1,90})\s*$")


def single_fact(goal, text, rows):
    """Only a single, fully cited attribute with a literal matching source."""
    request = re.fullmatch(r"Nenne (den|die|das) (\w+) (des|der) ([\w-]+ [\w-]+) mit Beleg \[1\]\.?",
                           goal.strip(), re.I)
    if not request:
        return None
    article, field, genitive, subject = request.groups()
    article = {"den": "Der", "die": "Die", "das": "Das"}[article.lower()]
    prefix = f"{article} {field} {genitive} {subject} ist "
    answer = re.fullmatch(re.escape(prefix) + r"([\w-]+) \[1\]\.?", text.strip())
    if not answer or len(rows) != 1:
        return "unklar", "Einzelaussage und Beleg [1] nicht eindeutig"
    value = answer[1]
    fact = prefix + value
    # Accept a second, explicit attribution only for this same item and value.
    kind, name = subject.split()
    if genitive == "des":
        kind = kind.removesuffix("s")
    attribution = (r"Für (?:den|die|das) " + re.escape(f"{kind} {name}") +
                   r" ist (?:ausschließlich |nur )?" + re.escape(value) + r" (?:angegeben|vermerkt)\.")
    source = " ".join(rows[0]["body"].split())
    head, sep, tail = source.partition(". ")
    if source in (fact, fact + ".") or (head == fact and sep and re.fullmatch(attribution, tail)):
        return "ok", "Einzelaussage wortgleich durch [1] belegt"
    return "unklar", "Einzelaussage nicht eindeutig durch [1] belegt"


def review_result(verdict, text, rows):
    if not isinstance(verdict, dict) or set(verdict) != set(REVIEW["required"]):
        raise ValueError()
    finding, reason = verdict["finding"], verdict["reason"]
    source, quote, claim = verdict["source"], verdict["quote"], verdict["claim"]
    if (finding not in REVIEW["properties"]["finding"]["enum"] or type(source) != int
            or not 0 <= source <= len(rows) or not isinstance(reason, str) or not reason.strip()
            or any(not isinstance(s, str) or len(s) > 220 for s in (quote, claim))):
        raise ValueError()
    if finding == "Widerspruch":
        if (not source or not quote.strip() or not claim.strip()
                or quote not in rows[source-1]["body"][:430] or claim not in text[:2500]
                or quote.strip() == claim.strip()):
            return "unklar", "Widerspruch ohne überprüfbares Zitat"
    return finding, reason[:240]


def calculate(expr):
    if not 1<=len(expr)<=90 or not re.fullmatch(r"[0-9., +*/()×÷-]+",expr):
        raise ValueError()
    expr=expr.strip().replace(",",".").replace("×","*").replace("÷","/")
    try:
        tree=ast.parse(expr,mode="eval")
        if sum(1 for _ in ast.walk(tree))>50:
            raise ValueError()
        def visit(n):
            if isinstance(n,ast.Constant):
                raw=ast.get_source_segment(expr,n)
                if re.fullmatch(NUMBER,raw):
                    return Decimal(raw)
            if isinstance(n,ast.BinOp) and type(n.op) in OPS:
                return OPS[type(n.op)](visit(n.left),visit(n.right))
            if isinstance(n,ast.UnaryOp) and type(n.op) in (ast.USub,ast.UAdd):
                return (-1 if isinstance(n.op,ast.USub) else 1)*visit(n.operand)
            raise ValueError()
        with localcontext() as ctx:
            ctx.prec=28
            result=visit(tree.body)
            if abs(result)>Decimal("1e30"):
                raise ValueError()
            return result
    except (SyntaxError,DecimalException,RecursionError) as exc:
        raise ValueError() from exc


def expression(goal):
    m=re.fullmatch(r"(?i)(?:bitte )?(?:berechne|rechne|wie viel (?:ist|sind)|was ist)?\s*([0-9., +*/()×÷-]{3,90})[?=]?",goal.strip())
    if m and re.search(r"\d\s*[+*/×÷-]",m[1]):
        return m[1].strip()
    return ""


def simple_quantity(question):
    """Only self-contained, unambiguous quantities. Never mine history or quotes for numbers."""
    if len(question)>180:
        return None
    text=" ".join(question.casefold().split())
    stock=re.fullmatch(
        r"([1-9][0-9]{0,5}) [a-zäöü]{2,30}, davon ([0-9]{1,6}) reserviert[.] "
        r"wie viele (?:sind frei|bleiben übrig)[?](?: nur die zahl[.]?)?",text)
    if stock:
        total,held=map(int,stock.groups())
        return str(total-held) if held<=total else None
    trip=re.fullmatch(
        r"abfahrt ([0-9]{1,2})(?::([0-9]{2}))? uhr, fahrzeit ([0-9]{1,4}) minuten[.] "
        r"(?:nur die ankunftszeit als hh:mm[.]?|wann (?:ist die ankunft|komme ich an)[?])",text)
    if trip:
        hour,minute,duration=map(int,trip.groups("0"))
        end=hour*60+minute+duration
        if hour<24 and minute<60 and end<24*60:
            return f"{end//60:02d}:{end%60:02d}"
    return None


def claims(text):
    for line in text.splitlines():
        # Studio represents a spreadsheet row as "A1=Name | B1=Wert".
        fields=re.findall(r"(?:^| \| )[A-Z]{1,3}\d{1,7}=([^|]+)",line)
        if len(fields)==2:
            yield fields[0].strip()[:55],fields[1].strip()[:90]
        else:
            yield from CLAIM.findall(line[:180])


def compare(rows):
    groups={}
    for i,r in enumerate(rows,1):
        for k,v in claims(r["body"][:3000]):
            values=groups.setdefault(k.strip().casefold(),{})
            values.setdefault(v.strip(),[]).append(i)
    if len(groups)>120:
        raise ValueError("Zu viele Merkmale")
    return [(k," · ".join("".join(f"[{i}]" for i in ids)+" "+v for v,ids in entries.items()),
             "Abweichung" if len(entries)>1 else "Übereinstimmung" if len(next(iter(entries.values())))>1 else "Einzelbeleg")
             for k,entries in groups.items()]


def issues(text,rows):
    errors=[]
    for m in re.finditer(rf"(?<![\w.,])([0-9()][0-9., +*/()×÷-]{{1,88}})\s*=\s*({NUMBER})(?![\d.,]\d)",text):
        try:
            if abs(calculate(m[1])-Decimal(m[2].replace(",",".")))>Decimal("0.000001"):
                errors.append("Rechenfehler bei "+m[1])
        except ValueError:
            errors.append("Rechnung nicht prüfbar")
    if rows:
        def measures(s):
            return {(Decimal(n.replace(",",".")),unit.lower()) for n,unit in MEASURE.findall(s)}
        for sentence in re.split(r"(?<=[.!?])\s+|\n",text):
            values=measures(sentence)
            cited=[int(i)-1 for i in re.findall(r"\[(\d{1,8})\]",sentence) if 1<=int(i)<=len(rows)]
            if values and not values.issubset(measures(" ".join(rows[i]["body"] for i in cited))):
                errors.append("Einheit oder Messwert ohne passenden Beleg im selben Satz")
    if "\x60\x60\x60" in text:
        errors.append("Freier Code ist ungetestet. Nur freigegebene Laborprogramme sind ausführbar.")
    return errors[:5]
