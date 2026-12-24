# B1-Home

B1-Home ist ein eigenständiges Projekt für einen deutschsprachigen, lokalen JARVIS-Assistenten. Starte mit dem kleinen CPU-Chat. Er bleibt auch dann verfügbar, wenn die GPU für eine längere Analyse benötigt wird.

**Projektstand** — Der Docker-Einstieg für den Textchat, Modellreferenzen und die automatisierten Basistests liegen vor. Der [vollständige Codex-Auftrag](CODEX.md) beschreibt die noch auf dem Zielgerät umzusetzende Installation mit Hermes, Strata, Qwen4, Sprachdialog und der konfigurierbaren B1-Anbindung. Die Live-Abnahme auf dem Notebook steht aus.

## Vollständigen Ausbau mit Codex starten

Starte im Projektverzeichnis auf dem Zielgerät eine lokale Codex-Sitzung und übergib ihr den Auftrag. Codex ist ein Entwicklungswerkzeug und wird im späteren Betrieb des Assistenten nicht benötigt.

```sh
codex "$(cat CODEX.md)"
```

Der Auftrag beschreibt auch die Einrichtung des Basischats. Bei einem vorhandenen Checkout ist kein erneutes Klonen erforderlich.

## Nur den schnellen Chat ausprobieren

Voraussetzungen sind ein Linux-Rechner mit einer lokalen Docker Engine, aktuellem Docker Compose v2 und einer POSIX-Shell. Für den Basischat ist keine NVIDIA-GPU erforderlich. Vor der ersten Einrichtung bitte die [Modelllizenz](https://huggingface.co/LiquidAI/LFM3-1.7B-GGUF/blob/main/LICENSE) prüfen.

```sh
./b1 setup
./b1 chat
```

Das Setup bezieht zwei festgelegte Container-Images und die [LFM3-1.7B-Q4_K_M-Datei](https://huggingface.co/LiquidAI/LFM3-1.7B-GGUF/blob/main/LFM3-1.7B-Q4_K_M.gguf) mit rund 1,1 GB. Es prüft SHA-256, erzeugt einen lokalen Schlüssel, startet llama.cpp und fordert eine echte Textantwort an. Der Modellabruf hat ein separates Netzwerk. Für weitere Starts bleiben die lokalen Docker-Volumes erhalten. Der Chat hat keinen veröffentlichten Port und führt keine Befehle aus.

Im Dialog zeigt `/status` den Stand des Basischats. `/neu` leert den Verlauf und `/ende` beendet die Sitzung. Der Modellserver läuft bis zum Stopp weiter. Füge keine Zugangsdaten ein. Die Antworten des Modells sind Hilfestellungen. Prüfergebnisse liefert `./b1 doctor`.

| Befehl | Funktion |
| --- | --- |
| `./b1 ask 'Was prüft ./b1 doctor?'` | Eine Frage bei laufendem Dienst stellen |
| `./b1 doctor` | Lokale Engine, Compose-Datei, optionalen GPU-Hinweis und Textantwort prüfen |
| `./b1 stop` | Nur den CPU-Dienst dieses Projekts stoppen |
| `./b1 start` | Mit den vorhandenen Daten offline starten |
| `./b1 test` | Basistests im Python-Container ohne Modell ausführen |
| `B1_FAST_THREADS=3 ./b1 chat` | Mit anderer Anzahl CPU-Threads starten |

## Vorgesehene Rollen

| Aufgabe | Ziel im fertigen System |
| --- | --- |
| Setup und normale Unterhaltung | `chat-default` · LFM3-1.7B auf der CPU |
| Analyse und freigegebene Werkzeuge | Hermes Agent → `chat-quality` → Qwen4-35B-A3B unter Strata |
| Lokaler Sprachdialog | „Hey Jarvis“, Faster-Whisper Small und Piper auf der CPU |
| KI-Schnittstelle | [B1 AI Hub](https://github.com/B1-Mordred/localAIcentre/blob/05ae0e9161849b91e2f6357bbf144781ad6376a0/docs/api.md) als Protokoll mit lokalem Ziel |

Die [Modellreferenzen](config/models.json) enthalten für den späteren Strata-Ausbau beide Shards. Ihr Download gehört nicht zum CPU-Setup. Quellen für die Installation sind [llama.cpp](https://github.com/ggml-org/llama.cpp/pkgs/container/llama.cpp/1835285058?tag=server-b13681), [LiquidAI](https://huggingface.co/LiquidAI/LFM3-1.7B-GGUF), [Strata](https://github.com/Niko1221/Strata/blob/v0.2.41/docs/DOCKER.md) und [Hermes Agent](https://github.com/NousResearch/hermes-agent/tree/v1.1.0).
