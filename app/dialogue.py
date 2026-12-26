"""Routing and presentation rules, independent of both language models."""
import re

BLOCK = re.compile(r"\b(sudo|powershell|rm -[rf]|shutdown|reboot|formatiere|installiere|"
                   r"lösch(?:e)? (?:die |das |meine |alle )?(?:festplatte|datei|daten|notiz)|"
                   r"starte .*(?:server|rechner|dienst) neu|führe .*befehl)\b", re.I)
COMPLEX = re.compile(r"\b(analysier\w*|debug\w*|programmier\w*|prüfe den code|erklär\w* ausführlich|"
                     r"code.review|python|architektur|quellcode|php|sql|werkzeug|berechne|"
                     r"plan(?:e|en|ung)|entwirf|konzipiere|vergleiche|implementier\w*|hermes)\b|\x60{3}", re.I)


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
        match = re.match(r"^(?:(?:bitte )?(?:such(?:e)?|recherchiere|google|such mal|suche mal|"
                         r"suche im internet|suche im web|suche online|websuche)\b|"
                         r"kannst du (?:bitte )?(?:recherchieren|suchen))"
                         r"[\s,:.!]*(?:(?:mal|im internet|online|im web|nach|für mich)\s+)*", text, re.I)
        if match:
            return "web", text[match.end():].strip()
    if mode != "auto":
        return mode, text
    if re.fullmatch(r"(mach das|erledige das|los|prüfe das|und jetzt)[.?! ]*", text, re.I):
        return "clarify", text
    return ("analysis" if COMPLEX.search(text) or len(text) > 1100 else "fast"), text


class NoFinalAnswer(ValueError):
    """The model did not provide a usable public answer."""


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


def direct_answer(question, answer):
    """Drop unsolicited model credits, keeping the answer and intentional repetitions."""
    if "liquid" not in answer.casefold() or _ASKED.search(question) or "```" in answer:
        return answer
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


def spoken(text):
    # Select the final section before dropping generic markup, URLs or code.
    text = Visible.complete(text)
    text = re.sub(r"(?s)\x60{3}.*?(?:\x60{3}|$)|<[^>]*>|https?://\S+", " ", text)
    return " ".join(re.sub(r"[\x60#*_~\[\]{}|]", "", text).split())[:600].rstrip()
