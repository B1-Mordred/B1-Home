"""Synthetische Gegenproben ohne GPU, Mikrofon, Modell oder Docker-Zugang."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import auswerten
import lauf
import messwerte as m
import sehen
from video import ANZAHL, BREITE, HOEHE, position, szene


class Wertung(unittest.TestCase):
    def test_keine_vertauschten_faelle(self):
        voll = [{"fall": "links"}, {"fall": "rechts"}]
        soll = [("links",), ("rechts",)]
        auswerten.pruefe(voll, ("fall",), soll)
        for reihe in ([], voll[:1], [voll[0], voll[0]], voll * 2):
            with self.assertRaises(ValueError):
                auswerten.pruefe(reihe, ("fall",), soll)

    def test_auswertung_lehnt_fremdes_format_ab(self):
        for version, profil in ((0, "audio"), (1, "andere"), (2, "video")):
            with self.assertRaises(ValueError):
                auswerten.auswerten(dict(version=version, profil=profil))

    def test_kurzformen(self):
        self.assertEqual(m.woerter("Ja, JA!"), ["ja", "ja"])
        self.assertEqual(m.woerter("Nur 3."), m.woerter("nur drei"))
        self.assertEqual(m.woerter("B M E 280."), m.woerter("BME280"))
        self.assertNotEqual(m.woerter("BME280"), m.woerter("BME208"))
        self.assertNotEqual(m.woerter("Nein"), m.woerter("Ja"))
        self.assertEqual(len(m.SAETZE), 12)

    def test_fehlerzahl(self):
        self.assertEqual(m.abstand([], [1, 2]), 2)
        self.assertEqual(m.abstand(["ja", "ja"], ["ja"]), 1)
        self.assertEqual(m.abstand(["a", "b"], ["b", "c"]), 2)
        self.assertEqual(m.abstand("abc", "xbcf"), 2)
        self.assertEqual(m.abstand("abc", "abc"), 0)

    def test_unsicherheit(self):
        def probe(text, flag):
            return m.erkannte_woerter("Nein.", dict(text=text, uncertain=flag))
        self.assertTrue(probe("Ja", False)["falsch_sicher"])
        self.assertFalse(probe("Ja", True)["falsch_sicher"])
        self.assertFalse(probe("", False)["falsch_sicher"])
        self.assertTrue(probe("", False)["leer"])
        self.assertTrue(probe("Nein", True)["exakt"])
        self.assertNotIn("text", probe("Ja", False))

    def test_rang(self):
        self.assertEqual(m.verteilung([1, 2])["median"], 1.5)
        self.assertIsNone(m.verteilung([1] * 19)["p95"])
        self.assertEqual(m.verteilung(range(1, 21))["p95"], 19)
        for liste in ([], [float("inf")], [-1], [float("nan")]):
            with self.assertRaises(ValueError):
                m.verteilung(liste)

    def test_ocr(self):
        self.assertTrue(m.zeichentest("M3 16 mm", "m3 16 MM.")["exakt"])
        self.assertEqual(m.zeichentest("BME280", "BME28O")["fehler"], 1)
        self.assertEqual(m.zeichentest("DHT22", "")["fehler"], 5)

    def test_antwort(self):
        self.assertTrue(m.bildantwort("links", "Links."))
        for v in ("nicht links", "links oder rechts", "links links", "", "rechts"):
            self.assertFalse(m.bildantwort("links", v))
        self.assertFalse(m.bildantwort("M3 16 mm", "M316mm"))

    def test_videosequenz(self):
        for fall in ("rechts", "links", "steht", "leer"):
            frames = list(szene(fall))
            self.assertEqual(len(frames), ANZAHL)
            for i, frame in enumerate(frames):
                self.assertEqual(len(frame), BREITE * HOEHE * 3)
                blau = b"\x18\x3c\xda"
                if fall == "leer":
                    self.assertNotIn(blau, frame)
                else:
                    self.assertEqual(frame.count(blau), 79 ** 2)
                    mitte = frame.index(blau) // 3 % BREITE + 39
                    self.assertEqual(mitte, position(fall, i))
        self.assertEqual(position("rechts", 0), position("links", 11))
        with self.assertRaises(ValueError):
            position("steht", ANZAHL)

    def test_keine_teilserie(self):
        with patch.object(subprocess, "Popen") as start:
            with self.assertRaises(ValueError):
                sehen.pruefen([])
            start.assert_not_called()


class Sprachvergleich(unittest.TestCase):
    def test_schutzwoerter(self):
        for text in ("Stopp.", "STOP", "Stop, bitte"):
            self.assertEqual(m.schutzwoerter("stopp", m.woerter(text)),
                             {"stoppwort": True, "nichts": False})
        self.assertEqual(m.schutzwoerter("stopp", ["stoppuhr", "nicht"]),
                         {"stoppwort": False, "nichts": False})
        self.assertEqual(m.schutzwoerter("negation", ["nein", "nichts"]),
                         {"nein": True, "nicht": False})
        self.assertEqual(m.schutzwoerter("frage", ["nein"]), {})

    def test_wortindikatoren(self):
        r = dict(fall="stopp", leer=False, exakt=False)
        self.assertEqual(auswerten.woerter_pruefen([r]), {})
        probe = dict(**r, stoppwort=True, nichts=False)
        self.assertEqual(auswerten.woerter_pruefen([probe] * 2),
                         {"worttreffer": {"stoppwort": 2, "nichts": 0}})
        for fehler in (r, dict(probe, exakt=True), dict(probe, leer=True), dict(probe, nichts=1)):
            with self.assertRaises(ValueError):
                auswerten.woerter_pruefen([probe, fehler])

    def test_zwei_modelle_ein_eingang(self):
        with tempfile.TemporaryDirectory() as d:
            ziel = Path(d) / "bericht.json"
            args = ["lauf.py", "--ausgabe", str(ziel), "audio", "--modelle", d,
                    "--voice-tag", "b1-dev-voice:test", "--cohere-tag", "b1-dev-cohere:test",
                    "--nano-modelle", d, "--2b-modelle", d]
            eingang = [{"pcm": "synthetisch"}]
            werte = [{"transfer": eingang}, {"laden_ms": 1}, {"laden_ms": 2}]
            with patch("sys.argv", args), patch.object(lauf, "testimage", return_value="image"), \
                    patch.object(lauf, "messen", side_effect=werte) as start:
                lauf.main()
            self.assertEqual([x.args[1] for x in start.call_args_list], ["audio", "nano", "2b"])
            self.assertIs(start.call_args_list[1].args[-1], eingang)
            self.assertIs(start.call_args_list[2].args[-1], eingang)
            self.assertNotIn("synthetisch", ziel.read_text())
            self.assertEqual(json.loads(ziel.read_text())["2b"]["laden_ms"], 2)

    def test_cohere_optionen(self):
        with tempfile.TemporaryDirectory() as d:
            args = ["lauf.py", "--ausgabe", str(Path(d) / "abbruch.json"), "audio",
                    "--modelle", d, "--voice-tag", "b1-dev-voice:test"]
            for extra in (["--cohere-tag", "b1-dev-cohere:test"], ["--nano-modelle", d],
                          ["--2b-modelle", d]):
                with patch("sys.argv", args + extra), patch("sys.stderr", io.StringIO()), \
                        patch.object(lauf, "testimage") as start, self.assertRaises(SystemExit) as exc:
                    lauf.main()
                self.assertEqual(exc.exception.code, 2)
                start.assert_not_called()

    def test_cohere_reserve(self):
        with patch.object(Path, "read_text", return_value="MemAvailable: 10000000 kB"), \
                patch.object(subprocess, "run") as docker, self.assertRaises(RuntimeError):
            lauf.messen("test", "2b")
        docker.assert_not_called()

    def test_cohere_container(self):
        with patch.object(Path, "read_text", return_value="MemAvailable: 24000000 kB"), \
                patch.object(lauf, "paket"), patch.object(subprocess, "run") as docker:
            docker.return_value = subprocess.CompletedProcess([], 0, "{}")
            for modell, ram in (("nano", 7), ("2b", 16)):
                lauf.messen("test", modell)
                argv = docker.call_args.args[0]
                self.assertIn(f"--memory={ram}g", argv)
                self.assertIn(f"--memory-swap={ram}g", argv)
                self.assertEqual(argv[argv.index("--network") + 1], "none")
                self.assertIn("HF_HUB_OFFLINE=1", argv)
                self.assertIn("TRANSFORMERS_OFFLINE=1", argv)
                self.assertIn("--read-only", argv)
                self.assertFalse(set(argv) & {"--gpus", "--device", "--mount", "--volume", "-v"})

    def test_leere_datei_mit_pruefsumme(self):
        with tempfile.TemporaryDirectory() as d:
            pfad = Path(d) / "probe"
            pfad.touch()
            leer = hashlib.sha256(b"").hexdigest()
            with patch.object(lauf, "gewichte", return_value=[(pfad, pfad.name, leer)]):
                with io.BytesIO() as paket:
                    lauf.paket(paket, "vosk", Path(d), None)
                    with tarfile.open(fileobj=paket) as archiv:
                        self.assertEqual(archiv.getmember("modelle/probe").size, 0)
                pfad.write_bytes(b"geaendert")
                with self.assertRaises(ValueError):
                    lauf.paket(io.BytesIO(), "vosk", Path(d), None)

    def test_kandidat_muss_vollstaendig_sein(self):
        zeilen = [{"stimme": s, "runde": r, "fall": f} for s in ("thorsten", "thorsten_emotional")
                  for r in range(1, 4) for f in m.SAETZE]
        for name in ("nano", "2b", "vosk"):
            with self.assertRaises(ValueError):
                auswerten.audio({"messungen": zeilen, name: {"messungen": []}})


class Isolation(unittest.TestCase):
    def test_keine_produktivtags(self):
        with patch.object(subprocess, "check_output") as inspect:
            for tag in ("b1-home-voice:1", "b1-dev-voice:neu\n", "--privileged"):
                with self.assertRaises(ValueError):
                    lauf.testimage(tag, "voice")
            inspect.assert_not_called()

    def test_keine_volumes(self):
        with patch.object(subprocess, "check_output", return_value="sha256:" + "a" * 64 + " 1"):
            with self.assertRaises(ValueError):
                lauf.testimage("b1-dev-vision:neu", "vision")

    def test_archiv(self):
        with io.BytesIO() as paket:
            lauf.paket(paket, "video", None, None)
            with tarfile.open(fileobj=paket) as archiv:
                self.assertEqual(set(archiv.getnames()), {"video.py", "lauf.py", "messwerte.py"})
                self.assertTrue(all(f.isfile() and f.mode == 0o400 for f in archiv))

    def test_gewicht_geaendert(self):
        with tempfile.TemporaryDirectory() as d:
            datei = Path(d) / "probe"
            datei.write_bytes(b"synthetisch")
            with patch.object(lauf, "gewichte", return_value=[(datei, "probe", "0" * 64)]):
                with self.assertRaises(ValueError):
                    lauf.paket(io.BytesIO(), "audio", Path(d), None)

    def test_entpackte_gewichte(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "probe").write_bytes(b"synthetisch")
            wert = hashlib.sha256(b"synthetisch").hexdigest()
            with patch.object(lauf, "TOOL", root):
                manifest = root / "vosk_de_015.json"
                manifest.write_text(json.dumps({"probe": wert}))
                self.assertEqual(list(lauf.gewichte(root, "vosk")), [(root / "probe", "probe", wert)])
                for name in ("../probe", "/etc/probe", "fehlt"):
                    manifest.write_text(json.dumps({name: wert}))
                    with self.assertRaises(ValueError):
                        list(lauf.gewichte(root, "vosk"))

    def test_zusatzmodul_bildschutz(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            (repo / "app").mkdir()
            for name in ("pixels.py", "optics.py"):
                (repo / "app" / name).touch()
            for vorhanden in (False, True):
                if vorhanden:
                    (repo / "app/protected_text.py").touch()
                with patch.object(lauf, "REPO", repo), io.BytesIO() as paket:
                    lauf.paket(paket, "bilder", None, [])
                    with tarfile.open(fileobj=paket) as archiv:
                        self.assertEqual("app/protected_text.py" in archiv.getnames(), vorhanden)

    def test_keine_audios_im_bericht(self):
        with tempfile.TemporaryDirectory() as d:
            ziel = Path(d) / "bericht.json"
            args = ["lauf.py", "--ausgabe", str(ziel), "audio", "--modelle", d,
                    "--voice-tag", "b1-dev-voice:test", "--vosk-tag", "b1-dev-vosk:test",
                    "--vosk-modelle", d]
            audio = {"transfer": [{"pcm": "synthetisch"}], "messungen": []}
            with patch("sys.argv", args), patch.object(lauf, "testimage", return_value="image"), \
                    patch.object(lauf, "messen", side_effect=[audio, {"messungen": []}]) as test:
                lauf.main()
                self.assertEqual(test.call_args.args[-1], [{"pcm": "synthetisch"}])
            self.assertNotIn("synthetisch", ziel.read_text())
            self.assertNotIn("transfer", json.loads(ziel.read_text()))

    def test_laufzeit(self):
        with patch.object(subprocess, "run") as docker:
            docker.return_value = subprocess.CompletedProcess([], 0, json.dumps({"ok": True}).encode())
            self.assertTrue(lauf.messen("test", "video")["ok"])
            argv = docker.call_args.args[0]
            self.assertIn("--pull=never", argv)
            for option, wert in (("--network", "none"), ("--cap-drop", "ALL"),
                                 ("--security-opt", "no-new-privileges")):
                self.assertEqual(argv[argv.index(option) + 1], wert)
            self.assertFalse(set(argv) & {"--privileged", "--device", "--gpus", "--mount",
                                          "-v", "--volume", "-p", "--publish"})


if __name__ == "__main__":
    unittest.main()
