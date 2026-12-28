# JARVIS 12.0 · Lokales Geräteverzeichnis

Öffne **Arbeit → Geräte → Geräteverzeichnis**. JARVIS zeigt den Verbindungsstatus, die Herkunft der Meldung und bekannte Funktionen an. Mit **Neue Funde** kannst du die noch unbenannten Netzwerkdienste auswählen. Die Erkennung startet automatisch mit dem lokalen Arbeitsbereich. Sie benötigt weder einen Cloud-Zugang noch manuelle IP-Einträge oder ein Sprachmodell.

## Meldungen im Hintergrund

B1 sucht im lokalen Betrieb alle 30 Sekunden nach unterstützten Ankündigungen. Der Dienst arbeitet auch bei geschlossenem Geräteverzeichnis. Sobald JARVIS im Browser angemeldet ist, meldet ein Hinweis oben rechts aktuelle neue Funde mit Anzahl und Gerätetyp. Angezeigt werden nur die im Projekt sichtbaren Geräte. JARVIS zeigt auch neue Zuordnungsanfragen der angeschlossenen Adapter an.

- Während **Arbeit** geöffnet ist, bleibt der Hinweis ausgeblendet. Wenn du den Arbeitsbereich schließt, siehst du noch aktuelle, unbestätigte Funde wieder.
- **Ansehen** öffnet **Arbeit → Geräte → Neue Funde**. Mit **×** schließt du die Meldung direkt. Beides quittiert genau die angezeigte Gruppe für das aktuelle Projekt. Ungesehene Änderungen bleiben offen.
- Die letzten 1.024 quittierten Kennungen je Projekt bleiben über einen Neustart hinweg gespeichert. Wiederkehrende Geräte mit gleicher Kennung lösen damit keinen neuen Hinweis aus. Die Auswahl im Verzeichnis bleibt verfügbar. Ein gelöschtes Projektgedächtnis entfernt die Quittierungen.
- Ein verifizierter Administrator mit passenden Sprachrechten kann bei einer kurzen Auskunft wie „Wie spät ist es?“ einmal einen Hinweis hören. JARVIS liest keine unbestätigten Netzwerknamen vor. Es gibt keine ungefragte Durchsage in anderen Räumen.
- Für kompatible Fernseher und Lautsprecher öffnet **Einrichten** den [Assistenten der Mediathek](JARVIS-14.5.md). Die Quittierung erteilt keine Steuerrechte und löst keine Kopplung aus.

Eine Meldung setzt einen aktuellen Fund voraus. Das Verzeichnis führt kein lückenloses Protokoll vergangener Verbindungen. Geräte ohne unterstützte Ankündigung und Geräte in getrennten Netzsegmenten können fehlen.

## Update auf B1

Sichere vor dem Update die lokale Installation. Aktualisiere das Projekt und baue das Web-Image einmal neu. Starte anschließend wie gewohnt mit der gewünschten Offline-Variante. Für die Grundinstallation genügen im aktualisierten Projektverzeichnis diese Befehle.

```sh
./b1 test
./b1 offline
```

Der Neubau kann Paketquellen benötigen. Bei einem vollständig abgeschotteten B1 die vorbereiteten Images vorab übertragen. Beim Offline-Start werden keine Images oder Pakete nachgeladen.

Wenn du [Valetudo](VALETUDO.md) bereits nutzt, aktualisiere zusätzlich vor dem Start mit `./b1 valetudo-install` das Gateway. Verwende dann `./b1 offline-valetudo` oder die bisherige kombinierte Offline-Variante mit `--valetudo`. Zusätzliche ESP-, Kamera- und Terminaldienste behalten ihre bisherigen Startvarianten und Freigaben. Der einfache Offline-Start aktiviert diese Dienste nicht.

## Was ein Fund bedeutet

