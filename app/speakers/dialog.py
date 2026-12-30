"""Short-lived, speaker-scoped dialogue and local, deterministic read-only answers."""

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
import re
import secrets
import time
from weakref import WeakValueDictionary

from .. import calendar12, personal, pixels, shelf
from ..dialogue import NoFinalAnswer
from .profiles import normal
from .model import unit

WINDOW = 12
HISTORY = 180
LONG_HISTORY = 600
TRANSFER = 60
READ = {"calendar", "tasks", "files"}
TAKE = {"gespräch mitnehmen", "gespräch übergeben", "nimm das gespräch mit"}
RESUME = {"gespräch hier fortsetzen", "gespräch fortsetzen", "setze das gespräch hier fort"}
REPEAT = {"wiederhole das", "noch einmal", "nochmal", "wiederholen", "bitte wiederholen"}
BRIEF = {"warum", "wieso", "weshalb", "genauer", "kürzer", "kurz bitte", "ein beispiel",
         "wie genau", "etwas ausführlicher", "und dann", "auf deutsch", "langsamer", "schneller"}
REFINE = {
    "kürzer":"shorter","kurz bitte":"shorter","etwas kürzer":"shorter",
    "in einem satz":"shorter","noch kürzer bitte":"shorter","fasse das kurz zusammen":"shorter",
    "ein beispiel":"example","ein beispiel bitte":"example","ein konkretes beispiel":"example",
    "hast du ein beispiel":"example","zum beispiel":"example",
    "einfacher":"simpler","noch einfacher":"simpler","erklär das einfacher":"simpler",
    "mit einfachen worten":"simpler","was heißt das genau":"simpler",
}
GUIDANCE = {
    "shorter":"Gib die Kernaussage in einem Satz wieder. Erhalte notwendige Warnungen.",
    "example":"Erkläre den letzten Punkt mit einem kurzen konkreten Beispiel.",
    "simpler":"Erkläre den Kern in einfachen Worten ohne Fachsprache.",
}
BRIEF.update(REFINE)
STOP = {"stopp", "stop", "pause", "genug", "danke das reicht", "lass gut sein"}
SHIFT = re.compile(r"^(?:anderes thema|neues thema|themenwechsel)\b[\s,:.!-]*", re.I)
CORRECT = re.compile(r"^(?:bitte[,\s]+)?(?:korrektur|(?:nein[,\s]+)?ich meinte|ich meine eigentlich)\b[\s,:.!-]*", re.I)


def select(turns, text):
    """Keep recent pairs and relevant earlier mentions, always in chronological order."""
    focus = {w for w in normal(text).split() if len(w) >= 4 or w.isdecimal()}
    focus.difference_update({"bitte", "noch", "einmal", "welche", "erkläre", "über", "dazu", "hatte"})
    def weight(i):
        words = set(normal(" ".join(turns[i])).split())
        return (i >= len(turns)-2, len(words & focus), i)
    chosen, left = [], 4800
    for i in sorted(range(len(turns)), key=weight, reverse=True):
        size = len(" ".join(turns[i]).encode()) + 64
        if size <= left:
            left -= size
            chosen.append(i)
    return [turns[i] for i in sorted(chosen)]


@dataclass
class Turn:
    speaker: str
    token: str
    until: float
    intent: str
    duplex: bool = False
    evidence: tuple = ()
    report: object = None
    recent: tuple = ()


class MissingReference(NoFinalAnswer):
    """The last question has no answer that can safely be replaced."""

    hint = "Bitte stelle die vollständige Frage erneut. Die letzte Antwort fehlt."


@dataclass
class Delivery:
    """One local reply in progress. Never retain speech or an earlier pair."""
    needs_history: bool


class Turns(deque):
    # A pending turn leaves no text behind. Only delivery replaces this queue.
    pending = None
    event = None
    signal = None


