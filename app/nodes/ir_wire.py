"""One-shot raw IR exchanges through the enrolled node's authenticated MQTT topics."""
import asyncio
import secrets
import time

from . import catalog as c


def waveform(raw):
    if not isinstance(raw, list) or not 7 <= len(raw) <= 301 or not len(raw) % 2:
        raise ValueError("IR-Länge")
    for i, t in enumerate(raw):
        c.integer(t, -55000, -80) if i % 2 else c.integer(t, 80, 12000)
    if sum(map(abs, raw)) > 300000 or sum(raw[::2]) > 120000:
        raise ValueError("IR-Dauer")
    return raw


def carrier(n):
    if type(n) is not int or n not in (36, 38, 40, 56):
        raise ValueError("IR-Träger")
    return n


class Exchanges:
    """Never queue or retry a toggle. Captures expire even if the caller disappears."""

    def __init__(self):
        self.pending = {}
        self.last = {}

    def reset(self, dev=None):
        if dev is None:
            self.pending.clear()
            self.last.clear()
        else:
            self.pending.pop(dev, None)
            self.last.pop(dev, None)

    def expire(self, dev, key):
        if self.pending.get(dev, {}).get("key") == key:
            self.pending.pop(dev)

    def request(self, gate, dev, op, args):
        now = time.monotonic()
        if not gate.online or gate.devices[dev]["spec"]["parts"] != ["ir"]:
            raise ValueError()
        ticket = self.pending.get(dev)
        if ticket and ticket["until"] < now:
            self.pending.pop(dev)
            ticket = None
        if op == "irResult":
            if not ticket or ticket["key"] != c.token(args["key"]):
                raise ValueError()
            if "result" not in ticket:
                return dict(wait=True)
            return self.pending.pop(dev)["result"]
        if op not in ("irLearn", "irSend") or ticket or now - self.last.get(dev, -1) < 0.6:
            raise ValueError()
        stamp, sample, used = gate.rows[dev]
        if (used or not 0 <= now - stamp <= 3 or not sample["guard"]
                or sample["version"] != args["version"]):
            raise ValueError()
        learn = op == "irLearn"
        seq = secrets.randbelow(4294967295) + 1
        cmd = dict(seq=seq, n=sample["n"], version=sample["version"], learn=learn)
        if not learn:
            cmd.update(khz=carrier(args["khz"]), raw=waveform(args["raw"]))
        key = secrets.token_hex(16)
        gate.rows[dev] = stamp, sample, True
        self.last[dev] = now
        duration = 14 if learn else 3
        self.pending[dev] = dict(seq=seq, n=sample["n"], key=key, learn=learn, until=now + duration)
        asyncio.get_running_loop().call_later(duration, self.expire, dev, key)
        try:
            gate.send(dev, cmd)
        except Exception:
            self.pending.pop(dev, None)
            raise
        return dict(key=key)

    def receive(self, dev, data):
        ticket = self.pending.get(dev)
        if not ticket or "result" in ticket or time.monotonic() > ticket["until"]:
            return
        c.fields(data, ("n", "seq", "raw") if ticket["learn"] else ("n", "seq"))
        if any(c.integer(data[k], 1, 4294967295) != ticket[k] for k in ("seq", "n")):
            return
        ticket["result"] = dict(raw=waveform(data["raw"])) if ticket["learn"] else dict(accepted=True)
