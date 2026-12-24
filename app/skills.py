"""Closed vocabulary for learned, read-only procedures. No executable payloads."""
import re
from collections import Counter

# Commands are application constants, never interpolated from memories, results or model text.
STEPS = {
    "scope": "Bestimme das Ziel und die Randbedingungen der aktuellen Aufgabe.",
    "requirements": "Liste die Anforderungen und gewichte sie nach der Nutzerfrage.",
    "reproduce": "Grenze das Problem mit einem reproduzierbaren, schonenden Prüfschritt ein.",
    "cause": "Trenne beobachtetes Verhalten, mögliche Ursache und Gegenprobe.",
    "options": "Vergleiche die Optionen anhand derselben Kriterien.",
    "units": "Rechne mit konsistenten Einheiten und prüfe die Größenordnung.",
    "calculate": "Leite die Rechnung her und setze die Werte nachvollziehbar ein.",
    "order": "Ordne die Arbeitsschritte nach ihren Abhängigkeiten.",
    "assumptions": "Kennzeichne Annahmen und fehlende Messwerte ausdrücklich.",
    "risks": "Prüfe Risiken, Grenzfälle und mögliche Nebenwirkungen.",
    "test": "Nenne einen überprüfbaren Test mit erwartetem Ergebnis.",
    "fallback": "Beschreibe einen sicheren Rückweg bei einem Fehlschlag.",
    "recommend": "Begründe eine Empfehlung und benenne ihre Grenzen.",
    "example": "Gib ein konkretes Beispiel.",
    "table": "Zeige den Vergleich als Tabelle mit Spaltenüberschriften.",
    "list": "Verwende eine nummerierte Schrittfolge.",
    "brief": "Fasse dich kurz und stelle das Ergebnis voran.",
    "detail": "Erkläre die entscheidenden Zwischenschritte ausführlich.",
    "verify": "Kontrolliere die Antwort anhand der aktuellen Frage. Erfinde keine Aktionen."
}
BASE = {
    "Vergleich": ("requirements","options","recommend"),
    "Fehlersuche": ("reproduce","cause","test"),
    "Berechnung": ("units","calculate"),
    "Planung": ("requirements","order"),
    "Prüfung": ("requirements","risks","test"),
    "Erklärung": ("example",),
    "Analyse": ("assumptions",)
}
TYPES = [
    ("Vergleich",r"vergleich\w*|gegenüberstellung|versus|alternativen|compare|auswahl"),
    ("Fehlersuche",r"debug\w*|fehler\w*|ursache\w*|diagnos\w*|problem\w*|troubleshoot\w*"),
    ("Berechnung",r"berechn\w*|kalkulier\w*|ermittle|calculate|dimensionier\w*"),
    ("Planung",r"plan\w*|entwirf|konzept\w*|architektur\w*|anleitung|design"),
    ("Prüfung",r"prüf\w*|review\w*|bewert\w*|kontrollier\w*|begutacht\w*"),
    ("Erklärung",r"erklär\w*|beschreib\w*|explain")]
PATTERNS = {
    "table":r"tabelle\w*|tabellarisch\w*|matrix|table",
    "list":r"nummeriert\w*|schritt für schritt|schrittfolge|checkliste|liste|steps",
    "brief":r"kurz\w*|knapp\w*|kompakt\w*|prägnant\w*|kürzer|brief",
    "detail":r"detail\w*|ausführlich\w*|genauer|detaillier\w*",
    "test":r"test\w*|prüfschritt\w*|gegenprobe\w*|validier\w*",
    "example":r"beispiel\w*|example\w*",
    "risks":r"risik\w*|gefahr\w*|nebenwirkung\w*|grenzfäll\w*|risk\w*",
    "fallback":r"rollback|rückweg|rückgängig|wiederherstell\w*|fallback",
    "units":r"einheit\w*|dimension\w*|größenordnung",
    "assumptions":r"annahme\w*|voraussetzung\w*|ungewiss\w*",
    "recommend":r"empfehl\w*|empfiehl\w*|fazit|recommend\w*",
    "cause":r"ursache\w*|auslöser",
    "order":r"abhängigkeit\w*|reihenfolge|priorität\w*"
}
OPPOSITE = {"brief":"detail","detail":"brief","list":"table","table":"list"}
STOP = set("""der die das den dem des ein eine einer eines einem einen ich von zu mit bei im als für und oder aus
 in an auf auch mir mich mein meine meiner unser unsere deinem meinen sowie bitte the or are what is how
 was wie wäre warum kannst welche welchen welches über einer ohne zwischen nach ist sind sollten kann
 diese dieses dieser wenn dann zum zur von jetzt noch gib erstelle nutze verwende hilf unter soll
 dazu dabei anhand zeige nenne immer besser nur durch wichtigsten besonders gründlich analysiere
 analyse hierzu dass meinen erstelle mache gib folgende folgenden mehr dazu letzte zuletzt nochmal vorher
 erinnerst früher damals hatten haben mir dazu diese mach künftig korrektur bitte frage antwort
 bevorzuge bevorzuge verwende gern möchte sollst bevorzugt merke dir""".split())


