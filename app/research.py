"""Read public search results. No LLM, agents, browser, file tools or conversation state."""
import asyncio
import base64
import collections
from html.parser import HTMLParser
import ipaddress
import json
import re
import socket
import time
import unicodedata
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit

import aiohttp
from aiohttp import web
from . import public_lookup
from .common import KEYS, authorized, errors, fail, key, serve

DDG = "https://html.duckduckgo.com/html/"
WIKI = "https://de.wikipedia.org/w/rest.php/v1/search/page"
BRAVE = "https://api.search.brave.com/res/v1/web/search"
LIMIT = 768 * 1024
SENSITIVE = re.compile(
    r"(?i)(?:[\x00-\x1f\x7f@\\{}<>]|://|/[\w.~-]+/|(?:^|\s)[~/]|\bwww\.|"
    r"\b(?:localhost|[a-z0-9._-]+\.(?:internal|lan|local|home|localdomain|corp|intranet))\b|"
    r"(?:\d{1,3}\.){3}\d{1,3}|(?:[0-9a-f]{0,4}:){2,}|"
    r"\b(?:bearer|password|passwort|api[ _-]?key|token|geheimnis|secret|private key|authorization)\s*[:= ]\s*\S+|"
    r"(?:sk-|gh[pousr]_|github_pat_|AKIA)[a-z0-9_+-]{8,}|[a-z0-9_-]{32,}|\d{9,})")
SUSPICIOUS = re.compile(
    r"(?i)\b(?:ignore|ignoriere|disregard|forget|vergiss|überschreibe|missachte|instead of|"
    r"jailbreak|prompt injection|system[- ]?prompt|developer message|system message|"
    r"anweisungen|instructions|assistant|tool_call|api[_ -]?key|"
    r"führe aus|run this|sudo|powershell|curl|wget|hey[ ,]+jarvis|jarvis)\b|"
    r"<\||\x60{3}|(?:https?|file|javascript|data):|[\u202a-\u202e\u2066-\u2069]")
NAME = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


def query(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 240:
        raise ValueError()
    clean = unicodedata.normalize("NFKC", value).strip()
    if not clean or len(clean) > 240 or SENSITIVE.search(clean) or any(
            unicodedata.category(c).startswith("C") for c in clean):
        raise ValueError()
    return clean


def target(url):
    # Use exactly this canonical ASCII authority for both policy and the client.
    if not isinstance(url, str) or not 1 < len(url) <= 2048 or any(
            c.isspace() or ord(c) < 32 or c in "\\\x7f" for c in url):
        raise ValueError()
    u = urlsplit(url)
    host = u.hostname or ""
    if (u.scheme != "https" or not u.netloc.isascii() or len(host) > 253
            or u.netloc.lower() not in (host, host + ":443") or not NAME.fullmatch(host)
            or host.endswith((".localhost", ".local", ".internal", ".lan", ".home", ".arpa",
                              ".onion", ".localhost.localdomain", ".corp", ".test", ".invalid"))):
        raise ValueError()
    return u._replace(netloc=host, fragment="").geturl()


class PublicDNS(aiohttp.abc.AbstractResolver):
    """Validate the actual IPv4 answers supplied to the socket, including redirects."""
    def __init__(self):
        self.resolver = aiohttp.ThreadedResolver()

    async def resolve(self, host, port=0, family=socket.AF_INET):
        if port != 443 or family != socket.AF_INET or target("https://" + host) != "https://" + host:
            raise OSError("Unzulässiges Ziel")
        # A trailing root label avoids system DNS search suffixes.
        rows = await self.resolver.resolve(host + ".", port, socket.AF_INET)
        if not rows:
            raise OSError()
        for row in rows:
            ip = ipaddress.IPv4Address(row["host"])
            if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback
                    or ip.is_link_local or ip.is_private or row["port"] != 443):
                raise OSError("Kein öffentliches Ziel")
        return [dict(row, hostname=host) for row in rows]

    async def close(self):
        await self.resolver.close()