| Gerät | Woran JARVIS es erkennt | Was anschließend möglich ist |
| --- | --- | --- |
| [WLED](WLED.md) | Eigene mDNS-Erkennung und Hardwareprüfung | Bei eindeutiger Projektwahl automatisch Stufe 2 mit maximal 60 % Helligkeit. Name, Raum, RGB oder RGBW, Pixelzahl und Effektanzahl kommen aus dem Lichtadapter. |
| [ESP32 und ESP8266](JARVIS-6.5.md) | ESPHome-Dienst mit MAC-Adresse oder aktuelle Meldung über den lokalen MQTT-Broker | Ein unbekanntes ESPHome-Gerät bleibt ein Hinweis. Bereits registrierte Boards liefern nach bestandener Geräteprüfung automatisch ihre bestätigte Ausstattung und den Status. Die Prüfung umfasst die Firmware und aktuelle Messungen. |
| [Raumterminals](JARVIS-7.5.md) | Kopplungsanfrage im Browser, aktive HTTPS-Sitzung oder optionales mDNS-Profil | Beim ersten Mal im Arbeitsplatz koppeln. Die zeitliche Begrenzung, die getrennte Übergabe des Arbeitsstands und die Rechte für Sprache bleiben erhalten. |
| Smart-TV und Medienempfänger | SSDP für UPnP-Medienwiedergabe, mDNS für Cast und AirPlay | Der Online-Status zeigt eine aktuelle Dienstmeldung. Er sagt nichts über die Wiedergabe oder den eingeschalteten Bildschirm aus. |
| [ONVIF-Kameras](PHASE-14.md) | Passende WS-Discovery-Antwort eines Netzwerkvideosenders | Die Kamera erscheint als Fund. Kamera, Bild, Audio und Bewegung erfordern weiterhin separate Freigaben. |
| [Mikrofone](JARVIS-4.1.md) | Unterstützter mDNS-Dienst oder Verbindungsstatus einer bereits freigegebenen lokalen Sprachstation | Aufnahme und Stimmprüfung bleiben an die bisherige Einrichtung gebunden. |
| [Valetudo](VALETUDO.md) | Aktuelle Statusmeldungen der am lokalen Broker eingerichteten Roboter | Das Verzeichnis zeigt gemeldete Funktionen wie Zonenreinigung oder Saugstärke. Ein aktives Robotertool erfordert weiterhin die manuelle Projektkopplung. |
| VNC, RDP und SSH | RFB oder VNC, RDP, SSH und SFTP | Name und Raum zuordnen. JARVIS startet keine Fernsitzung. |
| Netzwerkrechner und Dateidienste | Workstation, SMB, NFS, AFP, WebDAV, WebDAV über TLS oder FTP | Der Fund zeigt den Dienst. Freigaben werden weder aufgelistet noch eingehängt. |
| Drucker und Scanner | IPP, IPPS, LPD, Direktdruck, eSCL, Scanner oder SANE | Ein Multifunktionsgerät erscheint mit allen erkannten Druck- und Scanverfahren in einem Eintrag. |
| 3D-Druck | OctoPrint oder Moonraker | Die Erkennung löst keinen Druckauftrag aus. |
| Medien und Video | Plex, AirPlay-Audio, Spotify Connect, Sonos, RTSP und RTSPS | Die Einrichtung der Mediathek und die Kamerafreigaben bleiben getrennt. |
| Smart Home | Home Assistant, HomeKit, Matter, Thread, Hue, Shelly und MQTT | Die Meldung allein erlaubt weder eine Kopplung noch das Schalten von Geräten. |
| Sonstige Dienste | HTTP oder HTTPS über mDNS | Geeignete HTTP-Umweltsensoren können einen [lokal simulierten Leseadapter](JARVIS-12.5.md) erhalten. Echte Messungen brauchen eine separate Freigabe. |

