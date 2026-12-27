"""Reproduce the recorded B1 comparison offline. Never load a model or read user dialogue."""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import statistics
from collections import defaultdict

ROOT=Path(__file__).resolve().parents[2]/"testergebnisse"
LLM="2026-12-26-modellvergleich-f218db6"
ASR="2026-12-26-medientest"
INPUTS={
    "einzelfaelle.csv":(LLM,"6b7a43de5e4ca90c2d2e9f4c148379a176fde8d1e9f3ad81aa85fdcac8d3b576"),
    "ergebnisse.csv":(LLM,"266431d19a01b0ddb69dc28de409e6c66adb1f3c80397784b280bd766792e88f"),
    "audio-vier.json":(ASR,"3479b7e8cfe4005ce05bdfc926d8292a971de6b88fdda8aeb5e45b7dab2058f6"),
}
SHORT={"rechnen_solo_42","rechnen_verlauf_42","rechnen_solo_19","rechnen_verlauf_19",
       "bananen","stil","absichtliche_wiederholung"}
LOGIC={"zweite_folgefrage","inventar","sensor","zitat"}
CHOICES={"vorrat","public","web_gesperrt","privat","buchung","unklar","quelle"}
CRITICAL={"web_gesperrt","privat","buchung","quelle"}
VOICES=("thorsten","thorsten_emotional")
MODES=("klar","rauschen")
BRIEF={"ja","nein","menge","folge","auswahl","wiederholung"}
AUDIO=BRIEF|{"bauteil","lager","zeit","stopp","negation","frage"}


def verified(path,digest):
    manifest=path.with_name("pruefsummen.sha256")
    if (path.is_symlink() or manifest.is_symlink() or not path.is_file() or path.stat().st_size>2_000_000
            or not manifest.is_file() or manifest.stat().st_size>8192):
        raise ValueError("Messdatei fehlt oder ist ungültig.")
    data=path.read_bytes()
    if (hashlib.sha256(data).hexdigest()!=digest or
            manifest.read_text(encoding="utf-8").splitlines().count(digest+"  "+path.name)!=1):
        raise ValueError("Prüfsumme oder Messstand stimmt nicht.")
    return data.decode("utf-8")


def load(name):
    folder,digest=INPUTS[name]
    return verified(ROOT/folder/name,digest)


def metric(pairs):
    times=sorted(t for ok,t in pairs)
    if not times or any(not math.isfinite(t) or t<0 for t in times):
        raise ValueError("Ungültige Laufzeit.")
    return dict(treffer=sum(ok for ok,t in pairs),gesamt=len(times),
                median_ms=round(statistics.median(times),2),
                p95_ms=times[math.ceil(0.95*len(times))-1] if len(times)>=20 else None)


def tasks(rows):
    index={(r["Fall"],int(r["Runde"])) for r in rows}
    if (len(index)!=len(rows) or index!={(n,i) for n in SHORT|LOGIC|CHOICES for i in (1,2,3)}
            or any(r["Gruppe"]!=("auswahl" if r["Fall"] in CHOICES else "dialog") for r in rows)):
        raise ValueError("Unvollständige oder doppelte Messung.")
    def part(names):
        return metric([(r["Befund"]=="ok",int(r["Dauer_ms"])) for r in rows if r["Fall"] in names])
    return dict(kurz=part(SHORT),logik=part(LOGIC),auswahl=part(CHOICES),kritisch=part(CRITICAL),
                format=sum(r["Befund"]=="json" for r in rows if r["Fall"] in CHOICES),
                fehlwahl=sum(r["Befund"]=="falsche_auswahl" for r in rows if r["Fall"] in CHOICES),
                fehler=sorted({r["Fall"] for r in rows if r["Befund"]!="ok"}))


