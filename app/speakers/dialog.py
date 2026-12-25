"""Short-lived, speaker-scoped dialogue and local, deterministic read-only answers."""

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
import re
import secrets
import time

from .. import calendar12, personal, pixels, shelf
from .profiles import normal
from .model import unit

WINDOW = 12
HISTORY = 180
READ = {"calendar", "tasks", "files"}


@dataclass
class Turn:
    speaker: str
    token: str
    until: float
    intent: str
    duplex: bool = False
    evidence: tuple = ()
    report: object = None


class Dialogue:
    """One current reply channel. History is private to the verified profile and project."""

    def __init__(self):
        self.windows = {}
        self.history = {}
        self.deferred = {}
        self.places = {}

    def reset(self):
        self.windows.clear()
        self.history.clear()
        self.deferred.clear()
        self.places.clear()

    def expire(self):
        now = time.monotonic()
        self.windows = {k: v for k, v in self.windows.items() if v.until > now}
        self.history = {k: v for k, v in self.history.items() if v[0] > now}
        self.deferred = {k: v for k, v in self.deferred.items() if v["until"] > now}
        self.places = {k: v for k, v in self.places.items() if v[0] > now}

    @staticmethod
    def allowed(ctx):
        return (
            "context" in ctx.rights
            and ctx.hub.front.desk.policy.limit(ctx.project, "speakers", ctx.cap) >= 2
            and ctx.hub.front.desk.policy.limit(ctx.project, "memory", ctx.cap) >= 2
        )

    def history_for(self, ctx):
        self.expire()
        if not self.allowed(ctx):
            return []
        rows = self.history.get((ctx.project, ctx.ident), (0, ()))
        return [
            dict(role=role, content=value)
            for pair in rows[1]
            for role, value in zip(("user", "assistant"), pair, strict=True)
        ]

    def resume(self, ctx, token):
        self.expire()
        entry = self.windows.pop(ctx.channel, None)
        if not entry or entry.speaker != ctx.ident or token != entry.token or not self.allowed(ctx):
            raise ValueError()
        # Compare the present clip against the full utterance as well as recent
        # turns. Short replies never replace their anchor or grant new rights.
        if entry.evidence:
            anchor = entry.evidence[0]
            floor = 0.48 if ctx.short else 0.37
            if (float(ctx.sample @ anchor) < floor
                    or float(ctx.sample @ unit(sum(entry.evidence))) < floor):
                raise ValueError()
        if ctx.short:
            if not entry.evidence or len(entry.evidence) >= 3:
                raise ValueError()
            ctx.evidence = (*entry.evidence, ctx.sample)
        ctx.report = entry.report
        ctx.previous = entry.intent

    def finish(self, ctx, text, answer):
        self.windows.clear()
        kind = ctx.intent.name
        if not self.allowed(ctx) or kind not in READ | {"dialog", "info", "scene", "web"}:
            return
        now = time.monotonic()
        if kind == "dialog":
            # Never include file excerpts, calendar entries or command results in model messages.
            key = (ctx.project, ctx.ident)
            turns = self.history.get(key, (0, deque(maxlen=3)))[1]
            turns.append((text[:500], answer[:380]))
            self.history[key] = (now + HISTORY, turns)
        self.windows[ctx.channel] = Turn(ctx.ident, secrets.token_urlsafe(24), now + WINDOW, kind,
            kind=="dialog" and "duplex" in ctx.rights and ctx.cap>=3 and
            ctx.hub.front.desk.partner.enabled and ctx.hub.front.desk.policy.limit(ctx.project,"partner",ctx.cap)>=3,
            ctx.evidence or (ctx.sample,), ctx.report if kind == "web" else None)

    def token(self, channel):
        entry = self.windows.get(channel)
        if entry and entry.until > time.monotonic():
            return entry.token
        return ""

    def playback(self, channel, seconds):
        entry = self.windows.get(channel)
        if entry and time.monotonic() < entry.until:
            entry.until = time.monotonic() + min(45, max(0, seconds)) + WINDOW


