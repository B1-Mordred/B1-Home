"""Verified local inventory dialogue. Can only add a label, never pair a device."""

import time

from .. import pixels
from ..nodes import catalog as c
from ..speakers import capabilities, direct, privacy
from ..speakers.profiles import normal
from ..wled.voice import label
from . import profiles

RIGHTS = {
    "tuya": "tuya",
    "wled": "wled",
    "camera": "scene",
    "media": "cinema",
    "mic": "duplex",
    "vacuum": "vacuum",
    "terminal": "world",
    **{k: g.voice_right for k, g in profiles.GROUPS.items() if g.voice_right},
}
ADMIN_ONLY = {"unknown", "neighbor", *(k for k, g in profiles.GROUPS.items() if g.admin_voice)}


def parse(text):
    phrase = normal(text).removeprefix("bitte ")
    if phrase.replace("-", " ") in {
        "suche tuya geräte", "suche smart life geräte", "welche tuya geräte sind online",
        "welche tuya geräte hast du gefunden", "suche tuya",
    }:
        return "tuya"
    if phrase in {
        "suche alle geräte", "suche alle netzwerkgeräte", "suche alle geräte im netzwerk",
        "suche alle geräte im heimnetz", "welche geräte sind im netzwerk",
        "welche geräte sind im heimnetz", "zeige alle geräte",
    }:
        return "all"
    if phrase in {
        "suche saugroboter", "suche meinen saugroboter", "suche valetudo",
        "suche meinen eureka", "hast du meinen eureka gefunden",
        "hast du den saugroboter gefunden", "hast du meinen saugroboter gefunden",
    }:
        return "robots"
    if phrase.replace("v n c server", "vnc server").replace("vncserver", "vnc server") in {
        "welche vnc server sind online",
        "welche vnc server gibt es",
        "suche vnc server",
        "ist ein vnc server online",
        "gibt es einen vnc server",
        "hast du einen vnc server gefunden",
    }:
        return "vnc"
    if phrase in {
        "welche sensorwerte gibt es",
        "lies die sensorwerte vor",
        "aktuelle sensorwerte",
        "welche sensorwerte sind verfügbar",
    }:
        return "sensors"
    if phrase in {
        "suche geräte",
        "suche neue geräte",
        "suche geräte im netzwerk",
        "welche neuen geräte gibt es",
        "suche netzwerkgeräte",
    }:
        return "search"
    if phrase in {
        "gerätestatus",
        "netzwerkgeräte",
        "welche geräte sind online",
        "wie viele geräte sind online",
        "welche geräte hast du gefunden",
    }:
        return "status"


def personal(ctx):
    return bool(
        ctx.ident
        and not ctx.short
        and not ctx.overlap
        and not getattr(ctx, "booking", None)
        and not privacy.shared_room(ctx)
    )


def permitted(ctx):
    return personal(ctx) and capabilities.permitted(ctx, "nodes")


def visible(ctx, directory):
    if not permitted(ctx) or directory.level(ctx.project) < 3:
        raise ValueError()
    return [
        r
        for r in directory.state(ctx.project)["devices"]
        if (r["kind"] not in RIGHTS or capabilities.permitted(ctx, RIGHTS[r["kind"]]))
        and (r["kind"] not in ADMIN_ONLY or ctx.person.role == "admin")
    ]


def question(ctx, directory, rows=None, *, automatic=False):
    if (
        ctx.previous
        or not directory.enabled
        or not permitted(ctx)
        or ctx.person.role != "admin"
        or directory.level(ctx.project) < 3
    ):
        return ""
    if rows is None:
        rows = visible(ctx, directory)
    options = [
        r
        for r in rows
        if r["editable"] and r["online"] and not r["saved"] and r["kind"] != "unknown"
    ]
    p = ctx.project
    if automatic:
        unseen = directory.unseen(p)
        options = [
            r
            for r in rows
            if r["id"] in unseen and (p, r["id"]) not in directory.announced and r["kind"] != "wled"
        ]
        if not options or len(directory.announced) + len(options) > 128:
            return ""
    elif len(options) != 1:
        return ""
    row = options[0]
    ctx.check()
    wled = directory.d.wled.discovery
    key = (p, ctx.ident, ctx.channel)
    if (
        automatic
        and key in wled.questions
        and wled.questions[key][0] > time.monotonic()
    ):
        return ""
    wled.questions.pop(key, None)
    if automatic:
        directory.announced.update((p, r["id"]) for r in options)
        if len(options) > 1:
            return f"Im Heimnetz sind {len(options)} neue Geräte oder Dienste. Du findest sie unter Geräte."
        if row["kind"] != "esp":
            return f"Neuer Fund im Heimnetz, {row['title']}. Details findest du unter Geräte."
    if (
        (row["kind"] == "media" or row.get("receiver"))
        and row["via"] != "AirPlay"
        and directory.d.cinema.enabled
        and capabilities.permitted(ctx, "settings")
    ):
        return "Ich habe ein Mediengerät gefunden. Für die Einrichtung sage „Verbinde meinen Fernseher“ oder öffne die Mediathek."
    now = time.monotonic()
    directory.questions = {k: v for k, v in directory.questions.items() if v[0] > now}
    directory.questions[p, ctx.ident, ctx.channel] = (
        now + 45,
        ctx.serial,
        row["id"],
        c.digest(row),
        directory.d.policy.view(p)["epoch"],
        directory.d.revision.get(p, 0),
    )
    ctx.discovery_question = True
    return f"Ich habe ein neues Gerät gefunden, {row['title']}. Wie soll es heißen und in welchem Raum ist es?"


