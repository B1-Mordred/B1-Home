"""Local voice and writing preferences. Never consulted by authentication or authorization."""
import json
import re
import secrets
import unicodedata

DEFAULT_WAKE = "Hey Jarvis"
DEFAULT_VOICE = "de_DE-thorsten-medium"
DEFAULT_CUES = ("Ja?", "Bitte?", "Ich höre.", "Ich bin ganz Ohr.")
HEADER = "X-B1-Sound"
SAMPLE = "Guten Abend. Ich bin bereit. Womit fangen wir heute an?"
TONES = {"natural": "Sprich natürlich, zugewandt und ungekünstelt. Variiere Satzlängen.",
         "direct": "Antworte ruhig, direkt und präzise.",
         "dry": "Antworte gelassen, pointiert und mit feinem Understatement."}
LENGTHS = {"brief": "Antworte möglichst in einem Satz.", "normal": "Komme zügig zum Punkt.",
           "explain": "Erkläre die wichtigsten Schritte in verständlicher Reihenfolge."}
SERIOUS = re.compile(
    r"(?i)\b(?:notfall\w*|notruf|hilfe|feuer\w*|brand\w*|rauch\w*|gas\w*|gefahr\w*|"
    r"stopp?\w*|warn\w*|alarm\w*|unfall\w*|panik\w*|angst\w*|tod|todes\w*|sterb\w*|"
    r"trauer\w*|krank\w*|schmerz\w*|ärzt\w*|arzt\w*|gesund\w*|medizin\w*|medikament\w*|"
    r"depress\w*|suizid\w*|verletzt\w*|sicher\w*|passwort\w*|berechtigung\w*|freigab\w*|"
    r"bestätig\w*|anmelde\w*|fehler\w*|problem\w*|defekt\w*|ausfall\w*|rechtlich\w*|"
    r"vertrag\w*|finanz\w*|geld\w*|schulden\w*|überweis\w*|ernst\w*|sachlich)\b")


# Store the user's prose locally, compile only known wishes to fixed behaviour.
# Nothing from the free-text field becomes a user question or a privileged instruction.
TRAITS = (
    (r"\b(?:duz\w*|per du|ansprache du)\b", "Du-Ansprache", "Sprich den Nutzer direkt mit du und dein an."),
    (r"\b(?:siez\w*|per sie|formell\w*)\b", "Sie-Ansprache", "Durchgehend höfliche Anrede mit Sie und Ihr. Schreiben Sie „Ich empfehle Ihnen“ und „Sie können“."),
    (r"\b(?:gelassen\w*|ruhig\w*|entspannt\w*)\b", "Ruhiger Ton", "Vermeide Ausrufezeichen und Übertreibungen."),
    (r"\b(?:neugierig\w*|wissbegierig\w*|interessiert\w*)\b", "Gezielte Rückfragen",
     "Nur bei Unklarheit eine gezielte Rückfrage stellen."),
    (r"\b(?:aufmerksam\w*|einfühlsam\w*|empathisch\w*)\b", "Aufmerksam zuhören",
     "Greife bei Rückfragen das letzte konkrete Detail auf."),
    (r"\b(?:freundlich\w*|herzlich\w*|respektvoll\w*|warm\w*)\b", "Freundlicher Ton",
     "Formuliere zugewandt und ohne Belehrung."),
    (r"\b(?:geduldig\w*|verständlich\w*|einfach\w*)\b", "Einfache Erklärungen",
     "Erkläre Fachwörter mit einem alltagsnahen Beispiel."),
    (r"\b(?:präzis\w*|direkt\w*|knapp\w*|kurz\w*|sachlich\w*)\b", "Ergebnis zuerst",
     "Beginne mit dem Ergebnis und lasse Vorreden weg."),
    (r"\b(?:trocken\w*|schlagfertig\w*|ironisch\w*|sarkastisch\w*|humorvoll\w*)\b", "Trockener Humor nach Regler",
     "Wenn Humor erlaubt ist, bevorzuge eine kurze Untertreibung."),
    (r"\b(?:ohne|kein\w*|nie|nicht) (?:humor|witze?|sarkasmus|iron\w*|sarkastisch\w*)\b",
     "Humor aus", "Bleibe beim Sachverhalt."),
)


