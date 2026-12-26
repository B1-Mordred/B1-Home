"""Project audio transports. An input may receive audio, never grant a tool."""
import json
import re

STAMP = re.compile("[0-9a-f]{64}")
SOURCE = re.compile(r"browser|device|cam/[a-z][a-z0-9_-]{0,30}|term/[a-z][a-z0-9_-]{0,22}")


def validate(names):
    if (not isinstance(names, list) or len(names) > 18
            or any(not isinstance(k, str) or not SOURCE.fullmatch(k) for k in names)
            or len(set(names)) != len(names)):
        raise ValueError()
    return sorted(names)


def load(db, project):
    row = db.execute("SELECT names FROM voice_inputs WHERE project=?", (project,)).fetchone()
    return validate(json.loads(row[0])) if row else ["browser"]


def save(db, project, names):
    db.execute("INSERT OR REPLACE INTO voice_inputs VALUES(?,?)", (project, json.dumps(validate(names))))
