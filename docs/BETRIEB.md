# Betrieb auf B1

## Aufbau

### Abnahme nach Aktualisierungen

Vor und nach einem Wechsel die bisherige Dienstwahl, die vollständigen Container-
und Image-IDs, den Gesundheitszustand und die Neustartregeln vergleichen. Den
Bestand auf das konkrete Compose-Projekt und dessen Installationsordner begrenzen.
Wechselt eine Kennung während der Abfrage, die gesamte Stichprobe wiederholen.
Bei anhaltender Abweichung die Umstellung aussetzen. Die Startseite und die
Übereinstimmung der Anwendungsdateien separat prüfen.

Bei Hermes und Strata besonders auf die Neustartregel achten. Der ausgelieferte
Stack begrenzt die Versuche nach einem Fehler. Eine vor Ort genehmigte Regel
`unless-stopped` kann bei einer Neuerstellung verloren gehen, auch wenn die
Compose-Prüfsumme gleich bleibt. Die tatsächlich aktive Regel am Container
vergleichen und bei Abweichung die Abnahme offenlassen. Nach einem regulären
Systemstart die lokale Analyse und die Dienstgesundheit erneut prüfen. Manuell
angehaltene Dienste bleiben angehalten.

Die lokale Abnahme mit `./b1 smoke` prüft zuerst den Dienststatus. Meldet
Web beim Start einen Dienst als noch nicht bereit, wartet die Prüfung
einmal knapp über die vier Sekunden des Statuscaches hinaus und liest dann
den gesamten Status erneut. Bleibt ein Dienst unerreichbar, schlägt die
Abnahme fehl. Chat, Sprach- und Werkzeugaufträge werden dabei nicht wiederholt.

### Wenn die Analyse auf die GPU wartet

Unter **Einstellungen → System → Analyse** zeigt JARVIS bei blockiertem
Start **Wartet auf GPU**. Der CPU-Kurzchat bleibt verfügbar. Die lokale
Analyse startet von selbst, sobald die Prüfung erfolgreich ist. Eine
abgewiesene Frage musst du erneut stellen. Ein bereits im Router wartender
Auftrag hat eine begrenzte Wartezeit. Nach einem Abbruch läuft die
Bedarfsmeldung innerhalb von 20 Sekunden aus. Der erste Start der Installation
prüft auch ohne Auftrag weiter.

Vor jedem Laden und Wiederaufwecken prüft Strata unter der Sperre des
Bilddiensts den aktuell nutzbaren Grafikspeicher der ersten GPU.
Die Startsteuerung verwendet auch für 32K vorsichtshalber den bisherigen
Richtwert des 64K-Profils auf B1 von 4.608 MiB
zuzüglich der vorhandenen Reserve aus `B1_VRAM_RESERVE`. Mit der
Standardreserve von 1.024 MiB müssen mindestens 5.632 MiB frei sein.
Das ist ein Richtwert für dieses Profil. Treiber und Laufzeit können den
tatsächlichen Verbrauch beeinflussen.

Bei fehlender Messung oder zu wenig Speicher gibt die Steuerung die Sperre
frei und misst nach fünf Sekunden erneut. Währenddessen bleibt die Analyse
in der Bereitschaftsprüfung offen. Wenn der Bilddienst die Sperre hält,
wird sie nach einer Sekunde erneut angefragt. Ein Ladefehler mit Exitcode 6
führt nur dann zum Warten, wenn eine neue Messung zu wenig freien Speicher
bestätigt. Andere Startfehler bleiben sichtbar.

Die Sperre koordiniert B1-Home und seinen lokalen Bilddienst. Ein
unabhängiger Scheduler kann nach der Messung selbst GPU-Speicher belegen.
Plane große Aufgaben auf derselben GPU deshalb nacheinander. Prüfe bei
anhaltendem Warten die Belegung, die Verfügbarkeit des GPU-Sensors und die
eingestellte Reserve. B1-Home beendet keine fremden Prozesse und überträgt
keinen Auftrag an andere Rechner.

