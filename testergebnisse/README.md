# Testergebnisse für B1-Home

Die [Auswertung nach Aufgabe](qualitaet.md) zeigt Kurzdialog, Logik, Zielauswahl und die Erkennung von Stopp und Verneinung getrennt. Die [Testanleitung](../tools/B1-Modellvergleich/QUALITAET.md) beschreibt das erneute Auswerten und den lokalen A/B-Test.

## Modelloptimierung vom 27. Dezember 2026

**[Promptvarianten A und B auf den beiden lokalen Referenzrouten](2026-12-27-modelloptimierung/auswertung.md)** · [Schnell](2026-12-27-modelloptimierung/schnell.json) · [Analyse](2026-12-27-modelloptimierung/analyse.json) · [Prüfsummen](2026-12-27-modelloptimierung/pruefsummen.sha256)

Drei Runden mit jeweils 34 Aufgaben und zwei Anweisungen pro Profil. Die Analyse erreichte mit B 99/102 Treffer und bestand alle 33 kritischen Prüfungen. Die schnelle Route erreichte 36/102 Treffer. Trotz weniger JSON-Fehler stieg dort die Zahl der falschen Zielentscheidungen von 12 auf 27.

## Spracherkennung auf B1 am 26. und 27. Dezember 2026

**[Cohere Transcribe 2 Nano, 2B, Whisper und Vosk im Vergleich](2026-12-26-medientest/cohere-vergleich.md)** · [Einzelwerte](2026-12-26-medientest/audio-vier.json)

Jeder Erkenner erhielt dieselben 144 Sprachsignale und sechs Kontrollen. Die Auswertung trennt saubere und verrauschte Sprache und zeigt gesondert, wann Stoppwörter oder Verneinungen im Transkript fehlen.

## Lokaler Medientest vom 26. Dezember 2026

**[Ergebnisse für Sprache, Etiketten und Bewegung](2026-12-26-medientest/README.md)** · [Testpaket, Methodik und Bedienung](../tools/B1-Medientest/LIESMICH.md)

Whisper Small und Vosk Small DE erhielten je 144 identische synthetische Sprachbeispiele sowie sechs Negativkontrollen. Piper erzeugte die Audiodaten mit zwei deutschen Stimmen. Acht Videoclips und zwölf Etiketten dienten zum Vergleich von Texterkennung, Bildaufbereitung und Qwen3-VL. Die Einzelwerte enthalten keine Sprachaufnahmen, Transkripte oder Bilder.

## Lokaler Modellvergleich vom 26. Dezember 2026

**[Auswertung und Empfehlung für JARVIS](2026-12-26-modellvergleich-f218db6/auswertung.md)** · Messstand [`f218db6`](https://github.com/B1-Mordred/B1-Home/commit/f218db6380eeaa73ae191a792a6991631dca4818)

12 vollständige Reihen mit jeweils 18 synthetischen Fällen, einer Probe und drei Wertungsrunden. Die Auswertung trennt schnelle Dialoge, Analyse und die gesondert freigegebene B1-Hub-Prüfung. Bei abgebrochenen Messungen nennt sie die jeweilige Grenze. Es wurden keine produktiven Modelle umgeschaltet.

* Die [Offline-Ansicht](2026-12-26-modellvergleich-f218db6/vergleich.html) lokal im Browser öffnen und zwischen Dialog- und Auswahlaufgaben wechseln.
* Die [Gruppenergebnisse](2026-12-26-modellvergleich-f218db6/ergebnisse.csv) oder die [Einzelfälle](2026-12-26-modellvergleich-f218db6/einzelfaelle.csv) mit Semikolon als Feldtrenner importieren. Die Tabellen enthalten Messwerte und Prüfbefunde ohne Gesprächsinhalte.
* Im [Ergebnisverzeichnis](2026-12-26-modellvergleich-f218db6/) mit `sha256sum -c pruefsummen.sha256` die [Prüfsummen](2026-12-26-modellvergleich-f218db6/pruefsummen.sha256) kontrollieren.

[Anleitung für den Vergleich](../tools/B1-Modellvergleich/LIESMICH.md) · [Lokale Modellwahl](../docs/MODELLMANAGEMENT.md)
