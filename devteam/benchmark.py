"""Fixed, non-private development exercises. Model output is never executable."""
import json

SUITE = "entwicklung-v1"
INSTRUCTION = "Beantworte nur die synthetischen Testfragen im gewünschten Format."
# The answer key stays on the client. A model receives no test files, Git data or tickets.
CASES = (
    ("grenze", "tests",
     "Erlaubt sind 1 bis 8 Einträge inklusive. Die Funktion prüft 1 <= n < 8. "
     "Welcher ganzzahlige Testwert zeigt den Fehler?", 8),
    ("widerruf", "tests",
     "Ein Auftrag startet im Projekt A mit Recht. Anschließend wird das Recht entzogen. "
     "Darf das erst danach eintreffende Ergebnis gespeichert werden? Antworte mit einem JSON-Boolean.", False),
    ("reihenfolge", "review",
     "Die Reihenfolge soll stabil bleiben. Welche Zeile verletzt das bei der Eingabe [2, 1]?\n"
     "1: result = list(items)\n2: result.sort()\n3: return result\nAntworte mit der Zeilennummer.", 2),
    ("teilung", "review",
     "Die Funktion def teile(a, b): return a / b soll bei b == 0 den Wert None liefern. "
     "Welche Python-Ausnahme löst teile(3, 0) im aktuellen Code aus? Nur der Klassenname.", "ZeroDivisionError"),
)


def describe():
    return dict(suite=SUITE, cases=[dict(id=key, role=role, prompt=text) for key, role, text, _ in CASES])


def prompt():
    tasks = {key: text for key, _, text, _ in CASES}
    return ("Löse die vier unabhängigen Entwicklungsaufgaben. Gib ausschließlich ein JSON-Objekt "
            "mit denselben Schlüsseln und den jeweiligen Antworten als Werten zurück. "
            "Kein Markdown und keine Erklärung.\n" + json.dumps(tasks, ensure_ascii=False))


def strict_json(text):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Doppelter JSON-Schlüssel")
        return result

    def invalid_number(_):
        raise ValueError("Ungültige JSON-Zahl")

    return json.loads(text, object_pairs_hook=unique, parse_constant=invalid_number)


def evaluate(message, elapsed_ms):
    try:
        answers = strict_json(message)
    except (ValueError, RecursionError):
        answers = None
    valid = isinstance(answers, dict) and answers.keys() == {key for key, *_ in CASES}
    passed = {key: valid and type(answers[key]) is type(expected) and answers[key] == expected
              for key, _, _, expected in CASES}
    return dict(suite=SUITE, elapsed_ms=elapsed_ms, valid_format=valid, passed=passed)


def score(result, role):
    """Compare only like-for-like runs. A good role-specific result outranks the heuristic."""
    if not result or result["suite"] != SUITE:
        return 0
    return sum(1 if result["passed"][key] else -1 for key, kind, _, _ in CASES if kind == role)


def latest(job):
    # Older records predate the optional P40 path and were restricted to B1.
    return {(r["reference"], r["runtime"]): r for r in job.get("benchmarks", [])
            if r["suite"] == SUITE and r.get("host", "B1") == "B1" and not r.get("synthetic_only")}


def points(result, role, preferred):
    penalty = min(10, result["elapsed_ms"] // 5000) if result else 0
    return 30 * score(result, role) + 6 * preferred - penalty