def traits(soul):
    chosen = [(label, hint) for pattern,label,hint in TRAITS if re.search(pattern, soul, re.I)]
    if TRAITS[0][1:] in chosen and TRAITS[1][1:] in chosen:
        chosen.remove(TRAITS[0][1:])
    if TRAITS[-1][1:] in chosen and TRAITS[-2][1:] in chosen:
        chosen.remove(TRAITS[-2][1:])
    return chosen


def summary(data):
    row = data["profiles"][data["active"]]
    return " · ".join(label for label, _ in traits(row["soul"])) or "Nur Ton und Antwortlänge"


def normalized(text):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold()))


EXPRESSION = {
    "humor": {"light":"", "dry":"Bei Humor bleib trocken und knapp.", "gentle":"Nutze nur freundlichen Wortwitz ohne Spott."},
    "initiative": {"normal":"", "quiet":"Lass ungebetene Vorschläge weg.", "suggest":"Biete bei Bedarf einen nächsten Schritt an."},
    "curiosity": {"normal":"", "low":"Frage nur zur notwendigen Klärung nach.", "high":"Frage bei offenem Ziel nach dem wichtigsten Detail."},
    "directness": {"normal":"", "direct":"Beginne mit dem Ergebnis.", "tactful":"Formuliere taktvoll und respektvoll."},
    "pause": {"normal":0,"short":-30,"long":45},
    "room": {"normal":0,"night":20,"adaptive":25},
}
STYLE_DEFAULTS={key:next(iter(values)) for key,values in EXPRESSION.items()}


def defaults():
    base = dict(name="Natürlich", soul="Aufmerksam, gelassen und neugierig. Duze mich.",
                tone="natural", length="normal", wit=15, voice=DEFAULT_VOICE, speaker=0,
                speed=100, variation=55, volume=95, cues=list(DEFAULT_CUES), **STYLE_DEFAULTS)
    return dict(wake=DEFAULT_WAKE, active=0, profiles=[
        base, dict(base, name="Sachlich", cues=["Ja?", "Bereit."], tone="direct", soul="Ruhig und präzise.", wit=0,
                   length="brief", variation=30),
        dict(base, name="Trocken", tone="dry", cues=["Ja?", "Ganz Ohr.", "Was gibt’s?", "Ich lausche."], wit=25, speed=103,
             soul="Aufmerksam und schlagfertig. Bleibe freundlich und respektvoll.") ])


def choose_cue(settings, previous=""):
    """Keep the wake phrase out of the speaker, including after a change of wake word."""
    trigger = " " + normalized(settings["wake"]) + " "
    choices = [s for s in settings["profiles"][settings["active"]]["cues"]
               if trigger not in " " + normalized(s) + " "]
    if len(choices) > 1 and previous in choices:
        choices.remove(previous)
    return secrets.choice(choices) if choices else ""


def validate_sound(data):
    if (not isinstance(data, dict) or set(data) - {"pause_ms"} != {"wake", "voice", "speaker", "speed", "variation", "volume"}
            or type(data.get("pause_ms", 0)) is not int or not 0 <= data.get("pause_ms", 0) <= 240):
        raise ValueError()
    wake = data["wake"]
    if (not isinstance(wake, str) or not 1 <= len(wake) <= 80 or not wake.isprintable()
            or wake.strip() != wake or not 1 <= len(normalized(wake).split()) <= 10):
        raise ValueError()
    if not re.fullmatch(r"de_[A-Z]{2}-[a-zA-Z0-9_-]{1,72}", data["voice"]):
        raise ValueError()
    for name, low, high in (("speed", 80, 120), ("volume", 35, 100),
                            ("variation", 0, 100), ("speaker", 0, 4095)):
        if type(data[name]) is not int or not low <= data[name] <= high:
            raise ValueError()
    return data


def sound(settings, index=None):
    row = settings["profiles"][settings["active"] if index is None else index]
    return validate_sound(dict(wake=settings["wake"],
        **{k: row[k] for k in ("voice", "speaker", "speed", "volume", "variation")}))


