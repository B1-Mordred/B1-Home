"""Fixed, argument-free labels shared by semantic selection and the local router."""
GUIDE = {
    "mediaConnect":"ein neues Wiedergabegerät suchen und die Einrichtung beginnen",
    "mediaAddSource":"eine Plex-Bibliothek oder ein NAS als Medienquelle einrichten",
    "mediaPlay":"jetzt einen ausdrücklich genannten Titel oder ausgewählten Treffer abspielen",
    "mediaSearch":"Medien suchen, auflisten oder Verfügbarkeit prüfen, ohne Wiedergabestart",
    "mediaSuggest":"eine Empfehlung aus der Mediathek erbitten",
    "mediaResume":"zuletzt begonnenen Film oder Serie aus dem Verlauf fortsetzen",
    "mediaPause":"laufende Wiedergabe pausieren",
    "mediaContinue":"pausierte Wiedergabe weiterlaufen lassen",
    "mediaStop":"laufende Wiedergabe beenden",
    "mediaSeek":"in der Wiedergabe um eine genannte Zeit springen",
    "mediaGerman":"laufende Wiedergabe auf deutsche Tonspur umstellen",
    "mediaLouder":"Fernsehton lauter stellen",
    "mediaQuieter":"Fernsehton leiser stellen",
    "mediaMute":"Fernsehton stumm schalten",
    "mediaPlex":"Plex-App auf dem Fernseher öffnen",
    "mediaWake":"Fernseher einschalten",
    "mediaOff":"Fernseher ausschalten",
    "umbrella":"Regenbekleidung oder draußen nass werden",
    "laundry":"Wäsche draußen trocknen","forecast":"Wettervorhersage vor Ort",
    "vent":"Fenster auf oder Lüften","departure":"Abfahrtszeit für den nächsten Termin",
    "calendar":"Termine, Tagesplan oder was bei mir ansteht",
    "tasks":"offene Aufgaben oder was ich noch erledigen muss",
    "inventory":"Bestand und Lagerort eines ausdrücklich genannten Artikels",
    "files":"freigegebene Projektquellen", "world":"Arbeitsstand", "vacuum":"Saugerstatus",
    "shipping":"Versand", "cheaper":"günstigstes Angebot", "saving":"Ersparnis",
    "recommend":"Kaufempfehlung", "stock":"Lieferbarkeit", "version":"Softwareversion",
    "selected":"zuletzt erwähnter Treffer", "sources":"Quellen", "evidence":"Verlässlichkeit",
    "askWeb":"aktuelle öffentliche Daten erforderlich", "summary":"Fazit", "more":"weitere Belege",
    "contrast":"vergleichen", "example":"Beispiel", "brief":"kürzer", "expand":"vertiefen",
    "refer":"Rückbezug", "clarify":"Bezug unklar",
}


def schema(labels):
    if (not isinstance(labels,list) or not 2<=len(labels)<=len(GUIDE)+1 or labels[0]!="chat"
            or not all(isinstance(k,str) and k in GUIDE for k in labels[1:]) or len(set(labels))!=len(labels)):
        raise ValueError()
    return {"type":"json_object","schema":{"type":"object","properties":{
        "intent":{"type":"string","enum":labels}},"required":["intent"],"additionalProperties":False}}


def valid(value):
    try:
        return value==schema(value["schema"]["properties"]["intent"]["enum"])
    except (ValueError,TypeError,KeyError):
        return False
