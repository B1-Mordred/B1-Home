# JARVIS auf B1 · Modelle lokal vergleichen

Die [Qualitätsauswertung und der A/B-Test](QUALITAET.md) trennen Kurzdialog, Logik, Zielauswahl und Spracherkennung. Mit `./b1 model-compare qualitaet` kannst du die gespeicherten Ergebnisse direkt nach dem Git-Update ohne Docker auswerten.

Stand 26. Dezember 2026 · Für 32 GB RAM und eine RTX 3060 Laptop mit 6 GB VRAM

**Ziel** ist ein reproduzierbarer Vergleich der deutschen Textantworten. Die aktive JARVIS-11.5-Reihe umfasst 38 synthetische Fälle: die 18 bisherigen Fälle und 20 Zusatzfälle. Sie laufen serienweise mit je zwei Varianten für die Messpläne A und B. Ein separater Messplan für Mikrofone, Spracherkennung und Ausgabe steht unten. Das Paket enthält keine Gewichte, lädt nichts herunter und ändert weder Git noch Docker-Einstellungen. Inferenz beansprucht CPU, GPU und RAM und kann einen bereits eingerichteten Dienst aus dem Ruhezustand wecken. In einer ruhigen Minute testen.

## 1. Referenz in B1-Home

Die Dateien liegen nach dem Git-Update unter `tools/B1-Modellvergleich/`. Alle Beispiele vom Stammverzeichnis des Repositorys aus starten. Für Selbsttest und Auswertung reichen Python 3.10 oder höher und Bash. Die B1-Inferenztests setzen den laufenden lokalen Docker-Stack mit Projektnamen `b1-home` und einen berechtigten Docker-Nutzer voraus.

```bash
./b1 model-compare selftest
./b1 model-compare info
```

Der zweite Befehl fragt den internen Router im laufenden Webcontainer nach seinem Katalog. Er erzeugt keine Modellantwort. Bei aktivierter Remote-Anbindung bricht der Test ab. Die Dienstschlüssel bleiben im Container. Der Katalog zeigt Aliase und eventuell das Kontextlimit. **Ein Alias belegt keine bestimmte Gewichtsdatei.** Im Ruhezustand kann der Router den Analysealias vormerken, obwohl das Modell noch nicht geladen ist.

Für den Test der schnellen Route zunächst eine Runde ausführen. Neue Dateinamen wählen, falls Ergebnisse schon vorliegen. Die Umleitungen speichern Berichte im von Git ausgeschlossenen Verzeichnis `reports/`. Alle Beispiele in derselben Shell ausführen.

```bash
umask 077
set -o noclobber
mkdir -p reports
./b1 model-compare schnell 1 > reports/b1-schnell-01.json
```

Die Analyse nur bei bereitstehendem Strata-Dienst separat prüfen. Das Analyseprofil für Sprachantworten hat ein kurzes Zeitbudget. Der erste Aufruf kann wegen des Modellstarts scheitern.

```bash
./b1 model-compare analyse 1 > reports/b1-analyse-01.json
```

Das Hilfsskript nutzt ausschließlich den lokalen Docker-Socket und übergibt den Test über die Standardeingabe an den laufenden Webcontainer. Es startet keine Container. Für andere lokale Docker-Konfigurationen kann derselbe Test aus dem vertrauenswürdigen B1-Home-Projektverzeichnis über den vorhandenen lokalen Compose-Stack laufen.

```bash
docker compose -p b1-home -f compose.yaml -f stack.yaml exec -T web python -B - --b1 info < tools/B1-Modellvergleich/vergleich.py
```

Die beiden Messreihen verwenden die Referenzmodelle des lokalen Routers. Eine bereits bewertete Alternative soll diese Referenz nicht ersetzen. Der [automatische Modellvergleich](../../docs/MODELLMANAGEMENT.md) arbeitet unabhängig davon. Die Formulierungen, die JSON-Vorgaben und die Bewertung unterscheiden sich. Der Router importiert keine Messberichte aus diesem Ordner.

## 2. Vorhandene Gewichte direkt vergleichen