def handle(ctx, op):
    if ctx.previous:
        raise ValueError()
    ctx.check()
    directory = ctx.hub.front.desk.discovery
    if op == "sensors":
        # adapterRead independently requires the personal directory right.
        if not personal(ctx) or not (
            capabilities.permitted(ctx, "adapterRead") or direct.allowed(ctx, "adapterRead")
        ):
            raise ValueError()
        return directory.d.adapters.spoken(ctx.project, ctx=ctx)
    rows = visible(ctx, directory)
    online = [r for r in rows if r["online"]]
    if op == "tuya":
        if not capabilities.permitted(ctx, "tuya"):
            raise ValueError()
        devices = [r for r in rows if r["kind"] == "tuya"]
        if not devices:
            return "Im Geräteverzeichnis gibt es noch keine Tuya-Geräte."
        prompt = question(ctx, directory, devices)
        return prompt or (f"Tuya hat {len(devices)} Einträge im Geräteverzeichnis. "
                          f"Für {sum(bool(r['online']) for r in devices)} liegt eine aktuelle Meldung vor.")
    if op in {"all", "robots"}:
        if op == "robots" and not capabilities.permitted(ctx, "vacuum"):
            raise ValueError()
        parts = []
        if op == "all":
            label = "Eintrag" if len(rows) == 1 else "Einträge"
            parts.append(f"{len(rows)} {label} im Geräteverzeichnis, davon {len(online)} online.")
            if count := sum(r["kind"] == "neighbor" for r in rows):
                parts.append(f"Bei {count} liegt nur ein Hinweis aus der Nachbartabelle vor.")
        models = {r["title"] for r in online if r["kind"] == "valetudo"}
        if models:
            parts.append("Im Heimnetz habe ich " + " und ".join(sorted(models)) + " erkannt.")
        if op == "robots":
            if any(r["kind"] == "vacuum" for r in online):
                parts.append("Über MQTT liegt eine aktuelle Saugrobotermeldung vor.")
            elif models:
                parts.append("Eine aktuelle MQTT-Meldung fehlt noch.")
            else:
                return "Mir liegt keine aktuelle Meldung eines Saugroboters vor."
        return " ".join(parts)
    if op == "vnc":
        if ctx.person.role != "admin":
            raise ValueError()
        online = [r for r in online if r["kind"] == "vnc"]
        if not online:
            return "Mir liegt keine aktuelle Meldung eines VNC-Servers vor."
        names = [r["name"] + " im Raum " + r["room"] for r in online if r["saved"]]
        count = "Ein VNC-Server hat" if len(online) == 1 else f"{len(online)} VNC-Server haben"
        result = count + " sich im Heimnetz gemeldet."
        return result + (" " + ", ".join(names[:3]) + "." if names else "")
    if op == "search":
        if prompt := question(ctx, directory, rows):
            return prompt
        new = sum(1 for r in online if (not r["managed"] or r["unassigned"]) and not r["saved"])
        if new:
            return f"{new} neue Geräte oder Dienste gefunden. Die Auswahl findest du unter Geräte."
    if not online:
        return (
            "Im Geräteverzeichnis liegen gerade keine aktuellen Online-Meldungen vor."
        )
    # Only owner-assigned labels or built-in descriptions are spoken.
    labels = []
    for r in online[:5]:
        label = r["name"] or r["title"]
        if r["room"]:
            label += " im Raum " + r["room"]
        if sum(map(len, labels)) + len(label) > 235:
            break
        labels.append(label)
    other = len(online) - len(labels)
    if other:
        labels.append(f"{other} weitere")
    if len(online) == 1:
        return labels[0] + " ist online."
    return f"{len(online)} Geräte oder Dienste sind online. " + ", ".join(labels) + "."


def reply(ctx, text):
    from ..speakers.commands import Intent

    directory = getattr(getattr(ctx.hub.front, "desk", None), "discovery", None)
    if not directory:
        return
    prompt = directory.questions.pop((ctx.project, ctx.ident, ctx.channel), None)
    if not prompt or not isinstance(text, str) or pixels.SECRET.search(text):
        return
    names = label(text)
    if not names:
        return
    until, serial, ident, proof, epoch, revision = prompt
    p = ctx.project
    ctx.intent = Intent("nodes", 3, "nodes", "directory", "assign")
    ctx.check()
    if (
        ctx.previous not in ("", "directory")
        or until <= time.monotonic()
        or serial != ctx.serial
        or ctx.person.role != "admin"
        or epoch != directory.d.policy.view(p)["epoch"]
        or revision != directory.d.revision.get(p, 0)
        or not any(
            r["id"] == ident and r["online"] and not r["saved"]
            for r in visible(ctx, directory)
        )
    ):
        raise ValueError()
    directory.apply(p, "save", {"id": ident, "name": names[0], "room": names[1]}, proof)
    return (
        f"{names[0]} im Raum {names[1]} eingetragen. Die Freigaben bleiben unverändert."
    )
