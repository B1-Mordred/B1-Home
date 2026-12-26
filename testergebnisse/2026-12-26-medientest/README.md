# JARVIS · Spracherkennung, Ausgabe und Bildanalyse auf B1

**26. Dezember 2026** · [Testverfahren und Aufruf](../../tools/B1-Medientest/LIESMICH.md) · [Audiopaar](audio-paar.json) · [Einzeltest](audio.json) · [Bild und Video](video.json)

**Empfehlung für JARVIS** · Whisper Small für die deutsche Spracherkennung und Piper Thorsten Medium als Ausgangspunkt beibehalten. Whisper erzielte im Paarversuch 61 von 72 exakten Sätzen bei sauberem Ton und 37 von 72 bei Rauschen. Vosk Small DE erreichte 44 und 30 Treffer. Vosk war in allen vier Teilgruppen erheblich schneller. Vor einem Einsatz als schneller Zweitprüfer müssen Fehlannahmen und Verneinungen separat untersucht werden. Auf den synthetischen Etiketten reicht OCR als erster Schritt aus. Die Bildpaare liefern keine verlässliche Grundlage für Bewegungsentscheidungen.

## Deutsche Spracherkennung

Beide Erkenner bekamen **identische PCM-Daten**. Zwei Piper-Stimmen lasen je zwölf kurze Texte dreimal. Jeder der 72 Clips wurde sauber und mit weißem Rauschen bei nominell 10 dB geprüft. Pro Erkenner sind das 144 Transkriptionen und sechs zusätzliche Negativkontrollen. Die 117 Wörter pro Teilgruppe verteilen sich auf 36 Sätze. Die Tabelle zeigt exakte Sätze, Wortfehler und die Wortfehlerrate (WER). Die Zeitwerte in Millisekunden gelten für die vollständige Erkennung des schon bereitstehenden Clips.

| Stimme | Signal | Modell | Exakt | Wortfehler | WER | Leer | Unsicher | Falsch ohne Warnung | Median | p95 |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Thorsten | klar | Whisper | 31/36 | 8/117 | 6,8 % | 0 | 8 | 0 | 2133,1 | 2319,4 |
| Thorsten | klar | Vosk | 25/36 | 17/117 | 14,5 % | 0 | – | – | 301,7 | 404,8 |
| Thorsten | 10 dB | Whisper | 20/36 | 43/117 | 36,8 % | 0 | 22 | 1 | 2113,7 | 2285,6 |
| Thorsten | 10 dB | Vosk | 15/36 | 53/117 | 45,3 % | 0 | – | – | 374,5 | 566,9 |
| Emotional | klar | Whisper | 30/36 | 10/117 | 8,5 % | 0 | 7 | 3 | 2146,9 | 2282,9 |
| Emotional | klar | Vosk | 19/36 | 28/117 | 23,9 % | 0 | – | – | 276,4 | 399,2 |
| Emotional | 10 dB | Whisper | 17/36 | 54/117 | 46,2 % | 0 | 22 | 2 | 2120,4 | 5113,5 |
| Emotional | 10 dB | Vosk | 15/36 | 55/117 | 47,0 % | 0 | – | – | 304,2 | 621,4 |

„Unsicher“ entspricht dem Hinweis des JARVIS-Decoders bei Whisper. „Falsch ohne Warnung“ zählt nichtleere, vom Soll abweichende Ergebnisse ohne diesen Hinweis. Eine Wortabweichung allein belegt keinen Bedeutungswechsel. Für Vosk ist diese Warnschwelle nicht kalibriert. Die Striche sind daher keine Nullwerte. Bei drei stillen und drei reinen Rauschclips lieferten Whisper 0 und Vosk 0 nichtleere Ergebnisse. Die Erkenner bekamen weder die Solltexte noch eine Befehlsgrammatik.

### Welche Formulierungen gelingen?

Die sechs Versuche pro Spalte und Fall kombinieren beide Stimmen und je drei Wiederholungen. Die Fallnamen beziehen sich auf die [zwölf Solltexte](../../tools/B1-Medientest/messwerte.py).

