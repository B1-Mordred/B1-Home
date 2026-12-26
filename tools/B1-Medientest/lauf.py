#!/usr/bin/env python3
"""B1-Medientest in kurzlebigen CPU-Containern mit vorhandenen Test-Tags."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

TOOL = Path(__file__).resolve().parent
REPO = TOOL.parent.parent
AUDIO = ("whisper/config.json", "whisper/model.bin", "whisper/tokenizer.json",
         "whisper/vocabulary.txt", "de_DE-thorsten-medium.onnx",
         "de_DE-thorsten-medium.onnx.json", "de_DE-thorsten_emotional-medium.onnx",
         "de_DE-thorsten_emotional-medium.onnx.json")
BILD = ("model.gguf", "projector.gguf")
DATEIEN = {
    "audio": ("audio.py", "app/speakers/transcript.py"),
    "vosk": ("zweite_asr.py",),
    "nano": ("cohere_asr.py",),
    "2b": ("cohere_asr.py",),
    "video": ("video.py",),
    "bilder": ("bilder.py", "video.py", "app/pixels.py", "app/optics.py"),
    "sehen": ("sehen.py",),
}
DOCKER = ["docker", "--host", "unix:///var/run/docker.sock"]
UMGEBUNG = {"PATH": os.defpath, "HOME": "/nonexistent", "LC_ALL": "C"}


def testimage(tag, art):
    if not re.fullmatch("b1-dev-" + art + r":[a-z0-9][a-z0-9._-]{1,95}", tag):
        raise ValueError(f"Eigener lokaler Testtag für {art} erforderlich")
    cmd = DOCKER + ["image", "inspect", "--format",
                    '{{.Id}} {{if index .Config "Volumes"}}1{{else}}0{{end}}', tag]
    image, volumes = subprocess.check_output(cmd, env=UMGEBUNG, timeout=15, text=True).split()
    if volumes != "0" or not re.fullmatch("sha256:[0-9a-f]{64}", image):
        raise ValueError("Ungeeignetes Testimage")
    return image


def gewichte(ordner, teil):
    if teil in ("nano", "2b"):
        manifest = json.loads((TOOL / "cohere_2.json").read_text())[teil]
        namen = tuple(manifest)
    elif teil == "vosk":
        manifest = json.loads((TOOL / "vosk_de_015.json").read_text())
        namen = tuple(manifest)
    else:
        namen = AUDIO if teil == "audio" else BILD
        manifest = {}
        for datei in (("voice", "voices") if teil == "audio" else ("vision",)):
            manifest.update(json.loads((REPO / "config" / (datei + ".json")).read_text()))
    for name in namen:
        if Path(name).is_absolute() or ".." in Path(name).parts:
            raise ValueError("Ungültiger Modellpfad")
        pfad = ordner.absolute() / name
        if not pfad.is_file() or pfad.resolve() != pfad:
            raise ValueError(f"Fehlendes oder verlinktes Modellartefakt {name}")
        yield pfad, name, manifest[name] if teil in ("vosk", "nano", "2b") else manifest[name]["sha256"]


def eintrag(archiv, name, daten):
    info = tarfile.TarInfo(name)
    info.size = len(daten)
    info.mode = 0o400
    archiv.addfile(info, io.BytesIO(daten))


def paket(datei, teil, modelle, eingabe):
    with tarfile.open(fileobj=datei, mode="w") as tar:
        module = DATEIEN[teil]
        if teil == "bilder" and (REPO / "app/protected_text.py").exists():
            module += ("app/protected_text.py",)
        for name in ("messwerte.py", "lauf.py", *module):
            pfad = (REPO if name.startswith("app/") else TOOL) / name
            if pfad.resolve() != pfad or not pfad.is_file():
                raise ValueError("Ungeprüfter Quellpfad")
            eintrag(tar, name, pfad.read_bytes())
        if eingabe is not None:
            eintrag(tar, "eingabe.json", json.dumps(eingabe).encode())
        if modelle:
            for pfad, name, soll in gewichte(modelle, teil):
                with pfad.open("rb") as f:
                    info = tarfile.TarInfo("modelle/" + name)
                    info.mode = 0o400
                    info.size = os.fstat(f.fileno()).st_size
                    tar.addfile(info, f)
                # Auch die tatsächlich zur Übergabe vorgesehenen Bytes verifizieren.
                ende = datei.tell()
                datei.seek(ende - ((info.size + 511) // 512) * 512)
                h = hashlib.sha256()
                rest = info.size
                while rest:
                    block = datei.read(min(rest, 1024 * 1024))
                    if not block:
                        raise ValueError("Unvollständiges Archiv")
                    h.update(block)
                    rest -= len(block)
                datei.seek(ende)
                if h.hexdigest() != soll:
                    raise ValueError(f"Falsche Prüfsumme für {name}")
    datei.seek(0)


def messen(image, teil, modelle=None, eingabe=None):
    if teil not in DATEIEN:
        raise ValueError("Unbekannter Test")
    cohere = teil in ("nano", "2b")
    ram = {"nano": 7, "2b": 16}.get(teil, 6)
    if cohere:
        frei = next(int(s.split()[1]) for s in Path("/proc/meminfo").read_text().splitlines()
                    if s.startswith("MemAvailable:"))
        if frei < (ram + 6) * 1024 ** 2:
            raise RuntimeError("Zu wenig Speicherreserve für den CPU-Test")
    tmp = 5 if teil == "2b" else 3
    python = "/opt/cohere/bin/python" if cohere else "python3"
    print("Messung", teil, file=sys.stderr, flush=True)
    cmd = DOCKER + [
        "run", "--rm", "-i", "--network", "none", "--pull=never", "--read-only",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "65532:65532",
        f"--memory={ram}g", f"--memory-swap={ram}g", "--cpus=4", "--pids-limit=192",
        "--tmpfs", f"/tmp:rw,noexec,nosuid,nodev,size={tmp}g,mode=1777",
        "--env", "HOME=/tmp", "--env", "HF_HUB_OFFLINE=1", "--env", "OMP_NUM_THREADS=2",
        "--env", "OPENBLAS_NUM_THREADS=1", "--env", "OMP_THREAD_LIMIT=4" if cohere else "OMP_THREAD_LIMIT=2",
        "--env", "HF_HUB_DISABLE_TELEMETRY=1", "--env", "TRANSFORMERS_OFFLINE=1",
        "--env", "HF_HOME=/tmp/hf", "--env", "TOKENIZERS_PARALLELISM=false",
        "--entrypoint", "/bin/sh", image, "-ec",
        f'umask 077; cd /tmp; mkdir pruefung; cd pruefung; tar -xf -; exec {python} -IB lauf.py "$1"',
        "test", teil,
    ]
    with (io.BytesIO() if teil == "vosk" else tempfile.TemporaryFile()) as archiv:
        paket(archiv, teil, modelle, eingabe)
        quelle = {"input": archiv.getvalue()} if teil == "vosk" else {"stdin": archiv}
        p = subprocess.run(cmd, capture_output=True, timeout=1800, env=UMGEBUNG, **quelle)
    if p.returncode:
        # Keine freien Modelltexte und keine fremden Protokolle veröffentlichen.
        fehler = re.findall(rb"^([A-Za-z]+(?:Error|Exception|Expired)):", p.stderr, re.M)
        raise RuntimeError(f"{teil} abgebrochen, Exit {p.returncode}, "
                           + (fehler[-1].decode() if fehler else "Laufzeitfehler"))
    return json.loads(p.stdout)


def intern(teil):
    sys.path.insert(0, str(TOOL))
    if teil == "audio":
        from audio import sprache
        return sprache("modelle", Path("eingabe.json").is_file())
    if teil == "video":
        from video import folgen
        return folgen()
    daten = json.loads(Path("eingabe.json").read_bytes())
    if teil in ("nano", "2b"):
        from cohere_asr import erkennen
        return erkennen(daten)
    if teil == "vosk":
        from zweite_asr import erkennen
        return erkennen(daten)
    if teil == "bilder":
        from bilder import tafel
        return tafel(daten)
    from sehen import pruefen
    return pruefen(daten)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ausgabe", type=Path, required=True)
    gruppen = parser.add_subparsers(dest="profil", required=True)
    audio = gruppen.add_parser("audio")
    audio.add_argument("--voice-tag", required=True)
    audio.add_argument("--vosk-tag")
    audio.add_argument("--vosk-modelle", type=Path)
    audio.add_argument("--cohere-tag")
    audio.add_argument("--nano-modelle", type=Path)
    audio.add_argument("--2b-modelle", dest="gross_modelle", type=Path)
    bild = gruppen.add_parser("video")
    bild.add_argument("--studio-tag", required=True)
    bild.add_argument("--vision-tag", required=True)
    for teil in (audio, bild):
        teil.add_argument("--modelle", type=Path, required=True)
    args = parser.parse_args()
    if os.path.lexists(args.ausgabe):
        parser.error("Bitte neue Ausgabedatei wählen")
    if args.profil == "audio":
        if bool(args.vosk_tag) != bool(args.vosk_modelle):
            parser.error("Vosk benötigt einen eigenen Testtag und Modellordner")
        kandidaten = {"nano": args.nano_modelle, "2b": args.gross_modelle}
        if bool(args.cohere_tag) != any(kandidaten.values()):
            parser.error("Cohere benötigt einen Testtag und mindestens einen Modellordner")
        cohere = testimage(args.cohere_tag, "cohere") if args.cohere_tag else None
        vosk = testimage(args.vosk_tag, "vosk") if args.vosk_tag else None
        daten = messen(testimage(args.voice_tag, "voice"), "audio", args.modelle,
                       True if vosk or cohere else None)
        transfer = daten.pop("transfer")
        if vosk:
            daten["vosk"] = messen(vosk, "vosk", args.vosk_modelle, transfer)
        for name, ordner in kandidaten.items():
            if ordner:
                daten[name] = messen(cohere, name, ordner, transfer)
    else:
        studio = testimage(args.studio_tag, "studio")
        vision = testimage(args.vision_tag, "vision")
        teile = messen(vision, "video")
        bilder = messen(studio, "bilder", eingabe=teile)
        antworten = messen(vision, "sehen", args.modelle, bilder.pop("pakete"))
        daten = dict(**bilder, **antworten)
    with args.ausgabe.open("x", encoding="utf-8") as f:
        json.dump(dict(version=1, profil=args.profil, **daten), f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) == 2 and sys.argv[1] in DATEIEN and TOOL == Path("/tmp/pruefung"):
        print(json.dumps(intern(sys.argv[1])))
    else:
        main()
