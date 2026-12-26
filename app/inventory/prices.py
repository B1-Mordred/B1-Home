"""One-off, explicitly approved public queries. Keep quantities and project data on B1."""
import asyncio
import re
import secrets
import time
from decimal import Decimal

import aiohttp

from . import Problem, key, catalog, planning
from .. import research, webreports
from ..speakers import profiles, websearch

CONFIRM = "ich bestätige die preissuche"
MONEY = r"(?<![\d.,])(\d{1,5}(?:[.,]\d{1,2})?)\s*(?:€|eur\b)"
PRICE = re.compile(MONEY + r"\s*(?:(?:je|pro|/)\s*(?:(\d{1,4})\s*)?(?:stück|stk)\b)", re.I)
DELIVERY = re.compile(r"(?:versand(?:kosten)?|porto)\s*[:+]?\s*"+MONEY, re.I)


def quote(term, count, source):
    """Only unambiguous EUR unit or pack evidence, never turn a missing cost into zero."""
    text = source["excerpt"]
    evidence = source["title"]+" "+text
    if (not set(key(term).split()).issubset(key(evidence).split()) or
            re.search(r"(?i)\b(?:ab|zzgl mwst|netto|mindestens|mindestmenge|rabatt|ausverkauft|nicht verfügbar)\b",text)
            or research.SUSPICIOUS.search(evidence)):
        return
    matches, shipping = PRICE.findall(text), DELIVERY.findall(text)
    free = bool(re.search(r"(?i)\b(?:versandkostenfrei|versandfrei|kostenloser versand)\b",text))
    if (len(matches)!=1 or len(shipping)+free!=1 or len(re.findall(MONEY,text,re.I))!=1+len(shipping)):
        return
    value, units = matches[0]
    qty = int(units or 1)
    cost = Decimal(value.replace(",","."))
    transport = Decimal(shipping[0].replace(",",".")) if shipping else Decimal(0)
    if not qty or not cost:
        return
    return ((count+qty-1)//qty)*cost+transport, transport, source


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
        name = websearch.public(term)
        result.append((r["id"],r["rev"],n,name,websearch.public(name+" Preis Versand")))
    return tuple(result)


async def estimate(inv,p,op,phrase,ref,check):
    """The proposal itself is a scoped, expiring reference consumed by the next full turn."""
    check()
    if op=="price":
        terms = targets(inv,p,ref)
        words = " ".join(secrets.SystemRandom().sample(profiles.ALPHABET,3))
        message = ("Öffentlich suchen nach „"+"“, „".join(v[4] for v in terms)+"“. "
                   "Zur Freigabe innerhalb einer Minute „Ich bestätige die Preissuche "+words+"“ sagen oder eingeben.")
        if len(message)>380:
            raise Problem("Bitte einen einzelnen Artikel für die Preissuche wählen.")
        return message, ("quote",time.monotonic()+60,key(words),ref,terms), []
    if (not ref or ref[0]!="quote" or time.monotonic()>=ref[1] or phrase!=CONFIRM+" "+ref[2]):
        raise Problem("Keine gültige Preisfreigabe. Bitte erneut anfragen.")
    items = ref[4]

    def current():
        check()
        if items != targets(inv,p,ref[3]):
            raise Problem("Der Bedarf wurde geändert. Bitte die Preisfreigabe erneuern.")

    async def lookup(entry):
        current()
        try:
            async with asyncio.timeout(35):
                data = await webreports.report(inv.d.front,entry[4])
        except (ValueError, KeyError, OSError, aiohttp.ClientError):
            return
        current()
        valid = [offer for s in data["sources"] if (offer:=quote(entry[3],entry[2],s))]
        return min(valid,key=lambda x:x[0],default=None)

    offers = await asyncio.gather(*(lookup(entry) for entry in items))
    current()
    sources = []
    if not all(offers):
        return "Kein belastbarer Gesamtpreis. Eindeutige Stückpreise und Versandkosten fehlen oder der Suchdienst ist nicht erreichbar.", ref[3], []
    total = sum(v[0] for v in offers)
    transport = sum(v[1] for v in offers)
    lines = []
    for item, (cost, _, source) in zip(items,offers,strict=True):
        sources.append(source)
        lines.append(f"{item[2]} × {item[3]} ca. {cost:.2f} €")
    text = (f"Ungeprüfte Schätzung bei Einzelbestellungen {total:.2f} €, davon {transport:.2f} € Versand. "
            + ". ".join(lines) + ".")
    return re.sub(r"(?<=\d)\.(?=\d\d €)",",",text), ref[3], sources