| Fall | Whisper klar | Whisper 10 dB | Vosk klar | Vosk 10 dB |
|---|---:|---:|---:|---:|
| ja | 6/6 | 6/6 | 6/6 | 6/6 |
| nein | 6/6 | 6/6 | 6/6 | 5/6 |
| menge | 6/6 | 3/6 | 6/6 | 5/6 |
| folge | 3/6 | 2/6 | 4/6 | 6/6 |
| auswahl | 6/6 | 6/6 | 6/6 | 6/6 |
| wiederholung | 6/6 | 6/6 | 1/6 | 1/6 |
| bauteil | 0/6 | 0/6 | 0/6 | 0/6 |
| lager | 5/6 | 0/6 | 0/6 | 0/6 |
| zeit | 6/6 | 3/6 | 5/6 | 1/6 |
| stopp | 5/6 | 0/6 | 6/6 | 0/6 |
| negation | 6/6 | 0/6 | 4/6 | 0/6 |
| frage | 6/6 | 5/6 | 0/6 | 0/6 |

Bei „BME280“ gelang beiden Erkennern in keiner der zwölf Wiederholungen eine exakte Wiedergabe. Die Tests trennen Aussprache, Erkennung und alternative Schreibweisen nur begrenzt. Unter Rauschen verfehlten beide Erkenner alle sechs Wiederholungen des Stoppsatzes und alle sechs der Verneinung. Beim Stoppsatz blieben zwei dieser Whisper-Abweichungen ohne Unsicherheitshinweis. Auch mit klarem Eingang gab es eine entsprechende Abweichung. Ob das Wort „Stopp“ selbst oder ein anderer Satzteil betroffen war, zeigen die gespeicherten Werte nicht. Für kritische Anweisungen bleiben Rückfrage, Bestätigung und ein separat zugänglicher Notstopp wichtig.

Das kürzere neutrale Emotional-Profil erzeugte seine Audiodaten etwas schneller, aber der Rückweg über die Spracherkennung war insgesamt weniger treffsicher. Die zwölf synthetischen Sätze und die wiederholten Stimmen bilden kein repräsentatives deutsches Sprachkorpus.

## Sprachausgabe

| Piper-Stimme | Erzeugte Sekunden | Erster PCM-Block p50 ms | Vollständig p50 ms | Vollständig p95 ms | Echtzeitfaktor | Samples am Anschlag |
|---|---:|---:|---:|---:|---:|---:|
| Thorsten | 50,9 | 61,1 | 61,1 | 144,9 | 0,049 | 0 |
| Emotional | 42,4 | 55,2 | 55,2 | 131,2 | 0,057 | 0 |

Thorsten Medium nutzt Sprecher 0, Thorsten Emotional Medium das neutrale Profil 4. Die erste synthetische Aufwärmphrase zählt nicht mit. Die Spalten messen die Erzeugung im Arbeitsspeicher. Tonausgabe, Netzweg zum Browser, Bluetooth, Natürlichkeit und Verständlichkeit für Menschen sind offen. Aus der Erkennungsquote allein folgt keine allgemeine Rangfolge der Stimmen.

### Separater Vorversuch

Vor dem gepaarten Versuch lief Whisper allein. Mit sauberem Ton traf es 61 von 72 Sätzen, mit Rauschen 36 von 72. Sechs Wortabweichungen blieben ohne Warnung, davon drei beim Stoppsatz. Im ersten Versuch erhielt Whisper das Signal vor der zusätzlichen 16-Bit-Quantisierung des gemeinsamen Eingangs. Für den Vergleich mit Vosk zählt ausschließlich der spätere Paarversuch. Die Läufe werden nicht zusammengezählt.

## Etiketten und Bildfolgen

| Prüfung | Treffer | Median ms | p95 ms |
|---|---:|---:|---:|
| Tesseract mit JARVIS-Bildaufbereitung | 36/36 | 158,2 | 187,4 |
| Qwen3-VL-2B auf denselben Etiketten | 36/36 | 7.975,1 | 9.918,5 |
| Qwen3-VL-2B auf den Bildpaaren | 11/24 | 14.134,1 | 14.938,3 |

OCR war bei diesen sechs sauberen Motiven in zwei Darstellungen deutlich schneller. Die Zeichenfehlerrate der OCR betrug 0/210. Die zusätzliche Schwärzungsprobe und die Warnung vor einer eingebetteten Anweisung gelangen. Beides sind einzelne Kontrollen. Die Modellzeit beginnt erst nach der Bildaufbereitung. Das Laden des CPU-Modells dauerte 1.755,6 ms, die zusätzliche Aufwärmanfrage 7.985,4 ms. Kein Versuch endete am Ausgabelimit.

