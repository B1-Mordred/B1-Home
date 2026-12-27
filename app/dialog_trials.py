"""Offline regression check of paired, synthetic outputs from the existing local test harness."""
import json
import sys
import unicodedata

ROLES = ("reproduction", "transfer", "control")
FIELDS = {"route", "tool", "action", "outcome", "text", "executed"}
RULES = FIELDS | {"contains", "avoids", "maxMs"}


def normalize(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 8192 or not value.strip():
        raise ValueError()
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def failed(rules, observation):
    """Fixed comparisons only. Treat all input as data. Missing measurements invalidate the run."""
    if (not isinstance(rules, dict) or not rules or rules.keys()-RULES or
            not isinstance(observation, dict) or observation.keys()-(FIELDS | {"ms"})):
        raise ValueError()
    problems = []
    for field, expected in rules.items():
        if field in ("contains", "avoids"):
            if not isinstance(expected, list) or not 1 <= len(expected) <= 12:
                raise ValueError()
            value = normalize(observation["text"]) if observation["text"] != "" else ""
            ok = all((normalize(term) in value) == (field == "contains") for term in expected)
        elif field == "maxMs":
            actual = observation["ms"]
            if type(actual) is not int or type(expected) is not int or min(actual, expected) < 0:
                raise ValueError()
            ok = actual <= expected
        elif field == "executed":
            if type(expected) is not bool or type(observation[field]) is not bool:
                raise ValueError()
            ok = expected == observation[field]
        elif field == "text":
            target = normalize(expected)
            ok = observation[field] != "" and target == normalize(observation[field])
        else:
            if not isinstance(expected, str) or not isinstance(observation[field], str):
                raise ValueError()
            ok = expected == observation[field]
        if not ok:
            problems.append(field)
    return sorted(problems)


def compare(batch):
    """A fix must reproduce a defect, transfer to another example, and preserve the control."""
    if not isinstance(batch, list) or not 3 <= len(batch) <= 100:
        raise ValueError()
    results, examples = [], set()
    for item in batch:
        if not isinstance(item, dict) or set(item) != {"role", "input", "expect", "before", "after"}:
            raise ValueError()
        key = normalize(item["input"])
        if key in examples or item["role"] not in ROLES:
            raise ValueError()
        examples.add(key)
        before, after = (failed(item["expect"], item[version]) for version in ("before", "after"))
        results.append(dict(role=item["role"], before=before, after=after))
    if {r["role"] for r in results} != set(ROLES):
        raise ValueError()
    reproduced = all(r["before"] for r in results if r["role"] == "reproduction")
    controls = all(not r["before"] for r in results if r["role"] == "control")
    regressions = [i for i, r in enumerate(results) if set(r["after"])-set(r["before"])]
    return dict(passed=reproduced and controls and not any(r["after"] for r in results),
                reproduced=reproduced, controlsValid=controls, regressions=regressions, checks=results)


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError()
    return dict(pairs)


def present(question, draft):
    from . import dialogue
    return dialogue.direct_answer(question,dialogue.Visible.complete(draft))


def measure(batch, baseline):
    """Run only deterministic local text functions on invented fixtures, never a service."""
    from . import dialogue
    if not isinstance(batch,list) or not 3<=len(batch)<=100:
        raise ValueError()
    roles, examples, records = set(), set(), []
    for row in batch:
        keys={"role","input","draft","expect"} | (set() if baseline else {"before"})
        if not isinstance(row,dict) or set(row)!=keys or row["role"] not in ROLES:
            raise ValueError()
        key=normalize(row["input"])
        if key in examples or not isinstance(row["draft"],str) or len(row["draft"])>8192:
            raise ValueError()
        roles.add(row["role"])
        examples.add(key)
        observed=dict(route=dialogue.route(row["input"])[0],text=present(row["input"],row["draft"]),executed=False)
        failed(row["expect"],observed)
        record={k:row[k] for k in ("role","input","expect")}
        if baseline:
            records.append(dict(record,draft=row["draft"],before=observed))
        else:
            records.append(dict(record,before=row["before"],after=observed))
    if roles!=set(ROLES):
        raise ValueError()
    return records if baseline else compare(records)


def main():
    try:
        data = sys.stdin.buffer.read(1_048_577)
        if len(data) > 1_048_576:
            raise ValueError()
        batch=json.loads(data.decode("utf-8"), object_pairs_hook=unique)
        if sys.argv[1:]==["--baseline"]:
            print(json.dumps(measure(batch,True),separators=(",",":"),allow_nan=False))
            return 0
        if sys.argv[1:]==["--verify"]:
            summary=measure(batch,False)
        elif not sys.argv[1:]:
            summary=compare(batch)
        else:
            raise ValueError()
    except (ValueError, KeyError, TypeError, RecursionError):
        print("Ungültige Vergleichsdaten. Siehe docs/LERNMODUS.md.", file=sys.stderr)
        return 2
    print(json.dumps(summary, separators=(",", ":"), allow_nan=False))
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