def delivery(settings, question, answer, *, habits=()):
    """Derive a single Piper setting for this turn. Never alter saved preferences."""
    data = sound(settings)
    if normalized(question) in ("langsamer", "schneller"):
        pace = -14 if normalized(question) == "langsamer" else 10
        variation = 0
    elif SERIOUS.search(question + " " + answer):
        pace, variation = -8, -24
    elif len(answer) >= 190 or len(re.findall(r"\d+", answer)) >= 3:
        pace, variation = -6, -8
    elif answer.endswith("?"):
        pace, variation = -3, 10
    elif len(answer) < 70:
        pace, variation = 4, 6
    else:
        pace, variation = 0, 0
    data["pause_ms"] = (190 if SERIOUS.search(question+" "+answer) or len(answer) >= 190 else
                        130 if answer.endswith("?") else 90)
    if normalized(question) not in ("langsamer", "schneller") and not SERIOUS.search(question+" "+answer):
        if "langsamere sprache" in habits:
            pace -= 9
        elif "schnellere sprache" in habits:
            pace += 7
        if re.search(r"\b\d+(?:[,.]\d+)?\s*(?:mm|cm|kg|mAh|Volt|Euro|EUR|Uhr)\b",answer,re.I):
            pace = min(pace, -4)
            data["pause_ms"] = max(155, data["pause_ms"])
        if "deutliche pausen" in habits:
            data["pause_ms"] = min(240,data["pause_ms"]+60)
    profile=settings["profiles"][settings["active"]]
    if not SERIOUS.search(question+" "+answer):
        data["pause_ms"]=min(240,max(0,data["pause_ms"]+EXPRESSION["pause"][profile.get("pause","normal")]))
    data["speed"] = min(120, max(80, data["speed"] + pace))
    data["variation"] = min(100, max(0, data["variation"] + variation))
    return validate_sound(data)


def room_headers(settings,headers,noise,hour=None):
    """Only reduce existing playback volume. Ambient level never affects access."""
    from datetime import datetime
    from .personal import ZONE
    mode=settings["profiles"][settings["active"]].get("room","normal")
    if mode=="normal":
        return headers
    if hour is None:
        hour=datetime.now(ZONE).hour
    reduction=EXPRESSION["room"][mode] if hour<7 or hour>=22 else 0
    if mode=="adaptive" and noise<120:
        reduction=max(12,reduction)
    data=validate_sound(json.loads(headers[HEADER])) if HEADER in headers else sound(settings)
    data["volume"]=max(35,data["volume"]-reduction)
    return {**headers,HEADER:json.dumps(validate_sound(data))}


def validate(data):
    if not isinstance(data, dict) or set(data) != {"profiles", "active", "wake"}:
        raise ValueError()
    rows = data["profiles"]
    if (not isinstance(rows, list) or not 1 <= len(rows) <= 8 or type(data["active"]) is not int
            or not 0 <= data["active"] < len(rows)):
        raise ValueError()
    names = set()
    for i, row in enumerate(rows):
        if isinstance(row, dict) and "cues" not in row:
            # Profiles saved before spoken acknowledgements keep their voice and style.
            row["cues"] = list(DEFAULT_CUES)
        if isinstance(row,dict):
            for key,default in STYLE_DEFAULTS.items():
                if row.setdefault(key,default) not in EXPRESSION[key]:
                    raise ValueError()
        if not isinstance(row, dict) or row.keys() != defaults()["profiles"][0].keys():
            raise ValueError()
        if not isinstance(row["cues"], list) or len(row["cues"]) > 16:
            raise ValueError()
        seen = set()
        for cue in row["cues"]:
            if (not isinstance(cue, str) or not 1 <= len(cue) <= 48 or not cue[0].isalpha()
                    or any(not c.isalpha() and c not in " .,!?'’…-" for c in cue)):
                raise ValueError()
            key = normalized(cue)
            if cue.strip() != cue or len(key.split()) > 5 or key in seen:
                raise ValueError()
            seen.add(key)
        if (not re.fullmatch(r"[\w äöüÄÖÜß.-]{1,32}", row["name"]) or not row["name"].strip()
                or row["name"].strip().casefold() in names or row["tone"] not in TONES
                or row["length"] not in LENGTHS or type(row["wit"]) is not int
                or not 0 <= row["wit"] <= 25
                or not re.fullmatch(r"[\w .,!?'’äöüÄÖÜß-]{0,240}", row["soul"])):
            raise ValueError()
        names.add(row["name"].strip().casefold())
        sound(data, i)
    return data


