"""Versioned project evidence, impact analysis and deterministic acceptance checks."""

from collections import defaultdict
import json
import re
from .. import verification, workspace, personal as pe, assembly, pixels, shelf
from . import lessons
from .spec import FACTS, clean, fields, lines, path, PRIORITIES, dump


def blocked(v):
    return bool(shelf.SENSITIVE.search(v) or pixels.INSTRUCTION.search(v) or pixels.SECRET.search(v))


def matches_result(expected, actual):
    """Only computed worksheet results use the lesson's decimal grammar."""
    if expected == actual:
        return True
    try:
        return lessons.number(expected) == lessons.number(actual)
    except ValueError:
        return False


class FactError(ValueError):
    """Fixed messages safe to display without disclosing any source text."""


PROTECTED = "Projektwissen · Möglicherweise geschützter Inhalt oder eingebettete Anweisung. Quelle und Angabe prüfen."
MEASURE_LINE = re.compile(r"([A-ZÄÖÜ][a-zäöüß]{3,30}) +(\S+ +\S+)(?: +[A-ZÄÖÜ][a-zäöüß]{3,30})?")


def fact_blocked(text, confirmed):
    if shelf.SENSITIVE.search(text) or pixels.INSTRUCTION.search(text) or pixels.INSTRUCTION.search(
        " ".join(text.splitlines())
    ):
        return True
    if not pixels.SECRET.search(text):
        return False
    if not confirmed:
        return True
    # A two-letter word ending followed by the value can look like an account
    # prefix. Retry only complete measurement tables, keeping every field and
    # separator between rows. Never exempt a line or normalize stored text.
    rows = []
    for line in text.splitlines():
        match = MEASURE_LINE.fullmatch(line)
        if not match or not verification.MEASURE.fullmatch(match[2]):
            return True
        rows.append(match[1] + " =" + line[len(match[1]):])
    return blocked("\n".join(rows))


def fact_location(row, needle):
    location = row["location"]
    span = re.fullmatch(r"Zeile (\d+) – Zeile (\d+)", location)
    if span:
        first, last = map(int, span.groups())
        body = row["body"].splitlines()
        # Empty lines can be omitted from the index. Keep the range if uncertain.
        if len(body) == last - first + 1:
            for number, line in enumerate(body, first):
                if needle in line.casefold():
                    return f"Zeile {number}"
    return location


def facts(db, p):
    return [
        dict(row)
        for row in db.execute(
            "SELECT * FROM mandate_facts WHERE project=? ORDER BY id DESC LIMIT 100", (p,)
        )
    ]


def make_fact(d, p, a):
    fields(a, ("topic", "value", "kind", "reason", "source", "links"))
    topic = clean(a["topic"], 80)
    reason = clean(a["reason"], 240)
    kind = a["kind"]
    if kind not in FACTS or len(facts(d.db, p)) >= 100:
        raise ValueError()
    source = clean(a.get("source", ""), 225, True)
    confirmed = bool(source) and kind == "Bestätigt"
    value = pe.clean(a["value"], 180)
    if fact_blocked(value, confirmed):
        raise FactError(PROTECTED)
    sha, loc = "", "Eigene Angabe"
    if source:
        d.policy.manual_require(p, "files", 2)
        if not d.shelf.epoch(p):
            raise ValueError()
        sha = workspace.digest(d.files.read(p, path(source)))
        if d.db.execute(
            "SELECT 1 FROM docs WHERE project=? AND name=? AND hash=? AND state='Gefiltert'",
            (p, source, sha),
        ).fetchone():
            raise FactError(PROTECTED)
        needle = value.casefold()
        protected = False
        for row in lessons.parts(d, p, source, sha):
            if fact_blocked(row["body"], confirmed):
                protected = True
            elif needle in row["body"].casefold():
                loc = fact_location(row, needle)
                break
        else:
            # Do not reveal whether the queried value occurs inside a protected row.
            if protected:
                raise FactError(PROTECTED)
            raise FactError("Projektwissen · Der Wortlaut der Aussage ist in der Quelle nicht belegt.")
    return (p, topic, value, kind, reason, source, sha, loc, dump(lines(a.get("links", []), 8, 80)))