JARVIS gruppiert die neuen Dienstmeldungen nach lokalem Host und Funktion. Ein Rechner mit VNC und SMB erscheint deshalb mit zwei Einträgen. Meldet derselbe Rechner mehrere VNC-Displays über `_rfb._tcp` oder `_vnc._tcp`, genügt eine Quittierung für VNC. Eine zusätzliche allgemeine Web- oder Rechnermeldung entfällt bei einem konkreten Fund. Im Verzeichnis stehen nur bekannte Profilbezeichnungen und eine Kennung. Namen vergibst du selbst.

JARVIS verarbeitet nur unterstützte Ankündigungen. Verschiedene Geräte mit derselben behaupteten Kennung werden bei einem erkannten Adresskonflikt im selben Suchlauf verworfen. Ein Router, der Multicast blockiert, ein schlafendes Gerät oder ein Dienst ohne unterstützte Ankündigung kann zu fehlenden Einträgen führen.

## Name und Raum

Wähle bei einem Fund **Benennen**, gib zum Beispiel **Fernseher** und **Wohnzimmer** ein und bestätige die Vorschau mit dem lokalen Anmeldecode. Der Eintrag bleibt bei einem IP-Wechsel erhalten, solange die Geräte- oder Dienstkennung gleich bleibt. Die Zuordnung gilt für ein Projekt. **Zuordnung entfernen** löscht die gespeicherte Beschriftung. Ein weiterhin gesendeter Dienst kann danach erneut unter **Neue Funde** erscheinen.

Bereits eingebundene Geräte behalten den Namen, Raum und die Grenzen ihres jeweiligen Adapters. Deren Einrichtung änderst du direkt dort. Die Zuordnung im Verzeichnis erzeugt weder einen Zugang noch einen Schaltbefehl.

Mit verifizierter Stimme, dem persönlichen Recht **Geräteverzeichnis, Raumstatus, Anwesenheit und Gerätestopp** und mindestens Stufe 3 für Sprache, Geräte und Smart Home funktionieren zum Beispiel folgende Befehle.

- „Hey Jarvis, welche Geräte sind online?“
- „Hey Jarvis, suche neue Geräte.“
- Als Administrator „Hey Jarvis, welche VNC-Server sind online?“ JARVIS nennt die Anzahl und bis zu drei von dir vergebene Namen mit Raum.
- Bei einer eindeutigen Rückfrage als Administrator „Raumklima im Wohnzimmer.“

Bei genau einem geeigneten Fund kann JARVIS nach Name und Raum fragen oder auf die Medieneinrichtung hinweisen. Bei einem neuen ESP kann diese Frage einmal nach einer kurzen Informationsantwort folgen. Mehrere Funde wählst du in der Oberfläche aus. Die Antwort muss innerhalb von 45 Sekunden von derselben verifizierten Person über denselben Eingang im selben Projekt und in derselben Sprachsitzung kommen. Ohne Gesprächskontext erneut das Aktivierungswort voranstellen. Meldet sich das Gerät inzwischen ab oder ändern sich die Rechte, verfällt die Zuordnung.

Für WLED gilt der eigene Sprachbefehl „Suche WLED-Leuchten“. Direktes Lichtschalten bleibt für berechtigte Profile ab Stufe 2 möglich.

## Rechte und Betrieb

- **Stufe 0** sperrt das Verzeichnis. Im Privatmodus, bei Notstopp und im Remote-Modus ist der Zugriff ebenfalls gesperrt.
- **Stufe 1** zeigt vorhandene, zulässige Einträge. Ab **Stufe 2** sind neue Funde sichtbar. Änderungen in der Oberfläche erfordern die Bestätigung mit Anmeldecode.
- **Stufe 3** erlaubt berechtigten Personen die Sprachabfrage. Für sensible Gerätetypen werden zusätzlich die persönlichen Rechte des jeweiligen Adapters geprüft. Für VNC, RDP, SSH, Dateidienste und MQTT gibt JARVIS nur verifizierten Administratoren per Sprache Auskunft. Nur sie können einen neuen Fund per Sprache benennen.
- **Stufe 4** schaltet durch die Erkennung keine weiteren Gerätefunktionen frei. Für Steuerbefehle gelten immer die Grenzen des zuständigen Adapters.