class Character:
    def __init__(self, front):
        self.front = front
        front.db.execute("CREATE TABLE IF NOT EXISTS character(slot INTEGER PRIMARY KEY, prefs TEXT NOT NULL)")
        saved = front.db.execute("SELECT prefs FROM character WHERE slot=1").fetchone()
        self.use(validate(json.loads(saved[0])) if saved else defaults())

    def use(self, data):
        # A browser draft may outlive this process. Never reuse a revision on restart.
        self.revision = secrets.token_hex(16)
        self.data = data
        self.credit = 0
        self.previous_preview = ""
        if hasattr(self.front, "speakers"):
            self.front.speakers.cues.reset()
        config = sound(data)
        if config == sound(defaults()):
            self.front.voice_headers.pop(HEADER, None)
        else:
            self.front.voice_headers[HEADER] = json.dumps(config, ensure_ascii=True, separators=(",", ":"))

    def save(self, data):
        validate(data)
        self.front.db.execute("INSERT OR REPLACE INTO character VALUES(1,?)", (json.dumps(data),))
        self.use(data)

    def introduction(self):
        profile = self.data["profiles"][self.data["active"]]
        if TRAITS[1][1:] in traits(profile["soul"]):
            return "Sie sind JARVIS. Antworten Sie in ein bis drei kurzen Sätzen auf Deutsch in der höflichen Sie-Form."
        return "Du bist JARVIS. Antworte auf Deutsch in ein bis drei kurzen Sätzen."

    def style(self, text, history=(), *, expressive=False, sober=False, dry=False, address_rule=""):
        """Only for free-form local chat, never for a tool, review, web result or fixed response."""
        profile = self.data["profiles"][self.data["active"]]
        history = tuple(history)
        rules = traits(profile["soul"])
        address = [address_rule] if address_rule else [v for k,v in rules if k.endswith("-Ansprache")]
        if sober or SERIOUS.search(text) or any(SERIOUS.search(s) for s in history):
            return " ".join(["Antworte einfühlsam und sachlich, ohne Humor, Ironie oder Sarkasmus.",*address])
        situation = ""
        if expressive:
            if re.search(r"(?i)\b(?:frustriert|ärgerlich|kaputt|ausgefallen|streit|traurig|sorgen|gescheitert|das nervt)\b",text):
                return " ".join(["Nimm die Schwierigkeit ernst. Biete einen konkreten nächsten Schritt an. Kein Sarkasmus.",*address])
            if re.search(r"(?i)\b(?:unsicher|stimmt das|bist du sicher|enttäuscht|genervt|verwirrt|"
                         r"noch einmal|verstehe ich nicht|klappt nicht|funktioniert nicht)\b", text):
                return " ".join(["Antworte geduldig und präzise. Nenne Unsicherheiten und den nächsten Schritt. Kein Sarkasmus.", *address])
            if re.search(r"(?i)\b(?:danke|vielen dank|dankeschön)\b", text) and len(text.split()) <= 5:
                return " ".join(["Reagiere herzlich in wenigen Worten, ohne neue Frage oder Wiederholung.", *address])
            if re.search(r"(?i)\b(?:korrektur|ich meinte|missverstanden|falsch verstanden|sachlich)\b", text):
                return " ".join(["Gehe direkt auf die Korrektur ein. Antworte ruhig, ohne Humor oder Sarkasmus.", *address])
            if history and len(normalized(text).split()) < 6:
                situation = "Antworte direkt auf die Rückfrage. Wiederhole die Einleitung nicht."
            elif re.search(r"(?i)\b(?:idee|fantasie|witzig|lustig|kreativ\w*|spaß|scherz)\b", text):
                situation = "Sprich locker und spielerisch. Verwende ein kurzes anschauliches Beispiel."
            else:
                situation = "Kurze Sätze ohne Aufzählungszeichen."
        wit = 0 if TRAITS[-1][1:] in rules else profile["wit"]
        self.credit += wit
        joke = wit > 0 and self.credit >= 100
        if joke:
            self.credit -= 100
        hint = ("Wenn es passt, ist ein einziger trockener, leicht sarkastischer Nebensatz erlaubt. "
                "Richte ihn ausschließlich auf die Situation, nie auf eine Person. "
                "Bei ernsten Themen, Unsicherheit, Risiken oder Fehlern immer sachlich bleiben."
                if joke else "Verzichte diesmal auf Ironie und Sarkasmus.")
        if joke and profile["humor"]=="gentle":
            hint="Höchstens ein freundliches Wortspiel zur Situation, ohne Ironie oder Sarkasmus."
        elif joke:
            hint+=" "+EXPRESSION["humor"][profile["humor"]]
        if expressive and dry and joke and profile["humor"]!="gentle":
            hint += " Bevorzuge eine knappe Untertreibung zur Situation."
        return " ".join(filter(None, (TONES[profile["tone"]], LENGTHS[profile["length"]], situation,
                         *(EXPRESSION[k][profile[k]] for k in ("initiative","directness","curiosity")),
                         *(rule for label,rule in rules if not label.endswith("-Ansprache")), hint,
                         "Keine Kommentare zum eigenen Stil.", *address)))


