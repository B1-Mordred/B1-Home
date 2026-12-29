"""Routing and presentation rules, independent of both language models."""
import re

BLOCK = re.compile(r"\b(sudo|powershell|rm -[rf]|shutdown|reboot|formatiere|installiere|"
                   r"lösch(?:e)? (?:die |das |meine |alle )?(?:festplatte|datei|daten|notiz)|"
                   r"starte .*(?:server|rechner|dienst) neu|führe .*befehl)\b", re.I)
COMPLEX = re.compile(r"\b(analysier\w*|debug\w*|programmier\w*|prüfe den code|erklär\w* ausführlich|"
                     r"code.review|berechne|"
                     r"plan(?:e|en|ung)|entwirf|konzipiere|vergleiche|implementier\w*|hermes)\b|\x60{3}", re.I)
TECHNICAL = re.compile(r"\b(?:python|architektur|quellcode|php|sql|werkzeug)\b", re.I)
FACT = re.compile(r"(?:was (?:ist|sind|bedeutet|kostet|versteht man unter)|wie (?:lautet|funktioniert|teuer ist)|"
                  r"welche(?: ist)?) (?:[\w+-]+ ){0,7}[\w+-]+[.?!]?", re.I)
SEARCH_PLACE = r"(?:im (?:internet|web|netz)|online)"
SEARCH_PREFIX = re.compile(
    r"(?:such(?:e)?|recherchiere|google|websuche|kannst du (?:bitte )?(?:recherchieren|suchen))\b"
    rf"[\s,:!]*(?:(?:mal|für mich|{SEARCH_PLACE})(?=$|[\s,:])[\s,:]*)*"
    r"(?:nach(?=$|[\s,:])[\s,:]*)?", re.I)


# Check the whole request before removing a verb, applying a correction or
# deriving an automatic follow-up. Quoted titles are not instructions. Never
# remove them from the actual term inspected by the privacy filters.
_SEARCH = re.compile(r"(?i)\b(?:such(?:e|en)?|websuche|internetsuche|recherchier\w*|google|"
                     r"nachschauen|nachsehen|schau(?:e)?|sieh|recherche)\b")
_VETO = re.compile(r"(?i)\b(?:nein|nicht|nichts|nie|niemals|keinesfalls|kein(?:e[nrms]?)?|(?:not)?stopp?[et]?|halt|abbruch|abbrechen|"
                   r"(?:brich|breche)(?: [^.!?]{1,100})? ab|widerruf\w*|zurücknehmen|"
                   r"(?:nehme?|nimm)(?: [^.!?]{1,100})? zurück|vergiss (?:es|das)|lass (?:es|das)|"
                   r"ohne (?:websuche|internet|web|netz|recherche))\b")
_LOCAL = re.compile(r"(?i)\b(?:lokal(?:e[nmrs]?)?|offline|vor ort|(?:im|auf|in|aus|bei) "
                    r"(?:(?:de[mrn]|die|das|mein\w*|unser\w*) )?"
                    r"(?:(?:lokal|eigen|heimisch|privat|intern|persönlich|gespeichert)(?:e[nmrs]?)? ){0,3}"
                    r"(?:plex|mediathek|bibliothek|nas|festplatte|gedächtnis|speicher|"
                    r"heimnetz|rechner|computer|pc|dateien|laufwerk|archiv|ordner|"
                    r"notizen|inventar|kalender|mailarchiv|gerät\w*))\b")
_TITLE = re.compile(r'„[^“”\n]*[“”]|“[^”\n]*”|»[^«\n]*«|«[^»\n]*»|"[^"\n]*"')
CANCEL_SEARCH = "Keine Websuche ausgeführt. Bitte stelle einen neuen, eindeutigen Suchauftrag."
LOCAL_SEARCH = ("Keine Websuche ausgeführt. Bitte nutze die lokale Funktion für die gewünschte Quelle. "
                "Für eine öffentliche Suche nenne das Thema in einem eigenen Auftrag.")


def search_restriction(text, *, explicit=False):
    request = " ".join(_TITLE.sub(" ", text).split())
    if not explicit and not (_SEARCH.search(request) or re.search(r"(?i)\b(?:im (?:internet|web|netz)|online)\b", request)):
        return ""
    if _VETO.search(request):
        return CANCEL_SEARCH
    return LOCAL_SEARCH if _LOCAL.search(request) else ""


def search_phrase(text):
    """Strip politeness only at the command head, never inside the topic."""
    clean = re.sub(r"^bitte[, ]+", "", text.strip().rstrip(".?!"), flags=re.I)
    return re.sub(r"^(such(?:e)?|schau(?:e)?|sieh|recherchier(?:e)?|google|websuche)"
                  r"[, ]+bitte(?=$|[, ])[, ]*", r"\1 ", clean, flags=re.I).strip()