### Optionaler Vorrang für lokale Arbeit

Ein gesondert eingerichteter Betreiberprozess auf demselben Rechner kann
anhand der Änderungszeiten von `.local/demand/analysis` und
`.local/vision/gpu/request` erkennen, wann JARVIS die GPU braucht.
Er darf keine Eingaben, Bilder oder Anmeldedaten auswerten. Im Lieferumfang
ist kein Hostdienst enthalten. Die Container erhalten weder einen Zugriff
auf fremde Prozesse noch einen Docker-Socket.

Der Betreiberprozess kann mit einer leeren Datei `priority.ready` in
`.local/meter` und `.local/vision/gpu` melden, dass er für andere
lokale Rechenaufträge vorübergehend Platz schaffen kann. Die Analyse
wartet dann beim Start auf Bedarf. Der Bilddienst misst bei knapper GPU
bis zu sechs Sekunden lang nach. RAM-, Akku-, Rechte- und Auftragsgrenzen,
die GPU-Sperre und die Messung des tatsächlich freien Speichers gelten
weiterhin. `priority.release` in `.local/meter` bittet eine bereits
geladene Analyse, ihren Speicher im Leerlauf vorzeitig freizugeben.
Beide Hinweise verfallen nach fünf Sekunden. Mit
`B1_GPU_IDLE_SECONDS=0` bleibt Strata im Dauerbetrieb und ignoriert diese
Hinweise. Der Betreiberprozess muss vor dem Pausieren fremder Arbeit im
frischen Messwert `.local/meter/gpu.json` den Wert `yieldOnIdle=true`
prüfen. Ohne die Zusage darf er keine fremden Aufträge auslagern. Eine neue Anforderung hat
Vorrang vor der Freigabe. Ohne Hinweise gelten die üblichen Start- und
Ruhezeiten. Eine fremde Anwendung darf erst wieder anlaufen, wenn die
gemeinsame Sperre frei ist und der Grafikspeicher dafür ausreicht.

### Dienste

Die Weboberfläche und der optionale ALSA-Dienst nutzen dieselbe Sitzungs- und Sprachlogik. Der Terminaldialog über `./b1 chat` spricht direkt mit dem CPU-Dienst und bleibt selbst während der Einrichtung verfügbar.

```mermaid
flowchart TD
    B["Browser auf B1"] --> E["Loopback 127.0.0.1"]
    E -->|Unix-Socket| W["Lokale Oberfläche"]
    A["ALSA optional"] --> W
    W --> K["Projektgedächtnis auf B1"]
    K --> P["Aufgabenplaner"]
    P -->|Keine Werkzeuge| R
    W -->|Unix-Socket| U["Dokumente und Anwendungen"]
    W -->|Geprüfte Bilder| QV["Qwen3-VL auf CUDA oder CPU"]
    W -.-> Z["GitHub nach Freigabe"]
    W -.-> M3["Mail, CalDAV und Home Assistant nach Freigabe"]
    T3["Terminalfreigabe auf B1"] -->|Einmalauftrag| W
    K -->|Unix-Socket| D["E5 auf CPU"]
    K -->|Schrittkennungen| L["Isoliertes Prüflabor"]
    W --> V["Sprache auf CPU"]
    W -->|Kurzchat| R["Inferenz-Router"]
    W -->|Analyse| H["Hermes"]
    H -->|Leserechte| M["Status und Hilfe"]
    H --> R
    R --> F["LFM3 auf CPU"]
    R --> G["Strata mit Qwen4"]
    R -.-> X["Externer Modelladapter optional"]
    W -->|Suchbegriffe| S["Recherche"]
    S --> T["Suchanbieter und öffentliche Seiten"]
```

