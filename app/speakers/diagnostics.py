"""Offline smoke checks using synthetic questions. No user state, network, inference or microphones."""
from ..dialogue import spoken
from . import commands, websearch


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
