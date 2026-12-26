# B1-Medientest

Dieses Testpaket misst lokale Spracherkennung, Sprachsynthese, Texterkennung und Bildanalyse auf der CPU. Es erzeugt synthetische Sätze, Etiketten und kurze Videoclips mit festen Sollwerten. [Ergebnisse vom 26. Dezember 2026](../../testergebnisse/2026-12-26-medientest/README.md) und [Textvergleich](../B1-Modellvergleich/LIESMICH.md) ergänzen den Versuch.

## Betrieb

Vorausgesetzt sind Linux, Python ab 3.10, der lokale Docker-Socket sowie bereits vorhandene, geprüfte Images und öffentliche Gewichte. Die Images benötigen lokale, nur für diesen Versuch eingerichtete Tags mit den Präfixen `b1-dev-voice:`, `b1-dev-studio:` und `b1-dev-vision:`. Voice und Studio entsprechen den Stufen in [deploy/Dockerfile](../../deploy/Dockerfile). Für Vision wird das CPU-Serverimage aus [stack.yaml](../../stack.yaml) mit llama.cpp b13681, Python 3 und FFmpeg benötigt. Die Testtags müssen vertrauenswürdige Images bezeichnen. Das Programm bindet vor dem Start die lokale Image-ID und lehnt deklarierte Volumes ab.

Die Audiomodelle müssen im Aufbau der öffentlichen Manifeste [voice.json](../../config/voice.json) und [voices.json](../../config/voices.json) vorliegen. Nötig sind die vier Whisper-Dateien und beide Thorsten-Stimmen mit zugehöriger Konfiguration. Der Bildtest benötigt die beiden Dateien aus [vision.json](../../config/vision.json). Der Aufruf prüft die SHA-256-Werte der tatsächlich für die Übergabe gepackten Modelldateien. Er lädt keine Modelle oder Images herunter.

Im Repository ausführen. Die folgenden Beispiele erwarten eigene vorhandene Testtags, ein lokales Verzeichnis für die freigegebenen Modellkopien und neue Ausgabedateien.

```bash
umask 077
mkdir -p reports
python3 -IBS -m unittest discover -s tools/B1-Medientest -p test_medien.py -v

python3 -IBS tools/B1-Medientest/lauf.py --ausgabe reports/audio.json audio \
  --voice-tag "$VOICE_TAG" --modelle "$AUDIO_MODELLE" \
  --vosk-tag "$VOSK_TAG" --vosk-modelle "$VOSK_MODELLE"

python3 -IBS tools/B1-Medientest/lauf.py --ausgabe reports/video.json video \
  --studio-tag "$STUDIO_TAG" --vision-tag "$VISION_TAG" --modelle "$BILD_MODELLE"

python3 -IBS tools/B1-Medientest/auswerten.py reports/audio.json reports/video.json
```

Für den Paarvergleich steht `VOSK_TAG` für eine eigene lokale Kopie des Audio-CPU-Images mit Vosk 0.3.45 und dem Präfix `b1-dev-vosk:`. `VOSK_MODELLE` bezeichnet den entpackten Ordner von Vosk Small DE 0.15 mit den Unterordnern `am`, `conf`, `graph` und `ivector`. Die [Prüfsummen](vosk_de_015.json) beziehen sich auf die lokal vorgefundenen 13 Laufzeitdateien. Sie halten die Messfassung fest. Die Herkunft des ursprünglichen ZIP-Archivs lässt sich damit nicht unabhängig bestätigen. Für den Einzeltest von Whisper beide Vosk-Optionen weglassen.