Die `entry`-Instanz veröffentlicht nur die Oberfläche auf Loopback. Ihr einziger Anwendungsweg führt über einen Unix-Socket zum Webdienst. Die KI-Dienste liegen auf internen Compose-Netzen. Downloads laufen über kurzlebige Installationscontainer. Nur der optionale Modelladapter erhält eine Verbindung zum konfigurierten externen KI-Ziel. Der getrennte Recherchedienst teilt ein internes Netz mit der Oberfläche und erhält zusätzlich ein ausgehendes Netz. Er besitzt weder Modell- noch Login-Schlüssel, keinen Zugriff auf Notizen, Gedächtnis oder Skills und keinen Docker-Socket. Die Begrenzung auf lesende HTTPS-Abrufe setzt der Dienst selbst um. Sie ist keine separate Hardware-Firewall.

Der [Arbeitsbereich](ARBEITSBEREICH.md) läuft auf B1 mit dem Ordner `.local/workspace` und dem zusätzlichen Dienst `studio`. Der Dienst verarbeitet Eingaben ohne Netzwerk und ohne Zugriff auf Projektordner, Zugangsdaten oder Datenbanken. Der Webdienst prüft Pfade und Freigaben. Der optional freigeschaltete GitHub-Dienst `forge` erhält einen eigenen Netzwerkzugang und ausschließlich seinen GitHub-Schlüssel. Der ebenfalls optionale Dienst `connect` erhält ausschließlich das freigegebene Profil für Mail, CalDAV oder Home Assistant. Siehe [Phase 12](PHASE-12.md). Mit `./b1 offline` starten die bereits installierten lokalen Dienste ohne die externen Adapter.

Die [Bildverarbeitung](PHASE-13.md) nutzt den Dokumentendienst für die sichere Aufbereitung. Die Container `vision` und `vision-cuda` haben kein Netzwerk. Sie starten das Modell nur bei Bedarf. Der separate Bildpfad bleibt bei externer KI gesperrt.

## Suche

`B1_WEB_ENABLED=true` erlaubt Suchen ohne Nachfrage. Der Modus Web sendet jede kurze Eingabe an den Leser. Im Automatikmodus muss ein Suchauftrag erkennbar sein. „Suche nach …“ ist auch über das Mikrofon möglich. `/web` hat vor der automatischen Routenwahl Vorrang. Beim Ausfall des Lesers meldet JARVIS den Fehler. Es wird keine aktuelle Antwort erfunden.

1. Nur die aktuelle Suchanfrage wird freigegeben. Maximal 240 Zeichen. Adressen mit Schema, erkennbare lokale IPs, Mailadressen und typische Schlüssel werden abgewiesen. Die Prüfung erfasst nicht alle vertraulichen Angaben. Auch ein selbst genannter Name kann privat sein.
2. Für die Standardsuche gelten die folgenden Grenzen. Für `/recherche` und Beobachtungen gelten die [erweiterten Grenzen](JARVIS-2.md). Der Anbieter liefert Kandidaten. Der Leser besucht höchstens drei Treffer per GET, jeweils mit höchstens zwei erneut geprüften Weiterleitungen. Er verwirft ungeeignete MIME-Typen und komprimierte Antworten. Pro Seite werden höchstens 768 KiB ausgewertet. Zeitlimit je Recherche 24 Sekunden, höchstens zwölf Anfragen pro Minute.
3. Der DNS-Resolver übergibt ausschließlich geprüfte öffentliche IPv4-Adressen an den Verbindungsaufbau. Lokale DNS-Antworten, IP-Literale, Zugangsdaten in URLs, HTTP und fremde Ports werden verworfen. TLS bleibt aktiv. Der Client übernimmt keine Proxy-Einstellungen und speichert keine Cookies.
4. Eine Textauswahl entfernt u. a. Skripte und typische Befehlsmuster. Treffer dürfen trotz dieser Filter falsch, manipuliert oder unvollständig sein. Der wichtigste Schutz ist die Trennung von Modell und Auszügen. Die Oberfläche erzeugt nur Textknoten und explizite HTTPS-Quellenlinks. Wer einem Link im normalen Browser folgt oder Inhalte selbst in den Chat kopiert, verlässt diese Trennung.

