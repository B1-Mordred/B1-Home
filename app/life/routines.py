"""Short owner leases. Dispatch only through Home, Regulator and Valetudo's existing checks."""

import time

from ..nodes import catalog as c
from ..nodes.home import fresh
from ..world import regulation
from . import journal


def diagnostics(life, p):
    h = life.h
    result = []
    for r in h.devices(p):
        if h.level(p, r) < 1:
            continue
        dev = r["device"]
        live = h.live.get(dev)
        advice = ""
        if live and live["faults"]:
            advice = "Messwerte oder Hardwaregrenzen verletzt · Versorgung und Sensoren vor Ort prüfen"
        elif not fresh(live):
            advice = "Daten fehlen · " + (
                "lokalen MQTT-Dienst prüfen" if not h.online else "WLAN und Versorgung prüfen"
            )
        elif live["sample"]["version"] != r["active"]:
            advice = "Andere Firmware gemeldet · signierten Stand prüfen"
        elif r["state"] != "Bereit":
            advice = r["note"] + " · Freigabe und Test prüfen"
        elif r["stats"]["warn"]:
            advice = r["stats"]["warn"][0]
        if advice:
            result.append(dict(device=dev, name=r["name"], room=r["room"], reason=advice))
    return result


def sensor(life, p, r, testing=False):
    h = life.h
    life.w.require(p, 3, "journey", "repairs", "home", "nodes", "rules")
    h.require(p, 3, r, "rules")
    if (
        c.outputs(r["spec"])
        or not h.release(r, r["active"])["tested"]
        or r["rule"]
        or r["target"] != (r["active"] if testing else "")
    ):
        raise ValueError()
    return c.digest([r[k] for k in ("room", "binding", "active", "spec", "cap", "name")])


def repair(life, p, a):
    c.fields(a, ("device", "minutes"))
    dev = c.ident(a["device"])
    h = life.h
    r = h.get(p, dev)
    h.ready(r)
    if dev in life.repairs or dev in h.jobs or not h.online:
        raise ValueError()
    return dict(
        device=dev,
        room=r["room"],
        name=r["name"],
        binding=sensor(life, p, r),
        generation=r["generation"],
        minutes=c.integer(a["minutes"], 1, 120),
    )


def paused(life, r, lost):
    dev = r["device"]
    lease = life.repairs.get(dev)
    if not lease:
        return
    if (
        not lost
        or lease.get("incident")
        or lease["generation"] != r["generation"]
        or lease["p"] != r["project"]
    ):
        life.repairs.pop(dev, None)
        return
    lease["incident"] = time.monotonic()


def recover(life, p, dev, lease):
    h = life.h
    r = h.get(p, dev)
    if not life.valid(p, lease) or sensor(life, p, r) != lease["binding"] or dev in h.jobs:
        raise ValueError()
    if not lease.get("incident"):
        if r["generation"] != lease["generation"] or r["state"] != "Bereit":
            raise ValueError()
        return
    if (
        r["state"] != "Pausiert"
        or r["generation"] != lease.get("paused")
        or time.monotonic() - lease["incident"] > 180
    ):
        raise ValueError()
    live = h.live.get(dev)
    if not h.online or not fresh(live) or live["stamp"] <= lease["incident"]:
        return
    if (
        live["faults"]
        or live["sample"]["version"] != r["active"]
        or any(live["sample"]["levels"].values())
    ):
        raise ValueError()
    h.validate(p, lease["s"], "resume", dict(device=dev))
    life.repairs.pop(dev)
    h.trial(r, r["active"], None)
    h.trials[dev]["repair"] = True
    life.testing[dev] = dict(lease, trial=h.trials[dev], generation=r["generation"])
    journal.event(
        life.db, p, "Verbindung", "Frische Daten nach Ausfall · einmaliger Selbsttest · " + r["name"]
    )


def authorized_trial(life, r, trial):
    """Check at the source of each sample, including the final admission sample."""
    p = r["project"]
    grant = life.testing.get(r["device"])
    return bool(
        grant
        and grant["trial"] is trial
        and life.valid(p, grant)
        and grant["generation"] == r["generation"]
        and sensor(life, p, r, testing=True) == grant["binding"]
    )


def guard(life, p, run):
    """Revalidate the household interlock on both calculation and MQTT dispatch."""
    ticket = life.house.get(p)
    if not ticket or ticket.get("run") != run["id"] or not life.valid(p, ticket):
        raise ValueError()
    life.w.require(p, ticket["tier"], "journey", "household", "regulation", "rules", "nodes", "home")
    if vacuum_busy(life, p) or life.quiet(p):
        raise ValueError()


def vacuum_busy(life, p):
    v = life.d.vacuum
    return v.enabled and any(not v.idle(r) for r in v.rows(p))


def prepare(life, p, a):
    c.fields(a, ("control", "minutes"))
    ctrl = life.w.control
    trial = ctrl.preview(p, a["control"], dry=True)
    q = trial["config"]
    tier = 4 if q["adaptive"] or q["standby"] else 3
    life.w.require(p, tier, "journey", "household", "regulation", "home", "nodes", "rules")
    for dev in regulation.ids(q):
        life.h.require(p, tier, life.h.get(p, dev), "rules")
    if p in life.house or p in ctrl.runs:
        raise ValueError()
    return dict(
        config=q,
        proof=trial["proof"],
        detail=trial["detail"],
        tier=tier,
        minutes=c.integer(a["minutes"], 1, 120),
    )


def supervise(life, p, ticket):
    ctrl = life.w.control
    if not life.valid(p, ticket):
        raise ValueError()
    life.w.require(p, ticket["tier"], "journey", "household", "regulation", "rules", "nodes", "home")
    run = ctrl.runs.get(p)
    if ticket.get("run"):
        if not run or run["id"] != ticket["run"]:
            life.house.pop(p)
            journal.event(life.db, p, "Haushalt", "Regelung beendet · keine Wiederholung")
            return
        guard(life, p, run)
        return
    q = ticket["config"]
    if run or life.w.control.preview(p, q, dry=True)["proof"] != ticket["proof"]:
        raise ValueError()
    if life.quiet(p) or vacuum_busy(life, p):
        ticket["state"] = "Warte auf Ende von Ruhezeit oder Reinigung"
        return
    sensor = life.h.ready(life.h.get(p, q["sensor"]))
    value = sensor["values"][regulation.CHANNEL[q["output"]][1]]
    occ = life.h.occupancy(p, life.h.rooms(p)[q["room"]])
    if (
        occ["value"] is not True
        or life.h.ready(life.h.get(p, q["motion"]))["values"]["motion"] != 1
        or not regulation.adjust(q, 0, value, q["step"])
    ):
        ticket["state"] = "Warte auf eindeutige Belegung und Bedarf"
        return
    data = ctrl.preview(p, q)
    if data["proof"] != ticket["proof"] or ticket["end"] - time.monotonic() < q["seconds"]:
        raise ValueError()
    ctrl.start(p, ticket["s"], data)
    ctrl.runs[p]["household"] = True
    ticket.update(run=ctrl.runs[p]["id"], state="Regelung läuft")
    journal.event(
        life.db,
        p,
        "Haushalt",
        f"{q['room']} · Bewegung und Bedarf gemessen · {value} · einmalige Regelung",
    )