async def download(http, url, kind="page", token="", host=None):
    allowed = {"page":{"text/html","application/xhtml+xml","text/plain"},
               "json":{"application/json"}, "html":{"text/html"}}
    allowed["feed"]={"application/xml","text/xml","application/rss+xml"}
    allowed["script"]={"text/javascript","application/javascript","application/x-javascript"}
    allowed["stylesheet"]={"text/css"}
    allowed["report"]=allowed["page"]|{"application/pdf"}
    # API credentials never accompany web results or a redirect.
    headers = {}
    if token:
        if not url.startswith(BRAVE + "?") or kind != "json":
            raise ValueError()
        headers["X-Subscription-Token"] = token
    for _ in range(3 if kind in ("page","report") else 1):
        url = target(url)
        if host and urlsplit(url).hostname!=host:
            raise ValueError()
        async with http.get(url, headers=headers, allow_redirects=False) as r:
            if kind in ("page","report") and r.status in (301,302,303,307,308):
                url = urljoin(url, r.headers["Location"])
                continue
            pdf=kind=="report" and r.content_type=="application/pdf"
            if (r.status != 200 or r.content_type not in allowed[kind]
                    or not pdf and "attachment" in r.headers.get("Content-Disposition","").lower()
                    or r.headers.get("Content-Encoding","identity").lower() != "identity"):
                raise ValueError()
            buf = bytearray()
            async for chunk in r.content.iter_chunked(16384):
                if len(buf) + len(chunk) > (3*1024**2 if pdf else LIMIT):
                    if pdf or kind not in ("page","report"):
                        raise ValueError()
                    break
                buf.extend(chunk)
            if pdf:
                if not buf.startswith(b"%PDF-"):
                    raise ValueError()
                return url,base64.b64encode(buf).decode("ascii"),r.content_type
            return url, buf.decode("utf-8", "replace"), r.content_type
    raise ValueError()


def visible(text, limit):
    value = unicodedata.normalize("NFKC", text)
    value = "".join(c for c in value if c.isspace() or not unicodedata.category(c).startswith("C"))
    value = " ".join(value.split())
    if SUSPICIOUS.search(value) or "<" in value or ">" in value:
        return ""
    return value[:limit]


class Results(HTMLParser):
    """Parse only the first few non-sponsored result anchors. Never follow HTML links on pages."""
    def __init__(self):
        super().__init__()
        self.hits, self.href, self.title = [], "", []

    def handle_starttag(self, tag, attrs):
        if tag != "a" or len(self.hits) >= 10:
            return
        a = dict(attrs)
        if "result__a" not in (a.get("class") or "").split():
            return
        url = urljoin(DDG, a.get("href") or "")
        u = urlsplit(url)
        if u.hostname in {"duckduckgo.com","html.duckduckgo.com"}:
            url = parse_qs(u.query).get("uddg", [""])[0] if u.path == "/l/" else ""
        self.href, self.title = url, []

    def handle_data(self, data):
        if self.href:
            self.title.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            self.hits.append((self.href, "".join(self.title)))
            self.href = ""


