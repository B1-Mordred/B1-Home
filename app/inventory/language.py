"""German stock phrasing. Only literal, unambiguous identifiers may authorize a draft."""
from difflib import SequenceMatcher
import re
from . import Problem, key

ARTICLE = re.compile(r"^(?:(?:ein|mein|unser)(?:e|en|er|es)?|der|die|das|den|dem) ")
NON_STOCK = re.compile(r"\b(?:termine?|aufgaben?|stunden?|minuten?|tage?|kalender|zeit|geld|urlaub|nachrichten|meetings?|mails?)\b")
SYNONYMS = {"schraube":"schrauben", "sensor":"sensoren", "batterie":"batterien",
            "mutter":"muttern", "kabelbinder":"kabelbinder", "fühler":"sensoren",
            "akkumulator":"akkus", "akku":"akkus", "lager":"lager"}
NUMBER = (r"(ein|eins|eine|einen|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn|elf|zwölf|dreizehn|"
          r"vierzehn|fünfzehn|sechzehn|siebzehn|achtzehn|neunzehn|zwanzig|dreissig|vierzig|fünfzig|hundert|[0-9]{1,7})")
CHANGE = re.compile(r"(?:(?:nein|korrektur) )?(?:(?:nimm|reserviere|buche) )?(?:doch )?(?:nur )?"+
                    NUMBER+r" statt "+NUMBER+r"(?: stück)?")
REVISE = re.compile(r"(?:nur |(?:nein |korrektur )(?:doch )?(?:nur )?|(?:nein )?nimm (?:doch )?nur )"+NUMBER+r"(?: stück)?")
OTHER = {"nein die anderen","nein die andere","nein den anderen","nein das andere","doch die anderen"}
CHOICE = {"erste":0,"ersten":0,"eins":0,"zweite":1,"zweiten":1,"zwei":1,"dritte":2,"dritten":2,"drei":2}


def parse(t, raw):
    if t in OTHER:
        return "inventory","other",""
    if CHANGE.fullmatch(t) or REVISE.fullmatch(t):
        return "booking","correct",raw
    if t in {"reserviere das vorhandene material","reserviere die verfügbaren teile",
             "reserviere schon mal das vorhandene material","reserviere das material für mein projekt",
             "reserviere die stückliste","reserviere was da ist"}:
        return "booking","batch",""
    if m:=re.fullmatch(r"(?:kann ich|können wir) (?:dieses |am |nächstes |kommendes |am kommenden |am nächsten )?wochenende "
                       r"(?:(?:meine?|die|das|den|unsere?) )?(.+?) (?:fertigbauen|fertig bauen|fertigstellen|abschliessen|bauen|montieren)",t):
        return "inventory","weekend",m[1]
    if t in {"stückliste","zeige die stückliste","was fehlt für den bau","was brauche ich noch für mein projekt",
             "welches material fehlt noch","was fehlt für das aktuelle projekt","was fehlt uns noch für das projekt"}:
        return "inventory","plan",""
    if t in {"welche alternativen gibt es im lager","welche ersatzteile passen","gibt es alternative artikel",
             "welche alternativen haben wir","welche alternativen gibt es für die fehlenden teile"}:
        return "inventory","alternatives",""
    if t.removeprefix("und ") in {"wo liegen die beiden anderen","wo sind die anderen","wo sind die restlichen",
              "wie viele sind schon reserviert","wie viele davon sind reserviert","wie viele sind noch frei",
              "wie viele davon sind noch frei","wie viele sind frei","wie viele sind verfügbar","wo liegen sie"}:
        return "inventory","again",""
    if NON_STOCK.search(t):
        return
    if m:=re.fullmatch(r"wie viele? (.+?) (?:brauche ich|brauchen wir|fehlen mir|fehlen uns|fehlen)"
                       r"(?: noch)? für (?:(?:die|den|das|mein|meine|unsere) )?(.+)",t):
        return "inventory","enough",(m[1],m[2])
    if m:=re.fullmatch(r"(?:was (?:brauche ich|brauchen wir|fehlt)|welche teile fehlen)(?: noch)? für "
                       r"(?:den bau )?(?:meiner |meines |meine |mein |die |das |den )?(.+)",t):
        return "inventory","plan",m[1]
    for pattern in (
            r"wie viele? (.+?) (?:ist|sind) (?:davon )?(?:noch |schon |derzeit )?(?:frei|verfügbar|reserviert|auf lager|vorrätig)",
            r"(?:wie viele?|wie viele? stück) (?:von )?(.+?) (?:gibt es|liegen)(?: noch)? (?:im lager|auf lager|im inventar)",
            r"(?:ist|sind|gibt es) (.+?) (?:noch )?(?:da|auf lager|vorrätig|im lager|verfügbar)",
            r"haben wir (.+?) noch (?:da|auf lager|übrig|vorrätig)",
            r"(?:schau|sieh) (?:bitte )?(?:mal )?(?:im lager |im inventar )?nach ob wir noch (.+) haben"):
        if m:=re.fullmatch(pattern,t):
            return "inventory","lookup",m[1]