def search_fragment(phrase):
    """Do not supply an absent verb or a missing topic, even after a previous search."""
    return re.fullmatch(
        rf"(?:[.…]+ *)?(?:(?:uche|che|he|e) )?{SEARCH_PLACE} nach(?: .*)?|"
        rf"(?:such(?:e)?|recherchier(?:e)?|google|websuche)(?: mal)?(?: für mich)?"
        rf"(?: {SEARCH_PLACE})?(?: (?:mal )?(?:nach|zu))?|"
        rf"(?:schau(?:e)?|sieh)(?: doch)?(?: mal)? {SEARCH_PLACE}(?: (?:mal )?nach)?|"
        rf"(?:(?:könntest|würdest) du (?:bitte )?|kannst du bitte )(?:mal )?{SEARCH_PLACE} "
        r"(?:nachsehen|nachschauen|recherchieren|suchen|prüfen)",
        phrase.rstrip(" ,:…"), re.I)


def search_topic(value):
    topic = value.strip()
    if re.fullmatch(rf"(?:bitte|mal|nach|für mich|{SEARCH_PLACE})?[, :.…?!]*", topic, re.I):
        return ""
    return topic


def route(text, mode="auto"):
    if mode not in ("auto", "fast", "analysis", "web"):
        raise ValueError()
    if BLOCK.search(text):
        return "blocked", text
    for target, prefix in [("web", r"/web"),
                           ("fast", r"/schnell|kurz antworten"),
                           ("analysis", r"/analyse|analysiere gründlich")]:
        match = re.match(r"^(?:" + prefix + r")(?:[\s,:.!]+|$)", text, re.I)
        if match:
            return target, text[match.end():].strip()
    if mode in {"auto", "web"}:
        phrase = search_phrase(text)
        if search_fragment(phrase):
            return "web", ""
        if match := SEARCH_PREFIX.match(phrase):
            topic = search_topic(phrase[match.end():])
            if re.match(r"(?:im|in (?:meinem|unserem|dem))\s+projekt(?:wissen)?\b", topic, re.I):
                return "project", text
            return "web", topic
    if mode != "auto":
        return mode, text
    if re.fullmatch(r"(mach das|erledige das|los|prüfe das|und jetzt)[.?! ]*", text, re.I):
        return "clarify", text
    if len(text) > 1100 or COMPLEX.search(text) or (TECHNICAL.search(text) and not FACT.fullmatch(text)):
        return "analysis", text
    return "fast", text


class NoFinalAnswer(ValueError):
    """The model did not provide a usable public answer."""


class FastReply:
    """Validate a single bounded SSE choice before using its text or allowing recovery."""
    tool_markup = re.compile(r"<\s*/?\s*(?:tool_call|tool_response|function)\b", re.I)

    def __init__(self):
        self.chunks = []
        self.size = 0
        self.reason = None

    def receive(self, packet):
        if not isinstance(packet, dict) or "error" in packet:
            raise NoFinalAnswer()
        choices = packet.get("choices")
        if choices == [] and isinstance(packet.get("usage"), dict):
            return
        if self.reason or not isinstance(choices, list) or len(choices) != 1:
            raise NoFinalAnswer()
        choice = choices[0]
        if not isinstance(choice, dict) or choice.get("index", 0) != 0 or "message" in choice:
            raise NoFinalAnswer()
        self.reason = choice.get("finish_reason")
        delta = choice.get("delta")
        if (self.reason not in (None, "stop", "length") or not isinstance(delta, dict)
                or delta.get("role") not in (None, "assistant")
                or set(delta) - {"role", "content", "reasoning", "reasoning_content", "refusal", "function_call", "tool_calls"}
                or any(row.get(k) for row in (packet, choice, delta) for k in ("refusal", "function_call", "tool_calls"))):
            raise NoFinalAnswer()
        content = delta.get("content")
        if content is not None:
            if not isinstance(content, str):
                raise NoFinalAnswer()
            self.size += len(content)
            if self.size > 65536 or len(self.chunks) >= 65536:
                raise NoFinalAnswer()
            self.chunks.append(content)

    def complete(self):
        # Older local servers omit finish_reason. DONE alone is not a valid response.
        if not self.chunks and not self.reason:
            raise NoFinalAnswer()
        raw = "".join(self.chunks)
        if self.tool_markup.search(raw):
            raise NoFinalAnswer()
        answer = Visible.complete(raw)
        return "" if self.reason == "length" else answer


DIRECT_REPLY = ("Bleibe bis zum letzten Satz bei der Frage. Erwähne deine Identität, dein Modell "
                "und dessen Herkunft nur auf ausdrückliche Nachfrage.")

