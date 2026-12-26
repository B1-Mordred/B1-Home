"""Offline smoke checks using synthetic questions. No user state, network, inference or microphones."""
from ..dialogue import spoken
from . import commands, websearch


def practice():
    """Repeatable checks shared by the running hub and the network-free Docker command."""
    from ..inventory import language, prices
    from .. import character
    from . import routing, evidence, profiles
    from .quality import CAUSES
    from .model import FOLLOW_FRAMES, COMMAND_FRAMES
    def separate_channels():
        from types import SimpleNamespace
        def scope(channel):
            return routing.scope(SimpleNamespace(project="test", ident="synthetic", channel=channel, serial="1"))
        return scope("term/one/1")!=scope("term/two/1")

    checks = {
        "Artikelnamen":lambda:language.canonical("einen B M E 280")==language.canonical("BME280"),
        "Themenwechsel":lambda:routing.select([(0,("plan",)),(0,("item",7))],"zurück zum Artikel")==("item",7),
        "Korrektur":lambda:commands.parse("Nimm doch nur zwei").arg=="correct",
        "Stimmprüfung":lambda:FOLLOW_FRAMES>=12 and COMMAND_FRAMES>=48 and profiles.MATCH>=.56 and profiles.MARGIN>=.10,
        "Raumtrennung":lambda:separate_channels(),
        "Werkzeugfolge":lambda:commands.parse("Kann ich am Wochenende meine Montierung fertigbauen?").arg=="weekend",
        "Lieferzeit":lambda:prices.delivery("Lieferzeit 2 bis 4 Werktage")=="Lieferzeit 2–4 Werktage",
        "Widersprüche":lambda:evidence.compare([{"excerpt":"Nennleistung 5 W"},{"excerpt":"Nennleistung 6 W"}])[1],
        "Sprechtempo":lambda:character.delivery(character.defaults(),"Wie groß?","12 mm")["pause_ms"]>=155,
        "Fehlerauskunft":lambda:commands.parse("Warum hast du nicht reagiert?").arg=="diagnosis" and "lost" in CAUSES,
    }
    failed=[]
    for name,run in checks.items():
        try:
            if run():
                continue
        except (ValueError,TypeError,KeyError,AttributeError,IndexError):
            pass
        failed.append(name)
    return dict(total=len(checks), passed=len(checks)-len(failed), failed=failed)


def check():
    fixtures = {"sources":[{"title":"Optik", "url":f"https://{host}.example/",
                            "excerpt":f"Das Teleskop kostet {price} EUR."}
                           for host,price in (("a",275),("b",240),("c",320))]}
    def dialogue():
        report = websearch.evaluate("Teleskop",fixtures)
        for text, expected in (("Vergleiche das erste mit dem zweiten Angebot", "35 EUR"),
                               ("Wie viel spare ich?", "35 EUR"),
                               ("Und wenn ich den Versand einrechne?", "Versand")):
            ref = websearch.follow_up(text,report)
            if not ref or expected not in websearch.spoken(report,ref):
                return False
        return True

    checks = {
        "Quellenstatus":lambda:commands.parse("Hast du Internetzugriff?").name == "capabilities",
        "Suche":lambda:commands.parse("Suche im Web nach Optik").arg == "Optik",
        "Aktualität":lambda:websearch.automatic("Regnet es morgen in München?") == "Regen morgen München",
        "Datenschutz":lambda:not websearch.automatic("Was kostet mein Router heute?"),
        "Rückfragen":dialogue,
        "Kalender":lambda:commands.parse("Wie viele Termine habe ich noch?").name=="calendar",
        "Inventar":lambda:commands.parse("Haben wir noch Schrauben?").name=="inventory",
        "Reservierung":lambda:commands.parse("Reserviere vier Schrauben.").name=="booking",
        "Projektbedarf":lambda:commands.parse("Habe ich alles für den Bau meiner Montierung?").arg=="plan",
        "Antwortfilter":lambda:spoken("Vorläufig.</think>Sieben.") == "Sieben.",
    }
    failed = []
    for name, run in checks.items():
        try:
            if run():
                continue
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            pass
        failed.append(name)
    return (f"Lokale Dialogtests · {len(checks)-len(failed)} von {len(checks)} bestanden." +
            (" Bitte prüfen · " + ", ".join(failed) if failed else ""))


if __name__=="__main__":
    import json
    result=practice()
    print(json.dumps(result,ensure_ascii=False))
    raise SystemExit(int(bool(result["failed"])))