def canonical(value):
    text=ARTICLE.sub("",key(value))
    text=re.sub(r"^(?:stück|einheiten) (?:von )?", "",text)
    tokens=[SYNONYMS.get(t,t) for t in text.split()]
    return "".join(tokens)


def code_check(query):
    """A second valid part code can differ by one sound or two transposed digits."""
    needle=canonical(query)
    if not re.fullmatch(r"[a-z]{2,8}[0-9]{3,8}",needle):
        return None
    def similar(word):
        word=canonical(word)
        if len(needle)!=len(word) or not re.fullmatch(r"[a-z]{2,8}[0-9]{3,8}",word):
            return False
        diff=[(a,b) for a,b in zip(needle,word) if a!=b]
        return len(diff)==1 or (len(diff)==2 and diff[0]==diff[1][::-1])
    return lambda row: any(similar(v) for v in (row["code"],row["name"],*row.get("aliases",())))


def resolve(rows, query, *, spoken=False):
    """Treat small transcription errors as a clarification, never silently change a part number."""
    needle=canonical(query)
    if not needle:
        raise Problem("Bitte einen Artikelnamen nennen.")
    exact,partial,similar,nearby=[],[],[],[]
    check=code_check(query) if spoken else None
    numbers=re.findall(r"\d+",needle)
    for row in rows:
        names=(row["name"], *row.get("aliases",()))
        variants=[canonical(name) for name in (*names,row["code"])]
        if needle in variants:
            exact.append(row)
        elif check and check(row):
            if len(nearby)<3:
                nearby.append(row)
        elif len(needle)>=3 and any(needle==canonical(word) for name in names for word in key(name).split()):
            partial.append(row)
        elif len(needle)>=5 and any(re.findall(r"\d+",v)==numbers and
                SequenceMatcher(None,v,needle).ratio()>=.84 for v in variants):
            similar.append(row)
    if len(exact)==1:
        if not nearby:
            return exact[0],None
        exact.extend(nearby)
    choices=exact or partial or similar
    if not choices:
        raise Problem("Kein passender Eintrag. Bitte genauen Artikelnamen oder Code nennen.")
    if len(choices)>3:
        raise Problem("Mehr als drei Artikel passen. Bitte einen genaueren Namen oder Code nennen.")
    labels=[f"{i}. {r['name']} ({r['code']})" for i,r in enumerate(choices,1)]
    msg="Welchen Artikel meinst du? "+" · ".join(labels)+". Bitte Nummer oder Code nennen."
    if len(msg)>380:
        raise Problem("Mehrere Artikel passen. Bitte den genauen Code nennen.")
    return None,(msg,("choice",tuple((r["id"],r["rev"]) for r in choices)))


def choose(inv,p,ref,t):
    t=re.sub(r"^(?:nein |ich meine )?(?:den |die |das |der |nummer |mit code )?","",key(t))
    choices=ref[1]
    index=CHOICE.get(t,int(t)-1 if t in {"1","2","3"} else -1)
    rows=[inv.get(p,i) for i,_ in choices]
    if any(row["rev"]!=rev for row,(_,rev) in zip(rows,choices,strict=True)):
        raise Problem("Artikelauswahl geändert. Bitte erneut suchen.")
    if 0<=index<len(rows):
        return rows[index]
    matches=[r for r in rows if key(r["code"])==t or key(r["name"])==t]
    if len(matches)==1:
        return matches[0]
    raise Problem("Keine eindeutige Auswahl. Bitte erneut den Artikel nennen.")


def correct(pending,raw,binding,now,numbers):
    if not pending or pending[0]!=binding or now>=pending[1] or pending[3]=="batch":
        raise Problem("Kein passender offener Vorschlag. Bitte neu beginnen.")
    # Do not let punctuation normalization turn a sign or decimal into a positive integer.
    t=" ".join(raw.casefold().strip().rstrip(".!?").replace("nein, ","nein ").split())
    m=CHANGE.fullmatch(t) or REVISE.fullmatch(t)
    if not m:
        raise Problem("Menge unklar. Bitte die Buchung neu beginnen.")
    op,args=pending[3:5]
    values=[int(v) if v.isdecimal() else numbers.get(v,0) for v in m.groups()]
    if (len(values)==2 and values[1]!=args["amount"]) or not 1<=values[0]<=1000000:
        raise Problem("Menge passt nicht zum Vorschlag. Bitte neu beginnen.")
    if "reserviere" in t and op!="reserve" or "buche" in t and op not in ("in","out"):
        raise Problem("Die Buchungsart lässt sich nur mit einem neuen Auftrag ändern.")
    return op,dict(args,amount=values[0])