| Option in `.env` | Standard | Wirkung beim nächsten Start |
| --- | --- | --- |
| `B1_DISCOVERY_ENABLED` | `true` | Mit `false` bleiben der allgemeine Suchdienst und das Verzeichnis aus. |
| `B1_DISCOVERY_INTERFACE` | leer | Optional auf eine LAN-Schnittstelle wie `enp2s0` begrenzen. |
| `B1_WLED_MDNS` | `true` | Steuert die separate WLED-Erkennung. Um beide Suchen abzuschalten, beide Schalter auf `false` setzen. |

Der Docker-Dienst in [discovery.yaml](../discovery.yaml) nutzt das Hostnetz für lokal begrenzte IPv4-Multicast-Abfragen. Er hat keinen Zugriff auf Tresor, Broker-Zugangsdaten oder Gerätesockets. Er beginnt alle 30 Sekunden eine neue Suchrunde. Das Verzeichnis verwirft eine mehr als 85 Sekunden alte Ergebnisdatei. Bei einem Ausfall bleiben gespeicherte Namen erhalten. **Unbekannt** bedeutet, dass kein verlässlicher aktueller Status vorliegt. Die Browseransicht aktualisiert sich alle sechs Sekunden, solange der Gerätebereich offen ist.

Die Suche ist eine lokale Funktion des Hosts. Eine Projektsperre verhindert die Nutzung in diesem Projekt. Zum Abschalten der Netzwerkabfragen auf dem gesamten Host dienen die Schalter oben. Der Suchdienst öffnet keine Geräte-URLs und fragt keine einzelnen IP-Bereiche ab. Er verarbeitet begrenzte Antworten aus direkt angeschlossenen privaten IPv4-Netzen. Ins Verzeichnis gelangen nur geprüfte Gerätetypen, abgeleitete Kennungen und die Herkunft der Meldung. Die Zuordnungen liegen in der vorhandenen Projektdatenbank.

## Technische Prüfung

Für die automatische Erkennung müssen B1 und die Geräte lokale Multicast-Nachrichten austauschen können. Prüfe bei fehlenden Funden die Schnittstelle, Client-Isolation im WLAN und die VLAN-Grenzen. Die relevanten UDP-Ports sind 5353 für mDNS, 1900 für SSDP und 3702 für WS-Discovery. Für das Verzeichnis müssen keine Ports ins Internet weitergeleitet werden.

Die allgemeine Suche umfasst 48 mDNS-Profile. [lan.py](../app/discovery/lan.py) definiert acht bestehende Profile mit festen Ports. Für die 40 Diensttypen in [profiles.py](../app/discovery/profiles.py) akzeptiert JARVIS den angekündigten Port von 1 bis 65535, auch bei abweichenden VNC-Displaynummern. JARVIS öffnet für diese Meldungen keine Verbindung zum Dienst und prüft keine Anmeldedaten. Ein Server ohne passende Ankündigung bleibt bei dieser Suche unsichtbar. Die optionalen Diensttypen `_b1-terminal._tcp.local.` und `_b1-mic._tcp.local.` sind für Clients vorgesehen, die sich selbst auf Port 443 ankündigen. Ein gewöhnlicher Browser erscheint über den bestehenden Kopplungsdialog. Der Valetudo-Adapter liest nur Meldungen aus seinem eigenen lokalen Broker. Ein fremder MQTT-Broker wird nicht durchsucht.

Prüfe auf B1 zuerst die Anzeige, dann die Namenszuordnung und das Wiedererkennen nach einem Adresswechsel. Schalte am Testgerät den Dienst aus und prüfe den nächsten Suchlauf. Eine gefundene Kamera darf dabei keine Aufnahme starten und der Sauger darf keine Fahrt beginnen. Die automatisierten Tests verwenden simulierte Geräte und Sprachproben.