# Match first-person attributions only in free-form chat. Never rewrite a
# prompt, source extract, tool result or arbitrary text submitted to TTS.
_ASKED = re.compile(
    r"\b(?:liquid(?:[ -]?(?:ai|ki))?|l[fl]m\d*|übersetz\w*|zitier\w*|wörtlich|wortgetreu|"
    r"sprich mir nach|wiederhole (?:genau|den satz)|(?:wer|was) bist du|"
    r"wer hat dich|wer ist dein (?:entwickler|hersteller)|von wem (?:bist|wurdest) du|basierst du auf|"
    r"(?:worauf|auf was) basierst du|(?:dein\w*|welche\w*|was für ein\w*) "
    r"(?:(?:technische\w*|lokale\w*) )?(?:herkunft|basis|hersteller|entwickler|ki|ai|(?:sprach|ki[- ]?)?modell))\b", re.I)
_VENDOR = r"liquid(?:[ -]?(?:ai|ki))?"
_KIND = (r"(?:(?:ki|ai)[ -]?)?(?:assistent(?:in)?|(?:sprach)?modell|chatbot)"
         r"|ki|ai|künstliche[nr]? intelligenz|l[fl]m(?:[ -]?\d+(?:-\d+\.\d+b)?)?|liquid foundation model")
_ORIGIN = r"(?:entwickelt|trainiert|erstellt|gebaut|programmiert)"
_DESCRIPTION = (
    rf"(?:(?:ein(?:e[rmn]?)?|d(?:er|ie|as|em)) )?(?:große[rsnm]? |virtuelle[rsnm]? )?"
    rf"(?:von {_VENDOR} {_ORIGIN}e[rsnm]? (?:{_KIND})|"
    rf"(?:{_KIND})(?:,? (?:{_ORIGIN} )?von {_VENDOR}|,? (?:der|die|das) von {_VENDOR} {_ORIGIN} wurde))")
_SELF = re.compile(
    rf"(?:ich (?:bin (?:jarvis,? )?|basiere auf ){_DESCRIPTION}|"
    rf"ich wurde von {_VENDOR} {_ORIGIN}|ich wurde {_ORIGIN} von {_VENDOR})"
    r"(?:[.!]?|, (?:aber|doch) (.+))", re.I)
_TANGENT = re.compile(r"(?:das|dies) hat (?:aber |jedoch )?(?:gar )?nichts "
                      r"(?:mit [^.!?]{1,100}|damit) zu tun[.!]?", re.I)
_ASIDE = re.compile(rf"als {_DESCRIPTION},? (kann|habe|bin|möchte|darf|würde|empfehle|weiß) ich\b", re.I)


# Restrict attribution removal to a complete first-person claim. A product
# mentioned elsewhere in a sentence is not an assertion about JARVIS.
_BRAND = r"(?-i:[A-ZÄÖÜ][\w-]{0,35}(?: [A-ZÄÖÜ][\w-]{0,35}){0,2})"
_CREDIT = re.compile(
    rf"(?:ich bin (?:jarvis,? )?(?:ein(?:e)? )?(?:{_KIND})(?:,? (?:{_ORIGIN} )?von {_BRAND}|"
    rf",? (?:der|die|das) von {_BRAND} {_ORIGIN} wurde)|"
    rf"ich wurde (?:von {_BRAND} {_ORIGIN}|{_ORIGIN} von {_BRAND}))[.!]?", re.I)
_VERBATIM = re.compile(
    r"\b(?:wiederhol\w*|mehrmals|zweimal|doppelt|nachsprech\w*|gedicht|dialog|rollen\w*|"
    r"erzählung|geschichte|schreib\w*|herkunft|anbieter|programmiert|entwickelt|zitat\w*|übersetzung\w*)\b", re.I)


def _trim_echo(question, answer):
    """Only an exact question echo or two identical, complete factual sentences."""
    question = question.strip()
    if not question or len(question.split()) < 3 or len(answer) > 1600 or "\n" in answer:
        return answer
    if question.endswith("?") and answer.endswith(question):
        prefix = answer[:-len(question)]
        if prefix.endswith((". ", "! ")):
            answer = prefix.rstrip()
    parts = re.split(r"(?<=[.!?])\s+", answer)
    if (len(parts) == 2 and parts[0] == parts[1] and parts[0].endswith(".")
            and len(parts[0].split()) >= 3 and question.endswith("?")
            and re.search(r"\b(?:ist|sind|war|waren|liegt|liegen|hat|haben|beträgt|betragen)\b", parts[0], re.I)):
        return parts[0]
    return answer