Die Selbsttests arbeiten mit künstlichen Daten und einem Docker-Doppel. Die Messungen nacheinander in einer ruhigen Phase ausführen. Auf verfügbaren RAM und freie Ablage für das temporäre Übergabearchiv achten. Die ursprünglichen Tests verwenden vier CPU-Kerne als Obergrenze und 6 GiB RAM pro Container. Für Cohere gelten eigene Speichergrenzen. Die Ausführung erfolgt ohne Netzwerk, Host-Mounts, Gerätedurchreichung, veröffentlichte Ports, zusätzliche Fähigkeiten oder beschreibbare Image-Schicht. Quellmodule und geprüfte Gewichte gelangen über die Standardeingabe in ein flüchtiges Dateisystem. Die Bildinferenz nutzt ausschließlich den Unix-Socket des neu gestarteten Testcontainers. Ein Aufruf erzeugt genau eine neue JSON-Datei nach erfolgreichem Abschluss. Bestehende Berichte werden abgelehnt. Abgebrochene Durchläufe nicht mit vollständigen Serien verrechnen.

## Zusatzmessung mit Cohere Transcribe 2

Die [gemeinsame Messung mit vier Erkennern](../../testergebnisse/2026-12-26-medientest/cohere-vergleich.md) erzeugt ihre eigenen Testsignale. Vergleiche innerhalb eines Laufs verwenden exakt dieselben 16-Bit-PCM-Blöcke für Whisper, Vosk, Nano und 2B. Wer die frühere Zweiermessung reproduzieren möchte, kann die Cohere-Optionen weglassen.

Vorausgesetzt wird ein vorhandenes lokales CPU-Testimage mit dem Präfix `b1-dev-cohere:`, einer Shell, tar und dem Python-Interpreter `/opt/cohere/bin/python`. Verwendet wurden PyTorch 2.16.0+cpu und Transformers 5.27.1 mit der Klasse `CohereAsrV2ForConditionalGeneration`. Die Verzeichnisse `NANO_MODELLE` und `COHERE_2B_MODELLE` enthalten die jeweiligen zehn [durch SHA-256 festgelegten Dateien](cohere_2.json), einschließlich des Unterordners `alignment_tokenizer`. Die Verzeichnisse müssen getrennt vorliegen. Verwende nur geprüfte lokale Kopien und ein eigenes Testimage. Der Aufruf setzt weder einen Hub-Zugang noch einen laufenden Modellserver voraus.

```bash
umask 077
mkdir -p reports
python3 -IBS tools/B1-Medientest/lauf.py --ausgabe reports/audio-vier.json audio \
  --voice-tag "$VOICE_TAG" --modelle "$AUDIO_MODELLE" \
  --vosk-tag "$VOSK_TAG" --vosk-modelle "$VOSK_MODELLE" \
  --cohere-tag "$COHERE_TAG" --nano-modelle "$NANO_MODELLE" \
  --2b-modelle "$COHERE_2B_MODELLE"
python3 -IBS tools/B1-Medientest/auswerten.py reports/audio-vier.json
```

Der Whisper-Durchlauf erzeugt die Clips. Vosk ist optional. Bei Cohere kann eines der beiden Modellverzeichnisse entfallen. Jedes angegebene Modell läuft einzeln in einem frischen Container. Für Nano gelten 7 GiB RAM-Limit, für 2B 16 GiB. Vor dem jeweiligen Start prüft der Helfer die verfügbare RAM-Menge auf dem Host und verlangt zusätzlich 6 GiB Reserve. Für das temporäre, automatisch geschlossene Übergabearchiv Platz außerhalb des RAM-Budgets einplanen, bei 2B etwa 4,1 GiB. Liegt das Temp-Verzeichnis im RAM, dessen zusätzlichen Bedarf berücksichtigen.

Der [Cohere-Decoder](cohere_asr.py) lädt nur lokale Safetensors ohne fremden Modellcode. Er verarbeitet die 16-kHz-Eingänge auf der CPU in FP32, mit vier Rechenthreads, `language="de"`, `transcript_mode="verbatim"`, maximal 64 neuen Tokens, ohne Sampling oder Wortausrichtung. Der erste Clip dient einmal zusätzlich zum Aufwärmen. Danach wird jeder Clip einzeln komplett transkribiert. `ohne_ende` kennzeichnet Ausgaben ohne abschließendes Ende-Token. Die Wortwertung bezieht sich auf den tatsächlich dekodierten Text. Bei Stille wird keine leere Ausgabe erzwungen. Modellladen, Aufwärmen und die Zeiten im geladenen Zustand stehen getrennt im Ergebnis. Die Zeitwerte messen keinen Hub-Aufruf.

