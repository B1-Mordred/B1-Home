"""Bounded control uses Home's existing nonce, MQTT acknowledgements and firmware leases."""

import secrets
import time

from .. import manual
from ..nodes import catalog as c

CHANNEL = {"led": ("lux", "lux", "lx"), "fan": ("bme", "temperature", "°C")}


def settings(a):
    c.fields(
        a,
        (
            "room",
            "output",
            "sensor",
            "standby",
            "motion",
            "outputs",
            "low",
            "high",
            "maximum",
            "step",
            "seconds",
            "changes",
            "watts",
            "wh",
            "adaptive",
        ),
    )
    light = a["output"] == "led"
    if a["output"] not in CHANNEL:
        raise ValueError()
    outputs = a["outputs"]
    if not isinstance(outputs, list) or not 1 <= len(outputs) <= 4 or len(set(outputs)) != len(outputs):
        raise ValueError()
    low = c.integer(a["low"], 1 if light else 10, 2500 if light else 38)
    high = c.integer(a["high"], low + (10 if light else 1), 3000 if light else 40)
    max_level = c.integer(a["maximum"], 1, 100)
    standby = c.ident(a["standby"]) if a.get("standby") else ""
    if standby and (
        standby in outputs
        or standby == a["sensor"]
        or standby == a["motion"]
        or a["sensor"] in outputs
        or a["sensor"] == a["motion"]
    ):
        raise ValueError()
    return dict(
        room=c.label(a["room"]),
        output=a["output"],
        sensor=c.ident(a["sensor"]),
        standby=standby,
        motion=c.ident(a["motion"]),
        outputs=[c.ident(x) for x in outputs],
        low=low,
        high=high,
        maximum=max_level,
        step=c.integer(a["step"], 1, min(15, max_level)),
        seconds=c.integer(a["seconds"], 15, 600),
        changes=c.integer(a["changes"], 1, 30),
        watts=c.integer(a["watts"], 1, 400),
        wh=c.integer(a["wh"], 1, 100),
        adaptive=c.flag(a.get("adaptive", False)),
    )


def adjust(q, level, value, step):
    direction = (
        1
        if (value < q["low"] if q["output"] == "led" else value > q["high"])
        else -1
        if (value > q["high"] if q["output"] == "led" else value < q["low"])
        else 0
    )
    return max(0, min(q["maximum"], level + direction * step))


def ids(q):
    return {q["sensor"], q["motion"], *q["outputs"]} | ({q["standby"]} if q["standby"] else set())