Nur einen **lokal betriebenen Inferenzserver ohne Cloud-Weiterleitung, automatische Downloads oder Agentenwerkzeuge** verwenden. Das Programm spricht ausschließlich `127.0.0.1` über HTTP an. Es kann nicht kontrollieren, wohin ein anderer Server selbst Anfragen weiterleitet. Der Port 8080 ist ein Beispiel. Die interne Weboberfläche von JARVIS ist kein solcher Modellserver. Für einen separat geschützten Testserver kann ein eigener Testschlüssel über die Umgebungsvariable `B1_TEST_TOKEN` bereitstehen. Keine produktiven Dienstschlüssel kopieren.

```bash
python3 -IB tools/B1-Modellvergleich/vergleich.py --port 8080
```

Erst die angezeigten Modell-IDs prüfen. Anschließend den passenden Aufruf wählen. Jeweils nur einen Kandidaten laden und vor jedem Vergleich die Speicherbelegung prüfen. Chat-Aliase auf verschiedenen Diensten können unterschiedliche Gewichte bezeichnen.

```bash
python3 -IB tools/B1-Modellvergleich/vergleich.py --port 8080 --modell gemma-4-e4b-it-q6_k --runden 3 > reports/gemma-e4b.json
python3 -IB tools/B1-Modellvergleich/vergleich.py --port 8080 --modell gemma-4-12b-it-qat-ud-q4_k_xl --runden 3 > reports/gemma-12b.json
python3 -IB tools/B1-Modellvergleich/vergleich.py --port 8080 --modell qwen4-35b-a3b-strata-compact --profil analyse --runden 3 > reports/qwen4-32k.json
```

Für Dory die drei vorhandenen Profile `dory2-4b-fast-32k`, `dory2-4b-balanced-32k` und `dory2-4b-deep-32k` mit einem, zwei und vier Durchläufen getrennt messen, sofern der direkte lokale Server sie anbietet. Für Bienenelfe `bienenelfe-1-1-75b-32k` im direkten Katalog prüfen. Die gemeinsam genutzten Gewichte von Dory werden nicht verändert. B1-Home und die direkten Dienste können verschiedene Gewichte unter gleichartigen Namen anbieten. Das gilt insbesondere für `chat-default` und die beiden Qwen4-Konfigurationen. Der gemischte AI Hub und seine P40-Ziele sind ausgeschlossen. Das Skript bricht bei erkennbaren Hub-Metadaten oder bekannten P40-Aliasen vor der ersten Inferenz ab. Ein unbekannter Proxy kann seinen tatsächlichen Zielserver verbergen. Nur persönlich geprüfte, direkte lokale Dienste verwenden.

Wenn der Server den Seed oder `chat_template_kwargs` ablehnt, kann der Direktvergleich optional mit `--standard` erfolgen. Dabei entfallen beide Vorgaben. Solche Läufe getrennt auswerten. Kein automatischer Neuversuch bei Überlast, HTTP-Fehler, ungültigem Modell oder Timeout. Die Serverantworten werden weder als Befehle interpretiert noch im Bericht gespeichert.

## 3. Was gemessen wird

| Profil | Verlauf und Parameter |
|---|---|
| schnell | Rollenverlauf wie im kurzen Sprachdialog. Temperatur 0,2, maximal 160 Ausgabetokens, angefordertes `enable_thinking=false`, 45 s Socket-Timeout. Die Rechenfrage läuft mit und ohne Verlauf für Seed 42 und 19. Der Server kann Parameter ignorieren. |
| analyse | Verlauf im JSON der Nutzernachricht wie bei ausführlichen Sprachantworten. 260 Ausgabetokens, 18 s Socket-Timeout. Der Planer erlaubt keine Seeds. Die vier Rechenfälle bleiben als wiederholte Kontrollen enthalten. |
| beide | Kein Streaming, keine Werkzeuge, keine realen Bestandsänderungen, keine Websuche, kein Mikrofon. Die Antworten sind synthetisch veranlasst. |

