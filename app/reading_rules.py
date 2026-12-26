"""Finite declarative read skills. This module has no tool, model, DB or network dependencies."""
import re

READS={"calendar":"Termine heute","tomorrow":"Termine morgen","tasks":"Offene Aufgaben",
       "shopping":"Einkaufsliste","plan":"Stückliste","forecast":"Inventarprognose"}
BLOCK=re.compile(r"\b(?:und|oder|nein|nicht|kein\w*|ohne|stopp|abbruch|ende|privat|timer|buch\w*|"
                 r"bestell\w*|reservier\w*|lösch\w*|schalt\w*|bestätig\w*|ignorier\w*|passwort|"
                 r"jarvis|freig\w*|speicher\w*|vergiss|sende\w*|such\w*|web|internet|öffne|starte|"
                 r"licht|quelle\w*|kamera|alarm|notfall|stimme|schreib\w*|merke|recherchier\w*)\b")
DENY=("nein","stopp","nicht","buchung abbrechen","ich bestätige die buchung",
      "ja","suche im web","öffne die tür","reserviere drei schrauben","timer fünf minuten")


def build(phrase,target):
    if (not isinstance(phrase,str) or not re.fullmatch(r"[a-zäöü ]{7,64}",phrase)
            or not 3<=len(phrase.split())<=9 or " ".join(phrase.split())!=phrase
            or phrase.startswith("bitte ") or BLOCK.search(phrase) or target not in READS):
        raise ValueError()
    return dict(target=target,forms=[phrase,"bitte "+phrase,phrase+" bitte"])


def match(spec,s):
    return spec["target"] if s in spec["forms"] else None


def trial(payload):
    if not isinstance(payload,dict) or set(payload)!={"phrase","target"}:
        raise ValueError()
    skill=build(**payload)
    forms=skill["forms"]
    negative=[*DENY,*(f+" und lösche" for f in forms),*("nicht "+f for f in forms),
              *(" ".join(f.split()[:-1]) for f in forms[:2])]
    passed=sum(match(skill,v)==skill["target"] for v in forms)+sum(match(skill,v) is None for v in negative)
    return dict(spec=skill,passed=passed,total=len(negative)+len(forms))