class Dialogue:
    """Separate reply windows per input and scoped references per verified speaker."""

    def __init__(self):
        self.windows = {}
        self.history = {}
        self.deliveries = WeakValueDictionary()
        self.transfers = {}
        self.room_reports = {}
        self.deferred = {}
        self.places = {}
        self.bookings = {}
        self.settings = {}
        self.targets = {}
        self.references = {}

    def reset(self):
        self.windows.clear()
        self.history.clear()
        self.deliveries.clear()
        self.transfers.clear()
        self.room_reports.clear()
        self.deferred.clear()
        self.places.clear()
        self.bookings.clear()
        self.settings.clear()
        self.targets.clear()
        self.references.clear()

    def expire(self):
        now = time.monotonic()
        self.windows = {k: v for k, v in self.windows.items() if v.until > now}
        self.targets = {k:v for k,v in self.targets.items() if v.until > now}
        self.settings = {k:v for k,v in self.settings.items() if v.until > now}
        self.bookings = {k:v for k,v in self.bookings.items() if v[1] > now}
        self.references = {k:v for k,v in self.references.items() if v[0] > now}
        self.history = {k: v for k, v in self.history.items() if v[0] > now}
        self.transfers = {k:v for k,v in self.transfers.items() if v[0] > now and v[1] in self.history}
        self.room_reports = {k:v for k,v in self.room_reports.items() if v[0] > now}
        self.deferred = {k: v for k, v in self.deferred.items() if v["until"] > now}
        self.places = {k: v for k, v in self.places.items() if v[0] > now}

    @staticmethod
    def allowed(ctx):
        return (
            "context" in ctx.rights
            and ctx.hub.front.desk.policy.limit(ctx.project, "speakers", ctx.cap) >= 2
            and ctx.hub.front.desk.policy.limit(ctx.project, "memory", ctx.cap) >= 2
        )

    @staticmethod
    def advanced(ctx, permission):
        return (permission in ctx.rights and Dialogue.allowed(ctx) and
                all(ctx.hub.front.desk.policy.limit(ctx.project, k, ctx.cap) >= 3 for k in ("memory", "speakers")))

    @staticmethod
    def key(ctx):
        return (ctx.project, ctx.ident, ctx.channel)

    def forget(self, project, ident):
        key = (project, ident)
        self.transfers.pop(key, None)
        for store in (self.targets, self.settings, self.bookings, self.references, self.deliveries):
            for who in list(store):
                if who[:2] == key:
                    store.pop(who, None)
        self.room_reports = {k:v for k,v in self.room_reports.items() if v[1] != ident}
        self.history = {k:v for k,v in self.history.items() if k[:2] != key}
        self.windows = {k:v for k,v in self.windows.items() if v.speaker != ident}

    def disconnect(self, channel):
        self.windows.pop(channel, None)
        for store in (self.targets, self.settings, self.bookings, self.references, self.deliveries):
            for who in list(store):
                if who[2] == channel:
                    store.pop(who, None)
        self.room_reports = {k:v for k,v in self.room_reports.items() if k[2]!=channel}
        self.history = {k:v for k,v in self.history.items() if k[2:] != (channel,)}
        self.expire()

    def revoke_automatic(self, ctx):
        who = (ctx.project, ctx.ident)
        item = self.transfers.get(who)
        if item:
            _, _, source, _, automatic = item
            if source == ctx.source and automatic:
                del self.transfers[who]

    def handoff(self, ctx, take, *, automatic=False):
        """One short-lived pointer to ordinary chat, never tokens, tools, reports or audio."""
        self.expire()
        ctx.check()
        if (not self.advanced(ctx, "handoff") or not ctx.ident or ctx.short or ctx.overlap
                or (ctx.stream and ("link" not in ctx.stream.flags or not ctx.stream.scene.single_person()))):
            raise ValueError()
        who = (ctx.project, ctx.ident)
        key = self.key(ctx)
        now = time.monotonic()
        if take:
            if key not in self.history:
                return "Hier gibt es kein Gespräch zum Mitnehmen."
            self.transfers[who] = (now + TRANSFER, key, ctx.source, ctx.serial, automatic)
            return "Sag am anderen Eingang innerhalb einer Minute „Gespräch hier fortsetzen“."
        item = self.transfers.get(who)
        if not item or item[1] == key:
            return "Keine offene Übergabe von einem anderen Eingang."
        _, old, source, serial, automatic = item
        if (serial != ctx.serial or source not in ctx.hub.sources or ctx.person.level < 3
                or not {"handoff", "context"}.issubset(ctx.person.rights)):
            raise ValueError()
        self.transfers.pop(who)
        if automatic:
            from . import preferences
            if ("preferences" not in ctx.person.rights
                    or "automatische gesprächsübergabe" not in preferences.values(ctx, source=source)):
                return "Keine offene Übergabe von einem anderen Eingang."
        until, turns = self.history.pop(old)
        self.deliveries.pop(old, None)
        self.deliveries.pop(key, None)
        self.windows.pop(old[2], None)
        extended = self.advanced(ctx, "extended")
        moved = Turns(turns, maxlen=12 if extended else 3)
        if turns.pending is not None:
            moved.pending = object()  # Never transfer the right to commit an in-flight reply.
        self.history[key] = (min(until, now + (LONG_HISTORY if extended else HISTORY)), moved)
        ctx.edit = "resume"
        return "Gespräch übernommen. Wo möchtest du weitermachen?"

    def continue_elsewhere(self,ctx,text):
        from .profiles import normal
        if normal(text) not in {"und weiter","wo waren wir","wie geht es damit weiter","mach da weiter",
                                 "wiederhole die letzte antwort","zeig mir noch mal die zeichnung dazu"}:
            return False
        self.expire()
        row=self.transfers.get((ctx.project,ctx.ident))
        if not row or row[1]==self.key(ctx) or ctx.short or ctx.overlap:
            return False
        self.handoff(ctx,False)
        return ctx.edit=="resume"

    def scope_trace(self, ctx, trace):
        """A session can contain several independent speech histories."""
        self.expire()
        turns = self.history.get(self.key(ctx), (0, None))[1]
        event = turns.event if turns and turns.pending is None else None
        ctx.feedback_target = turns.signal if event is not None else None
        for link in ("previous", "preceding"):
            if trace.data.get(link) != event:
                trace.data.pop(link, None)

    def mark_trace(self, ctx, trace):
        previous = trace.session.get("dialogPrevious")
        turns = self.history.get(self.key(ctx), (0, None))[1]
        if (previous and previous[:2] == (trace.run, "voice") and turns and ctx.intent
                and ctx.intent.name == "dialog" and ctx.edit not in ("repeat", "resume")):
            turns.event = previous[2]
            # Ephemeral identity only. The recognizer does not receive a stored coaching ID.
            turns.signal = ctx.feedback_signal = object()

    def can_correct(self, ctx):
        self.expire()
        turns = self.history.get(self.key(ctx), (0, None))[1]
        return bool(turns) and turns.pending is None

    def begin_answer(self, ctx):
        """Keep the previous pairs, but never let a failed turn retarget a correction."""
        if not self.allowed(ctx):
            return
        self.expire()
        turns = self.history.get(self.key(ctx), (0, None))[1]
        if ctx.edit == "correct" and (not turns or turns.pending is not None):
            ctx.check()
            raise MissingReference()
        self.reserve(ctx)
        if turns:
            turns.pending = ctx.delivery

    def reserve(self, ctx):
        # Even the first answer and a repeat can still be in synthesis during a clear.
        # Never renew a reservation revoked while waiting for the model.
        if getattr(ctx, "delivery", None) is None:
            key = self.key(ctx)
            # A new topic uses no previous pair. Explicit removal still revokes its delivery.
            needs_history = getattr(ctx, "edit", "") != "new" and key in self.history
            ctx.delivery = self.deliveries[key] = Delivery(needs_history)

    def validate_delivery(self, ctx):
        delivery = getattr(ctx, "delivery", None)
        correct = getattr(ctx, "edit", "") == "correct"
        self.expire()
        if delivery is None and not correct:
            return
        key = self.key(ctx)
        previous = self.history.get(key, (0, None))[1]
        if (delivery is None or self.deliveries.get(key) is not delivery
                or (delivery.needs_history and not previous)
                or (correct and (not previous or previous.pending is not delivery))):
            ctx.check()
            raise MissingReference()

    def undo(self, ctx):
        self.expire()
        key = self.key(ctx)
        self.transfers.pop(key[:2], None)
        self.deliveries.pop(key, None)
        if key not in self.history:
            return False
        turns = self.history[key][1]
        turns.pop()
        # The removed pair owned the learning signal and any outstanding correction.
        turns.pending = turns.event = turns.signal = None
        if not turns:
            del self.history[key]
        return True

    def history_for(self, ctx, text=""):
        self.expire()
        if not self.allowed(ctx) or getattr(ctx, "edit", "") == "new":
            return []
        pairs = list(self.history.get(self.key(ctx), (0, ()))[1])
        if getattr(ctx, "edit", "") == "correct":
            if not self.can_correct(ctx):
                ctx.check()
                raise MissingReference()
            # Keep the question for an elliptical correction, omit the superseded answer.
            pairs[-1] = (pairs[-1][0], "Die vorige Antwort wurde zurückgezogen.")
        pairs = select(pairs, text) if self.advanced(ctx, "extended") else pairs[-3:]
        return [
            dict(role=role, content=value)
            for pair in pairs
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
        # Compare with up to two independently authenticated full turns as well.
        # Only the fresh proof can open a new anchor. The short-turn budget stays fixed.
        if entry.recent and float(ctx.sample @ unit(sum(entry.recent))) < (.48 if ctx.short else .37):
            raise ValueError()
        ctx.recent=entry.recent if ctx.short else (*entry.recent[-1:],ctx.sample)
        if ctx.short:
            if not entry.evidence or len(entry.evidence) >= 3:
                raise ValueError()
            ctx.evidence = (*entry.evidence, ctx.sample)
        ctx.report = entry.report
        ctx.previous = entry.intent

    def finish(self, ctx, text, answer):
        self.validate_delivery(ctx)
        kind = ctx.intent.name
        if kind == "dialog" or getattr(ctx, "delivery", None) is not None:
            self.deliveries.pop(self.key(ctx), None)
        self.windows.pop(ctx.channel, None)
        edit = getattr(ctx, "edit", "")
        if edit == "resume":
            kind = "dialog"
        if not self.allowed(ctx):
            if edit == "correct":
                raise ValueError()
            return
        if getattr(ctx,"discovery_question",False):
            kind="directory"
        elif getattr(ctx,"wled_question",False):
            kind="wled"
        elif kind not in READ | {"dialog", "info", "scene", "web"}:
            from . import routing
            # Open a follow-up only for a successful, repeatable read. Booking
            # and network consent still require a separately activated full turn.
            if (kind!="location" and not routing.readonly(ctx.intent)) or routing.scope(ctx) not in self.references:
                return
        now = time.monotonic()
        if kind == "dialog" and edit not in ("repeat", "resume"):
            # Never include file excerpts, calendar entries or command results in model messages.
            key = self.key(ctx)
            extended = self.advanced(ctx, "extended")
            previous = self.history.get(key, (0, None))[1]
            turns = Turns(previous or (), maxlen=12 if extended else 3)
            if edit == "new":
                turns.clear()
            elif edit == "correct":
                turns.pop()
            self.transfers.pop((ctx.project, ctx.ident), None)
            turns.append((text[:500], answer[:380]))
            self.history[key] = (now + (LONG_HISTORY if extended else HISTORY), turns)
            from . import preferences
            if (self.advanced(ctx,"handoff") and preferences.allowed(ctx) and
                    (not ctx.stream or "link" in ctx.stream.flags) and
                    "automatische gesprächsübergabe" in preferences.values(ctx)):
                self.handoff(ctx, True, automatic=True)
        if kind == "dialog" and edit != "new":
            from . import routing
            routing.retain(ctx)
        if ctx.source.startswith("term/"):
            return  # Room terminals require a full voice proof on every turn.
        self.open_window(ctx,kind)

    def open_window(self, ctx, kind):
        self.windows[ctx.channel] = Turn(ctx.ident, secrets.token_urlsafe(24), time.monotonic() + WINDOW, kind,
            kind=="dialog" and "duplex" in ctx.rights and ctx.cap>=3 and
            ctx.hub.front.desk.partner.enabled and ctx.hub.front.desk.policy.limit(ctx.project,"partner",ctx.cap)>=3,
            ctx.evidence or (ctx.sample,), ctx.report if kind == "web" else None,
            getattr(ctx,"recent",()) or ((ctx.sample,) if ctx.sample is not None else ()))

    def token(self, channel):
        entry = self.windows.get(channel)
        if entry and entry.until > time.monotonic():
            return entry.token
        return ""

    def playback(self, channel, seconds):
        entry = self.windows.get(channel)
        if entry and time.monotonic() < entry.until:
            entry.until = time.monotonic() + min(45, max(0, seconds)) + WINDOW


DAYS = {"heute": 0, "morgen": 1, "übermorgen": 2}


def count_query(text):
    t = normal(text).removeprefix("jarvis ").removeprefix("bitte ")
    m = re.fullmatch(r"wie viele (?:offene )?(termine|aufgaben) (?:habe ich|haben wir|sind)(?: (heute|morgen|übermorgen))?(?: noch)?(?: (heute|morgen|übermorgen|offen|übrig))?", t)
    if m:
        day = m[2] or m[3]
        if m[1]=="aufgaben":
            return "tasks", "count-" + day if day in DAYS else "count"
        period = day if day in DAYS else "heute"
        remaining = "noch" in t.split() or t.endswith(" übrig") or day not in DAYS
        return "calendar", ("count-remaining-" if remaining else "count-") + period


def query(text, previous):
    """Only supported local reads, without external fetches, prompts or tool generation."""
    simple = normal(text)
    if m:=re.fullmatch(r"und (?:die |meine )?termine (heute|morgen|übermorgen)",simple):
        return "calendar",m[1]
    if simple in {"und die aufgaben","zurück zu den aufgaben"}:
        return "tasks",""
    if simple=="zurück zum kalender":
        return "calendar","heute"
    if count := count_query(text):
        return count
    if m := re.fullmatch(r"(?:was steht (heute|morgen|übermorgen) an terminen an|"
                         r"(?:habe ich|gibt es) (heute|morgen|übermorgen) (?:noch )?termine)", simple):
        return "calendar", ("remaining-" if " noch " in simple else "") + (m[1] or m[2])
    if m := re.fullmatch(r"(?:welche (?:offenen )?aufgaben (?:habe ich|sind)|meine aufgaben für) "
                         r"(heute|morgen|übermorgen)(?: noch| fällig)?", simple):
        return "tasks", m[1]
    if simple in {"welche aufgaben habe ich noch", "was sind meine offenen aufgaben", "was steht auf meiner aufgabenliste"}:
        return "tasks", ""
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
        r"was steht (?:heute |morgen |übermorgen )?(?:in meinem kalender|im kalender|an|bei mir an)|"
        r"was steht bei mir (?:heute |morgen |übermorgen )?an|"
        r"was habe ich (?:heute |morgen |übermorgen )?vor|"
        r"(?:meine agenda|mein tagesplan)(?: für)? (?:heute|morgen|übermorgen)", simple
    ):
        return "calendar", next((d for d in ("morgen", "übermorgen") if d in simple.split()), "heute")
    if simple in {
        "wann ist mein nächster termin",
        "was ist mein nächster termin",
        "nächster termin",
        "mein nächster termin",
    }:
        return "calendar", "next"
    if simple in {"was muss ich noch erledigen", "was habe ich noch zu tun", "meine todos", "meine to dos",
                  "meine offenen todos", "meine offenen to dos", "meine erledigungen"} or re.fullmatch(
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
    return local_read(ctx.hub.front.desk, ctx.project, intent, now)


def _page(intent, rows):
    offset = int(intent.value or 0)
    if offset < 0:
        raise ValueError()
    if offset and offset >= len(rows):
        return [], "Keine weiteren Einträge in der aktuellen Auswahl."
    end = min(offset + 3, len(rows))
    hint = f" {end} von {len(rows)}. Weiter mit „Die nächsten drei“." if end < len(rows) else ""
    return rows[offset:end], hint


def local_read(desk, project, intent, now=None):
    if intent.name not in READ or desk.initiative.private(project):
        raise ValueError()
    desk.policy.require(project, intent.name, 1)
    if intent.name == "files":
        if not desk.shelf.epoch(project):
            return "Für dieses Projekt ist noch kein durchsuchbares Projektwissen eingerichtet."
        for row in desk.shelf.find(project, intent.arg, count=5):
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
    rows = personal.items(desk.db, project)
    today = datetime.fromtimestamp(now, personal.ZONE).replace(hour=0, minute=0, second=0, microsecond=0)
    period = intent.arg.removeprefix("count-")
    day = period.removeprefix("remaining-")
    if day in DAYS:
        start = today + timedelta(days=DAYS[day])
        lo, hi = int(start.timestamp()), int((start + timedelta(days=1)).timestamp())
    if intent.name == "tasks":
        tasks = [r for r in personal.ordered(rows, now) if r["kind"] == "task" and not r["done"]]
        if day in DAYS:
            tasks = [r for r in tasks if r["due"] and lo <= r["due"] < hi]
        elif day not in ("", "count"):
            raise ValueError()
        if intent.arg == "count" or intent.arg.startswith("count-"):
            amount = "Eine offene Aufgabe" if len(tasks) == 1 else f"{len(tasks)} offene Aufgaben"
            return amount + (f" für {day} fällig." if day in DAYS else ".")
        page, hint = _page(intent, tasks)
        if not page:
            return hint or "Keine offenen Aufgaben" + (f" für {day}." if day else ".")
        prefix = f"{day.capitalize()} fällig. " if day in DAYS else "Offene Aufgaben. "
        return prefix + ". ".join(safe(r["title"], 70) for r in page) + "." + hint
    if intent.arg == "next":
        lo, hi = now, int((today + timedelta(days=366)).timestamp())
    elif day not in DAYS:
        raise ValueError()
    events = calendar12.events(rows, lo, hi)
    remaining = period.startswith("remaining-")
    if remaining:
        events = [r for r in events if r["due"] >= now or r.get("allDay", False)]
    if intent.arg.startswith("count-"):
        if remaining:
            return (f"Für {day} steht noch ein Termin an." if len(events) == 1
                    else f"Für {day} stehen noch {len(events)} Termine an.")
        return f"Für {day} ein Termin." if len(events) == 1 else f"Für {day} {len(events)} Termine."
    if intent.arg == "next":
        events = [r for r in events if r["due"] >= now][:1]
    page, hint = _page(intent, events)
    if not page:
        return hint or "Kein Termin im abgefragten Zeitraum."
    result = []
    for item in page:
        date = datetime.fromtimestamp(item["due"], personal.ZONE)
        when = date.strftime("%d.%m. ") if intent.arg == "next" else ""
        if item.get("allDay"):
            when += "Ganztägig"
        elif item["due"] < lo:
            end = datetime.fromtimestamp(item["end"], personal.ZONE)
            when = f"Seit {date:%d.%m. %H Uhr %M} bis {end:%d.%m. %H Uhr %M}"
        else:
            when += date.strftime("%H Uhr %M")
            if item["end"] > hi:
                end = datetime.fromtimestamp(item["end"], personal.ZONE)
                when += f" bis {end:%d.%m. %H Uhr %M}"
        result.append(when + " " + safe(item["title"], 62))
    return "Termine. " + ". ".join(result) + "." + hint
