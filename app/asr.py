"""Local speech selection. No model is allowed to resolve a disputed confirmation."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import re
import socket
import time

import numpy as np

from .cohere import SOCKET, LIMIT
from .speakers import experiment
from .speakers.model import speech
from .speakers.transcript import decode

STOP=re.compile(r"\b(?:(?:not)?stop+|stopp(?:e|en)|abbruch|abbrechen|halt)\b")
VETO=re.compile(r"\b(?:nein|nicht|nichts|kein\w*|niemals|widerruf\w*|abbrech\w*|zurücknehmen)\b")
QUESTION=re.compile(r"^(?:was (?:bedeutet|ist|sind)|wer (?:ist|war)|wie (?:funktioniert|entsteht)|warum) ")
SENSITIVE=re.compile(r"\b(?:ja|bestätig\w*|freig\w*|buch\w*|schalt\w*|öffne\w*|schließ\w*|meine?\w*|"
                     r"termine?\w*|timer|aufgabe\w*|kamera|licht|saug\w*|such\w*|web|online|projekt\w*|"
                     r"erinner\w*|starte|sende|lösch\w*|passwort|code|pin|\d+)\b")


NUMBER_WORD=re.compile(r"\b(?:null|eins|zwei|drei|vier|fünf|sechs|sieben|acht|neun|elf|zwölf|"
                       r"\w*(?:zehn|zig|ßig|hundert|tausend))\b")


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


class Trace:
    """The ordinary optimizer gets timings and agreement only. Extra data requires a verified turn."""
    def __init__(self, detailed=False):
        self.details={} if detailed else None
        self.rows={}

    def run(self,name,fn,*args):
        start=time.monotonic()
        extra={}
        result=fn(*args,diagnostics=extra) if self.details is not None and name=="whisper" else fn(*args)
        if result is not None:
            self.rows[name]=(result,min(60000,round(1000*(time.monotonic()-start))))
            if self.details is not None:
                self.details[name]=dict(text=result["text"] if name=="whisper" else result,
                                        ms=self.rows[name][1], **extra)
        return result

    def attach(self, result):
        if self.details is not None:
            engine=result.get("engine") or ("nano" if "nano" in self.rows else "whisper")
            result["diagnostic"]=dict(engine=engine,decoders=self.details)
        return result

    def summary(self,revision):
        if len(self.rows)<2 or "whisper" not in self.rows:
            return None
        critical=False
        models={}
        groups={}
        for name,(result,ms) in self.rows.items():
            text=normalized(result["text"] if name=="whisper" else result)
            if STOP.search(text) or VETO.search(text) or SENSITIVE.search(text) or NUMBER_WORD.search(text):
                critical=True
            # Transient equivalence classes. No text or text digest leaves this comparison.
            usable=bool(text) and not (name=="whisper" and result.get("uncertain"))
            group=groups.setdefault(text,len(groups)+1) if usable else 0
            models[name]=dict(group=group,ms=ms)
        return dict(revision=revision,critical=critical,models=models)


def fingerprint(folder):
    digest=hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(folder).as_posix().encode()+b"\0")
            with path.open("rb") as f:
                digest.update(hashlib.file_digest(f,"sha256").digest())
    return digest.hexdigest()


class Local:
    def __init__(self,folder=None):
        self.mode=os.getenv("B1_ASR","whisper")
        self.counts=dict(nano=0,second=0,whisper=0,conflict=0)
        self.available=[]
        self.last=0
        self.whisper=fingerprint(folder) if folder is not None else ""
        self.versions={}

    def revision(self):
        # Keep the scoring protocol and all participating model files in one identity.
        data=["asr-peer-1",self.mode,self.whisper,self.versions]
        return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()

    def status(self):
        if self.mode in ("auto","nano") and time.monotonic()-self.last>5:
            self.last=time.monotonic()
            try:
                models=exchange("status",timeout=.1)
                self.available=[k for k in ("nano","2b") if k in models and (k=="nano" or self.mode=="auto")]
                self.versions={k:models[k] for k in self.available if isinstance(models,dict)
                               and isinstance(models[k],str) and re.fullmatch("[0-9a-f]{64}",models[k])}
            except (OSError,ValueError,TypeError):
                self.versions={}
                self.available=[]
        return dict(mode=self.mode,available=self.available,counts=dict(self.counts))

    def read(self,name,raw):
        if name not in self.available:
            return None
        try:
            response=exchange(name,raw)
            if not isinstance(response,dict):
                return None
            if name in self.versions and response.get("revision")!=self.versions[name]:
                self.last=0
                return None
            text=response["text"]
            if not isinstance(text,str) or len(text)>500 or not text.isprintable():
                return ""
            self.counts["nano" if name=="nano" else "second"]+=1
            return text.strip()
        except (OSError,KeyError,ValueError,TypeError):
            return None

    def trial(self,stt,raw,samples,index):
        """One clip, serial CPU measurements. Never return the recognized words."""
        if not 0<=index<len(experiment.CASES):
            raise ValueError()
        expected=experiment.CASES[index]
        self.status()
        result={}
        for name in experiment.MODELS:
            start=time.monotonic()
            if name=="whisper":
                row=decode(stt,samples)
                ok=not row.get("uncertain") and experiment.same(row["text"],expected)
            else:
                if self.mode not in ("nano","auto") or (name=="2b" and self.mode!="auto"):
                    continue
                text=self.read(name,raw)
                if text is None:
                    continue
                ok=experiment.same(text,expected)
            result[name]=dict(ok=ok,ms=round(1000*(time.monotonic()-start)))
        return result

    def compare(self,stt,raw,samples,choice,expected,*,detailed=False):
        """Measure the existing verified path once, with no background audio queue."""
        self.status()
        version=self.revision()
        trusted=bool(self.whisper and set(self.available)==set(self.versions))
        trace=Trace(detailed)
        if choice and trusted and expected==version:
            result=self.tuned(stt,raw,samples,choice,trace=trace)
        else:
            result=self.transcribe(stt,raw,samples,verify=True,trace=trace)
            if choice:
                result=dict(result,fallback=True)
        if trusted and version==self.revision():
            result["comparison"]=trace.summary(version)
        return trace.attach(result)

    def tuned(self,stt,raw,samples,choice,*,trace=None):
        """Verified audio only. Whisper has a veto even when a faster model wins."""
        trace=trace or Trace()
        if choice not in experiment.MODELS:
            raise ValueError()
        if self.mode not in ("nano","auto") or len(raw)>LIMIT:
            return dict(self.transcribe(stt,raw,samples,verify=True,trace=trace),engine="whisper",
                        fallback=choice!="whisper")
        try:
            speech(raw,public_only=True,follow=True)
        except ValueError:
            return dict(self.transcribe(stt,raw,samples,verify=True,trace=trace),engine="whisper",
                        fallback=choice!="whisper")
        self.status()
        if choice=="2b" and (self.mode!="auto" or "2b" not in self.available):
            return dict(self.transcribe(stt,raw,samples,verify=True,trace=trace),engine="whisper",fallback=True)
        other="2b" if choice=="2b" else "nano"
        # One bounded socket reader overlaps the existing CPU decoder. No speculative tools.
        with ThreadPoolExecutor(max_workers=1) as pool:
            candidate=pool.submit(trace.run,other,self.read,other,raw)
            self.counts["whisper"]+=1
            base=trace.run("whisper",decode,stt,samples)
            peer=candidate.result()
        if peer is None:
            # A missing elected decoder must not bypass a veto by a remaining one.
            remaining="nano" if other=="2b" else "2b"
            alternate=trace.run(remaining,self.read,remaining,raw) if self.mode=="auto" else None
            if alternate is None:
                return dict(base,engine="whisper",fallback=True)
            if (not normalized(alternate) or base.get("uncertain") or
                    normalized(alternate)!=normalized(base["text"])):
                stopped=any(STOP.search(normalized(t)) for t in (alternate,base["text"]))
                safe=dict(text="Stopp",uncertain=True) if stopped else self.conflict()
                return dict(safe,engine="whisper",fallback=True)
            return dict(base,engine="whisper",fallback=True)
        texts={"whisper":base["text"],other:peer}
        words=[normalized(t) for t in texts.values()]
        a=words[0]
        # Preserve the additional check for short, noisy or operational phrases in auto mode.
        if self.mode=="auto":
            frames=samples[:len(samples)//320*320].reshape(-1,320)
            low,peak=np.percentile(np.sqrt(np.mean(frames**2,axis=1)),(10,95))
            clear=(QUESTION.match(a) and not SENSITIVE.search(a) and not VETO.search(a)
                   and not STOP.search(a) and len(a.split())>=5 and len(raw)>=64000 and peak>=low*4)
            if not clear or len(set(words))>1 or base.get("uncertain"):
                name="nano" if other=="2b" else "2b"
                third=trace.run(name,self.read,name,raw)
                if third is not None:
                    words.append(normalized(third))
        if not a or base.get("uncertain") or len(set(words))!=1:
            if any(STOP.search(x) for x in words):
                return dict(text="Stopp",uncertain=True,engine=choice)
            return dict(self.conflict(),engine=choice)
        return dict(text=texts[choice],uncertain=False,engine=choice)

    def transcribe(self,stt,raw,samples,*,verify=False,trace=None):
        trace=trace or Trace()
        def whisper():
            self.counts["whisper"]+=1
            return trace.run("whisper",decode,stt,samples)

        if self.mode not in ("nano","auto") or len(raw)>LIMIT:
            return whisper()
        self.status()
        try:
            speech(raw,public_only=True,follow=True)
        except ValueError:
            return whisper()
        first=trace.run("nano",self.read,"nano",raw)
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
        second=trace.run("2b",self.read,"2b",raw) if not clear and self.mode=="auto" else None
        if not first and not second:
            return self.conflict()
        backup=whisper()
        words=[a,normalized(backup["text"])]
        if (clear and verify and self.mode=="auto" and "2b" in self.available
                and (len(set(words))>1 or backup.get("uncertain"))):
            second=trace.run("2b",self.read,"2b",raw)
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