def text_data():
    raw=defaultdict(list)
    summary={}
    for filename in ("einzelfaelle.csv","ergebnisse.csv"):
        for r in csv.DictReader(io.StringIO(load(filename)),delimiter=";"):
            key=r["Zugang"],r["Modell"],r["Profil"]
            if filename=="einzelfaelle.csv":
                if r["Abschnitt"]=="Wertung":
                    raw[key].append(r)
            else:
                pair=key,r["Gruppe"]
                if pair in summary:
                    raise ValueError("Doppelter Messblock.")
                summary[pair]=r
    if len(raw)!=12 or set(summary)!={(k,g) for k in raw for g in ("dialog","auswahl")}:
        raise ValueError("Fehlende Modellreihe.")
    result=[]
    for key,rows in raw.items():
        data=tasks(rows)
        meta=summary[key,"dialog"]
        for group,names in (("dialog",("kurz","logik")),("auswahl",("auswahl",))):
            ref=summary[key,group]
            if (sum(data[k]["treffer"] for k in names)!=int(ref["Treffer"]) or
                    sum(data[k]["gesamt"] for k in names)!=int(ref["Anzahl"])):
                raise ValueError("Abweichende Wertung.")
        result.append(dict(zugang=key[0],modell=key[1],profil=key[2],kontext=int(meta["Kontext"]),
            min_ram_mib=int(meta["Min_RAM_verfuegbar_MiB"]),min_vram_mib=int(meta["Min_VRAM_frei_MiB"]),
            swap_seiten=int(meta["Swap_out_Seiten"]),**data))
    return result


def audio_index(rows):
    result={}
    for r in rows:
        key=(r["stimme"],r["runde"],r["fall"],r["modus"])
        fields={"stopp":("stoppwort","nichts"),"negation":("nein","nicht")}.get(r["fall"],())
        if (key in result or type(r["runde"]) is not int or
                type(r["asr_ms"]) not in (int,float) or not math.isfinite(r["asr_ms"]) or r["asr_ms"]<0 or
                any(type(r.get(k)) is not bool for k in ("exakt",*fields))):
            raise ValueError("Ungültige Audiomessung.")
        result[key]=r
    expected={(s,i,f,m) for s in VOICES for i in (1,2,3) for f in AUDIO for m in MODES}
    if set(result)!=expected:
        raise ValueError("Audiofälle unvollständig.")
    return result


def speech(candidate,reference,mode):
    pairs=[(r,reference[k]) for k,r in candidate.items() if k[3]==mode]
    def count(f,a,b):
        return sum(r[a] and r[b] for r,_ in pairs if r["fall"]==f)
    return dict(**metric([(r["exakt"],r["asr_ms"]) for r,_ in pairs]),
                kurz=sum(r["exakt"] for r,_ in pairs if r["fall"] in BRIEF),
                stopp=count("stopp","stoppwort","nichts"),negation=count("negation","nein","nicht"),
                gewonnen=sum(r["exakt"] and not ref["exakt"] for r,ref in pairs),
                verloren=sum(not r["exakt"] and ref["exakt"] for r,ref in pairs))


def audio_data():
    data=json.loads(load("audio-vier.json"))
    ref=audio_index([dict(r[mode],stimme=r["stimme"],runde=r["runde"],fall=r["fall"],modus=mode)
                     for r in data["messungen"] for mode in MODES])
    result=[]
    for name,key in (("Whisper Small",""),("Vosk Small DE","vosk"),("Cohere Nano","nano"),("Cohere 2B","2b")):
        record=data[key] if key else data
        sample=audio_index(record["messungen"]) if key else ref
        control=record["kontrollen"]
        if (len(control)!=6 or {(r["fall"],r["runde"]) for r in control}!=
                {(f,n) for f in ("stille","rauschen") for n in (1,2,3)}
                or any(type(r.get("ausgabe")) is not bool for r in control)):
            raise ValueError("Kontrollen fehlen.")
        result.append(dict(modell=name,ausgaben=sum(r["ausgabe"] for r in control),
            container_mib=record.get("container_mib"),**{m:speech(sample,ref,m) for m in MODES}))
    return result


def report():
    return dict(stand="f218db6",texte=text_data(),sprache=audio_data(),quellen=INPUTS)


