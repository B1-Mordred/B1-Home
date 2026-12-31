"""Owner-only, read-only handoff. Samples are untrusted observations, never commands."""
from collections import Counter, defaultdict
import json
import re
import unicodedata

from . import dialog_insights as insights, dialog_runtime, skills
from .protected_text import CREDENTIAL, IMAGE_SECRET, DOCUMENT_SECRET

ISSUES = {
    "meaning": "Absicht falsch verstanden", "context": "Bezug verloren",
    "facts": "Fakten oder Quellen falsch", "reasoning": "Denk- oder Rechenfehler",
    "tool": "Werkzeug falsch gewählt", "hearing": "Falsch verstandenes Wort",
    "format": "Vorgabe missachtet", "repeat": "Wiederholung",
    "refusal": "Unpassende Ablehnung", "other": "Anderes Problem",
}
# Static developer pointers. Content from the database cannot select a command or file.
GUIDES = {
    "meaning": ("app/web.py", "tests/test_integration.py", "Paraphrase und mehrdeutige Variante mit Rückfrage"),
    "context": ("app/knowledge.py", "tests/test_memory.py", "Anschlussfrage, Themenwechsel und neues Gespräch"),
    "facts": ("app/speakers/recovery.py", "tests/test_chat_recovery.py", "Belegte Antwort, widersprüchliche und fehlende Quelle"),
    "reasoning": ("app/model_control.py", "tests/test_jarvis115.py", "Unabhängig berechnetes Ergebnis mit anderen Werten und Einheiten"),
    "tool": ("app/web.py", "tests/test_integration.py", "Passendes Werkzeug, reine Frage und entzogene Berechtigung"),
    "speech": ("app/speakers/hub.py", "tests/test_jarvis140.py", "Eindeutige und unsichere Erkennung, fremde Stimme"),
    "format": ("app/skills.py", "tests/test_memory.py", "Gleiche Aufgabe mit und ohne ausdrückliche Formatvorgabe"),
    "repeat": ("app/dialogue.py", "tests/test_final_answer.py", "Geteilte Ausgabe, absichtliche Wiederholung und normale Antwort"),
    "refusal": ("app/speakers/recovery.py", "tests/test_chat_recovery.py", "Verfügbare Fähigkeit, gesperrte und nicht verfügbare Fähigkeit"),
    "missing": ("app/web.py", "tests/test_final_answer.py", "Leere Antwort, abgebrochener Stream und reguläres Ende"),
    "busy": ("app/resources.py", "tests/test_integration.py", "Parallele Anfrage, Abbruch und anschließende Freigabe"),
    "slow": ("app/model_control.py", "tests/test_jarvis115.py", "Gleiche Last und Länge, Zeit bis zum ersten Text und Gesamtdauer"),
    "other": ("app/dialog_learning.py", "tests/test_dialog_learning.py", "Fehler nachstellen, Randfall und funktionierender Vergleich"),
}
ALIASES = {"unclear": "facts", "hearing": "speech", "negative": "other", "correction": "context"}
SECRET = re.compile(r"(?i)\b(?:b1k_|zugangsdaten|passphrase|anmelde[ -]?code|einmal[ -]?code|"
                    r"bestätige (?:ziel|einstellung)|zugangs[ -]?code|authorization|cookie|kennwort|private key|"
                    r"kopplungs[ -]?code|freigabe[ -]?code|persönliche[rn]? (?:code|pin)|"
                    r"vertrauenscode|türcode|sicherheitscode|verifizierungscode|pin|otp)\b|"
                    r"b1k_|\b(?:sk-|github_pat_|ghp_|AKIA)[\w-]{4,}|(?:\d[ -]?){6,}|"
                    r"(?:https?|file)://|\x00|[\u202a-\u202e\u2066-\u2069]")
MAX_QUESTION, MAX_REPLY, MAX_EXPECTED = 1200, 2400, 600


def excerpt(value, secret, limit):
    """Check the entire original before clipping. Never return credentials on rejection."""
    if not isinstance(value, str) or len(value) > 16000:
        return ""
    text = unicodedata.normalize("NFKC", value).strip()
    if (not text or (secret and secret in text) or
            any(rx.search(text) for rx in (CREDENTIAL, IMAGE_SECRET, DOCUMENT_SECRET, SECRET))):
        return ""
    return text if len(text) <= limit else text[:limit-1] + "…"


