"""Only public catalog terms leave B1. Recheck stock, scope and permissions for each read."""
import asyncio
import re
import time
from decimal import Decimal
from datetime import date
from urllib.parse import urlsplit

import aiohttp

from . import Problem, key, catalog, planning
from .. import research, webreports, shelf, public_lookup
from ..speakers import websearch, evidence, comparisons

CONFIRM = "ich bestätige die preissuche"
MONEY = r"(?<![\d.,])(\d{1,5}(?:[.,]\d{1,2})?)\s*(?:€|eur\b)"
PRICE = re.compile(MONEY + r"\s*(?:(?:je|pro|/)\s*(?:(\d{1,4})\s*)?(?:stück|stk)\b)", re.I)
DELIVERY = re.compile(r"(?:versand(?:kosten)?|porto)\s*[:+]?\s*"+MONEY, re.I)


FREE = re.compile(r"\b(?:versandkostenfrei|versandfrei|kostenloser versand)\b", re.I)
UNCERTAIN = re.compile(
    r"\b(?:ab|zzgl\.?\s*mwst|netto|mindestens|mindest\w+|rabatt|ausverkauft|vergriffen|"
    r"nicht|kein\w*|nur|außer|erst|sofern|falls|ausgenommen|bedingt|mitglied\w*|mitglieder\w*|"
    r"zuzüglich|versandkostenpflichtig|vorbehaltlich|gegen aufpreis)\b", re.I)