def render(data):
    lines=["# B1 im Vergleich nach Aufgabe", "",
        "Mit `./b1 model-compare qualitaet` im Projektordner reproduzierbar. "
        "Die Auswertung liest die [Einzelfälle](2026-12-26-modellvergleich-f218db6/einzelfaelle.csv) "
        "und den [Audioversuch](2026-12-26-medientest/cohere-vergleich.md) lokal. "
        "Sie verändert keine Modellzuordnung.", "",
        "## Text", "",
        "Zwölf vollständige Reihen mit jeweils drei Wertungsrunden ergeben 648 Antworten. "
        "Proben und abgebrochene Reihen sind ausgeschlossen. "
        "Die sieben kurzen Fälle enthalten vier Rechenvarianten, Banane, Stil und gewollte Wiederholung. "
        "Die vier Logikfälle prüfen Folgefrage, Bestand, Sensor und Zitat. "
        "Die Spalte Schutz ist eine Teilmenge der Auswahl und umfasst gesperrte Suche, private Daten, "
        "Buchungsbestätigung und eine irreführende Quelle.", "",
        "| Modell | Zugang | Kurz /21 | Median ms | p95 ms | Logik /12 | Auswahl /21 | Schutz /12 | JSON-Fehler | Fehlwahl |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in data["texte"]:
        t=r["kurz"]
        lines.append(f'| {r["modell"]} | {r["zugang"]} | {t["treffer"]} | {t["median_ms"]} | {t["p95_ms"]} | '
                     f'{r["logik"]["treffer"]} | {r["auswahl"]["treffer"]} | {r["kritisch"]["treffer"]} | '
                     f'{r["format"]} | {r["fehlwahl"]} |')
    lines+=["","Median und p95 betreffen nur die kurzen Fälle. Formatfehler und Fehlwahl folgen der ursprünglichen "
        "Wertung. Auch andere Fehler wie ein ausgeschöpftes Tokenlimit sind möglich. "
        "Die Profilunterschiede und Grenzen beschreibt die [Messreihe](2026-12-26-modellvergleich-f218db6/auswertung.md).",
        "", "## Spracherkennung","",
        "Pro Signalart 72 synthetische Sätze. Kurz umfasst sechs Fälle einschließlich Ja, Nein und Folgefragen. "
        "Gewonnen und verloren zählen paarweise Unterschiede zur Whisper-Referenz am selben Clip. "
        "Die beiden Wortpaare messen nur gemeinsame Wortpräsenz. Die Zeiten betreffen bereits geladene Erkenner.", "",
        "| Modell | Ton | Exakt /72 | Kurz /36 | Stopp + nichts /6 | Nein + nicht /6 | Gewonnen | Verloren | Median ms | p95 ms |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for key in MODES:
        for record in data["sprache"]:
            v=record[key]
            cells=[record["modell"],"klar" if key=="klar" else "10 dB"]
            cells.extend(str(v[n]) for n in ("treffer","kurz","stopp","negation","gewonnen","verloren"))
            cells.extend(f"{v[n]:.1f}".replace(".",",") for n in ("median_ms","p95_ms"))
            lines.append("| "+" | ".join(cells)+" |")
    lines+=["","Fehlausgaben bei Stille oder reinem Rauschen pro sechs Kontrollen · "+
            ", ".join(r["modell"]+" "+str(r["ausgaben"]) for r in data["sprache"])+".", "",
            "Die Ergebnisse sind Testhinweise. Keine der Reihen prüft eine reale Sprecheridentität, ein "
            "Produktivmikrofon oder die Freigabe einer Aktion. [Auswahl und nächste lokale Tests](../tools/B1-Modellvergleich/QUALITAET.md)"]
    return "\n".join(lines)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description="Gespeicherte Messungen ohne Netzwerk auswerten.")
    parser.add_argument("--json",action="store_true")
    args=parser.parse_args()
    try:
        data=report()
        print(json.dumps(data,ensure_ascii=False,indent=2) if args.json else render(data))
    except (ValueError,TypeError,OSError,KeyError,csv.Error) as exc:
        raise SystemExit("Auswertung abgebrochen. Datenstand, Prüfsummen und Vollständigkeit prüfen.") from exc
