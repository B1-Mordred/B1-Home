# Modellversorgung auf B1

## So prüfst du den Stand

Bei einem regulären Start prüft JARVIS die konfigurierten Modellgruppen. Unter **Einstellungen → System** erscheint bei fehlenden oder ungültigen Dateien eine Modellwarnung. Unter **Projekte → System → KI-Kontrollzentrum** findest du den Stand der letzten Dateiprüfung und die tatsächlich erreichbaren Spracherkenner. Die Konsole meldet auch Fehler vor dem Start der Oberfläche. Bei laufender Modellverwaltung liefert `./b1 model-status` den letzten Dateistand im Feld `supply`.

Ein vorhandenes Modell kann im Leerlauf entladen sein. Die Erreichbarkeit des Sprachdienstes, erfolgreiche Vergleiche und die bevorzugte Auswahl sind getrennte Schritte. Die [Sprachqualifizierung](JARVIS-14.0.md) setzt weiterhin geeignete Eingaben, persönliche Freigaben, ausreichende Ressourcen und die wirksame Autonomiestufe voraus.

## Wie Dateien nachgeliefert werden

1. Verwende dein bisheriges Startprofil. Beim Start prüft JARVIS vorhandene Dateien anhand der hinterlegten SHA-256. Die Prüfung großer Dateien kann den Start verlängern.
2. Für fehlende Dateien prüft JARVIS zuerst den lokalen Import und danach genau die zur Prüfsumme passende Datei im lokalen B1-Hub unter `/srv/b1-ai-hub/models/blobs/`. Der Hub bekommt keine Anfragen. Es gibt keine Suche außerhalb der vorgesehenen Pfade. JARVIS kopiert die Dateien und prüft sie vor der Veröffentlichung. Änderungen im Hub verändern die kopierten Dateien nicht.
3. Ohne Freigabe endet die automatische Beschaffung hier. Prüfe bei Bedarf den Status am lokalen B1-Terminal. Für den Bezug über die geprüften Quellen verwende einmalig `allow`. Mit `off` sperrst du künftige Abrufe. Bereits vorhandene Dateien bleiben erhalten.

```sh
./b1 model-sources status
./b1 model-sources allow
./b1 model-sources off
```

Die drei Befehle sind Einzelaktionen. Die Freigabe selbst startet keinen Download. Sie gilt für den gesamten aktuellen Modellkatalog dieser Installation. Sie liegt mit privaten Dateirechten in `.local/model-sources` und bleibt bei einem Update mit demselben Katalog erhalten. Änderungen am Katalog und der Verlust dieser Datei sperren den Bezug. Gib ihn dann nur nach Prüfung erneut frei. Eine laufende Übertragung kann noch enden.

Bei `./b1 start` und der Installation dürfen die vorhandenen Installationscontainer nach Freigabe fehlende Dateien von den festgelegten Hugging-Face-Revisionen und dem versionierten openWakeWord-Release bei GitHub beziehen. Dabei sehen die Quellen die angefragten Modelldateien und die Netzwerkadresse. Dialoge, Audiodaten und Zugangsdaten werden nicht mitgesendet. Die Inferenz bleibt lokal. `./b1 offline`, seine Offline-Varianten, die darauf basierenden Webprofile, `offline-import` und `B1_IMPORT_ONLY=1` sperren den externen Modellbezug auch bei erteilter Freigabe. Die Freigabe betrifft nur Modellgewichte und Begleitdateien. Der gesonderte Aufbau von Docker-Images und die Installation von Paketen bleiben getrennt.

## Was wird benötigt?

| Funktion | Aktivierung | Pfad unter `.local/import/` |
|---|---|---|
| LFM3 für den Kurzchat | Basisdienst | GGUF-Dateiname aus [models.json](../config/models.json) direkt im Importverzeichnis |
| Qwen4 für Strata | Lokale GPU-Installation | `gpu/` mit den beiden GGUF-Dateinamen |
| Whisper, Piper und Aktivierungswort | Eingerichteter Sprachdienst | `voice/` gemäß [voice.json](../config/voice.json) |
| Weitere Piper-Stimme | `./b1 voices-install` oder bereits installiert | `voices/` gemäß [voices.json](../config/voices.json) |
| Cohere Nano | `B1_ASR=nano` oder `auto` | `cohere/nano/` |
| Cohere 2B | `B1_ASR=auto` | `cohere/2b/` |
| Mehrsprachige E5-Suche | Gedächtnis aktiviert | `embeddings/` gemäß [embeddings.json](../config/embeddings.json) |
| Qwen3-VL mit Projektor | Bildanalyse aktiviert | `vision/` gemäß [vision.json](../config/vision.json) |

`B1_ASR=whisper` wählt beide Cohere-Modelle ab. Jeder Cohere-Satz benötigt genau die zehn Dateien aus dem [Katalog](../config/cohere.json), einschließlich `alignment_tokenizer/`. Der [isolierte Cohere-Dienst](JARVIS-11.5.md#cohere-optional-offline-bereitstellen) benötigt zusätzlich sein vorbereitetes Image. Bei fehlendem Nano oder nicht bereitem Dienst bleibt Whisper die lokale Reserve. Ein nicht verfügbarer 2B-Erkenner verhindert den Einsatz von geprüftem Nano nicht.

## Warnungen beheben

- **Fehlt**. Prüfe die ausgewählte Funktion, das Importverzeichnis und die Freigabe. Stelle nur die vorgesehenen Dateien bereit. Beim nächsten Start prüft JARVIS erneut.
- **Dateisatz ungültig**. Prüfe die angezeigte Gruppe auf falsche Versionen, Links oder zusätzliche Dateien. Der automatische Abgleich überschreibt vorhandene Dateien nicht. Sichere abweichende Dateien getrennt und prüfe sie vor einer manuellen Korrektur.
- **Bereitstellung fehlgeschlagen**. Prüfe lokalen Speicherplatz, Zugriffsrechte und bei erteiltem Onlinezugriff die Erreichbarkeit der Quelle. Ungeprüfte Inhalte werden nicht als neue Modelldatei veröffentlicht.
- **Nicht verfügbar**. Prüfe den lokalen Dienst und sein Image. Für selbst freigegebene GGUF-Modelle und externe Dienstprofile gibt es keine automatisch erlaubte Ersatzquelle. Prüfe diese unter [Modellmanagement](MODELLMANAGEMENT.md).

Die Dateiprüfung läuft beim Start und bei der Installation. Im laufenden Dialog ruft JARVIS keine Modellquellen auf. Nach einer Korrektur das bisherige Startprofil erneut verwenden. Ein Versionswechsel setzt weder einen Sprachvergleich noch eine neue Aufnahme voraus.
