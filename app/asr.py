"""Local speech selection. No model is allowed to resolve a disputed confirmation."""
import json
import os
import re
import socket
import time

import numpy as np

from .cohere import SOCKET, LIMIT
from .speakers.model import speech
from .speakers.transcript import decode

STOP=re.compile(r"\b(?:stop+p?|stopp(?:e|en)|abbruch|abbrechen|halt)\b")
VETO=re.compile(r"\b(?:nein|nicht|nichts|kein\w*|niemals|widerruf\w*|abbrech\w*|zurücknehmen)\b")
QUESTION=re.compile(r"^(?:was (?:bedeutet|ist|sind)|wer (?:ist|war)|wie (?:funktioniert|entsteht)|warum) ")
SENSITIVE=re.compile(r"\b(?:ja|bestätig\w*|freig\w*|buch\w*|schalt\w*|öffne\w*|schließ\w*|meine?\w*|"
                     r"termine?\w*|timer|aufgabe\w*|kamera|licht|saug\w*|such\w*|web|online|projekt\w*|"
                     r"erinner\w*|starte|sende|lösch\w*|passwort|code|pin|\d+)\b")


def normalized(text):
    return " ".join(re.findall(r"\w+",text.casefold()))


def exchange(name,raw=b"",timeout=9):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(timeout)
        client.connect(str(SOCKET))
        client.sendall(name.encode()+b"\n"+raw)
        client.shutdown(socket.SHUT_WR)
        with client.makefile("rb") as f:
            return json.loads(f.read(4097))


class Local:
    def __init__(self):
        self.mode=os.getenv("B1_ASR","whisper")
        self.counts=dict(nano=0,second=0,whisper=0,conflict=0)
        self.available=[]
        self.last=0

    def status(self):
        if self.mode in ("auto","nano") and time.monotonic()-self.last>5:
            self.last=time.monotonic()
            try:
                models=exchange("status",timeout=.1)
                self.available=[k for k in ("nano","2b") if k in models]
            except (OSError,ValueError,TypeError):
                self.available=[]
        return dict(mode=self.mode,available=self.available,counts=dict(self.counts))

    def read(self,name,raw):
        if name not in self.available:
            return None
        try:
            text=exchange(name,raw)["text"]
            if not isinstance(text,str) or len(text)>500 or not text.isprintable():
                return ""
            self.counts["nano" if name=="nano" else "second"]+=1
            return text.strip()
        except (OSError,KeyError,ValueError,TypeError):
            return None

    def transcribe(self,stt,raw,samples,*,verify=False):
        def whisper():
            self.counts["whisper"]+=1
            return decode(stt,samples)

        if self.mode not in ("nano","auto") or len(raw)>LIMIT:
            return whisper()
        self.status()
        try:
            speech(raw,public_only=True,follow=True)
        except ValueError:
            return whisper()
        first=self.read("nano",raw)
        if first is None:
            return whisper()
        a=normalized(first)
        # Simple spoken questions have no write grammar. Use a second decoder for
        # short, noisy or potentially operative input. Keep Whisper's veto for commands.
        simple=bool(QUESTION.match(a) and not SENSITIVE.search(a) and not VETO.search(a) and not STOP.search(a))
        # Approximate the noise floor from quiet frames, never from identity features.
        frames=samples[:len(samples)//320*320].reshape(-1,320)
        low,peak=np.percentile(np.sqrt(np.mean(frames**2,axis=1)),(10,95))
        clear=simple and len(a.split())>=5 and len(raw)>=64000 and peak>=low*4
        if clear and not verify:
            return dict(text=first,uncertain=False)
        second=self.read("2b",raw) if not clear and self.mode=="auto" else None
        if not first and not second:
            return self.conflict()
        backup=whisper()
        words=[a,normalized(backup["text"])]
        if second is not None:
            words.append(normalized(second))
        if len(set(words))!=1 or not a or backup.get("uncertain"):
            if any(STOP.search(x) for x in words):
                return dict(text="Stopp",uncertain=True)
            return self.conflict()
        return dict(text=first,uncertain=False)

    def conflict(self):
        self.counts["conflict"]+=1
        return dict(text="",uncertain=True,conflict=True)