def tokens(text):
    return list(dict.fromkeys(t for t in re.findall(r"[^\W_][\w+-]{1,39}",text.casefold())
                              if t not in STOP and not t.isdigit()))


def family(text):
    for name, pattern in TYPES:
        if re.search(r"\b(?:"+pattern+r")\b",text,re.I):
            return name
    return "Analyse"


def signals(text):
    hits = []
    for key, pattern in PATTERNS.items():
        match = re.search(r"\b(?:"+pattern+r")\b",text,re.I)
        if match and not re.search(r"\b(ohne|kein\w*|nicht|no)\s+$",text[:match.start()],re.I):
            hits.append((match.start(),key))
    return merge([k for _,k in sorted(hits)])


def anchors(text):
    result = []
    for word in tokens(text):
        if family(word) == "Analyse" and not signals(word) and not word.startswith(("analysier","auswert")):
            result.append(word)
    return result[:8]


def merge(items):
    result = []
    for s in items:
        if OPPOSITE.get(s) in result:
            result.remove(OPPOSITE[s])
        if s not in result:
            result.append(s)
    return result


def observed(text):
    found = signals(text)
    if re.search(r"(?m)^\s*\|?.*\|.*\n\s*\|?\s*:?-{2,}",text):
        found.append("table")
    if len(re.findall(r"(?m)^\s*\d+[.)]\s+",text)) >= 2:
        found.append("list")
    return merge(found)


def quality(text, required):
    """Objective proxy only. Feedback always overrides the structural score."""
    if len(text.strip()) < 12 or re.search(r"^(?:fehler|error|ich kann (?:das |leider )?nicht)",text,re.I):
        return 0
    checks = set(observed(text))
    if len(text)<=650:
        checks.add("brief")
    if len(text)>=300:
        checks.add("detail")
    if "table" in required and text.count("|")<4:
        checks.discard("table")
    if "list" in required and not re.search(r"(?m)^\s*(?:\d+[.)]|[-*])\s+",text):
        checks.discard("list")
    return round(100 * (1+len(checks.intersection(required))) / (1+len(required)))


def valid(kind, steps):
    return (kind in BASE and isinstance(steps,list) and 3<=len(steps)<=15
            and all(isinstance(s,str) and s in STEPS for s in steps)
            and merge(steps)==steps and steps[0]=="scope" and steps[-1]=="verify"
            and set(BASE[kind]).issubset(steps))


def render(kind, steps):
    if not valid(kind,steps):
        raise ValueError("Skill nicht zugelassen")
    return ("Erprobter Ablauf als Hilfestellung. Aktuelle Wünsche und Sicherheitsregeln haben Vorrang.\n"
            + "\n".join(f"{n}. {STEPS[step]}" for n,step in enumerate(steps,1)))


def derive(kind, previous, evidence, requested, corrections):
    """Induce an ordered plan from successful traces and current requirements."""
    if kind not in BASE:
        raise ValueError()
    counts = Counter(k for trace in evidence for k in set(trace))
    learned = [k for trace in evidence for k in trace if counts[k]>=max(1,(len(evidence)+1)//2)]
    # Most recent explicit corrections supersede conflicting inferred preferences.
    wanted = merge([*requested,*corrections])
    plan = list(BASE[kind])
    for step in [*wanted,*learned,*previous]:
        if (step in PATTERNS and step not in plan and OPPOSITE.get(step) not in plan
                and len(plan)<12):
            plan.append(step)
    return ["scope",*plan,"verify"]


def evaluate(case):
    """Pure regression tests. Only typed operator IDs, no question or answer text."""
    if not isinstance(case,dict) or set(case)!={"kind","old","new","targets","evidence"}:
        raise ValueError()
    kind, old, new = case["kind"],case["old"],case["new"]
    targets, traces = case["targets"],case["evidence"]
    if (not isinstance(kind,str) or not valid(kind,new) or not isinstance(old,list)
            or (old and not valid(kind,old)) or not isinstance(traces,list) or len(traces)>12
            or not all(isinstance(x,list) and len(x)<=len(PATTERNS)
                       and all(isinstance(k,str) and k in PATTERNS for k in x) for x in [targets,*traces])):
        raise ValueError()
    def score(plan):
        if not plan:
            return 0
        # Core steps, successful past observations and explicit requirements.
        weights = Counter(BASE[kind])
        for trace in traces:
            weights.update(k for k in trace if OPPOSITE.get(k) not in targets)
        weights.update(targets * 8)
        return round(100*sum(n for k,n in weights.items() if k in plan)/sum(weights.values()))

    before, after = score(old),score(new)
    # Replay every still applicable positive trace before promotion.
    preserved = all(set(old).intersection(trace).difference(OPPOSITE.get(k) for k in targets)
                    .issubset(new) for trace in traces)
    accepted = bool(new!=old and preserved and set(targets).issubset(new) and
                    (not old or after>before) and len(render(kind,new))<=1600)
    return {"accepted":accepted,"previous":before,"score":after,"tests":3+len(traces)}
