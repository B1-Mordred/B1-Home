"""Independent, expiring read grants for paired LAN clients. No owner or project DTOs."""

import secrets
import time

from ..nodes import catalog as c

UNITS = {"temperature": "°C", "humidity": "% rF", "pressure": "hPa", "lux": "lx", "power": "W"}
LABELS = {
    "temperature": "Temperatur",
    "humidity": "Feuchte",
    "pressure": "Luftdruck",
    "lux": "Helligkeit",
    "power": "Leistung",
}


def proof(life, p, s, a):
    c.fields(a, ("name", "devices", "hints"))
    w, h = life.w, life.h
    w.require(p, 3, "journey", "terminals", "roomnet", "home", "nodes")
    t = w.displays
    t.prune()
    (r,) = [x for x in t.clients.values() if x["p"] == p and x["name"] == a["name"] and x["s"] is s]
    if r.get("personal_only") or not t.enabled or time.monotonic() - r["last"] > 12:
        raise ValueError()
    room = h.rooms(p)[r["room"]]
    devices = a["devices"]
    if not isinstance(devices, list) or not 1 <= len(devices) <= 8 or len(set(devices)) != len(devices):
        raise ValueError()
    selected = {}
    motion = False
    hints = c.flag(a["hints"])
    for dev in devices:
        node = h.get(p, c.ident(dev))
        h.require(p, 3, node)
        if node["room"] != room["name"]:
            raise ValueError()
        frame = h.ready(node)
        motion |= "motion" in frame["values"]
        selected[dev] = dict(
            id=w.control.signature(node),
            name=node["name"],
            fields=sorted(UNITS.keys() & frame["values"].keys()),
        )
    if hints:
        w.require(p, 3, "initiative")
        if not motion or not life.d.initiative.available():
            raise ValueError()
    if not any(row["fields"] for row in selected.values()) and not hints:
        raise ValueError()
    return r, dict(
        identity=r["identity"], room=room["name"], layout=c.digest(room), selected=selected, hints=hints
    )


def grant(r, checked):
    r["feed"] = dict(checked, serial=secrets.token_hex(10), occupied=None, greeting=0, cooldown=0)


def view(life, r):
    feed = r.get("feed")
    if not feed:
        return None
    h, w, p = life.h, life.w, r["p"]
    now = time.monotonic()
    try:
        w.require(p, 3, "journey", "terminals", "roomnet", "home", "nodes")
        room = h.rooms(p)[r["room"]]
        if (
            not w.valid(p, r["s"])
            or r["epoch"] != w.epoch(p)
            or r["identity"] != feed["identity"]
            or now - r["last"] > 12
            or feed["layout"] != c.digest(room)
        ):
            raise ValueError()
        values = []
        movement = []
        for i, (dev, selected) in enumerate(feed["selected"].items()):
            node = h.get(p, dev)
            h.require(p, 3, node)
            if node["room"] != r["room"] or w.control.signature(node) != selected["id"]:
                raise ValueError()
            frame = h.ready(node)
            data = frame["values"]
            # Raw sample identifiers are command nonces. Expose a feed-local counter only.
            if selected.get("nonce") != frame["n"]:
                selected.update(nonce=frame["n"], counter=selected.get("counter", 0) + 1)
            if "motion" in data:
                movement.append(data["motion"] == 1)
            for key in selected["fields"]:
                values.append(
                    dict(
                        channel=str(i) + "-" + key,
                        metric=key,
                        value=round(data[key], 2),
                        unit=UNITS[key],
                        label=LABELS[key],
                        sample=selected["counter"],
                        age=max(0, round(now - h.live[dev]["stamp"])),
                    )
                )
        hello = ""
        if feed["hints"]:
            w.require(p, 3, "initiative")
            here = bool(movement) and all(movement) and h.occupancy(p, room)["value"] is True
            if here and not feed["occupied"] and now >= feed["cooldown"] and not life.quiet(p):
                feed.update(greeting=now + 18, cooldown=now + 900)
            feed["occupied"] = here
            if here and now < feed["greeting"] and not life.quiet(p):
                hello = "Willkommen · " + room["name"]
        return dict(
            room=r["room"],
            name=r["name"],
            serial=feed["serial"],
            values=values,
            hello=hello,
            hints=feed["hints"] and feed["occupied"] and not life.quiet(p),
        )
    except (ValueError, TypeError, KeyError, IndexError):
        r.pop("feed", None)
        return None


def spoken(feed):
    parts = [str(v["value"]).replace(".", ",") + " " + v["unit"] for v in feed["values"]]
    return "Aktuelle Messung. " + (", ".join(parts) or "Keine Werte freigegeben.")