def quote(term, count, source):
    """Only unambiguous EUR unit or pack evidence, never turn a missing cost into zero."""
    text = source["excerpt"]
    evidence = source["title"]+" "+text
    if (not set(key(term).split()).issubset(key(evidence).split()) or
            UNCERTAIN.search(evidence)
            # Counts below describe the excerpt. A second offer or delivery
            # condition in the headline would make this calculation ambiguous.
            or re.search(MONEY,source["title"],re.I)
            or re.search(r"\b(?:versand\w*|porto)\b",source["title"],re.I)
            or research.SUSPICIOUS.search(evidence)):
        return
    matches, shipping = PRICE.findall(text), DELIVERY.findall(text)
    free = list(FREE.finditer(text))
    if free and not re.match(r"\s*(?:$|[.!;](?:\s|$))",text[free[0].end():]):
        return
    if (len(matches)!=1 or len(shipping)+len(free)!=1 or len(re.findall(MONEY,text,re.I))!=1+len(shipping)):
        return
    value, units = matches[0]
    qty = int(units or 1)
    cost = Decimal(value.replace(",","."))
    transport = Decimal(shipping[0].replace(",",".")) if shipping else Decimal(0)
    if not qty or not cost:
        return
    return ((count+qty-1)//qty)*cost+transport, transport, source


def delivery(text):
    hits=re.findall(r"(?i)\bliefer(?:zeit|ung in|bar in)\s*[:=]?\s*(\d{1,2})(?:\s*(?:bis|–|-)\s*(\d{1,2}))?\s*(werktage|tage)n?\b",text)
    if len(hits)!=1 or re.search(r"(?i)\b(?:ab|mindestens|vorbehaltlich|lieferverzögerung|nicht lieferbar)\b",text):
        return "Lieferzeit offen"
    low,high,unit=hits[0]
    if not 0<int(low)<=int(high or low)<=90:
        return "Lieferzeit offen"
    return "Lieferzeit "+low+("–"+high if high else "")+" "+unit.capitalize()


def compare_offers(entry,rows,properties):
    valid=[]
    seen=set()
    for raw in rows[:8]:
        try:
            url=research.target(raw["url"])
            title=research.visible(raw["title"],125)
            excerpt=research.visible(raw["excerpt"],360)
        except research.WEB_ERRORS:
            continue
        if not title or not excerpt or url in seen or any(rx.search(title+" "+excerpt)
                for rx in (research.SUSPICIOUS,research.SENSITIVE,shelf.SENSITIVE,websearch.CONTROL,websearch.PUBLIC_SECRET)):
            continue
        seen.add(url)
        host=urlsplit(url).hostname
        if not host or len(host)>64 or research.SUSPICIOUS.search(host):
            continue
        row=dict(url=url,title=title,excerpt=excerpt,host=host)
        row["freshness"]=comparisons.dated(row,date.today())
        if row["freshness"] not in ("innerhalb von 30 Tagen","unbekannt"):
            continue
        offer=quote(entry[3],entry[2],row)
        if offer:
            valid.append(offer)
    if not valid:
        return [],""
    note,conflict=evidence.compare([v[2] for v in valid],properties)
    if conflict:
        return [],note
    for total,_,row in valid:
        row["delivery"]=delivery(row["excerpt"])
        row["crosscheck"]=(f"{entry[2]} Stück mit Versand {total:.2f} € · ".replace(".",",")+
                           row["delivery"]+". "+note).strip()
    return sorted(valid,key=lambda v:v[0]),note


def targets(inv,p,ref):
    if not ref or ref[0] not in ("shopping","plan","item"):
        raise Problem("Bitte zuerst einen Artikel, den Projektbedarf oder die Einkaufsliste abrufen.")
    if ref[0]=="item":
        row = inv.get(p,ref[1])
        rows = [(row,row["buy"] or 1)]
    else:
        active = list(inv.items(p))
        if ref[0]=="plan":
            required = {name for name,node in planning.models(inv,{},p).items() if node["need"]}
            links = inv.links(p)
            ids = {r["id"] for r in active}
            if not required or any(links.get(name) not in ids for name in required):
                raise Problem("Der Projektbedarf ist unvollständig. Bitte zuerst die Artikel zuordnen.")
        rows = [(r, r["buy"] if ref[0]=="shopping" else max(0,r["need"]-r["planned"])) for r in active]
        rows = [(r,n) for r,n in rows if n]
    if not rows:
        raise Problem("Es gibt keine offenen Positionen für die Preissuche.")
    if len(rows)>3:
        raise Problem("Bitte höchstens drei Positionen oder einen einzelnen Artikel auswählen.")
    result = []
    for r,n in rows:
        term=catalog.public_term(inv,p,r)
        if not term or r["unit"]!="Stück":
            raise Problem("Jeder Stückartikel benötigt einen ausdrücklich freigegebenen öffentlichen Suchbegriff.")
        try:
            name=public_lookup.term(term,p)
        except ValueError as exc:
            raise Problem("Für die Preissuche fehlt ein öffentlicher Artikelbegriff.") from exc
        try:
            query = websearch.public(name + " Preis Versand")
        except ValueError as exc:
            raise Problem("Preissuche gesperrt. Bitte einen anderen öffentlichen Artikelbegriff hinterlegen.") from exc
        result.append((r["id"],r["rev"],n,name,query))
    return tuple(result)


async def estimate(inv,p,op,phrase,ref,check):
    """An authenticated price question authorizes only this read, never a purchase."""
    check()
    if op=="price":
        reference=ref
        items=targets(inv,p,reference)
    elif (op=="sendPrice" and ref and ref[0]=="quote" and time.monotonic()<ref[1]
          and phrase==CONFIRM+" "+ref[2]):
        # A previous client may still hold an unexpired challenge during an update.
        reference,items=ref[3],ref[4]
    else:
        raise Problem("Keine gültige Preisfreigabe. Bitte erneut anfragen.")

    def current():
        check()
        if items != targets(inv,p,reference):
            raise Problem("Der Bedarf wurde geändert. Bitte die Preisfrage erneut stellen.")

    async def lookup(entry):
        current()
        try:
            async with asyncio.timeout(35):
                data = await webreports.report(inv.d.front,entry[4])
        except (ValueError, KeyError, OSError, aiohttp.ClientError):
            return [],""
        current()
        properties=inv.get(p,entry[0]).get("properties",{})
        return compare_offers(entry,data["sources"],properties)

    # The isolated search service runs one interactive report at a time.
    results=[await lookup(entry) for entry in items]
    current()
    sources = [o[2] for choices,_ in results for o in choices[:3]]
    for choices,note in results:
        if not choices and note:
            return note+" Keine verlässliche Gesamtschätzung.",reference,sources
    if not all(choices for choices,_ in results):
        return "Kein belastbarer Gesamtpreis. Eindeutige Stückpreise und Versandkosten fehlen oder der Suchdienst ist nicht erreichbar.", reference, []
    offers=[choices[0] for choices,_ in results]
    total = sum(v[0] for v in offers)
    transport = sum(v[1] for v in offers)
    lines = []
    for item, (cost, _, source),(choices,_) in zip(items,offers,results,strict=True):
        spread=f" bis {choices[-1][0]:.2f} €" if choices[-1][0]>cost else ""
        lines.append(f"{item[2]} × {item[3]} ca. {cost:.2f} €{spread}, "+source["delivery"])
    upper=sum(choices[-1][0] for choices,_ in results)
    spread=f" Weitere Kombinationen bis {upper:.2f} €." if upper>total else ""
    text = (f"Ungeprüfte Schätzung bei Einzelbestellungen {total:.2f} €, davon {transport:.2f} € Versand.{spread} "
            + ". ".join(lines) + ".")
    if any(v[2]["freshness"]=="unbekannt" for v in offers):
        text+=" Stand teilweise unbekannt."
    return re.sub(r"(?<=\d)\.(?=\d\d €)",",",text), reference, sources