### Bewegung

Acht Clips, zwölf Bilder je Clip. Die technische Kontrolle nach dem Dekodieren bestand **96/96**. Die größte Abweichung vom Sollschwerpunkt lag bei 0,533 Pixeln je Achse. Bei den Leerbildern fand der Farbtest kein Quadrat. Der Median der Dekodierung einschließlich Prozessstart und PNG-Ausgabe betrug 69 ms je Clip. Der Farbtest kennt das erwartete Motiv.

| Bewegung | MPEG-4 q=3 | MPEG-4 q=26 | Gesamt |
|---|---:|---:|---:|
| Nach rechts | 0/3 | 3/3 | 3/6 |
| Nach links | 0/3 | 2/3 | 2/6 |
| Stillstand | 0/3 | 0/3 | 0/6 |
| Leerer Hintergrund | 3/3 | 3/3 | 6/6 |

Das Bildmodell erhielt nur den ersten und letzten Frame jedes Clips. Die Wertung verlangt die richtige Einwortantwort. Eine Beschreibung mit Zusatztext kann deshalb trotz zutreffender Beobachtung scheitern. Die Differenz zwischen den Kompressionsstufen lässt bei so wenigen Clips keinen allgemeinen Schluss auf die bessere Bildqualität zu. Für Kamerafunktionen ist eine eigene zeitliche Bewegungserkennung mit Gegenproben auf identische Bilder erforderlich. Aus diesem Versuch folgt keine Freigabe für Aktionen.

## Reproduktion und Grenzen

* Der Testlauf beruht auf [d7927eb](https://github.com/B1-Mordred/B1-Home/commit/d7927eb8a10aae997bc11d367495e1c524016997). Die verwendeten Module für Spracherkennung, Bildaufbereitung und Bildanfragen sowie die Modellmanifeste waren identisch zu f218db6. Der spätere Veröffentlichungsstand hat die Erkennung schutzwürdiger Bildtexte in ein eigenes Modul ausgelagert. Die oben genannten Zeiten stammen von der ursprünglichen Messbasis.
* Lokale CPU, vier CPU-Kerne als Obergrenze, 6 GiB RAM-Limit je isoliertem Container. Piper 1.3.0, faster-whisper 1.2.1 Small mit int8 und drei Threads, Vosk 0.3.45 mit Small DE 0.15, Tesseract 5.3.0 und llama.cpp b13681 mit Qwen3-VL-2B Instruct Q4_K_M sowie F16-Projektor. Die Tests nutzten keine externen Anfragen und liefen nacheinander. Die CPU war nicht exklusiv reserviert. Während des Vosk-Laufs war ein weiterer Container desselben Images sichtbar. Seine Last ist unbekannt. Die Zeitwerte sind stichprobenabhängig.
* Die [Auswertung](../../tools/B1-Medientest/auswerten.py) prüft die Vollständigkeit der Fälle. Im Repository mit `python3 -IBS tools/B1-Medientest/auswerten.py testergebnisse/2026-12-26-medientest/*.json` die Gruppenwerte berechnen. Die [Prüfsummen](pruefsummen.sha256) lassen sich im Ergebnisordner mit `sha256sum -c pruefsummen.sha256` prüfen.
* Die synthetische Prüfung enthält weder echte Aufnahmen noch Identitätsnachweise, Mikrofonwege, physische Geräte oder Ausführungsrechte. Eine Abnahme mit Einwilligung muss Raumakustik, Echo, Abbruch, Fehlannahmen und die Zeit vom Ende der Sprache bis zur ersten hörbaren Antwort gesondert untersuchen.
* **Nächster Kandidat für die Spracherkennung** ist [Cohere Transcribe 2 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano) mit 450 Millionen Parametern. Die [größere Variante](https://docs.cohere.com/docs/transcribe) mit zwei Milliarden Parametern wäre eine Gegenprobe für schwierige Akustik. Beide unterstützen Deutsch und wortgetreue Transkription. Für den nächsten Vergleich Wiederholungen beibehalten, dieselben PCM-Blöcke verwenden und freie Speicherreserve sowie Antwortdauer messen. Für diese beiden Varianten, Parakeet TDT 0.6B v3, NeuTTS Mini 1, Pocket TTS und LFM3-VL-2B lag im Prüfaufbau keine bestätigte ausführbare Kombination vor. Keine Downloads oder Cloud-Inferenz.
