"""Conservative stable-release extraction from the existing isolated report service."""
from datetime import date
import re
from urllib.parse import urlsplit
from .. import research, shelf
from ..speakers import comparisons, websearch

VERSION=re.compile(r"(?i)(?<![\w.+-])v?(\d{1,4}(?:\.\d{1,4}){1,3})(?!\w|[.+-]\w)")
CHANNEL=re.compile(r"(?i)\b(?:stable|stabil(?:e[nrsm]?)?|stabilen|final(?:e[nrsm]?)?)\b")
REJECT=re.compile(r"(?i)\b(?:nightly|snapshot|daily|dev|unstable|instabil\w*|experiment\w*|preview|beta\d*|alpha\d*|rc\d*|"
                  r"pre[ -]?release|kandidat\w*|candidate|geplant|erwartet|demnächst|bald|älter\w*|archiv\w*|"
                  r"vorab\w*|nicht|kein\w*|no|not|soon|older|upcoming|will be|wenn|falls)\b")
LINUX=re.compile(r"(?i)\b(?:linux|appimage|flatpak)\b")


def numeric(value):
    parts=tuple(map(int,value.lstrip("vV").split(".")))
    return parts+(0,)*(4-len(parts))


def plausible(row, subject, linux):
    try:
        host=urlsplit(research.target(row["url"])).hostname.removeprefix("www.")
        body=research.visible(row["excerpt"],360)
        title=research.visible(row["title"],125)
        sample=title+" "+body
        if not host or len(host)>64 or not title or any(rx.search(sample) for rx in (
                research.SUSPICIOUS,research.SENSITIVE,shelf.SENSITIVE,websearch.CONTROL,websearch.PUBLIC_SECRET)):
            return
        if comparisons.dated(dict(excerpt=body),date.today()) in {"unplausibel","mehrdeutig"}:
            return
        clean=comparisons.STAMP.sub("",body)
        candidate=None
        for sentence in re.split(r"(?<=[.!?])\s+|[\r\n]",clean):
            if (not re.search(r"(?i)(?<!\w)"+re.escape(subject)+r"(?!\w)",sentence)
                    or not CHANNEL.search(sentence) or REJECT.search(sentence)
                    or linux and not LINUX.search(sentence)):
                continue
            versions=VERSION.findall(sentence)
            if len(versions)>1:
                return
            if not versions:
                continue
            n=numeric(versions[0])
            if not any(n) or 1900<=n[0]<=2200 and 1<=n[1]<=12 and 1<=n[2]<=31:
                continue
            if (len(versions[0].split("."))==3 and 1<=n[0]<=31 and 1<=n[1]<=12 and 1900<=n[2]<=2200):
                continue
            if candidate and candidate[0]!=n:
                return
            candidate=n,host,versions[0]
        return candidate
    except (*research.WEB_ERRORS, AttributeError):
        return


def consensus(rows,q):
    hits={}
    for row in rows[:8]:
        candidate=plausible(row,q["subject"],q["linux"])
        if candidate:
            version,host,value=candidate
            hits.setdefault(version,{})[host]=value
    if len(hits)!=1:
        return None
    hosts=next(iter(hits.values()))
    # Distinct websites are corroboration, not a claim of independent authorship.
    if len(hosts)<2:
        return None
    return next(iter(hosts.values())), sorted(hosts)[:3]