def direct_answer(question, answer):
    """Drop unsolicited model credits, keeping the answer and intentional repetitions."""
    if _ASKED.search(question) or "```" in answer:
        return answer
    keep = _VERBATIM.search(question) or any(c in answer for c in '"„“”«»`')
    if not keep:
        answer = _trim_echo(question, answer)
    parts = re.split(r"(?<=[.!?])(\s+)", answer)
    for i in range(0, len(parts), 2):
        sentence = parts[i]
        if len(sentence) <= 320 and (credit := _SELF.fullmatch(" ".join(sentence.replace("**", "").split()))):
            # Only discard a disclaimer when it belongs to the credit. An
            # independent "Das hat nichts mit ... zu tun" can be the real answer.
            tail = credit[1]
            if tail and not _TANGENT.fullmatch(tail):
                parts[i] = tail[:1].upper() + tail[1:]
                continue
            disclaimer = not tail and i+2 < len(parts) and _TANGENT.fullmatch(parts[i+2])
            end = i + (4 if disclaimer else 2)
            for index in range(i, min(end, len(parts))):
                parts[index] = ""
        elif not keep and len(sentence) <= 320 and _CREDIT.fullmatch(" ".join(sentence.split())):
            parts[i] = ""
            if i+1 < len(parts):
                parts[i+1] = ""
        elif match := _ASIDE.match(sentence):
            parts[i] = "Ich " + match[1].lower() + sentence[match.end():]
    result = "".join(parts)
    if result == answer:
        return answer
    return result.strip() or "Dazu habe ich keine passende Antwort."


class Visible:
    """Filter nested model markup. A stray reasoning close invalidates the draft before it.

    Complete responses use one pass over the entire content. Incremental consumers
    must also discard previously buffered chunks on restart, or stop if already sent.
    """
    reasoning = ("think", "thinking", "reasoning")
    tags = reasoning + ("tool_call", "tool_response", "function")
    angles = re.compile(r"<([^<>]*)(>?)")
    controls = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

    def __init__(self):
        self.hidden = []
        self.pending = ""
        self.restart = False

    @classmethod
    def complete(cls, content):
        if not isinstance(content, str):
            raise NoFinalAnswer()
        filt = cls()
        return (filt.push(content) + filt.finish()).strip()

    @staticmethod
    def _tag(body):
        body = body.strip().lower()
        closing = body.startswith("/")
        name = re.split(r"[\s=/]", body[1:].lstrip() if closing else body, maxsplit=1)[0]
        return closing, name

    def push(self, text):
        text = self.pending + self.controls.sub("", text)
        self.pending = ""
        self.restart = False
        visible = []
        pos = 0
        for match in self.angles.finditer(text):
            if not self.hidden:
                visible.append(text[pos:match.start()])
            pos = match.end()
            body, end = match.groups()
            if not end and pos == len(text):
                if len(body) > 4096:
                    raise NoFinalAnswer("Malformed tag")
                self.pending = match[0]
                break
            closing, name = self._tag(body)
            if name not in self.tags:
                # Preserve ordinary markup and comparisons such as "2 < 3".
                if not self.hidden:
                    visible.append(match[0])
            elif not end:
                raise NoFinalAnswer()
            elif not closing:
                if not body.rstrip().endswith("/"):
                    self.hidden.append(name)
            elif self.hidden:
                # A mismatched close can never reveal an enclosing hidden block.
                if self.hidden[-1] == name:
                    self.hidden.pop()
            elif name in self.reasoning:
                # LFM3 may omit the opener even with enable_thinking=false.
                visible.clear()
                self.restart = True
            else:
                # An unframed tool payload cannot be treated as an answer.
                raise NoFinalAnswer()
        if not self.hidden:
            visible.append(text[pos:])
        return "".join(visible)

    def finish(self):
        pending, self.pending = self.pending, ""
        if self.hidden or not pending:
            return ""
        closing, name = self._tag(pending[1:])
        if any(tag.startswith(name) for tag in self.tags):
            if closing:
                raise NoFinalAnswer()
            return ""
        return pending


def conversation(prior, system, question, budget):
    keep = []
    left = budget - len((system + question).encode()) - 256
    for turn in reversed(prior):
        cost = sum(len(m["content"].encode()) + 64 for m in turn)
        if cost > left:
            break
        keep[0:0] = turn
        left -= cost
    return [{"role": "system", "content": system}, *keep, {"role": "user", "content": question}]


def spoken(text, *, complete=False):
    # Select the final section before dropping generic markup, URLs or code.
    text = Visible.complete(text)
    text = re.sub(r"(?s)\x60{3}.*?(?:\x60{3}|$)|<[^>]*>|https?://\S+", " ", text)
    clean = " ".join(re.sub(r"[\x60#*_~\[\]{}|]", "", text).split())
    return clean if complete else clean[:600].rstrip()