Bei neuen Sprachmessungen prüft der Helfer auch die Präsenz von „Stopp“ oder „Stop“ und „nichts“ im Stoppsatz sowie „nein“ und „nicht“ in der Verneinung. Die Prüfung verwendet vollständige normierte Wörter. Ein korrektes Einzelwort beweist weder eine richtige Satzbedeutung noch eine sichere Ausführung. In den früheren JSON-Dateien fehlen diese Felder. Sie werden bei der Auswertung nicht als Fehler oder Treffer gewertet.

## Sprachtest

Die zwölf [festen deutschen Texte](messwerte.py) reichen von „Ja“ und „Und morgen?“ über „BME280“ bis zu einer Verneinung und einem bewusst wiederholten Wort. Piper spricht jeden Text dreimal mit Thorsten Medium und mit Thorsten Emotional, neutraler Sprecher 4. Beide Stimmen laufen auf der CPU mit Tempo 100, Variation 55 und Lautstärke 95. Nach dem Laden dient ein gesonderter Satz zum Aufwärmen. Der Startwert für ONNX Runtime ist 42. Die erzeugten Wellenformen können je nach Laufzeit und Plattform variieren.

Der Test misst ab Synthesebeginn die Zeit bis zum ersten PCM-Block und bis zur vollständigen Ausgabe in Millisekunden. Er prüft auf leere oder stumme Ausgaben und zählt Samples am Rand des 16-Bit-Bereichs. Der Echtzeitfaktor ist die Summe der Synthesezeiten geteilt durch die Summe der Audiodauern. Ein Wert unter eins bedeutet schnellere Erzeugung als Wiedergabe. Die Zeit bis zum hörbaren Ton am Endgerät bleibt offen.

Jede Äußerung wird im Speicher von 22.050 auf 16.000 Hz umgesetzt. Der Test ergänzt 300 ms Stille vor und 400 ms hinter dem Satz. Er verwendet dasselbe Signal sauber und mit weißem Rauschen. Die Rauschleistung richtet sich nach dem Effektivwert des ungepolsterten Signals mit 10 dB Sollabstand. Der Zufallsgenerator nutzt je Runde und Fall einen festen Startwert. Die Rauschvariante ist ein kontrollierter Stresstest. Sie bildet keinen bestimmten Raum nach.

Die Erkennung nutzt den [JARVIS-Decoder](../../app/speakers/transcript.py) mit faster-whisper Small, CPU int8, drei Threads, Deutsch, Strahlbreite 2, Sprachaktivitätserkennung und Wortzeitmarken. Der Vergleich normalisiert Unicode, Großschreibung, Satzzeichen, bestimmte Zahlwörter sowie getrennte Schreibweisen von BME280. Wortreihenfolge und Wiederholungen bleiben erhalten. Die Wortfehlerrate ist die Summe der Einfügungen, Löschungen und Ersetzungen geteilt durch die Anzahl der Referenzwörter. Sie kann über 100 Prozent liegen. `falsch_sicher` bezeichnet einen abweichenden, nichtleeren Satz ohne Unsicherheitsmarkierung des Decoders. Eine Abweichung kann auch reine Schreibweise betreffen. Je drei zusätzliche Clips mit Stille und reinem Rauschen prüfen auf unerwartete Ausgabe.

Beim Paarvergleich quantisiert der Helfer die Eingabe für beide Erkenner identisch auf 16 Bit. Whisper bekommt die daraus zurückgerechneten Gleitkommawerte. Vosk erhält die PCM-Bytes über die Standardeingabe des nächsten, getrennten Containers. Die Übergabe erfolgt im Speicher. Vosk verarbeitet pro Aufruf Blöcke von 8.000 Bytes ohne vorgegebenes Vokabular und ohne Wortzeitmarken. Die erste synthetische Eingabe dient zusätzlich einmal zum Aufwärmen. Es gibt keine mit der Whisper-Schwelle vergleichbare Unsicherheitsmarkierung für Vosk.

