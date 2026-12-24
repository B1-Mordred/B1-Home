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


class Visible:
    tags = ("think", "thinking", "reasoning", "tool_call", "tool_response", "function")
    def __init__(self):
        self.hidden = []
        self.pending = ""

    def push(self, text):
        self.pending += text
        visible = []
        while self.pending:
            before, start, tail = self.pending.partition("<")
            if not self.hidden:
                visible.append(before)
            if not start:
                self.pending = ""
                break
            tag, end, rest = tail.partition(">")
            if not end:
                self.pending = "<" + tail
                if len(tail) > 4096:
                    raise ValueError("Malformed tag")
                break
            name = re.split(r"[\s=]", tag.lower().strip())[0]
            if name in self.tags:
                self.hidden.append(name)
            elif name.startswith("/") and name[1:] in self.tags:
                if self.hidden and self.hidden[-1] == name[1:]:
                    self.hidden.pop()
            elif not self.hidden:
                visible.append("<" + tag + ">")
            self.pending = rest
        return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", "".join(visible))

    def finish(self):
        if self.hidden or any(("<" + t).startswith(self.pending.lower()) for t in self.tags):
            return ""
        return self.pending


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
    text = re.sub(r"(?s)\x60{3}.*?(?:\x60{3}|$)|<[^>]*>|https?://\S+", " ", text)
    return " ".join(re.sub(r"[\x60#*_~\[\]{}|]", "", text).split())[:600]