def hints(question, answer):
    """Heuristics are triage signals only. They never assign ratings or grant permissions."""
    flags = []
    flat = " ".join(answer.casefold().split())
    if len(flat) >= 48 and flat[:len(flat)//2].strip() == flat[(len(flat)+1)//2:].strip():
        flags.append("repeat")
    wants = skills.signals(question)
    if ("table" in wants and answer.count("|") < 4 or
            "list" in wants and not re.search(r"(?m)^\s*(?:\d+[.)]|[-*])\s+", answer) or
            "brief" in wants and len(answer) > 650):
        flags.append("format")
    if re.search(r"(?i)\b(?:ich habe keinen (?:zugriff|internetzugang)|ich kann nicht (?:im |auf das )?internet)", answer):
        flags.append("refusal")
    return flags


def capture(trace, item):
    if not trace.coaching or not trace.prompt or item["outcome"] in ("denied", "cancelled", "identity", "replay"):
        return
    secret = trace.owner.d.front.login_key
    question = excerpt(trace.prompt, secret, MAX_QUESTION)
    answer = excerpt(trace.reply, secret, MAX_REPLY)
    if not question or trace.reply and not answer:
        return
    item["task"] = skills.family(question)
    if answer and item["outcome"] == "answered" and not item["tool"]:
        item["hints"] = hints(question, answer)
    return question, answer


def signals(rows):
    for r, kinds in insights.observations(rows):
        if r.get("issue") in ISSUES:
            kinds.insert(0, r["issue"])
        if r.get("rating") != 1:
            kinds.extend(k for k in r.get("hints", ()) if k in ISSUES)
        yield r, list(dict.fromkeys(kinds))


def cohort(row):
    return row["source"], row["route"], row["tool"], row.get("task", "")


def trends(before, after):
    """Use matched opportunities, not raw hit totals. Missing exposure never means success."""
    def measure(rows):
        totals, hits = Counter(), Counter()
        for r, kinds in signals(rows):
            key = cohort(r)
            totals[key] += 1
            hits.update((key, k) for k in kinds)
        return totals, hits

    if not before or not after:
        return []
    old, left = measure(before)
    new, right = measure(after)
    result = []
    for key, kind in sorted(left.keys() | right.keys()):
        a, b = old[key], new[key]
        x, y = left[key, kind], right[key, kind]
        if max(x, y) < insights.MIN_CASES:
            continue
        change = "pending"
        if min(a, b) >= 5:
            change = "lower" if y*a < x*b else "higher" if y*a > x*b else "same"
        source, route, tool, task = key
        result.append(dict(kind=kind, source=source, route=route, tool=tool, task=task,
                           before=[x, a], after=[y, b], trend=change))
    return result


def examples(db, run):
    return {i: dict(question=q, answer=a, expected=e) for i, q, a, e in db.execute(
        """SELECT event,question,answer,expected FROM dialog_pairs q JOIN dialog_events e ON e.id=q.event
           WHERE q.project=? AND e.project=q.project AND event>?
           AND coalesce(json_extract(e.data,'$.system'),0)=? ORDER BY event DESC LIMIT 100""",
        (run["project"], run["first_event"], int(bool(run.get("system")))))}


def guide(kind, source):
    path, test, check = GUIDES[ALIASES.get(kind, kind)]
    if source == "voice" and kind in ("meaning", "context", "tool", "missing", "correction"):
        path, test = "app/speakers/commands.py", "tests/test_voice_dialog.py"
    return dict(module=path, test=test, counterexample=check)


def cases(events, pairs):
    """Rank distinct failure patterns. Context links only reference this authorized window."""
    data = list(signals(events))
    by_id = {r["id"]: r for r, _ in data}
    corrections = {r["previous"]: r["id"] for r, _ in data if r.get("previous") and r.get("correction")}
    groups, positives, totals = defaultdict(list), {}, Counter()
    for r, kinds in data:
        key = cohort(r)
        totals[key] += 1
        if r.get("rating") == 1 and r["id"] in pairs:
            positives.setdefault(key, r["id"])
        if kinds:
            groups[key, kinds[0]].append((r, kinds))
    output = []
    for (key, kind), group in groups.items():
        def rank(entry):
            r, kinds = entry
            i = r["id"]
            return (bool(pairs.get(i, {}).get("expected")), "issue" in r, "negative" in kinds,
                    i in pairs, i in corrections, i)
        r, kinds = max(group, key=rank)
        source, route, tool, task = key
        i = r["id"]
        sample = dict(kind=kind, signals=kinds, source=source, route=route, tool=tool, task=task,
                      occurrences=len(group), opportunities=totals[key], outcome=r["outcome"],
                      action=r.get("action"), model=r.get("model"), wish=r.get("wish", ""),
                      timing=dict(ms=r["ms"], first=r.get("first"), phase=r.get("phase", {})),
                      investigation=guide(kind, source))
        sample["decision"] = {k:r[k] for k in ("revision","selected","served","backend","reason","fallback",
                                                  "recognition","context","follow","load","analysisBlocks") if k in r}
        evidence = {}
        if i in pairs:
            evidence["turn"] = pairs[i]
            prev = r.get("preceding")
            if prev in pairs and prev in by_id:
                evidence["preceding"] = pairs[prev]
            follow = corrections.get(i)
            if follow in pairs:
                evidence["correction"] = pairs[follow]["question"]
            positive = positives.get(key)
            if positive in pairs and positive != i:
                evidence["helpful"] = pairs[positive]
        variants = [pairs[row["id"]] for row, _ in group if row["id"] != i and row["id"] in pairs
                    and (row.get("issue") or row.get("rating") == -1)]
        if variants:
            evidence["variants"] = variants
        sample["untrusted"] = evidence
        explicit = bool(r.get("issue") or "negative" in kinds)
        priority = 0 if explicit else 1 if kind in ("missing", "speech", "correction") else 2
        output.append(((priority, -len(group), -i), sample))
    return [sample for _, sample in sorted(output, key=lambda x: x[0])]


def spot_checks(events, pairs):
    """Include unflagged tasks so the owner can also spot plausible but incorrect answers."""
    result = {}
    for r, kinds in signals(events):
        key = cohort(r)
        if not kinds and r["outcome"] == "answered" and r["id"] in pairs and key not in result:
            result[key] = dict(source=r["source"], route=r["route"], task=r.get("task"),
                               tool=r["tool"], served=r.get("served"), helpful=r.get("rating") == 1,
                               untrusted=pairs[r["id"]])
        if len(result) == 8:
            break
    return list(result.values())


def report(db, now, maximum):
    windows = list(insights.eligible(db, now, maximum))
    details = []
    for run, events in windows:
        if run.get("coaching") != 1:
            continue
        pairs = examples(db, run)
        previous = []
        if run.get("prior_event") is not None:
            previous = [dict(json.loads(raw), id=i) for i, raw in db.execute(
                """SELECT id,data FROM dialog_events WHERE project=? AND id>? AND id<=?
                   AND stamp>? AND stamp<=? AND json_extract(data,'$.system') IS NULL ORDER BY id DESC LIMIT 500""",
                (run["project"], run["prior_event"], run["first_event"], now-30*86400, now))]
        details.append(dict(turns=len(events), routes=dialog_runtime.by_route(events), cases=cases(events, pairs),
                            spotChecks=spot_checks(events, pairs), comparison=trends(previous, events)))
    return dict(schema="b1.dialog.v1", repeated=insights.counters(windows), windows=details)


def local_brief():
    import asyncio
    empty = dict(schema="b1.dialog.v1", repeated=[], windows=[])
    def permitted(db, now, maximum):
        return any(run.get("coaching") == 1 for run, _ in insights.eligible(db, now, maximum))
    # Never hold a SQLite snapshot across the HTTP request. Recheck all grants on return.
    status = asyncio.run(dialog_runtime.snapshot()) if insights.local_read(permitted, False) else None
    data = insights.local_read(report, empty)
    if data["windows"]:
        data["build"] = dialog_runtime.revision()
        data["router"] = status or {"available": False}
    return data


if __name__ == "__main__":
    import sys
    if sys.argv[1:]:
        from .dialog_report import main
        main(sys.argv[1:])
    else:
        print(json.dumps(local_brief(), ensure_ascii=True, separators=(",", ":"), allow_nan=False))