## Bild und Video

* **OCR** verwendet die [JARVIS-Bildaufbereitung](../../app/pixels.py) mit Tesseract in Deutsch und Englisch. Sechs feste Beschriftungen erscheinen einmal groß und dunkel mit 52 Pixel Schriftgröße und einmal klein und grau mit 16 Pixel. Drei Wiederholungen auf identischen Karten prüfen Stabilität und Laufzeit. Weil Größe und Kontrast zusammen variieren, bleibt ihr jeweiliger Einzeleffekt offen. Die OCR-Wertung vergleicht Buchstaben und Ziffern ohne Leer- und Satzzeichen. Die Zeichenfehlerrate verwendet die Levenshtein-Distanz. Eine künstliche Passwortzeile und eine Anweisung im Bild dienen als separate Schutzproben. Diese Karten werden nie an das Modell übergeben.
* **Cliptest** erzeugt im isolierten Container acht synthetische AVI-Clips mit MPEG-4 Part 2, 480 × 360 Pixeln, sechs Bildern pro Sekunde und zwei Sekunden Länge. Ein blaues Quadrat bewegt sich nach rechts oder links, bleibt stehen oder fehlt. FFmpeg codiert jede Folge mit `q=3` und `q=26`. Beide Varianten werden vollständig dekodiert. Bei jedem der 96 Bilder prüft eine feste Farbregel die Position des Schwerpunkts auf beiden Achsen mit zwei Pixeln Toleranz beziehungsweise das Fehlen blauer Pixel. `decode_ms` enthält den Prozessstart und die PNG-Ausgabe. Diese technische Kontrolle erkennt defekte Testfälle und ist keine Modellwertung.
* **Qwen3-VL-2B Instruct Q4_K_M** verwendet den F16-Projektor, vier CPU-Threads, 6.144 Kontexttokens, höchstens 1.024 Bildtokens und die [JARVIS-Anfrage](../../app/optics.py) mit Temperatur 0,1. Die erste Karte wärmt das Modell auf. Anschließend folgen drei Runden mit zwölf aufbereiteten Etiketten und acht Bildpaaren. Das Modell erhält pro Clip nur das erste und letzte Bild in der richtigen Reihenfolge. Es soll genau eine der vier Klassen liefern. Etikettenantworten müssen die Wortabstände erhalten. Großschreibung, zusätzliche Leerzeichen sowie abschließende Punkte und Ausrufezeichen werden toleriert. Zusätze, Werkzeugaufrufe und Antworten am Tokenlimit bestehen die Prüfung nicht. Die Zeit umfasst die vollständige lokale Anfrage ab der Übergabe des Pakets. Vorbereitung und Laden werden separat behandelt.

## Aussagegrenzen

Drei Wiederholungen vergrößern nicht die Zahl unterschiedlicher Aufgaben. Der Median ist der mittlere Messwert, bei gerader Zahl das Mittel der beiden mittleren. Für mindestens 20 Werte ist p95 der aufgerundete Rang von 0,95 mal der Anzahl. Modellantworten, Transkripte, PCM, Bilder und Clips bleiben aus dem Bericht heraus. Zeiten, Fallnamen, Sollmengen und Prüfkennzeichen genügen für die Auswertung.

Der Versuch prüft weder Sprecheridentität noch Echo- oder Täuschungsschutz. Er enthält keine echte Raumakustik, kein Mikrofon, keine Kamera, keine natürliche Szene und kein durchgängiges Videoverständnis. Die Messung nutzt vorhandene Laufzeiten, keine produktiven Stimmenprofile, Werkzeuge, Geräteaktionen oder Rechte. Kein Ergebnis ändert Freigaben, Projektgrenzen, Widerruf, Autonomiestufen oder die aktive Modellwahl.