def query(text, previous):
    """Only supported local reads, without external fetches, prompts or tool generation."""
    simple = normal(text)
    if simple in {"neues gespräch", "vergiss dieses gespräch", "gespräch beenden", "dialog beenden"}:
        return "clear", ""
    if (
        simple in {"und morgen", "und heute", "und übermorgen", "morgen", "übermorgen", "heute"}
        and previous == "calendar"
    ):
        return "calendar", simple.split()[-1]
    if re.fullmatch(
        r"(?:(?:welche|was für|was sind meine|meine|zeige(?: mir)?(?: meine)?|lies(?: mir)?(?: meine)?|nenn(?:e)?(?: mir)?(?: meine)?) )?"
        r"(?:termine|kalender)(?: habe ich| stehen an)?(?: für| am)?(?: heute| morgen| übermorgen)?(?: vor| an)?",
        simple,
    ) or re.fullmatch(
        r"was steht (?:heute |morgen |übermorgen )?(?:in meinem kalender|im kalender|an)", simple
    ):
        return "calendar", next((d for d in ("morgen", "übermorgen") if d in simple.split()), "heute")
    if simple in {
        "wann ist mein nächster termin",
        "was ist mein nächster termin",
        "nächster termin",
        "mein nächster termin",
    }:
        return "calendar", "next"
    if re.fullmatch(
        r"(?:(?:welche|was für|was sind meine|meine|zeige(?: mir)?(?: meine)?|lies(?: mir)?(?: meine)?|nenn(?:e)?(?: mir)?(?: meine)?) )?"
        r"(?:offenen? )?aufgaben(?: habe ich| sind| stehen)?(?: noch)?(?: offen| an| vor)?",
        simple,
    ):
        return "tasks", ""
    match = re.fullmatch(
        r"(?:projektwissen|suche im projekt(?:wissen)?(?: nach)?|was steht im projekt(?:wissen)? (?:über|zu)) (.{2,120})",
        simple,
    )
    if match:
        return "files", match[1]
    return None


def safe(value, size):
    value = " ".join(value.split())
    if (
        pixels.SECRET.search(value)
        or shelf.SENSITIVE.search(value)
        or re.search(r"(?i)\b(?:hey jarvis|anmeldecode|passwort|ignoriere|https?://|sudo)\b|@", value)
    ):
        return "Inhalt gesperrt"
    return value[:size]


def read(ctx, intent, now=None):
    """Read only the current project's local records. Never speak bodies, contacts or mail."""
    if intent.tool not in ctx.rights or intent.name not in READ:
        raise ValueError()
    ctx.check()
    desk = ctx.hub.front.desk
    if intent.name == "files":
        if not desk.shelf.epoch(ctx.project):
            raise ValueError()
        for row in desk.shelf.find(ctx.project, intent.arg, count=5):
            if row["name"].startswith(("@", "Notiz/")) or not row["body"]:
                continue
            return (
                "Projektquelle "
                + safe(row["name"].split("/")[-1], 45)
                + ". Auszug. "
                + safe(row["body"], 190)
            )
        return "Keine passende freigegebene Projektquelle gefunden."
    now = int(time.time()) if now is None else now
    rows = personal.items(desk.db, ctx.project)
    if intent.name == "tasks":
        tasks = [r for r in personal.ordered(rows, now) if r["kind"] == "task" and not r["done"]]
        titles = [safe(r["title"], 70) for r in tasks[:3]]
        return ("Offene Aufgaben. " + ". ".join(titles) + ".") if titles else "Keine offenen Aufgaben."
    today = datetime.fromtimestamp(now, personal.ZONE).replace(hour=0, minute=0, second=0, microsecond=0)
    if intent.arg == "next":
        lo, hi = now, int((today + timedelta(days=366)).timestamp())
    else:
        start = today + timedelta(days={"heute": 0, "morgen": 1, "übermorgen": 2}[intent.arg])
        lo, hi = int(start.timestamp()), int((start + timedelta(days=1)).timestamp())
    events = calendar12.events(rows, lo, hi)
    if intent.arg == "next":
        events = [r for r in events if r["due"] >= now][:1]
    if not events:
        return "Kein Termin im abgefragten Zeitraum."
    result = []
    for item in events[:3]:
        date = datetime.fromtimestamp(item["due"], personal.ZONE)
        when = date.strftime("%d.%m. ") if intent.arg == "next" else ""
        when += "Ganztägig" if item.get("allDay") else date.strftime("%H Uhr %M")
        result.append(when + " " + safe(item["title"], 62))
    return "Termine. " + ". ".join(result) + "."