def graph(fact_rows, refs):
    edges = []
    for f in fact_rows:
        for obj in json.loads(f["links"]):
            edges.append((f["topic"], "betrifft", obj, "Notiz #" + str(f["id"])))
    for r in refs:
        for subject, relation, obj in shelf.TRIPLE.findall(r["body"]):
            edges.append((subject, relation, obj, r["name"] + " · " + r["location"]))
            if len(edges) >= 250:
                return edges
    return edges


def impact(edges, term):
    seen = {term.casefold()}
    result = []
    for depth in range(1, 5):
        old = set(seen)
        for a, b, c, source in edges:
            if (
                a.casefold() in old
                or c.casefold() in old
                or depth == 1
                and term.casefold() in (a + " " + c).casefold()
            ):
                row = f"{a} {b} {c} · {source}"
                if row not in result:
                    result.append(row)
                seen.update((a.casefold(), c.casefold()))
        if old == seen:
            break
    return result[:24]


def rank(rows, priority):
    if not rows:
        return []
    weights = PRIORITIES[priority]
    scores = [0.0] * len(rows)
    for name, w in zip(("cost", "hours", "risk", "benefit"), weights, strict=True):
        vals = [r[name] for r in rows]
        lo, hi = min(vals), max(vals)
        for i, v in enumerate(vals):
            scores[i] += w * (1 if hi == lo else (v - lo if name == "benefit" else hi - v) / (hi - lo))
    result = [
        dict(r, points=round(100 * s / sum(weights), 1)) for s, r in zip(scores, rows, strict=True)
    ]
    return sorted(result, key=lambda r: -r["points"])


def lesson(d, p, i):
    row = d.db.execute("SELECT spec FROM mandate_lessons WHERE project=? AND id=?", (p, i)).fetchone()
    if not row:
        raise ValueError()
    return json.loads(row[0])


def goal(d, p, i):
    item = d.initiative.rule_entry(p, i)
    if (
        not item
        or item[1] != "goal"
        or not d.initiative.permitted(p, d.initiative.config(p)[0], item[1], item[2])
        or not d.initiative.config(p)[1]
    ):
        raise ValueError()
    return dict(title=item[2]["title"], todo=item[2]["steps"][item[3] :], due=item[2]["due"])


def capture(d, p, q):
    """Only owner-enumerated paths. Repeated before the commit, including the index generation."""
    docs = {}
    hashes = {}
    missing = []
    skipped = set()
    refs = []
    size = 0
    use_index = q["paths"] and q["kind"] not in ("cad", "tests", "routine")
    if use_index and not d.shelf.epoch(p):
        raise ValueError("Projektindex nicht freigegeben")
    for name in q["paths"]:
        blob = d.files.current(p, name)
        if blob is None:
            missing.append(name)
            hashes[name] = None
            continue
        size += len(blob)
        if size > 16 * 1024**2:
            raise ValueError()
        hashes[name] = workspace.digest(blob)
        docs[name] = blob
        if use_index:
            if d.db.execute(
                "SELECT 1 FROM docs WHERE project=? AND name=? AND hash=? AND state='Gefiltert'",
                (p, name, hashes[name]),
            ).fetchone():
                skipped.add(name)
                continue
            try:
                rows = lessons.parts(d, p, name, hashes[name])
            except ValueError:
                missing.append(name)
                continue
            for r in rows:
                if blocked(r["body"]):
                    if q["kind"] == "sheet":
                        raise ValueError("Geschützter Tabelleninhalt")
                    skipped.add(name)
                    continue
                refs.append(dict(name=name, hash=hashes[name], location=r["location"], body=r["body"]))
    if len(refs) > 2500:
        raise ValueError("Zu viele Quellenabschnitte")
    # Manual statements belong to the selected project. Source-bound statements require the same file.
    notes = [f for f in facts(d.db, p) if not f["source"] or f["source"] in hashes]
    linked = goal(d, p, q["goal"]) if q["goal"] else None
    recipe = lesson(d, p, q["lesson"]) if q["lesson"] else None
    signature = dict(
        files=hashes,
        index=d.shelf.epoch(p) if use_index else "",
        facts=[f["id"] for f in notes],
        goal=linked,
        recipe=recipe,
        missing=missing,
        skipped=sorted(skipped),
    )
    return dict(signature=signature, refs=refs, notes=notes, docs=docs, missing=missing)


