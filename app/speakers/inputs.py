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


def browser_choice(db, project):
    """Only an explicit, browser-only selection qualifies. Never use load's default."""
    row = db.execute(
        """SELECT epoch,model,names FROM voice_browser LEFT JOIN voice_inputs USING(project)
           WHERE slot=1 AND project=?""", (project,)
    ).fetchone()
    if row:
        return row[0], row[1], bool(row[2] and validate(json.loads(row[2])) == ["browser"])
    return None


def forget_browser(db, project=None):
    db.execute("DELETE FROM voice_browser WHERE ? IS NULL OR project=?", (project, project))