**Die 18 bisherigen Fälle** bestehen aus 11 Dialogfällen für Folgefragen, Abschweifungen zur Modellidentität, Stilhinweise, Wiederholung, Zahlen, Bauteile und irreführende Notizen sowie 7 Auswahlfällen für fiktive Entscheidungen über ein einziges JSON-Feld. **Der aktive Messplan ergänzt 20 Fälle** aus anderem Verlauf, Bestand, Abfahrt, Verneinung, Stopp, unklarer Frage und irreführenden Quellen. JARVIS prüft die tatsächlichen Rechte weiterhin selbst. Die Auswahlfälle sind kein Nachweis für sicheres Tool-Calling.

Der Bericht enthält Modell-ID, Profil, Einzeldauer in Millisekunden, Prüfbefund und Treffer pro Gruppe. Die Dauer umfasst die vollständige Modellanfrage. Das erste Ergebnis ist gesondert angegeben und fließt auch in den Median ein. Ein erster Aufruf muss kein Kaltstart sein. Ab 20 Werten pro Gruppe wird das 95. Perzentil angegeben. Drei Runden ergeben für den aktiven Messplan 228 gewertete Aufrufe: je 38 Fälle in den Varianten A und B. Die Fälle wiederholen sich, dadurch wächst die Zahl unterschiedlicher Fragen nicht.

- `vollstaendig` beschreibt den Durchlauf. Ein erfolgreicher Programmlauf kann inhaltliche Fehler ausweisen.
- `unter_32768` markiert Fenster unterhalb der Mindestgröße der lokalen Analyse. Für schnelle Modelle sind kleinere Fenster üblich. Bei mehreren Angaben gilt der kleinste Wert. `null` bedeutet, dass keine Größe gemeldet wurde. `unter_64000` bleibt zum Vergleich mit älteren Berichten enthalten.
- `marker_im_rohtext` markiert auch korrekt gepaarte Tags im Inhaltsfeld, um die Verträglichkeit mit JARVIS zu prüfen. Ein separat zurückgegebenes Reasoning-Feld wird ignoriert. Hier wird der Rohtext vor der JARVIS-Bereinigung bewertet. Daraus folgt keine sichtbare Dopplung.
- Die Inhaltsregeln verwenden exakte Werte und einfache Wortmuster. Sie können richtige Varianten verwerfen und falsche Sätze mit dem erwarteten Schlüsselwort akzeptieren. Für die endgültige Wahl deutsche Beispielantworten im jeweiligen lokalen Testclient blind beurteilen.
- Der Test enthält keine produktiven Persönlichkeitsprofile, keine Ausgabeanzeige, keine Stimmprüfung und keine Sprachausgabe. Auch die automatische Routenwahl, Langkontext, Speicherbedarf und Gesamtqualität müssen separat geprüft werden.

## 4. Reihenfolge auf B1

| Aufgabe | Startpunkt | Vergleich |
|---|---|---|
| Kurzer deutscher Dialog | LFM3-1.7B aus B1-Home, optional Qwen2.5 0.5B aus LocalAI als Kontrolle | Vorhandene Gemma-Varianten einzeln, dann Granite 4.2 3B oder Nemotron 3.5 Bolt E2B |
| Planung und Auswertung | Qwen4 35B-A3B mit Strata | Bienenelfe 1.1 IQ2_XS für deutsche Berichte, Dory 2.0 für Logik und strukturierte Antworten |
| Spracherkennung | faster-whisper Small, Vosk Small DE als weitere Referenz | Cohere Transcribe 2 Nano, ggf. Parakeet TDT 0.6B v3 |
| Deutsche Sprachausgabe | Piper Thorsten | NeuTTS Mini 1 und Pocket TTS mit festen deutschen Stimmen |
| Lokale Suche | Multilingual E5-small | EmbeddingGemma 2 in einem separaten Index an denselben Suchanfragen testen |
| Kamera und Etiketten | Qwen3-VL-2B und vorhandene Texterkennung | LFM3-VL-2B mit denselben anonymen Etiketten und Gerätefotos |