Für den optionalen [Brave-Suchanbieter](https://api-dashboard.search.brave.com/app/documentation/web-search/get-started) den Schlüssel mit einem lokalen Editor in `.local/keys/search-token` speichern. Nur eine Zeile, keine Anführungszeichen. Danach `chmod 600 .local/keys/search-token` und `./b1 web-reload` ausführen. Die leere Datei aktiviert wieder die schlüssellose Suche. Das API-Token wird nur an den festen Brave-Endpunkt gesendet. Eine Änderung von `B1_WEB_ENABLED` wird mit `./b1 start` übernommen.

## Modellzugang

Die [lokale Modellverwaltung](MODELLMANAGEMENT.md) beschreibt Kontextfenster, automatische Vergleiche, Zusatzgewichte und die getrennten Dienste auf B1. Sie erfordert keinen externen Adapter.

Standard ist das [B1 AI Hub Chat-Protokoll](https://github.com/B1-Mordred/localAIcentre/blob/05ae0e9161849b91e2f6357bbf144781ad6376a0/docs/api.md). Der interne Router unterstützt `GET /v1/models` und `POST /v1/chat/completions` unter `http://router:8080` mit Bearer-Authentifizierung, JSON und SSE. Er ist kein Modell-Downloadserver. Die lokale Oberfläche nutzt `chat-default` und Hermes `chat-quality`. Der Router liest die Modell-ID von Strata aus. Wenn mehrere IDs angeboten werden, muss `B1_STRATA_ID` die richtige ID auswählen. Die allgemeine Werkzeugsuche von Hermes ist deaktiviert. Der Router prüft auch die vom Modell vorgeschlagenen Aufrufe einschließlich zusammengesetzter Streaming-Fragmente. Die zwei zugelassenen Hermes-Werkzeuge heißen `mcp__b1__b1_status` und `mcp__b1__b1_help`.

**Externe KI bleibt bei der Ersteinrichtung aus.** Nur für eine spätere, bewusste Umschaltung der Analyse gelten die folgenden Schritte.

1. In `.env` die Basisadresse als `B1_REMOTE_URL=https://hub.example.org/v1` und die externe Modell-ID als `B1_AGENT_MODEL=chat-quality` setzen. Die Beispieladresse durch das eigene Ziel ersetzen. Als `B1_API_PROFILE` entweder `b1-hub` oder `openai` wählen. `B1_TIMEOUT` gilt in Sekunden. Nur einen Endpunkt mit ausreichendem Kontext, Chat-Completions, Streaming und Werkzeugunterstützung verwenden.
2. Das Token in `.local/keys/remote-token` speichern. Beim B1-Hub die Berechtigungen `models:read` und `inference:write` verwenden. Eine eigene CA ist unter `.local/keys/ca.pem` möglich. Nur dem Besitzer Zugriff gewähren.
3. `./b1 remote-on` fordert die Bestätigung des konfigurierten Ziels. Die Analyse überträgt ab dann die Anfrage samt relevantem Dialogkontext und ggf. Ergebnissen der lokalen Statuswerkzeuge. Im B1-Profil unterbindet `b1_tools: []` zusätzliche serverseitige Werkzeuge. Der Kurzchat bleibt lokal. Solange ein externer Adapter aktiv ist, sind für die gesamte Weboberfläche Abruf, Speicherung und Skill-Lernen deaktiviert. Bereits gespeicherte Inhalte bleiben auf B1.
4. `./b1 remote-off` entfernt den Adapter und startet wieder lokal. Eventuelle abweichende Modellaliase in `.env` vor der nächsten Abnahme zurücksetzen. Bei Nichterreichbarkeit gibt es keinen automatischen Anbieterwechsel.

## Speicherorte und Sicherung

Vor einem Update die [Updatesicherung mit Rückweg](UPDATESICHERUNG.md) und das [Dateninventar](SICHERUNGSINVENTAR.md) beachten.

| Ort | Inhalt |
| --- | --- |
| `.env` und `.local/keys` | Lokale Konfiguration und vertrauliche Zugänge |
| `.local/state/notes.sqlite` | Explizit bestätigte Notizen und Erinnerungen |
| `.local/state/memory.sqlite` | Lokale Angaben, Auszüge, Vektoren, Erfahrungen, Skills, Index, Graph, Aufträge, Regeln, Hinweise und Prüfwerte |
| `.local/workspace` | Originaldateien und Projektergebnisse. Separat sichern |
| `.local/assets` und `.local/strata` | Modellquellen, Prüfsummen und Stratas aufbereitete Dateien |
| `.local/progress` und `.local/reports` | Installationsfortschritt und lokale Testmessungen |
| Docker-Volumes `small` und `credentials` | CPU-Modell und dessen interner Zugang |
| `.local/backups` | Verschlüsselte neue Sicherungen mit Dienstschlüsseln. Altsicherungen gesondert schützen |
| `.local/vault/master` | Hauptschlüssel, getrennt sichern. Ohne ihn sind verschlüsselte Datenbanken nicht lesbar |

„Neues Gespräch“ beendet den aktiven Dialog und wechselt die flüchtige Hermes-Sitzung. Geeignete Texteingaben und Antwortauszüge bleiben standardmäßig 90 Tage im lokalen Archiv. Dauerhafte Angaben und Skills bleiben bis zur Änderung oder Löschung. Notizen und Termine haben eine eigene Datenbank. Die [Anleitung zu Gedächtnis und Skills](GEDAECHTNIS.md) beschreibt den privaten Modus und die Datenpflege. Schütze das gesamte Benutzerkonto, die lokalen Docker-Rechte und die Sicherungen.

Die [Umstellung und Wiederherstellung](JARVIS-2.md) beachten. Vor Aktualisierungen `./b1 backup` ausführen, die ausgegebene ID und den aktuellen Commit notieren. Für eine unabhängige Sicherung die Daten geschützt auf einen eigenen Datenträger kopieren. Nach einer Wiederherstellung auch die wiederhergestellten Terminregeln und Projektfreigaben prüfen. Für einen ersten Start ohne automatisierte Aufgaben kann `B1_AUTOMATION_ENABLED=false ./b1 start` verwendet werden. Der lokale Snapshot umfasst die Einstellungen, Schlüssel unter `.local/keys` sowie Notizen und Gedächtnis. Stimmprofile, Browserkopplungen und Arbeitsdateien sind von dieser regulären Sicherung ausgenommen. Ältere Sicherungen ohne Gedächtnisdatei lassen das aktuelle Gedächtnis beim Wiederherstellen unverändert. Eine Löschung im laufenden System bereinigt keine Sicherungen. Er enthält weder Images noch Gewichte oder Docker-Volumes.

Für eine eingerichtete Installation zuerst die aktuelle Version und die Änderungen prüfen. Den getesteten Nachfolger festhalten, alte Anwendungsimages sichern und alle betroffenen Schreiber anhalten. Der geprüfte [Updateablauf](UPDATESICHERUNG.md) sichert im Schritt `transfer` die Einstellungen unmittelbar vor dem Versionswechsel und übernimmt sie direkt danach einschließlich der vollständigen `.env`. Erst nach bestandenem Vergleich starten. Im selben Betriebsmodus wieder starten. `./b1 restore ID` ist für eine gesonderte manuelle Datenwiederherstellung vorgesehen. Es erhält gegenwärtige Einstellungen und Dienstschlüssel, berücksichtigt Sperren und erfordert die erneute Bestätigung von Freigaben. Frühere Einstellungen und Schlüssel lassen sich mit `./b1 backup-recover ID` ausschließlich in einem privaten, inaktiven Verzeichnis bergen.

## Offline-Import

Bei gewöhnlichen Neustarts reicht `./b1 start`. Ein frischer Offline-Import setzt lokal bereitgestellte Docker-Images für genau diesen Stand voraus. Dazu gehören die gebauten Images `b1-home-web:3`, `b1-home-studio:3` und `b1-home-voice:1` sowie die per Digest referenzierten Images für Python, llama.cpp, Hermes und die passende Strata-Variante. Für die Bildanalyse mit CUDA kommt das in `stack.yaml` festgelegte `server-cuda`-Image hinzu. Bei `B1_VISION_GPU=off` genügt die CPU-Variante. Vorab prüfen, ob Docker die genauen Digests lokal auflösen kann. Das Installationsskript führt im Importmodus weder Pull noch Build aus.

Lege die LFM3-Datei mit ihrem Originalnamen direkt in `.local/import`, beide GGUF-Dateien von Qwen4 mit ihrem jeweiligen Dateinamen in `.local/import/gpu` und die Sprachdateien mit den relativen Schlüsseln aus [voice.json](../config/voice.json) unter `.local/import/voice` ab. Für die lokale semantische Suche gehören `model_quantized.onnx` und `tokenizer.json` gemäß [embeddings.json](../config/embeddings.json) direkt nach `.local/import/embeddings/`. Für Phase 13 sind `model.gguf` und `projector.gguf` nach [vision.json](../config/vision.json) unter `.local/import/vision/` erforderlich. Der CPU-Import muss für die Gruppe 65532 im Container lesbar sein. Die private Projektwurzel `.local` bleibt auf dem Host für andere Benutzer gesperrt. `./b1 offline-import` startet ohne Recherchedienst. Setze `B1_WEB_ENABLED=false` in `.env`, wenn das so bleiben soll.

## Fehler eingrenzen

| Symptom | Nächster Schritt |
| --- | --- |
| Kurzchat startet nicht | Lokalen Docker-Kontext, Zugriffsrechte, freien Platz und Modellprüfsumme prüfen. `./b1 setup` wiederholen |
| Analyse fehlt | `./b1 doctor` ausführen. Treiber, GPU-Containerzugriff, beide Shards, laufendes Packen und Modell-ID prüfen |
| Speicher knapp | Mit einem Slot beginnen. VRAM-Reserve erhöhen, `B1_KV=q4_0` testen und Messungen vergleichen. Bei Bedarf `B1_FAST_THREADS` reduzieren |
| Sprachdienst fehlt | Platz und Vollständigkeit der Sprachmodelle prüfen. Nach abgebrochenem Download `./b1 install` wiederholen |
| Kein Ton oder kein Mikrofon | Loopback-Adresse, Audiofreigabe und Gerätauswahl prüfen. Optionalen Listener beenden. Im Browser den Tab aktiv halten |
| Nur Worttreffer oder ausstehende Skill-Prüfungen | Projekt, privaten Modus und Eingabequelle prüfen. `./b1 memory-check` aufrufen. Bei fehlendem Encoder `./b1 install` wiederholen. Auf die nächste Leerlaufphase warten und die Ansicht aktualisieren |
| Suche liefert nichts | `./b1 web-check` prüfen. Sperren, Suchanbieter, DNS und HTTPS kontrollieren. Optional Brave konfigurieren |
| Port belegt | `B1_PORT` in `.env` anpassen und `./b1 start` ausführen. Nur die ausgegebene Loopback-URL verwenden |

Die Tests auf B1 liefern lokale Berichte. Die Tokenrate in `./b1 smoke` teilt die Antworttoken durch die gesamte Dauer einschließlich Promptverarbeitung. Der erste sichtbare Text wird getrennt gemessen. Keine CI-Werte als Gerätebenchmark verwenden.