async def settings(front, request, sid):
    import wave
    from aiohttp import ClientError, web
    from .common import fail
    from . import pixels
    from .web import VOICE

    session = front.sessions.get(sid)
    denied = "Nur in der lokalen Besitzeroberfläche verfügbar."

    def allowed():
        # A conversation reset can reuse the cookie with a different session.
        return (session is not None and front.sessions.get(sid) is session and not front.remote
                and not session["private"] and front.session_valid(session))

    if sid == "device" or session is None or front.remote or session["private"]:
        return fail(403, denied)
    try:
        data = await request.json()
        if not allowed():
            return fail(403, denied)
        action = data["action"]
        character = front.character
        if action == "get":
            try:
                voices = (await front.speakers.worker("voices", b""))["voices"]
            except (OSError, ClientError, TimeoutError, ValueError, KeyError):
                voices = []
            if not allowed():
                return fail(403, denied)
            return web.json_response(dict(settings=character.data, revision=character.revision,
                                          defaults=defaults(), voices=voices, traits=summary(character.data)))
        if action not in ("save", "preview", "previewCue"):
            raise ValueError()
        selected = validate(data["settings"])
        if pixels.SECRET.search(selected["wake"]) or any(
                pixels.SECRET.search(s) for p in selected["profiles"] for s in [p["soul"], *p["cues"]]):
            raise ValueError()
        config = sound(selected)

        def unavailable():
            if not allowed() or front.desk and front.desk.policy.stopped:
                return fail(403, denied)
            return fail(503, "Lokale Sprachausgabe nicht bereit. Bitte später erneut versuchen.")

        if config["voice"] != DEFAULT_VOICE or config["speaker"]:
            try:
                voices = (await front.speakers.worker("voices", b""))["voices"]
                available = any(v["id"] == config["voice"] and config["speaker"] < v["count"] for v in voices)
            except (OSError, ClientError, TimeoutError, ValueError, KeyError, TypeError):
                if action == "save":
                    raise
                return unavailable()
            if not available:
                raise ValueError()
        if not allowed():
            return fail(403, denied)
        if action in ("preview", "previewCue"):
            if front.desk and front.desk.policy.stopped:
                raise ValueError()
            phrase = SAMPLE
            if action == "previewCue":
                phrase = choose_cue(selected, character.previous_preview)
                if not phrase:
                    return fail(400, "Keine Bestätigung ohne Aktivierungstext verfügbar.")
                character.previous_preview = phrase
            headers = {**front.voice_headers, HEADER: json.dumps(config, ensure_ascii=True)}
            from .cameras.speech import pcm
            try:
                async with front.http.post(VOICE + "/tts", data=phrase.encode(), headers=headers,
                                           allow_redirects=False, timeout=30) as reply:
                    if reply.status != 200:
                        return unavailable()
                    audio = await reply.read()
                pcm(audio, 20)
            except (OSError, ClientError, TimeoutError, ValueError, EOFError, wave.Error):
                return unavailable()
            if not allowed() or front.desk and front.desk.policy.stopped:
                return fail(403, denied)
            front.speakers.sound.output(len(audio) / 44100)
            return web.Response(body=audio, content_type="audio/wav")
        # Voice validation above may yield. Keep the final comparison and write synchronous.
        if data.get("revision") != character.revision:
            return fail(409, "Profilstand veraltet. Bitte Stimme & Persönlichkeit erneut öffnen.",
                        reason="character_changed")
        changed = selected["wake"] != character.data["wake"]
        character.save(selected)
        if changed:
            front.speakers.dialog.reset()
            front.speakers.sound.output(.2)
        return web.json_response(dict(ok=True, revision=character.revision, traits=summary(selected)))
    except (ValueError, KeyError, TypeError, OSError, ClientError, TimeoutError):
        return fail(400, "Profil, Bestätigungen, Aktivierungstext und lokal verfügbare Stimme prüfen.")