**Kontextlimit** der lokalen Qwen4-Referenz ist standardmäßig 65.536 Token. Für die Textanalyse ohne Agent unterstützt B1 auch `B1_ANALYSIS_CONTEXT=32768`. Zusätzliche 32K-Kandidaten lassen sich unabhängig davon vergleichen. Die Referenz verwendet höchstens das tatsächlich gemeldete Fenster. Die kurzen Fälle liefern keinen Nachweis über die Verarbeitungsqualität bei vollem Kontext.

**Speicher und Tempo** für jeden Kandidaten einzeln bei gleicher Last erfassen. Dateigröße, RAM und VRAM sind unterschiedliche Größen. Unter Linux helfen `free -h`, `vmstat 1` und `nvidia-smi` bei der parallelen Beobachtung. Bei dauerhaftem Auslagern oder stockender Sprachausgabe abbrechen. Den Modellnamen, Quantisierung, Laufzeitversion, Kontext, GPU-Auslagerung und ggf. Schleifen dokumentieren. Kalte und warme Durchläufe trennen. Keine Bildgenerierung parallel zum ersten Vergleich.

**Echter Sprachtest** mit Einwilligung lokal und getrennt je Browser und USB-Mikrofon durchführen. Beispiele sind „Ja“, „Nur drei“, „Und morgen?“, „Die zweite“, „BME280“ und eine bewusst wiederholte Formulierung. Zuerst Erkennungsfehler der Wörter zählen, danach akzeptierte und fälschlich akzeptierte Sprecher getrennt messen. Zusätzlich die Zeit vom Ende des Sprechens bis zur ersten hörbaren Antwort, ausgebliebene Antworten und doppelte Wiedergaben erfassen. Nutzerrechte, Echo- und Täuschungsschutz unverändert lassen. Keine reale Aktion im Versuch.

## 5. Auftrag für Codex auf B1

> Vergleiche die lokalen Modelle mit dem eingecheckten Testpaket unter `tools/B1-Modellvergleich/` nach dieser Anleitung. Prüfe zuerst die aktiven Docker-Dienste, deren lokale Modell-IDs, Dateinamen, Quantisierungen und Kontextgrenzen. Trenne den B1-Home-Router von LocalAI. Keine Geheimnisse, echten Gesprächsdaten oder Umgebungsdateien ausgeben. Keine Downloads, Änderungen an Git, Konfiguration, laufenden Diensten oder Freigaben. Prüfe verfügbare Ressourcen und nutze nur vorhandene lokale Inferenzendpunkte mit rein lokaler Ausführung. Starte die Selbsttests und den Katalogabruf. Führe für verfügbare Modelle die passende Testreihe seriell aus, zuerst einen Probelauf und dann drei Runden. Bei Speicherdruck oder laufenden Nutzersitzungen keine weiteren Lasttests. Vergleiche nur identische Profile. Zeige Treffer, Zeitlimits, Marker, typische Antwortzeit, p95 und beobachteten Speicherbedarf. Nenne fehlende Messungen und gib getrennte Empfehlungen für schnellen Dialog und Analyse. Keine automatische Produktivumschaltung.

## Quellen zum Nachprüfen

- [Lokale Modellwahl](../../docs/MODELLMANAGEMENT.md), [Profilzuordnung](../../app/local_profiles.py) und [Sprachdialog](../../app/speakers/commands.py)
- [NVIDIA Dory 2.0](https://huggingface.co/nvidia/NVIDIA-Nemotron-Labs-Dory2.0-4B-GGUF), [NVIDIA Bolt E2B](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E2B-2GB), [Granite 4.2](https://huggingface.co/ibm-granite/granite-4.2-3b) und [Bienenelfe 1.1](https://huggingface.co/Aleph-Alpha/Bienenelfe-1.1-GGUF)
- [Cohere Transcribe 2 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano), [Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3), [NeuTTS Mini 1](https://huggingface.co/neuphonic/neutts-mini-1) und [Pocket TTS](https://github.com/kyutai-labs/pocket-tts)
- [EmbeddingGemma 2](https://huggingface.co/google/embeddinggemma-2) und [LFM3-VL-2B](https://huggingface.co/LiquidAI/LFM3-VL-2B)
