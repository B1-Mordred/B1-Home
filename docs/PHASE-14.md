# JARVIS 4.0 · Räume und lokale Kameras

Für die zusätzlichen Kamerarechte, Raumauskünfte und den freiwilligen Gesichtsabgleich ab Version 4.5 siehe [Situationsbewusstsein](JARVIS-4.5.md).

Hier geht es um interaktive Kameraansichten. Für den separat freigegebenen Audiobetrieb ohne offenen Browser gilt die [Anleitung zu JARVIS 4.2](JARVIS-4.2.md#dauerbetrieb-ohne-browser).

Unter **Arbeit → Räume** kannst du bis zu vier Kameras gleichzeitig öffnen, in einen Raum sprechen, Kamerapositionen anfahren und JARVIS Bilder auswerten lassen. Jede Verbindung erfordert eine Auswahl und eine Bestätigung. Sie endet nach spätestens 15 Minuten. Der Arbeitsbereich muss sichtbar bleiben. Beim Start sind alle Kameras gesperrt.

**Sofort stoppen** kannst du über „Privatsphäre · alle Kameras stoppen“. Die Taste beendet auf B1 sämtliche Raumverbindungen und entzieht alle aktuellen Freigaben, auch in anderen Sitzungen. Mit `./b1 cameras-off` stoppst du die beiden Kameradienste und löschst die Freigabe auf dem Rechner. Die Kameras selbst bleiben eingeschaltet. Prüfe eigene SD-Aufzeichnungen, Cloudfunktionen und Herstellerzugriffe separat.

## Erste Einrichtung auf B1

Vorausgesetzt sind ein lokaler B1-Home-Betrieb auf Linux x86_64, Docker Engine mit Compose v2 und BuildKit, aktiviertes Gedächtnis und der Arbeitsbereich. Für eine Neuinstallation zuerst der [Installationsanleitung](../README.md) folgen. Auf einer bestehenden Installation lokale Änderungen erhalten, den aktuellen Stand übernehmen und vor dem Umstieg die bestehende Sicherung prüfen.

1. Ermittle die feste IPv4-Adresse der Kamera im Router. Aktiviere ONVIF und RTSP am Gerät, soweit nötig. Nutze ein eigenes lokales Konto mit den benötigten Rechten. Erlaube im Kameranetz nur die benötigten Verbindungen von B1. Kamera und B1 sollten dieselbe Uhrzeit haben.
2. Baue die optionalen Images einmal mit `./b1 cameras-install`. Der Befehl aktualisiert auch Web- und Sprachdienst und prüft das Medien-Image an einer simulierten Kamera. Für die Beschaffung der Images, Pakete, von go2rtc und der Modellgewichte ist einmal ein Internetzugang oder ein vorbereiteter Docker-Bestand erforderlich. Es erfolgt kein Kontakt zu deinen Kameras.
3. Lege die lokale Konfiguration an. Die folgenden Befehle erhalten eine bereits vorhandene Datei.

```sh
./b1 configure
test -e .local/cameras.json || install -m 600 config/cameras.example.json .local/cameras.json
```

Bearbeite `.local/cameras.json` in einem lokalen Editor. Ersetze Beispieladresse, Ports, Benutzer und Kennwort. Starte für die erste Probe mit der vorgegebenen Berechtigung `["video"]`. Die Datei enthält ein Klartextkennwort. Sie bleibt im geschützten Verzeichnis `.local`, außerhalb von Git, Docker-Build-Kontext und regulären B1-Sicherungen. Bewahre die Daten separat geschützt auf.

4. Führe `./b1 cameras-on` aus. Vergleiche die angezeigten Ziele und bestätige mit `FREIGEBEN`. Die Freigabe ist an den genauen Dateiinhalt und die Liste der Netzwerkziele gebunden. Der Befehl startet den Betrieb ohne externe Adapter, mit lokaler Kameraverbindung. Die laufende Anwendung übernimmt Dateiänderungen erst nach einer erneuten Freigabe. Stoppe vor Änderungen mit `./b1 cameras-off`.
5. Öffne [B1-Home](http://127.0.0.1:8787) und melde dich mit dem Code aus `./b1 login` an. Öffne **Arbeit → Räume** im passenden Projekt. Der Code schaltet die Auswahl für drei Minuten frei. „Funktionen prüfen“ liest ONVIF-Profile, PTZ-Hinweise, Anzahl der Presets und die per RTSP angebotenen Spuren. Die Probe beendet die Verbindung vor dem Start der Wiedergabe.
6. Markiere nur die gewünschten Funktionen, kontrolliere die Stufe und bestätige die angezeigte Auswahl. Für eine weitere Kamera in derselben Ansicht das Gerät wechseln und die Freigabe wiederholen. Die Sprechtaste aktiviert das Browsermikrofon nur beim Halten, höchstens 30 Sekunden. Für eine reine Durchsage nur den Lautsprecher wählen.

### Startarten

| Befehl | Wirkung |
| --- | --- |
| `./b1 offline-cameras` | Start aus lokalen Images mit freigegebenen Kameras. Öffentliche Suche, externe KI, GitHub und persönliche Adapter bleiben aus. Keine Downloads. |
| `./b1 offline` | Start ohne externe Adapter und ohne Kameradienste. Die lokale Dateifreigabe bleibt für einen späteren Kamerastart erhalten. |
| `./b1 start` | Start gemäß der Konfiguration, einschließlich freigegebener Adapter. Externe KI sperrt die Kameras. |
| `./b1 cameras-test` | Sechs lokale Medientests im bereits gebauten Image. Kein Zugriff auf Geräte oder Zugangsdaten. |
| `./b1 cameras-off` | Dienste stoppen und Dateifreigabe löschen. Beim nächsten Start verschwindet auch der Menüpunkt. |
| `./b1 stop` | Gesamten B1-Stack anhalten. |

Für einen Rechner ohne Internet auf einem vorbereiteten Linux-amd64-Rechner desselben Stands die Images erstellen. Übertrage zusätzlich zum [bestehenden Offline-Bestand](BETRIEB.md#offline-import) die drei aktualisierten Images. Das Beispiel speichert nur Docker-Images. Reale Zugangsdaten bleiben am Zielrechner.

```sh
./b1 cameras-install
docker image save -o b1-rooms.tar b1-home-web:3 b1-home-voice:1 b1-home-cameras:4
```

Auf B1 mit `docker image load -i b1-rooms.tar` laden. Bei einer Erstinstallation zuerst den restlichen Bestand mit `./b1 offline-import` einrichten. Anschließend `./b1 cameras-test` und die Schritte zur lokalen Freigabe ausführen. Für den laufenden Betrieb braucht B1 weder einen öffentlichen Dienst noch eine zweite KI-Maschine. Bei einer konkreten Kamera kann die Ersteinrichtung durch den Hersteller eine App erfordern.

## Geräteliste und Berechtigungen

Die Liste enthält höchstens 16 Einträge. `id` muss eindeutig sein. Das Feld `project` muss einschließlich Groß- und Kleinschreibung mit dem aktuellen B1-Projekt übereinstimmen. `room` benennt den Raum. Beispiel für eine kontrollierte Gegensprechanlage mit PTZ nach der ersten Probe:

```json
[
  {
    "id": "diele",
    "project": "Allgemein",
    "room": "Diele",
    "host": "192.168.10.81",
    "http": 80,
    "rtsp": 554,
    "user": "b1-lokal",
    "password": "BITTE_LOKAL_ERSETZEN",
    "allow": ["video", "listen", "talk", "ptz"]
  }
]
```

| Optionales Feld | Verwendung |
| --- | --- |
| `name` | Anzeigename mit bis zu 48 Zeichen, etwa „Eingang“. Ohne Angabe erscheint „ONVIF-Kamera“. |
| `note` | Kurzbeschreibung mit bis zu 120 Zeichen, etwa „Weitwinkel“ oder „Türbereich“. |
| `devicePath` | Pfad des ONVIF-Gerätediensts. Vorgabe ist `/onvif/device_service`. |
| `profile` | Exakter Profil-Token aus der Geräteprüfung, z. B. für eine zweite Linse oder einen Substream. Sonst wählt B1 das erste Videoprofil. |
| `path` | Bekannter RTSP-Pfad ab dem ersten Schrägstrich, bei Bedarf mit Query. Keine URL, Zugangsdaten oder go2rtc-Optionen eintragen. Ermöglicht einen festen Stream bei fehlender ONVIF-Medienauskunft. |

Die automatische Geräteerkennung arbeitet auch ohne aktiven Kameradienst. Sie gleicht WS-Discovery-Antworten mit der eigenen vollständigen Anfrage-ID ab. Manche Geräte antworten mit `uuid:` statt `urn:uuid:`. Eine verkürzte Gerätekennung im Format 6-4-4-12 wird nur bei gemeldeter Videofunktion und zur Absenderadresse passendem Diensthinweis berücksichtigt. JARVIS ruft die gemeldete Adresse dabei nicht auf. Eine PTZ-Meldung wählt ein schematisches Modell aus. Für eine bestätigte Dualkamera ist das Modell mit zwei Objektiven unter **Benennen** wählbar.

Die Funktionsprüfung zeigt Videoprofile nach Bildquelle, Kameraton, Audioausgang und PTZ gruppiert. Haupt- und Nebenstream können zur selben Bildquelle gehören. Ohne Quellenkennung bleibt die Zuordnung offen. Die angebotenen RTSP-Spuren gelten nur für das gewählte Profil. Die Prüfung startet weder Wiedergabe noch Gegensprechen. Für eine weitere Quelle einen eigenen Kanal einrichten. Gleichzeitige Zugriffe auf denselben Lautsprecher oder dieselbe PTZ-Steuerung über mehrere Profile derselben Adresse werden gesperrt.

Die Kameraauswahl zeigt für mehrere Einträge derselben Adresse im Projekt die Kanalnummer und die Gesamtzahl an. Die Reihenfolge entspricht der Konfiguration. Für zwei getrennte Profile einer Dualkamera kannst du zwei Einträge mit derselben Adresse, eigenen IDs und unterschiedlichen Profilen anlegen. Manche Geräte liefern beide Bilder bereits kombiniert oder erlauben nur eine gleichzeitige Verbindung. Ein zweites Objektiv belegt keinen zweiten PTZ-Antrieb. Wähle für den Anfang den kleineren H.264-Stream.

### Welche Stufe erlaubt welche Funktion?

Mit **[Geräte als Admin](VERWALTUNG.md#geräte-als-admin)** kannst du bei niedriger KI-Stufe Livebild, Kameramikrofon, Gegensprechen und manuelle PTZ-Steuerung einzeln freigeben. Die Geräteauswahl, die zulässigen Funktionen, die Bestätigung mit Anmeldecode und die gewählte Kamerastufe bleiben erforderlich. Jede weitere Auswertung und Automatik benötigt die regulären Werkzeugstufen.

Die wirksame Stufe für reguläre Zugänge ist das Minimum aus `B1_AUTONOMY_MAX`, Projekt, Werkzeug **Kameras und Räume** sowie der individuellen Verbindungsgrenze. Sie startet üblicherweise bei 2. Die Geräteliste und die bestätigte Auswahl begrenzen jede Stufe zusätzlich. Höhere Stufen kannst du unter **Arbeit → Autonomie** mit dem Anmeldecode freigeben. Änderungen entziehen laufende Berechtigungen.

| Stufe | Zusätzliche Möglichkeiten | Auswahl in `allow` |
| --- | --- | --- |
| 0 · Beobachten | Lokales Inventar im Projekt ansehen. Keine Verbindung zum Gerät. | Keine aktive Spur |
| 1 · Entwerfen | Gerätefunktionen prüfen, Livebild ansehen, aktuelle Aufnahme auf ausdrückliche Frage lokal analysieren. | `video` |
| 2 · Kontrolliert | Mithören, Gegensprechen, Piper-Durchsage, manuelle PTZ-Impulse, Presets und Objekterkennung. | `listen`, `talk`, `ptz`, `detect` |
| 3 · Rücknehmbar | Aktivierungswort, optionale Stimmprüfung, Antworten über denselben Raumlautsprecher, lokale Ereignismeldung. | `wake`, `identify`, `answer`, `notify` |
| 4 · Erweitert | Begrenzte automatische PTZ-Nachführung und eine fest vorgegebene Durchsage bei einem Ereignis. | `follow`, `announce` |

- `listen` gibt das Kameramikrofon frei. `talk` gibt den Lautsprecher frei. Beide lassen sich unabhängig vom Bild einsetzen. `ptz` und `detect` setzen das Bild voraus. Für die Einzelbildanalyse benötigt „Sehen“ Stufe 1, für die Erkennung Stufe 2 und ein eingeschaltetes Bildsystem.
- `wake` benötigt `listen`. `answer` benötigt zusätzlich `talk`. Bei aktiviertem „Hey Jarvis“ beginnt die lokale Wiedergabe des Kameratons erst mit **Am B1 mithören**. **Mithören beenden** öffnet nach einer kurzen Nachlaufzeit die Spracheingänge wieder. Nach „Hey Jarvis“ kurz pausieren und dann „Wie spät ist es?“, „Status“ oder „Was siehst du?“ fragen. Die letzte Antwort nutzt die aktuellen Objektklassen. Ohne freigegebene Raumausgabe erscheint die Antwort in der Oberfläche. Im klassischen Modus erhält die erste meldende Kamera für vier Sekunden Vorrang.
- `notify` setzt `detect` voraus. `announce` ergänzt `notify` und `talk`. Bei drei aufeinanderfolgenden Treffern desselben Ziels und einer aktuellen Konfidenz ab 65 % erscheint unter „Automatik“ eine allgemeine Meldung, höchstens einmal pro Minute je Verbindung. Die optionale Ansage bleibt immer gleich.
- `follow` setzt `detect` und `ptz` voraus. Wähle eine Zielklasse. Bei einem eindeutigen stabilen Ziel richtet B1 die Kamera in maximal zwölf kurzen Impulsen nach. Die Nachführung endet bei Verlust, Mehrdeutigkeit oder manuellem Eingriff. „PTZ stoppen“ beendet auch die laufende Bewegung. Erneute automatische Nachführung erfordert eine neue Verbindung.
- Alle Funktionen ab Stufe 3 benötigen zusätzlich die entsprechende Stufe für „Regeln“ und aktivierte Automatik. Ab [JARVIS 4.1](JARVIS-4.1.md) ermöglicht `identify` zusammen mit `wake` freie lokale Fragen und die dort beschriebenen Befehle. Bei aktiver Stimmprüfung ist diese zusätzliche Kamerafreigabe für das Aktivierungswort erforderlich. Während der Tonausgabe greift eine kurze Rückkopplungssperre. Reines Video lässt den Sprachchat aktiv. Der frühe Abbruch einer bereits gesprochenen Durchsage kann das Gehörte nicht zurücknehmen.

## Verarbeitung und Grenzen

| Phase | Umsetzung |
| --- | --- |
| 14.1 | Geräte nach lokaler Freigabe, ONVIF Media und Media2, feste IPs, Profilwahl und Funktionsprobe |
| 14.2 | RTSP über TCP, go2rtc im Pipe-Modus, FFmpeg und lokale WebSockets mit Kamera- und Tonspur |
| 14.3 | ONVIF ContinuousMove mit 400-ms-Zeitlimit und anschließendem Stop, Zoom und vorhandene Presets |
| 14.4 | Sprechtaste und lokale Piper-Ausgabe über den RTSP-Rückkanal |
| 14.5 | Zuordnung zu Raum und Projekt, bis zu vier parallele Raumkarten |
| 14.6 | Separater openWakeWord-Zustand je Kamera, maximal acht Sekunden Sprache pro Frage und lokales faster-whisper |
| 14.7 | YOLOX-S auf der CPU für 80 COCO-Klassen, lokale Qwen3-VL-Einzelbildanalyse auf Wunsch |
| 14.8 | Vorübergehende Objekt-IDs anhand überlappender Rechtecke und begrenzte PTZ-Nachführung |
| 14.9 | Lokale Ereignismeldung und optionale feste Sprachausgabe |
| 14.10 | Projekt-, Werkzeug- und Sitzungsgrenzen, Einmaltickets, Widerruf, Privatsphärensperre und Protokoll |

Der Browser verwendet ausschließlich den bestehenden lokalen B1-Zugang. WebSockets transportieren JPEG-Vorschauen mit 800 × 450 Pixeln und bis zu acht Bildern pro Sekunde sowie Mono-PCM mit 16 kHz. Die Medien laufen ohne öffentlichen Signalisierungsserver oder zusätzliche Browserports. Die Bildrate der Erkennung hängt von der verfügbaren CPU ab. Verwende bei mehreren Streams möglichst Substreams. Die Nachführung erkennt keine Identität und kann bei Verdeckung oder schnellen Bewegungen das Ziel verlieren.

Nur `cam-link` besitzt in der Kameraerweiterung eine Netzwerkschnittstelle zum LAN. Der Dienst erhält IPs und Ports ohne Kennwörter. Er öffnet Verbindungen nur zu diesen festen Zielen in privaten IPv4-Netzen. `cameras` läuft mit `network_mode: none` und erreicht die Ziele über private Unix-Sockets. Der Webdienst erhält keine Kamera-Zugangsdaten. Die Kameraanbindung unterstützt HTTP für ONVIF und RTSP über TCP. Bild und Ton können im LAN im Klartext übertragen werden. Nutze ein getrenntes Kameranetz und sperre Internetzugriffe der Kameras am Router. Die Docker-Netzwerkkonfiguration ersetzt keine Firewall am Gerät.

Der Dienst speichert keine Kameraaufnahmen, Sprachmitschnitte, Transkripte oder Personenprofile. Im Projektprotokoll stehen die ausgewählten Funktionen. Bei aktivierten Meldungen bleibt eine allgemeine Ereignismeldung im Projekt. Die Einzelbildanalyse läuft über die lokale Bildbereinigung der Phase 13. Privater Modus, Projektwechsel, Abmeldung, Projektstopp und geänderte Rechte beenden betroffene Freigaben. Einmaltickets verfallen nach 15 Sekunden. Die Dateifreigabe wird bei einer Wiederherstellung entfernt.

## Abnahme vor Ort, insbesondere JOOAN mit cam720

Die Angabe „ONVIF und Zwei-Wege-Audio“ im Angebot und die Anleitung für cam720 belegen keinen offenen Rückkanal. Die Prüfung kontrolliert die angebotenen Spuren getrennt. Ob der Lautsprecher wirklich funktioniert und ob gleichzeitiges Sprechen und Hören möglich ist, lässt sich nur am Gerät prüfen.

1. Ohne Hersteller-App und bei gesperrtem Internet der Kamera zunächst nur das Bild starten. Linsen, Seitenverhältnis und Verzögerung prüfen.
2. Kameramikrofon einzeln testen. Dann ausschließlich den Lautsprecher freigeben und mit einer zweiten Person am Gerät die hörbare Wiedergabe prüfen. Zum Schluss beide Richtungen zusammen testen. Bei Echo Kopfhörer verwenden. Fehlt der Rückkanal, `talk`, `answer` und `announce` abwählen.
3. PTZ erst manuell prüfen. Bewegungsrichtung, sofortigen Stopp und Presets testen. Einige Geräte akzeptieren nur eine Teilmenge dieser Befehle. Bei fehlerhafter Richtung oder fehlendem Stopp die Nachführung gesperrt lassen.
4. Eine Testperson oder einen Gegenstand im erlaubten Bereich bewegen. Erkennung, Verlust des Ziels, Meldung und Abbruch prüfen. Vor der ersten Nachführung auf freie Mechanik und einen geeigneten Sichtbereich achten.
5. Mit „Hey Jarvis“ die Uhrzeit abfragen. Prüfen, dass ein Befehl wie „Öffne die Tür“ keine Aktion auslöst. Privatsphäre aktivieren und im zweiten Tab kontrollieren, dass auch dort die Raumkarte verschwindet.

### Software und Nachweise

Die Linux-amd64-Binärdatei von [go2rtc 1.11.0](https://github.com/AlexxIT/go2rtc/releases/tag/v1.11.0) und das [YOLOX-S-Modell aus OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/object_detection_yolox) werden beim Imagebau mit SHA-256 geprüft. Ihre Lizenztexte liegen im Image unter `/opt/LICENSE.go2rtc` und `/opt/LICENSE.yolox`. Siehe auch [ONVIF Profile T](https://www.onvif.org/profiles/profile-t/) und [ONVIF Media2](https://www.onvif.org/specs/srv/media/ONVIF-Media2-Service-Spec.pdf).

`./b1 test` prüft unter anderem die Rechte und Dienstgrenzen mit lokalen Testdaten. `./b1 browser-test` prüft die Oberfläche. `./b1 cameras-test` verwendet eine simulierte RTSP-Kamera, ein Farbbild und Stille. Der letzte Test weist ausgehende RTP-Pakete nach. Die Ergebnisse der Geräteabnahme bleiben davon unabhängig.