class Regulator:
    def __init__(self, world):
        self.w = world
        self.h = world.d.nodes
        self.runs = {}
        self.last = {}

    def check(self, p, q, *, dry=False, run=None, waiting=False):
        needed = 1 if dry else 4 if q["adaptive"] or q["standby"] else 3
        preview = dry and manual.active(self.w.d.policy, p)
        if preview:
            self.w.require(p, needed, "home", "nodes")
        else:
            self.w.require(p, needed, "regulation", "rules", "home", "nodes")
        if not self.h.enabled or not self.h.online or not self.w.d.automation:
            raise ValueError()
        if not run and not dry and p in self.runs:
            raise ValueError()
        if run and (
            run["epoch"] != self.w.epoch(p)
            or time.monotonic() >= run["end"]
            or not self.w.valid(p, run["session"])
        ):
            raise ValueError()
        if run and run.get("household"):
            from ..life import routines
            routines.guard(self.w.d.life, p, run)
        devices = {dev: self.h.get(p, dev) for dev in ids(q)}
        part, measure, unit = CHANNEL[q["output"]]
        permissions = {}
        for dev, r in devices.items():
            if preview:
                self.h.require(p, needed, r)
            else:
                self.h.require(p, needed, r, "rules")
            if dev in q["outputs"] and not dry:
                if run:
                    run["permits"][dev].check(r)
                else:
                    permissions[dev] = self.w.d.rights.automatic(p, "nodes", r).serial
            if r["room"] != q["room"] or r["rule"] or dev in self.h.jobs:
                raise ValueError()
            if dev in (q["sensor"], q["standby"]):
                if (
                    part not in r["spec"]["parts"]
                    or measure == "temperature"
                    and q["high"] >= r["spec"]["thermal"]
                ):
                    raise ValueError()
            if dev == q["motion"] and "motion" not in r["spec"]["parts"]:
                raise ValueError()
            if dev in q["outputs"] and (
                q["output"] not in c.outputs(r["spec"]) or q["maximum"] > r["spec"]["maximum"]
            ):
                raise ValueError()
            cmd = self.h.lease.get(dev)
            if cmd and (not run or cmd.get("world") != run["id"]):
                raise ValueError()
            if run and dev == q["sensor"] and run["sensor"] != dev:
                continue
            if run and run["proof"][dev] != self.signature(r):
                raise ValueError()
            frame = self.h.ready(r)
            if not cmd and any(frame["levels"].values()):
                raise ValueError()
        sensor = run["sensor"] if run else q["sensor"]
        frame = self.h.ready(devices[sensor])
        current = frame["values"][measure]
        if q["standby"] and sensor != q["standby"]:
            ref = self.h.ready(devices[q["standby"]])["values"][measure]
            if abs(current - ref) > (max(40, current * 0.22) if measure == "lux" else 2):
                raise ValueError()
        occupied = self.h.occupancy(p, self.h.rooms(p)[q["room"]])
        if (
            self.h.ready(devices[q["motion"]])["values"].get("motion") != 1
            or occupied["value"] is not True
        ):
            if not dry and not waiting:
                raise ValueError()
        return dict(
            permissions=permissions,
            devices=devices, value=current, unit=unit, occupied=occupied["value"] is True, n=frame["n"]
        )

    def signature(self, r):
        return c.digest([r["binding"], r["generation"], r["spec"], r["room"], r["active"], r["cap"]])

    def preview(self, p, a, dry=False, *, waiting=False):
        # Waiting relaxes only the occupancy requirement. Only simulations are read-only.
        q = settings(a)
        view = self.check(p, q, dry=dry, waiting=waiting)
        if q["watts"] * 15 / 3600 >= q["wh"]:
            raise ValueError()
        names = {k: r["name"] for k, r in view["devices"].items()}
        unit = view["unit"]
        tests = [adjust(q, 0, x, q["step"]) for x in (q["low"] - 1, q["low"], q["high"] + 1)]
        if tests != ([q["step"], 0, 0] if q["output"] == "led" else [0, 0, q["step"]]):
            raise ValueError()
        proof = {k: self.signature(r) for k, r in view["devices"].items()}
        if not dry:
            proof["permissions"] = view["permissions"]
        step = adjust(q, 0, view["value"], q["step"]) if view["occupied"] else 0
        text = (
            f"{q['room']} · {q['low']}–{q['high']} {unit} · Messung {names[q['sensor']]} · Bewegung {names[q['motion']]}\n"
            f"Ausgänge {', '.join(names[k] for k in q['outputs'])} · {q['output']} · alle anderen Kanäle bleiben AUS\n"
            f"Höchstens {q['maximum']} % · Schritte bis {q['step']} % · {q['changes']} Änderungen in {q['seconds']} s\n"
            f"Gesamtleistung zur Budgetrechnung {q['watts']} W · {q['wh']} Wh inkl. 15 s Reserve\n"
            f"Ersatzsensor {names.get(q['standby'], 'aus')} · adaptive Schrittweite {'an' if q['adaptive'] else 'aus'}\n"
            "Simulation unter / im / über dem Zielbereich · " + " / ".join(str(x) + " %" for x in tests)
        )
        return dict(
            config=q,
            proof=proof,
            detail=text,
            now=f"Aktuell {view['value']} {unit} · erster Sollwert {step} %",
            step=step,
        )

    def start(self, p, s, data):
        q = data["config"]
        permits = {dev: self.w.d.rights.automatic(p, "nodes", self.h.get(p, dev)) for dev in q["outputs"]}
        if {dev: grant.serial for dev, grant in permits.items()} != data["proof"].get("permissions"):
            raise ValueError()
        now = time.monotonic()
        run = dict(
            config=q,
            permits=permits,
            id=secrets.token_hex(12),
            session=s,
            epoch=self.w.epoch(p),
            proof=data["proof"],
            end=now + q["seconds"],
            last=now,
            changed=now - 7,
            sensor=q["sensor"],
            consumed=0.0,
            level=0,
            n=self.h.ready(self.h.get(p, q["sensor"]))["n"],
            updates=0,
            settled=0,
            sample=None,
            previous=None,
            step=q["step"],
            trend=0,
            note="Freigegeben · warte auf Messung",
        )
        self.runs[p] = run
        self.last.pop(p, None)

    def stop(self, p, reason):
        run = self.runs.pop(p, None)
        if not run:
            return
        for dev in run["config"]["outputs"]:
            cmd = self.h.lease.get(dev)
            if cmd and cmd.get("world") == run["id"]:
                self.h.finish(self.h.get(p, dev), reason)
        self.last[p] = dict(
            active=False, note=reason, updates=run["updates"], wh=round(run["consumed"], 3)
        )
        self.w.log(p, "Regelung beendet · " + reason)

    def interrupt(self, p, dev, *, lost=False):
        run = self.runs.get(p)
        if not run or dev not in ids(run["config"]):
            return
        q = run["config"]
        # Never treat a hardware fault, manual stop or configuration change as a missing sensor.
        if lost and self.h.online and dev == run["sensor"] == q["sensor"] and q["standby"]:
            run["sensor"] = q["standby"]
            run["n"] = None
            run["settled"] = 0
            run["previous"] = None
            self.w.log(p, "Freigegebener Ersatzsensor gewählt · erneute Prüfung")
            return
        self.stop(p, "Verbindung unterbrochen" if lost else "Manueller Eingriff oder Gerätestopp")

    def reserved(self, p, dev):
        return p in self.runs and dev in ids(self.runs[p]["config"])

    def guard(self, p, cmd):
        run = self.runs.get(p)
        if not run or run["id"] != cmd.get("world"):
            raise ValueError()
        self.check(p, run["config"], run=run)

    def view(self, p):
        r = self.runs.get(p)
        if not r:
            return self.last.get(p, dict(active=False, note="Keine Regelung aktiv"))
        return dict(
            active=True,
            note=r["note"],
            config=r["config"],
            updates=r["updates"],
            level=r["level"],
            value=r["sample"],
            sensor=r["sensor"],
            seconds=max(0, int(r["end"] - time.monotonic())),
            wh=round(r["consumed"], 3),
        )

    def tick(self):
        for p, r in list(self.runs.items()):
            try:
                self.step(p, r, time.monotonic())
            except Exception:
                self.stop(p, "Freigabe, Messung, Anwesenheit oder Gerät nicht mehr gültig")

    def step(self, p, r, now):
        q = r["config"]
        if now >= r["end"]:
            return self.stop(p, "Zeitfenster beendet")
        if now - r["last"] > 10:
            return self.stop(p, "Überwachung unterbrochen")
        view = self.check(p, q, run=r)
        current = view["value"]
        r["sample"] = current
        watts = sum(self.h.ready(view["devices"][dev])["values"].get("power", 0) for dev in q["outputs"])
        rate = max(watts, q["watts"]) / 3600
        if r["level"]:
            r["consumed"] += (now - r["last"]) * rate
        r["last"] = now
        if r["consumed"] + rate * 17 >= q["wh"]:
            return self.stop(p, "Energiebudget erreicht")
        if r["level"]:
            for dev in q["outputs"]:
                cmd = self.h.lease.get(dev)
                if not cmd or cmd.get("world") != r["id"]:
                    return self.stop(p, "Manueller Eingriff oder Ausfall")
                if not cmd["confirmed"] or cmd["pending"]:
                    return
        if r["n"] == view["n"] or now - r["changed"] < 7:
            return
        r["n"] = view["n"]
        if q["low"] <= current <= q["high"]:
            r["settled"] += 1
            r["note"] = (
                "Ziel gemessen" if r["settled"] >= 2 else "Im Zielbereich · weitere Messung ausstehend"
            )
            return
        r["settled"] = 0
        if r["previous"] is not None and r["level"]:
            delta = current - r["previous"]
            if q["output"] == "fan":
                delta = -delta
            if delta * r["trend"] <= 0:
                r["stalled"] = r.get("stalled", 0) + 1
                if r["stalled"] >= 3:
                    return self.stop(p, "Keine plausible Wirkung · Position und Treiber prüfen")
            else:
                r["stalled"] = 0
        new = adjust(q, r["level"], current, r["step"])
        if new == r["level"]:
            r["note"] = (
                "Grenze erreicht · Ziel derzeit nicht erreichbar"
                if new
                else "Kein Eingriff erforderlich"
            )
            if new and now - r["changed"] >= 30:
                return self.stop(p, "Ziel innerhalb der Grenzen nicht erreicht")
            return
        if r["updates"] >= q["changes"]:
            return self.stop(p, "Änderungslimit erreicht")
        direction = 1 if new > r["level"] else -1
        if q["adaptive"] and direction * r["trend"] < 0:
            r["step"] = max(1, r["step"] // 2)
            new = adjust(q, r["level"], current, r["step"])
        if not new:
            return self.stop(p, "Untergrenze der Ausgabe erreicht · AUS")
        for dev in q["outputs"]:
            device = view["devices"][dev]
            if not r["level"]:
                self.h.start(device, dict(output=q["output"], level=new, duration=q["seconds"]), False,
                             permit=r["permits"][dev])
                self.h.lease[dev].update(world=r["id"], until=r["end"])
            else:
                cmd = self.h.lease[dev]
                cmd["levels"][q["output"]] = new
                cmd.update(confirmed=False, seq=0, pending=0)
        r.update(
            level=new,
            previous=current,
            trend=direction,
            changed=now,
            updates=r["updates"] + 1,
            note="Sollwert angefordert · Wirkung offen",
        )
        self.w.log(p, f"Messung {current} {view['unit']} · {new} % angefordert")