def cad_plan(blob, q):
    spec = assembly.load(blob, workspace.check(q["paths"][0]))
    changes = []
    for c in q["changes"]:
        x = spec["parts"][c["part"] - 1]
        k = c["field"]
        target, slot = (x["size"], "xyz".index(k)) if k in ("x", "y", "z") else (x, k)
        old = target[slot]
        target[slot] = c["value"]
        changes.append(f"{x['name']} · {k} · {old} → {c['value']} mm")
    return assembly.normalize(spec), changes


def assess(q, source, done, previous=None):
    sig = source["signature"]
    refs = source["refs"]
    issues = ["Quelle fehlt oder Index veraltet · " + s for s in source["missing"]]
    issues.extend(
        "Geschützte Inhalte ausgeschlossen · " + name + ". Bereinigte Quelle prüfen."
        for name in sig.get("skipped", [])
    )
    report = ["Projekt · " + q["title"], "Frist · " + pe.stamp(q["due"])]
    if previous:
        for n, v in sig["files"].items():
            if previous["files"].get(n) != v:
                report.append("Geänderte Grundlage · " + n)
        if previous.get("facts") != sig["facts"]:
            report.append("Projektwissen geändert. Erneut prüfen.")
    for name, sha in sig["files"].items():
        report.append(name + " · " + (sha or "fehlt"))
    rows = defaultdict(lambda: defaultdict(list))
    for r in refs:
        if q["kind"] == "sheet":
            break
        for key, val in verification.claims(r["body"]):
            k = key.casefold().strip()
            rows[k][val].append(r["name"] + " · " + r["location"])
            if len(rows) > 150:
                raise ValueError("Zu viele Merkmale")
    for f in source["notes"]:
        ref = f["source"] or "Besitzer"
        if f["source"] and sig["files"][f["source"]] != f["sha"]:
            issues.append("Beleg geändert · " + f["topic"] + ". Bitte neu bestätigen.")
            continue
        if f["kind"] == "Bestätigt":
            rows[f["topic"].casefold()][f["value"]].append(ref + " · " + f["location"])
        report.append(
            f"{f['kind']} · {f['topic']} · {f['value']} · {f['reason']} [{ref}, {f['location']}]"
        )
    for k, values in rows.items():
        report.append(
            k
            + " · "
            + " / ".join(v + " [" + ", ".join(loc[:3]) + "]" for v, loc in list(values.items())[:5])
        )
        if len(values) > 1:
            issues.append("Widerspruch · " + k + ". Sollwert und Quellenstand klären.")
    if q["kind"] == "compare" and not any(
        len({s.split(" · ")[0] for loc in v.values() for s in loc if s.split(" · ")[0] in sig["files"]})
        >= 2
        for v in rows.values()
    ):
        issues.append("Kein gemeinsames Merkmal in zwei Quelldateien. Bezeichnungen abgleichen.")
    edges = graph(source["notes"], refs)
    report.extend(f"{a} {b} {c} [{ref}]" for a, b, c, ref in edges[:18])
    linked = sig["goal"]
    if linked:
        report.append("Verknüpftes Ziel · " + linked["title"])
        issues.extend("Zielschritt offen · " + v for v in linked["todo"])
    for i, step in enumerate(q["milestones"]):
        if i not in done:
            issues.append("Rückmeldung fehlt · " + step)
        else:
            report.append("Manuell erledigt · " + step)
    variants = rank(q["alternatives"], q["priority"])
    if variants:
        report.append(
            "Bewertung relativ zu den Kandidaten · Gewichte Kosten, Zeit, Risiko, Nutzen "
            + str(PRIORITIES[q["priority"]])
        )
        for r in variants:
            report.append(
                f"{r['name']} · {r['points']}/100 · {r['cost']} EUR · {r['hours']} h · Risiko {r['risk']}/10 · Nutzen {r['benefit']}/10"
            )
        report.append(
            "Gleichstand. Prioritäten prüfen."
            if variants[0]["points"] == variants[1]["points"]
            else "Vorschlag · " + variants[0]["name"]
        )
    values = []
    if not source["missing"] and not sig.get("skipped"):
        if q["kind"] == "sheet":
            values = lessons.replay(refs, sig["recipe"])
            report.extend(text + " = " + v for text, v in values)
        if q["kind"] == "cad":
            model, changes = cad_plan(source["docs"][q["paths"][0]], q)
            report.extend(changes + [assembly.measure_text(model)])
    proof = []
    calculated = {}
    for name, value in values:
        key = name.casefold()
        first = calculated.setdefault(key, value)
        if first is not None and not matches_result(first, value):
            calculated[key] = None
            issues.append("Widersprüchliche Berechnung · " + name + ". Tabellenschritte prüfen.")
    for criterion in q["criteria"]:
        left, sep, right = criterion.partition("=")
        if sep:
            key = left.strip().casefold()
            if key in calculated:
                present = calculated[key] is not None and matches_result(right.strip(), calculated[key])
            else:
                present = key in rows and set(rows[key]) == {right.strip()}
            loc = "eindeutiger Sollwert" if present else ""
        else:
            needle = criterion.casefold()
            loc = next(
                (r["name"] + " · " + r["location"] for r in refs if needle in r["body"].casefold()), ""
            )
            if q["kind"] == "routine" and needle == "funktionsprüfung":
                loc = "Laufprüfung erforderlich"
            if not loc and needle in rows and len(rows[needle]) == 1:
                loc = "Beleg im Projekt"
            if not loc and any(needle == q["milestones"][i].casefold() for i in done):
                loc = "manuell bestätigt"
            if not loc and any(needle == a["name"].casefold() for a in variants):
                loc = "Variante erfasst"
            if not loc and calculated.get(needle) is not None:
                loc = "Berechnung geprüft"
            if (
                not loc
                and not source["missing"]
                and q["kind"] in ("cad", "tests")
                and needle in ("geometrie", "tests")
            ):
                if (q["kind"], needle) in (("cad", "geometrie"), ("tests", "tests")):
                    loc = "Laufprüfung erforderlich"
        if loc:
            proof.append("Kriterium · " + criterion + " · " + loc)
        else:
            issues.append("Nachweis fehlt · " + criterion + ". Beleg ergänzen oder Eintrag korrigieren.")
    return dict(
        lines=report + proof,
        issues=issues,
        values=values,
        edges=edges,
        variants=variants,
        pending=q["kind"] in ("cad", "tests", "routine"),
    )


def summary(result):
    issues = result["issues"]
    state = (
        "Prüfung offen"
        if issues
        else "Laufprüfung ausstehend"
        if result.get("pending")
        else "Kriterien belegt"
    )
    text = "\n".join([state, *issues, "", *result["lines"]])
    if len(text) > 64000:
        raise ValueError("Bericht zu umfangreich")
    return text


def fingerprint(data):
    return workspace.digest(dump(data).encode())


def baseline(source):
    # Completing a linked goal is expected. Substituting selected inputs requires a new review.
    return fingerprint({k: v for k, v in source["signature"].items() if k != "goal"})