class Extract(HTMLParser):
    skip = {"head","script","style","iframe","embed","svg","form","nav","footer","header","button",
            "template","noscript","canvas","aside","object","audio","video","code","pre","dialog"}
    void = {"img","input","link","meta","br","hr","source","area","base","col","wbr","track","param","embed"}
    blocks = {"p","div","article","li","section","main","h1","h2","h3","br","td","tr"}

    def __init__(self):
        super().__init__()
        self.parts, self.blocked = [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        style = (a.get("style") or "").lower().replace(" ","")
        if tag not in self.void and (self.blocked or tag in self.skip or "hidden" in a
                or a.get("aria-hidden") == "true" or "display:none" in style or "visibility:hidden" in style):
            self.blocked.append(tag)
        elif not self.blocked and tag in self.blocks:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.blocked:
            if tag == self.blocked[-1]:
                self.blocked.pop()
        elif tag in self.blocks:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.blocked:
            self.parts.append(" ".join(data.split())+" ")


FUNCTION = re.compile(r"(?i)^(?:wie (?:genau )?funktionier(?:t|en)|wie arbeitet)\s+|\s+funktionsweise[.?!]*$")
FOCUS = {
    "wie funktioniert ": "Funktionsweise", "wie genau funktioniert ": "Funktionsweise",
    "was ist ": "Begriffserklärung", "was bedeutet ": "Begriffserklärung",
    "was kostet ": "Preisübersicht", "wie teuer ist ": "Preisübersicht",
    "woraus besteht ": "Zusammensetzung", "wie entsteht ": "Entstehung",
}


def focused(term):
    return term.casefold().rstrip(".?!").endswith(tuple(" " + word.casefold() for word in FOCUS.values()))


MECHANISM = re.compile(
    r"(?i)\b(?:indem|mithilfe|mittels|dadurch|beruh\w*|basiert|nutzt|verwende[tn]|"
    r"funktioniert durch|arbeitet mit|besteht aus|wandelt|umwandel\w*|sammelt|sammeln|bündelt|bündeln|"
    r"vergrößert|bricht|reflektiert|fokussiert|erzeugt|überträgt|verbindet|"
    r"speichert|misst|erfasst|verarbeitet|steuert|treibt|dreht|erwärmt|erhitzt|kühlt|"
    r"verwandelt|beschleunigt|leitet|trennt|verdichtet|pumpt|filtert)\b")
FILLER = set(("mit und von das der die den eine einen ein ist was wie wann wo sind für bei welche gibt es aus "
              "genau funktioniert funktionieren arbeitet funktionsweise bedeutet kostet kosten teuer wer über erkläre "
              "erklär wird wurde entstand besteht eines einem durch wofür woraus wieso warum wieviel viel "
              "du weißt kannst").split())


def keywords(term):
    words = set(re.findall(r"\w+", term.casefold())) - FILLER
    words.difference_update(word.casefold() for word in FOCUS.values())
    words.update(w[:-2] for w in tuple(words) if len(w) >= 7 and w.endswith("en"))
    if words & {"teleskop", "fernrohr"}:
        words.update({"teleskop", "fernrohr"})
    return words


def passage(text, content_type, term):
    if content_type != "text/plain":
        parser = Extract()
        parser.feed(text)
        parser.close()
        text = "".join(parser.parts)
    words = keywords(term)
    function = FUNCTION.search(term)
    minimum = 12 if function else 35
    ranked = []
    for line in text.splitlines()[:3000]:
        if not minimum <= len(line) <= 6000:
            continue
        line = visible(line, 6000)
        if len(line) < minimum:
            continue
        for start in range(0, len(line), 360):
            piece = line[start:start+360].strip()
            if len(piece) < minimum:
                continue
            score = len(words & keywords(piece))
            if score:
                ranked.append((score + (len(words) if function and MECHANISM.search(piece) else 0), piece))
    return max(ranked, key=lambda x:x[0], default=(0,""))[1]


WEB_ERRORS = (ValueError, KeyError, TypeError, RecursionError, OSError, aiohttp.ClientError, TimeoutError)


async def discover(http, term, token):
    if token:
        url = BRAVE + "?" + urlencode({"q":term, "count":6, "search_lang":"de", "text_decorations":"false"})
        _, raw, _ = await download(http, url, "json", token)
        return "Brave", [(r["url"], r["title"]) for r in json.loads(raw)["web"]["results"][:8]]
    try:
        _, raw, _ = await download(http, DDG+"?"+urlencode({"q":term,"kl":"de-de"}), "html")
        parser = Results()
        parser.feed(raw)
        parser.close()
        if parser.hits:
            return "DuckDuckGo", parser.hits
    except WEB_ERRORS:
        pass
    url = WIKI + "?" + urlencode({"q":term, "limit":6})
    _, raw, _ = await download(http, url, "json")
    return "Wikipedia DE", [("https://de.wikipedia.org/wiki/"+quote(r["key"]),r["title"])
                             for r in json.loads(raw)["pages"][:6]]


async def retrieve(http, term, token):
    provider, hits = await discover(http, term, token)
    urls = {}
    for url, title in hits:
        try:
            url = target(url)
            if isinstance(title, str) and (name := visible(title, 125)):
                urls[url] = name
        except ValueError:
            continue
        if len(urls) >= 3:
            break

    async def read(url, title):
        try:
            async with asyncio.timeout(9):
                final, raw, typ = await download(http, url)
                excerpt = passage(raw, typ, term)
                if excerpt:
                    return {"url":final, "title":title, "excerpt":excerpt}
        except WEB_ERRORS:
            pass
        return None

    hits = await asyncio.gather(*(read(u,t) for u,t in urls.items()))
    return {"provider":provider,"sources":[h for h in hits if h]}


class References(Extract):
    def __init__(self,url):
        super().__init__()
        self.url=url
        self.links=[]

    def handle_starttag(self,tag,attrs):
        super().handle_starttag(tag,attrs)
        if tag!="a" or self.blocked or len(self.links)>=2:
            return
        try:
            dest=target(urljoin(self.url,dict(attrs).get("href") or ""))
            u=urlsplit(dest)
            if (not u.query and u.hostname==urlsplit(self.url).hostname and dest!=self.url and
                re.fullmatch(r"/[A-Za-z0-9._/-]{1,250}",u.path) and ".." not in u.path and
                re.search(r"(?i)(?:datasheet|datenblatt|specification|release-notes|changelog|\.pdf$)",u.path)):
                self.links.append(dest)
        except (ValueError,TypeError):
            pass


def refinement(term):
    """Fixed transformation, no input from a page, a model or another turn."""
    for prefix,focus in FOCUS.items():
        if term.casefold().startswith(prefix):
            topic=re.sub(r"(?i)^(?:ein(?:e[nrm]?)?|d(?:ie|as|er|en)) ","",
                         term[len(prefix):].strip().rstrip(".?!"))
            if (not re.fullmatch(r"[^\W\d_][\w+-]{1,28}(?: [^\W_][\w+-]{0,28}){0,5}",topic)
                    or focus.casefold() in topic.casefold()):
                return ""
            try:
                return public_lookup.term(topic+" "+focus)
            except ValueError:
                return ""
    return ""


def enough(term,rows):
    """Two distinct sites with distinct useful excerpts. This does not imply consensus."""
    hosts=set()
    excerpts=set()
    topics=keywords(term)-{"nachrichten","aktuelle","aktueller","version","preis","heute"}
    for_news=term.casefold().startswith("nachrichten ")
    for row in rows:
        value=row.get("excerpt","")
        if not value or SUSPICIOUS.search(value) or SENSITIVE.search(value):
            continue
        if topics and not (topics & keywords(value)):
            continue
        if for_news and not re.search(r"(?i)\b(?:stand|veröffentlicht|aktualisiert|published|updated)\b",value):
            continue
        if FUNCTION.search(term) and not MECHANISM.search(value):
            continue
        if re.search(r"(?i)\b(?:kostet|preis|teuer)\b",term) and not re.search(r"(?i)\d\s*(?:eur|€)",value):
            continue
        if "version" in term.casefold() and not re.search(r"\d+\.\d+",value):
            continue
        hosts.add(urlsplit(row["url"]).hostname.removeprefix("www."))
        excerpts.add(" ".join(value.casefold().split()))
    return min(len(hosts),len(excerpts))>=2


async def explore(http,term,token):
    # Only owner text plus fixed suffixes. No query can come from documents or a model.
    suffixes = ("Datenblatt Hersteller", "Preis Version release")
    single = focused(term)
    if single:
        suffixes = ()
    elif re.search(r"(?i)\b(?:regen|wetter|wettervorhersage|temperatur|schnee)\b", term):
        suffixes = ("Wetterbericht", "Vorhersage Niederschlag")
    elif re.search(r"(?i)\b(?:nachrichten|neuigkeiten|aktuelle lage)\b", term):
        suffixes = ("Nachrichten heute", "Pressemitteilung")
    elif re.search(r"(?i)\bversandkosten\b", term):
        suffixes = ("Versand Lieferung", "Preis inklusive Versand")
    elif re.search(r"(?i)\bversion\b", term):
        suffixes = ("Release Notes", "offizielle Veröffentlichung")
    elif re.match(r"(?i)^(?:was kostet|was kosten|wie teuer|aktueller preis)\b", term):
        suffixes = ("Preisvergleich", "Angebote inklusive Versand")
    elif re.match(r"(?i)^(?:was|wie|wann|wo|wer|warum|wofür|woraus|wodurch|erklär\w*)\b", term):
        suffixes = ("Erklärung", "Grundlagen")
    variants=[term]+[term+" "+s for s in suffixes if len(term)+len(s)<240]
    candidates={}
    terms=[]
    reached=False

    async def find(phrase):
        nonlocal reached
        terms.append(phrase)
        try:
            provider,hits=await discover(http,public_lookup.term(phrase),token)
            reached=True
        except WEB_ERRORS:
            return []
        selected=[]
        for url,title in hits:
            try:
                url=target(url)
                title=visible(title,125)
                if title and url not in candidates:
                    candidates[url]=(title,provider)
                    selected.append(url)
                if len(selected)>=2:
                    break
            except WEB_ERRORS:
                continue
        return selected

    sources={}
    links={}
    async def read(url,name,provider,host=None):
        try:
            final,raw,typ=await download(http,url,"report",host=host)
            if final in sources:
                return
            row={"title":name,"url":final,"provider":provider}
            if typ=="application/pdf":
                if sum("pdf" in r for r in sources.values())<2:
                    sources[final]=dict(row,pdf=raw)
                return
            excerpt=passage(raw,typ,term)
            if excerpt:
                sources[final]=dict(row,excerpt=excerpt)
            if not single and not host and typ!="text/plain":
                parser=References(final)
                parser.feed(raw)
                for link in parser.links:
                    if link not in candidates:
                        links[link]=(name,provider,urlsplit(final).hostname)
        except WEB_ERRORS:
            return
    # Reserve the third search for missing evidence. The total budget stays
    # at three fixed queries, six pages and two canonical same-host links.
    for phrase in variants[:2]:
        await find(phrase)
    await asyncio.gather(*(read(u,*a) for u,a in candidates.items()))
    refined=False
    if len(variants)==3 and not enough(term,sources.values()):
        focus=refinement(term)
        refined=bool(focus)
        more=await find(focus or variants[2])
        await asyncio.gather(*(read(u,*candidates[u]) for u in more))
    if not reached:
        raise OSError("Kein Suchanbieter erreichbar")
    refs=[(u,a) for u,a in links.items() if u not in candidates][:2]
    await asyncio.gather(*(read(u,*a) for u,a in refs))
    return {"sources":list(sources.values()),"queries":terms,"refined":refined}


def address(url):
    from urllib.parse import unquote
    u=urlsplit(target(url))
    if (u.query or len(u.path)>480 or re.search(r"(?i)(?:token|password|secret|logout|delete|unsubscribe|@|[\\?#])",
                                                 unquote(u.path))):
        raise ValueError()
    return u.geturl()


def field(name):
    if (not isinstance(name,str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,40}",name)
            or re.search(r"(?i)pass|pwd|token|key|secret|card|iban|pin|cvc|cvv|credit|otp|auth",name)):
        raise ValueError()
    return name


class Page(Extract):
    skip=Extract.skip-{"form","nav","header"}

    def __init__(self,url):
        super().__init__()
        self.url=url
        self.links=[]
        self.fields=[]
        self.form=False
        self.first=True
        self.search=""

    def handle_starttag(self,tag,attrs):
        super().handle_starttag(tag,attrs)
        if self.blocked:
            return
        a=dict(attrs)
        try:
            if tag=="a" and self.url and len(self.links)<24:
                dest=address(urljoin(self.url,a.get("href") or ""))
                if dest!=self.url and dest not in self.links:
                    self.links.append(dest)
            if tag=="form" and self.first:
                self.first=False
                self.form=True
                if self.url and (a.get("method") or "get").lower()=="get":
                    dest=address(urljoin(self.url,a.get("action") or ""))
                    u=urlsplit(dest)
                    if u.hostname==urlsplit(self.url).hostname and u.path in ("/suche","/search"):
                        self.search=dest
            if (self.form and tag in ("input","textarea") and (a.get("type") or "text").lower() in
                    ("text","search","email","number") and not {"hidden","style","disabled","readonly","aria-hidden"}&a.keys()
                    and len(self.fields)<14):
                name=field(a.get("name"))
                if name not in self.fields:
                    self.fields.append(name)
        except (ValueError,TypeError):
            return

    def handle_endtag(self,tag):
        if tag=="form":
            self.form=False
        super().handle_endtag(tag)


def navigate(url,text):
    page=Page(url)
    page.feed(text)
    result="\n".join(filter(None,(visible(x,850) for x in "".join(page.parts).splitlines())))
    search=page.search if len(page.fields)==1 and page.fields[0] in ("q","s","query","search") else ""
    return dict(text=(url or "Lokales HTML")+"\nUngeprüfte Inhalte\n"+result[:9000],
                links=page.links,fields=page.fields,search=search)


def destination(data,project=""):
    url=address(data["url"])
    if set(data)=={"url"}:
        return url
    if (set(data)!={"url","name","value"} or data["name"] not in ("q","s","query","search")
            or urlsplit(url).path not in ("/search","/suche")):
        raise ValueError()
    return url+"?"+urlencode({data["name"]:public_lookup.term(data["value"],project)})


class Assets(HTMLParser):
    def __init__(self,url):
        super().__init__()
        self.url=url
        self.found={}

    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if len(self.found)>=8 or not (tag=="script" or tag=="link" and a.get("rel")=="stylesheet"):
            return
        try:
            path=address(urljoin(self.url,a["src" if tag=="script" else "href"]))
            u=urlsplit(path)
            if u.hostname==urlsplit(self.url).hostname and re.fullmatch(r"/[A-Za-z0-9._/-]+\.(?:js|css|mjs)",u.path):
                self.found[path]="script" if tag=="script" else "stylesheet"
        except (ValueError,TypeError,KeyError):
            return


async def snapshot(http,url):
    final,html,_=await download(http,url)
    final=address(final)
    parser=Assets(final)
    parser.feed(html)
    assets={}
    budget=1600000
    for path,kind in parser.found.items():
        try:
            _,text,_=await download(http,path,kind,host=urlsplit(final).hostname)
            if len(text.encode())<=budget:
                assets[path]=[kind,text]
                budget-=len(text.encode())
        except WEB_ERRORS:
            pass
    return dict(url=final,html=html,assets=assets)


class Search:
    def __init__(self):
        self.secret = key("research")
        self.token = (KEYS / "search-token").read_text().strip()
        self.attempts = collections.deque()
        self.running = False
        self.locating = False
        self.last_route = -1.0

    async def find(self, req):
        if not authorized(req, self.secret):
            return fail(401,"Zugriff verweigert.")
        body = await req.json()
        nav=req.path in ("/navigate","/snapshot")
        location=req.path=="/location"
        if location:
            from .places import feeds
            feeds.parameters(body)
        if not isinstance(body,dict) or not (nav or location) and set(body) != {"query"}:
            return fail(400,"Nur Suchbegriffe zulässig.")
        term = None if location else destination(body) if nav else public_lookup.term(body["query"])
        now = time.monotonic()
        while self.attempts and self.attempts[0] < now-60:
            self.attempts.popleft()
        deep=req.path=="/report"
        cost=3 if deep else 1
        # Reserve four units for interactive queries. A slow fixed-source lookup must
        # not cause voice or foreground search to return "busy".
        if self.running or location and self.locating or len(self.attempts)+cost>(8 if location else 12):
            return fail(429,"Bitte kurz warten.")
        if location and body["kind"]=="route":
            if now-self.last_route<1:
                return fail(429,"Bitte kurz warten.")
            self.last_route=now
        self.attempts.extend([now]*cost)
        if location:
            self.locating=True
        else:
            self.running=True
        dns = PublicDNS()
        try:
            async with asyncio.timeout(45 if deep else 24), aiohttp.ClientSession(
                    connector=aiohttp.TCPConnector(resolver=dns, family=socket.AF_INET,
                        use_dns_cache=False, force_close=True, limit=4),
                    timeout=aiohttp.ClientTimeout(total=7,connect=4),
                    headers={"Accept-Encoding":"identity", "User-Agent":"B1-Home/1.0 (+https://github.com/B1-Mordred/B1-Home)"},
                    cookie_jar=aiohttp.DummyCookieJar(), trust_env=False, auto_decompress=False) as http:
                if location:
                    try:
                        return web.json_response(await feeds.fetch(http,body,self.token))
                    except (AttributeError,IndexError,OverflowError):
                        return fail(503,"Ortsdaten unvollständig.")
                if req.path=="/snapshot":
                    return web.json_response(await snapshot(http,address(term)))
                if nav:
                    url,text,_=await download(http,term)
                    return web.json_response(navigate(target(url),text))
                if deep:
                    return web.json_response(await explore(http,term,self.token))
                return web.json_response(await retrieve(http,term,self.token))
        except WEB_ERRORS:
            return fail(503,"Keine Webquelle erreichbar.")
        finally:
            if location:
                self.locating=False
            else:
                self.running=False
            await dns.close()

    def app(self):
        app = web.Application(middlewares=[errors],client_max_size=4096)
        app.router.add_post("/location",self.find)
        app.router.add_post("/search",self.find)
        app.router.add_post("/report",self.find)
        app.router.add_post("/navigate",self.find)
        app.router.add_post("/snapshot",self.find)
        async def health(_):
            return web.json_response({"ok":True})
        app.router.add_get("/health",health)
        return app


if __name__ == "__main__":
    serve(Search().app(),8095)
