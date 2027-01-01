# JARVIS 12.0 · Lokales Geräteverzeichnis

Öffne **Projekte → Geräte → Geräteverzeichnis**. JARVIS zeigt den Verbindungsstatus, die Herkunft der Meldung und bekannte Funktionen an. Mit **Neue Funde** kannst du die noch unbenannten Netzwerkdienste auswählen. Die Erkennung startet automatisch mit dem lokalen Arbeitsbereich. Sie benötigt weder einen Cloud-Zugang noch manuelle IP-Einträge oder ein Sprachmodell.

## Einen Saugroboter vor der MQTT-Einrichtung finden

1. Verbinde den Roboter mit dem Heimnetz und lass die Netzwerkankündigung in Valetudo eingeschaltet. B1 muss die lokalen Meldungen empfangen können.
2. Öffne **Projekte → Geräte**. Bei gesperrtem Verzeichnis öffne zuerst **[Geräte als Admin](VERWALTUNG.md#geräte-als-admin)** oder bestätige die lokale Geräteeinrichtung auf Projektstufe 4. Ein aktueller Fund erscheint automatisch im Geräteverzeichnis und im Bereich **Saugroboter**. Das funktioniert auch bei ausgeschaltetem MQTT-Gateway. Ist die Ansicht bereits geöffnet, genügt es, die nächste Suchrunde und die Aktualisierung der Anzeige abzuwarten.
3. Meldet sich ein Eureka E20 Evo Plus mit Hersteller und Modell per mDNS, zeigt JARVIS den Modellnamen. Über SSDP allein erscheint **Valetudo-Saugroboter**. Wähle mit freigegebener Einrichtung am aktuellen Fund [Einrichten](VALETUDO.md#einen-fund-in-jarvis-einrichten). Bei abgeschaltetem Dienst führt **Zum Sauger** zum Hinweis über die Voraussetzungen.
4. Für Karte, Statuswerte und Steuerung folge der [MQTT-Einrichtung](VALETUDO.md#am-roboter). Bei einer aktuellen, noch ungebundenen MQTT-Meldung erscheint die Kennung separat. Prüfe sie und bestätige die Bindung im gewünschten Projekt. Die Auswahl **Gekoppelt** enthält ausschließlich bereits zugeordnete Roboter.

Im Feld **Geräte filtern** kannst du nach Name, Raum, Gerätetyp, Beschreibung und Dienst suchen, etwa **Valetudo**, **Drucker** oder **VNC**. Der Filter ändert nur die Liste im Verzeichnis. Die Anzeige unter **Saugroboter** bleibt davon unabhängig.

Falls ein Fund fehlt, prüfe zuerst das aktive B1-Web-Image. Weboberfläche und Suchcontainer müssen beide den aktualisierten Stand verwenden. Der folgende Aufruf liest nur die lokale Statusdatei des Suchcontainers und zeigt keine Adressen oder Zugangsdaten.

```sh
docker exec b1-discovery-directory-1 python -c '
import json, time
from app.discovery import lan
s = json.loads(lan.SNAPSHOT.read_text())
print("Valetudo-Suche", hasattr(lan, "valetudo_root"))
print("Status", s["status"], "Alter in Sekunden", round(time.monotonic() - s["at"]))
print("Valetudo-Meldungen", [r["via"] for r in s["items"] if r["kind"] == "valetudo"])
'
```

Bei fehlender Valetudo-Suche zuerst den [B1-Stand aktualisieren](UPDATESICHERUNG.md). Bei frischem Status `ready` ohne Treffer WLAN-Beitritt, Netzwerkankündigung, Schnittstelle und Multicast im Heimnetz prüfen. Bei einem Treffer ohne Anzeige im Browser Projekt, Gerätestufen für Geräte, Smart Home und Sauger sowie die angezeigten Filter prüfen. Der Netzwerkfund ist auch ohne das Anlegen einer neuen MQTT-Kennung möglich.

## Zuordnungen bei wechselnden Meldungen

Ein Fernseher kann sich einmal mit Herstellerprofil, später als Medienempfänger oder nur als allgemeines UPnP-Gerät melden. Bei derselben gültigen SSDP-UUID blendet JARVIS den Fund in anderen Projekten auch bei einem solchen Wechsel aus. Bindestriche in der UUID spielen dabei keine Rolle. Das gilt auch bei einer unvollständigen Suchrunde und in der Mediathek-Einrichtung.

Der Abgleich dient ausschließlich der Ausblendung. Auf andere Kennungen gehen weder Name und Raum noch Kopplung oder Bedienrechte über. Ein allgemeiner Fund lässt sich dadurch auch nicht als Empfänger einrichten. Für den Abgleich enthält die lokale Statusdatei vier feste Prüfwerte je entsprechender Meldung. Die UUID selbst erscheint weder dort noch im Verzeichnis. Nach einem Update müssen Suchdienst und Webdienst auf demselben Stand laufen.

## Gleichnamige Geräte unterscheiden

Wähle bei einem Fund **Benennen** oder **Bearbeiten**, bei einem neuen Shelly oder Tuya-Gerät als Admin **Einrichten**. Trage Name, Raum und bei Bedarf eine **Kurzbeschreibung** mit bis zu 120 Zeichen ein. So kannst du zwei „Fernseher“ im Wohnzimmer und in der Küche anhand von „Am Fenster“ und „Über dem Tisch“ unterscheiden. Auf schmalen Bildschirmen stehen die Felder untereinander. Wähle darunter **Zuordnung speichern** und bestätige mit dem Anmeldecode. Adressen und Zugangsdaten gehören nicht in diese Felder.

JARVIS behält die Angaben für dieselbe Gerätekennung im Projekt über neue Suchrunden und Updates hinweg. Ältere Einträge bleiben erhalten. Zum Löschen der Beschreibung leere das Feld und speichere erneut. **Zuordnung entfernen** löscht auch den gespeicherten Namen und Raum. Bei eingerichteten Geräten bearbeitest du die Angaben im jeweiligen Gerätebereich. Bei fest zugeordneten Mediengeräten ergänzt das Verzeichnis fehlende Angaben aus der Mediathek. Eine übereinstimmende Netzwerkadresse allein reicht dafür nicht aus.

Ohne Namen erscheint der Gerätetyp. Gleichlautende Einträge im selben Raum können eine Nummer zur Orientierung bekommen. Die Nummer gilt für die aktuelle Auswahl. Namen, Beschreibungen und Nummern erteilen keine Bedienrechte.

## Geräte in 3D und im Grundriss

Wähle im Verzeichnis das **3D**-Symbol am Gerät. Die Ansicht zeigt den Verbindungsstatus, den Raum, die gemeldeten Funktionen und die geltende Freigabe. Unter **Geräte** und **Räume** prüft die geöffnete Oberfläche den Verzeichnisstand alle sechs Sekunden. Bei unverändertem Modell bleiben Blickwinkel, Zoom und das gewählte Bauteil erhalten.

| Bedienung | Ergebnis |
| --- | --- |
| Ziehen oder Pfeiltasten | Modell drehen |
| Mausrad, zwei Finger oder **+** und **−** | Vergrößern und verkleinern |
| Umschalttaste und Ziehen | Modell verschieben |
| Bauteil anklicken oder in der Liste auswählen | Baugruppe hervorheben |
| **Zerlegt** | Explosionsachse und Abstand einstellen |
| **Schnitt** | Schnitttiefe am Regler anpassen |
| **Montiert** und **0** bei fokussiertem Modell | Zusammenbauen und einpassen |

Alle Geräteklassen haben lokale [SVG-Symbole](../app/static/device_art.js) und [schematische 3D-Darstellungen](../app/static/device_models.js). Verwandte Dienste teilen sich teilweise eine Bauform. Die Ansichten dienen der Orientierung. Maße, Bauteile und Einbaulagen sind beispielhaft und eignen sich weder als Fertigungszeichnung noch als Reparaturanleitung.

Für **[Shelly Plug M Gen3](SHELLY.md)**, **Creality K2**, **HP LaserJet MFP M140w**, **Samsung UE49KS7090**, **StellarMate** und **B1-Terminal** gibt es eigene Varianten. JARVIS berücksichtigt passende Modellhinweise aus der lokalen Ankündigung und dem vergebenen Namen. Eine allgemeine TV-Meldung reicht zum Beispiel nur für ein Klassenmodell. Wenn die Geräteklasse eine Auswahl erlaubt, kannst du unter **Benennen** oder **Bearbeiten → 3D-Darstellung** eine Variante festlegen oder auf **Automatisch** zurückstellen. Bestätige die Zuordnung wie gewohnt. Die Darstellung ändert keine Steuerrechte und löst keine Kopplung aus.

Gib beim Benennen den passenden Raum an. Unter **Räume** kannst du das Symbol im Grundriss oder das Gerät in der Raumliste auswählen. Die Symbole zeigen die Raumzuordnung. Eine genaue Position im Raum lässt sich aus der Dienstmeldung nicht bestimmen. Pro Raum erscheinen bis zu fünf Verzeichnissymbole im Plan. Die Raumliste enthält auch die weiteren zugeordneten Geräte. Die vorhandenen Positionsmarken und Lichtregler bleiben bedienbar.

Bei importiertem Wohnungsplan kannst du in der 3D-Ansicht ein
[Objekt aus dem Grundriss verknüpfen](RAUMPLAN.md#ein-objekt-aus-dem-plan-als-gerätemodell-verwenden).
JARVIS lädt nur das ausgewählte Netz aus dem freigegebenen lokalen Projekt.
Die Vorschläge sind unverbindlich. Ein Klick im Plan öffnet dieselbe Ansicht.

Die Standardmodelle entstehen beim Öffnen direkt im Browser. Der Suchdienst gibt für die Darstellung nur [vordefinierte Modellkennungen](../app/discovery/visuals.py) weiter. JARVIS lädt weder Bilder noch Geometrien von den gefundenen Geräten oder externen Servern. Bei einem Projektwechsel oder Entzug der Freigabe schließt sich die Ansicht.

## Druckerstatus

1. Unter **Projekte → Geräte** den gefundenen Drucker benennen und einem Raum zuordnen. Suche und lokale Adapter müssen eingeschaltet sein.
2. Mit aktivem Adminzugang direkt zu Schritt 3 gehen. Für ein einzelnes Browserrecht unter [Gerät bedienen](VERWALTUNG.md#ein-gerät-einrichten-und-freigeben) als Systemadministrator oder mit lokal bestätigter Einrichtung auf Projektstufe 4 die Liste laden. **Gerätestatus** für den gewünschten Drucker und **Dieser Browser** auswählen und die Freigabe mit dem B1-Code bestätigen.
3. Nach einer Freigabe aktualisiert JARVIS das Geräteverzeichnis. Sobald **Status lesen** wieder aktiv ist, einmal anklicken. Ohne Adminzugang müssen „Geräte und Räume“, „Smart Home“ und „Lokale Sensoradapter“ mindestens Stufe 3 erlauben. Die Werte sind eine einzelne Momentaufnahme. Erst nach fünf Sekunden erneut lesen. Nach einer Änderung der Geräteadresse die Freigabe prüfen und gegebenenfalls neu erteilen.

| Dienst | Angezeigte Werte, soweit gemeldet |
|---|---|
| IPP über Port 631 | Betriebszustand, Papier- und Tonerhinweise, Auftragszahl und Füllstände. Ein leeres Fach kann auch bei betriebsbereitem Drucker gemeldet werden. |
| Creality K-Serie über den lokalen WebSocket auf Port 9999 | Fortschritt, Schicht, geschätzte Restzeit, Filament, Düse, Bett und Bauraum. Hinweis 508 betrifft den Druckerspeicher und kann während eines laufenden Drucks erscheinen. |
| Moonraker über Port 7125 | Zustand, Fortschritt, Schicht, Filament und Temperaturen über die Objektschnittstelle |

Der Adapter fragt nur Zustandswerte ab. Er zeigt weder Dateinamen noch Freitextmeldungen und kann keine Aufträge auslösen, pausieren oder abbrechen. Die Geräte müssen lokale Statusabfragen ohne Anmeldung erlauben. Reine IPPS-, OctoPrint- und PrusaLink-Meldungen bleiben Einträge im Verzeichnis. Die Statusprotokolle sind unverschlüsselt und nur für das vertraute LAN gedacht.

## AV-Receiver

Kompatible Denon- und Marantz-Receiver können über eine eindeutige Modellangabe in der SSDP-Meldung des Mediengeräts oder in AirPlay-Audio erscheinen. Ein manuell gewähltes 3D-Modell aktiviert keine Steuerung. Receiver ohne passende Ankündigung und Geräte mit deaktivierter IP-Steuerung sind damit nicht bedienbar.

- **Einrichten**. Im Geräteverzeichnis benennen und einen Raum zuordnen. Als Admin kannst du den Receiver direkt bedienen. Andernfalls in der lokalen Geräteeinrichtung unter **Bedienung und Automatik** gezielt **AV-Receiver · Bedienung** für diesen Browser freigeben. Die Freigabe umfasst Abfragen und die unten beschriebenen bestätigten Bedienbefehle. **Status lesen** und **AV-Receiver** werden aktiv, sobald JARVIS die Geräteliste aktualisiert hat.
- **Status lesen**. JARVIS zeigt die Hauptzone mit Eingang, Stummschaltung und Pegel an. Ohne Adminzugang benötigen „Geräte und Räume“, „Smart Home“ und „Mediathek · Plex und NAS“ dafür mindestens Stufe 3. Die Angaben sind Momentaufnahmen.
- **Bedienen**. Mit Adminzugang oder regulärer Bedienfreigabe auf Stufe 4 einen einzelnen Schritt lauter oder leiser, Ton an oder aus oder einen Eingang auswählen. **AV-Receiver** öffnet die Vorschau. Erst nach Bestätigung mit dem B1-Code folgt eine erneute Zustandsprüfung. Wenn eine Antwort fehlt, zuerst den Zustand ablesen. Eingänge sind modellabhängig.
- **Grenzen**. Nur Hauptzone, kein Einschalten und kein Ausschalten. Über −20 dB sind Pegelerhöhung, Quellenwechsel und Aufhebung der Stummschaltung gesperrt. Die Pegelgrenze ist keine Aussage über den Schalldruck. Am Gerät eingestellte Grenzen behalten ihre Wirkung. Bei abweichendem oder unbekanntem Zustand gibt es keinen automatischen Wiederholungsversuch.

Die Verbindung nutzt das lokale [Denon-IP-Protokoll](https://assets.denon.com/documentmaster/de/ip_protocol_avr-xx100.pdf) auf TCP 23 ohne Verschlüsselung oder Geräteanmeldung. Nur im vertrauten LAN einsetzen. Wenn das Modell nur eine Steuerverbindung unterstützt, kann ein anderer Controller den Zugriff blockieren.

## Meldungen im Hintergrund

B1 sucht im lokalen Betrieb alle 30 Sekunden nach unterstützten Ankündigungen. Der Dienst arbeitet auch bei geschlossenem Geräteverzeichnis. Sobald JARVIS im Browser angemeldet ist, meldet ein Hinweis oben rechts aktuelle neue Funde mit Anzahl und Gerätetyp. Angezeigt werden nur die im Projekt sichtbaren Geräte. JARVIS zeigt auch neue Zuordnungsanfragen der angeschlossenen Adapter an.

- Während **Arbeit** geöffnet ist, bleibt der Hinweis ausgeblendet. Wenn du den Arbeitsbereich schließt, siehst du noch aktuelle, unbestätigte Funde wieder.
- **Ansehen** öffnet **Projekte → Geräte → Neue Funde**. Mit **×** schließt du die Meldung direkt. Beides quittiert genau die angezeigte Gruppe für das aktuelle Projekt. Ungesehene Änderungen bleiben offen.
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
| [Valetudo](VALETUDO.md) | Lokale Ankündigung über mDNS oder SSDP, separat die Statusmeldungen am lokalen MQTT-Broker | Erst der MQTT-Eintrag zeigt gemeldete Funktionen wie Zonenreinigung und Saugstärke. Ein aktives Robotertool erfordert die manuelle Projektkopplung. |
| Weiterer Netzwerkdienst | Unbekannter gültiger DNS-SD- oder UPnP-Dienst | Die Dienstklasse lässt sich benennen. Es gibt keine automatische Verbindung. |
| Netzwerkgerät | Dynamischer IPv4-Eintrag in der Nachbartabelle von B1 | Ein Hinweis mit **ARP** und Status **Unbekannt**. Er löst weder eine Anwesenheitsmeldung noch eine Steuerfreigabe aus. |
| VNC, RDP und SSH | RFB oder VNC, RDP, SSH und SFTP | Name und Raum zuordnen. JARVIS startet keine Fernsitzung. |
| Netzwerkrechner und Dateidienste | Workstation, SMB, NFS, AFP, WebDAV, WebDAV über TLS oder FTP | Der Fund zeigt den Dienst. Freigaben werden weder aufgelistet noch eingehängt. |
| Drucker und Scanner | IPP, IPPS, LPD, Direktdruck, eSCL, Scanner oder SANE | Ein Multifunktionsgerät erscheint mit allen erkannten Druck- und Scanverfahren in einem Eintrag. |
| 3D-Druck | Creality, OctoPrint, Moonraker und PrusaLink | Bei einer passenden Modellmeldung erscheint zum Beispiel **Creality K2**. Du kannst einen Namen und Raum zuordnen. JARVIS löst keinen Druckauftrag aus. |
| Medien und Video | Plex, AirPlay-Audio, Spotify Connect, Sonos, RTSP und RTSPS | Die Einrichtung der Mediathek und die Kamerafreigaben bleiben getrennt. |
| Smart Home | Home Assistant, HomeKit, Matter, Thread, Hue, Shelly und MQTT | Die Meldung allein erlaubt weder eine Kopplung noch das Schalten von Geräten. |
| Haus und Energie | Zigbee, Z-Wave, LIFX, Nanoleaf, Home Connect, Miele, Raumklima, Zähler, Photovoltaik, Ladestationen und USV | Bei einer spezifischen Meldung zeigt JARVIS den Systemtyp. |
| Medien und Netzwerk | Samsung, Philips, Android TV, Apple TV, HEOS, Bose, Kodi, Router und UPnP-Medienserver | Nur für bereits unterstützte Empfänger steht die Medieneinrichtung zur Verfügung. |
| Sonstige Dienste | HTTP oder HTTPS über mDNS | Geeignete HTTP-Umweltsensoren können einen [lokal simulierten Leseadapter](JARVIS-12.5.md) erhalten. Echte Messungen brauchen eine separate Freigabe. |

JARVIS gruppiert die neuen Dienstmeldungen nach lokalem Host und Funktion. Ein Rechner mit VNC und SMB erscheint deshalb mit zwei Einträgen. Meldet derselbe Rechner mehrere VNC-Displays über `_rfb._tcp` oder `_vnc._tcp`, genügt eine Quittierung für VNC. Eine zusätzliche allgemeine Web- oder Rechnermeldung entfällt bei einem konkreten Fund. Im Verzeichnis stehen nur bekannte Profilbezeichnungen und eine Kennung. Namen vergibst du selbst.

Valetudo-Meldungen über mDNS und SSDP von derselben Adresse erscheinen pro Suchrunde gemeinsam. Dabei hat die Modellangabe aus mDNS Vorrang. Die authentifizierte MQTT-Kennung ist frei wählbar. Deshalb können Netzwerkfund und Broker-Eintrag nebeneinander stehen. Ein ähnlicher Name überträgt keine Berechtigungen.

Verschiedene Geräte mit derselben behaupteten Kennung werden bei einem erkannten Adresskonflikt im selben Suchlauf verworfen. Die Nachbartabelle von B1 ist kein vollständiges Verzeichnis der WLAN-Clients des Routers. Geräte ohne eigene Meldung oder vorherigen Kontakt zu B1, isolierte Clients und reine IPv6-Geräte können fehlen. Ein alter ARP-Eintrag kann auch nach dem Ausschalten noch sichtbar sein.

## Name und Raum

Wähle bei einem Fund **Benennen**, gib zum Beispiel **Fernseher** und **Wohnzimmer** ein und bestätige die Vorschau mit dem lokalen Anmeldecode. Der Eintrag bleibt bei einem IP-Wechsel erhalten, solange die Geräte- oder Dienstkennung gleich bleibt. Die Zuordnung gilt für ein Projekt. **Zuordnung entfernen** löscht die gespeicherte Beschriftung. Ein weiterhin gesendeter Dienst kann danach erneut unter **Neue Funde** erscheinen.

Bereits eingebundene Geräte behalten den Namen, Raum und die Grenzen ihres jeweiligen Adapters. Deren Einrichtung änderst du direkt dort. Die Zuordnung im Verzeichnis erzeugt weder einen Zugang noch einen Schaltbefehl.

Mit verifizierter Stimme, dem persönlichen Recht **Geräteverzeichnis, Raumstatus, Anwesenheit und Gerätestopp** und mindestens Stufe 3 für Sprache, Geräte und Smart Home funktionieren zum Beispiel folgende Befehle.

- „Hey Jarvis, welche Geräte sind online?“
- „Hey Jarvis, suche alle Geräte.“ Die Antwort zählt die sichtbaren Einträge und die Online-Meldungen getrennt. Nur Administratoren hören auch die Anzahl der ARP-Hinweise.
- „Hey Jarvis, hast du meinen Eureka gefunden?“ Mit dem persönlichen Saugerrecht nennt JARVIS den aktuellen Netzwerkfund und den MQTT-Status getrennt.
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

Unter **Projekte → Geräte** zeigt die Statuszeile, ob die Kamerasuche freigegeben ist, der Kameradienst aktiviert wurde oder die letzte vollständige Suchrunde keinen ONVIF-Videosender gemeldet hat. Eine Dienstmeldung kann auch bei ausgeschaltetem Kameradienst als Hinweis sichtbar sein. Die Erkennung nimmt keine Verbindung zum Stream auf und bewegt die Kamera nicht.

Bei einer Dual-Kamera zählt jede eindeutige ONVIF-Endpunktkennung einmal. Mehrere Dienstadressen desselben Endpunkts sind kein Beleg für weitere Kanäle. Meldet die Kamera einen einzigen Endpunkt, können dennoch mehrere Profile vorhanden sein. Für jeden benötigten Kanal eine eigene Kamera-ID und das zugehörige Profil gemäß [Kameraeinrichtung](PHASE-14.md) hinterlegen und die Rechte gesondert prüfen. Meldungen desselben Endpunkts von mehreren Adressen bleiben gesperrt.

Für die automatische Erkennung müssen B1 und die Geräte lokale Multicast-Nachrichten austauschen können. Prüfe bei fehlenden Funden die Schnittstelle, Client-Isolation im WLAN und die VLAN-Grenzen. Die relevanten UDP-Ports sind 5353 für mDNS, 1900 für SSDP und 3702 für WS-Discovery. Für das Verzeichnis müssen keine Ports ins Internet weitergeleitet werden.

Die [LAN-Erkennung](../app/discovery/lan.py) behält die festen Ports der bestehenden Adapter bei. Die zusätzlichen Profile erlauben für Dienstmeldungen den angekündigten Port von 1 bis 65535. Die optionalen Diensttypen `_b1-terminal._tcp.local.` und `_b1-mic._tcp.local.` sind für Clients vorgesehen, die sich selbst auf Port 443 ankündigen. Ein gewöhnlicher Browser erscheint über den bestehenden Kopplungsdialog. Der Valetudo-Adapter liest nur Meldungen aus seinem eigenen lokalen Broker. Ein fremder MQTT-Broker wird nicht durchsucht.

Prüfe auf B1 zuerst die Anzeige, dann die Namenszuordnung und das Wiedererkennen nach einem Adresswechsel. Schalte am Testgerät den Dienst aus und prüfe den nächsten Suchlauf. Eine gefundene Kamera darf dabei keine Aufnahme starten und der Sauger darf keine Fahrt beginnen. Die automatisierten Tests verwenden simulierte Geräte und Sprachproben.

## Wie die automatische Suche arbeitet

Der Dienst sucht auch ohne Sprachbefehl und ohne geöffnete Oberfläche. Bei der Anmeldung zeigt JARVIS die aktuell sichtbaren, noch unbestätigten Funde an. Ein kurzzeitig eingeschaltetes Gerät zwischen zwei Runden kann fehlen. Wenn der Rechner, auf dem die Suche läuft, selbst einen Dienst anbietet, wird seine eigene Schnittstellenadresse ausgeschlossen.

| Verfahren | Umfang und Verhalten |
| --- | --- |
| DNS-SD über mDNS | Von 706 festen Diensttypen haben 174 eine besondere Zuordnung, beispielsweise zu Geräten, Protokollen oder Adaptern. Für 532 weitere kennt JARVIS den registrierten Dienstnamen und das Transportprotokoll. Ein bekannter Dienstname allein belegt kein bestimmtes Gerätemodell. |
| Variable Dienstnamen | In jeder Runde fragt JARVIS nach den lokal angebotenen Typen gemäß [RFC 6763, Abschnitt 9](https://www.rfc-editor.org/rfc/rfc6763#section-9). Bei einem Typ wie `_creality-<Kennung>._udp.local.` sucht JARVIS in der Instanz und im lokalen Hostnamen nach bekannten Modellbezeichnungen. Die Anzeige übernimmt nur festgelegte Namen wie **Creality K2**. |
| Antworten nur auf direkte Anfragen | 54 feste Profile einschließlich `_valetudo._tcp.local.` werden in jeder Runde direkt abgefragt. Für 120 weitere wechseln die Abfragen in Gruppen von bis zu 16. Bei durchgehenden Antworten ist nach acht Runden, also etwa vier Minuten, jede Gruppe einmal an der Reihe gewesen. Ein gefundener Typ wird anschließend in jeder Runde geprüft. |
| Zusätzliche Diensttypen | Bis zu 96 zusätzliche Typen pro Runde. JARVIS merkt sich ihre Schreibweise bis zu 120 Sekunden nach dem letzten Hinweis im Arbeitsspeicher. Für den Online-Status ist immer eine frische Meldung nötig. Beim Wechsel der Schnittstellen wird die Liste verworfen. Ein gültiger, unbekannter Dienst kann als **Weiterer Netzwerkdienst** erscheinen. |
| SSDP und UPnP | Neben Medienempfängern und `ssdp:all` fragt JARVIS gezielt `upnp:rootdevice` ab. So kann Valetudo auch ohne mDNS antworten. JARVIS prüft die Kennung, das Serverformat und den lokalen Pfad samt Absender, ohne die URL aufzurufen. Neben 44 festen Profilen erscheinen auch unbekannte UPnP-Geräte und Dienste mit gültiger Meldung. |
| Passive Hinweise | Der Container liest bis zu 512 Zeilen aus `/proc/net/arp` im Hostnetz. Nur eindeutige dynamische Einträge auf den gewählten privaten Schnittstellen kommen infrage. Aktuelle Dienstmeldungen haben Vorrang. Fehlt die Tabelle, läuft die übrige Suche weiter. |
| Begrenzung | Pro Runde löst JARVIS bis zu 64 mDNS-Instanzen auf und veröffentlicht höchstens 64 Dienstfunde mit bis zu acht Profilbezeichnungen sowie bis zu 64 zusätzliche ARP-Hinweise. Ein Eintrag kann mehrere Protokolle enthalten. |

Die Kataloge liegen lokal im Web-Image. Für die Suche ist kein Internetzugang nötig. Die neuen Profile nutzen nur Dienstmeldungen mit einer eindeutigen lokalen IPv4-Adresse. JARVIS öffnet keine Sitzung zum gemeldeten Dienst und folgt keinen Adressen aus den Antworten. Der Suchdienst schreibt keine rohen Gerätekennungen, Hostnamen oder IP-Adressen ins Geräteverzeichnis. Für den vorhandenen Einrichtungsassistenten und freigegebene Sensoren gelten weiter deren getrennte Prüfungen und Datenwege.

### Öffentliche Quellen und Pflege

Für Valetudo 2026.10.0 sind die [DNS-SD-Ankündigungen](https://github.com/Hypfer/Valetudo/blob/2026.10.0/backend/lib/NetworkAdvertisementManager.js) und das [SSDP-Antwortformat](https://github.com/Hypfer/Valetudo/blob/2026.10.0/backend/lib/utils/SSDPServer.js) maßgeblich.

Die [Gerätegruppen](../app/discovery/profiles.py) und [UPnP-Zuordnungen](../app/discovery/upnp.py) werden im Projekt gepflegt. Die variablen Creality-Typen und die Erkennung der Modellbezeichnung K2 wurden zusätzlich an lokalen Ankündigungen überprüft. Im Repository stehen keine gerätespezifischen Kennungen aus diesem Test.

Für den [lokalen Namenskatalog](../app/discovery/registry.py) verwendet der [Generator](../tools/build_discovery_catalog.py) ausschließlich Dienstkennungen aus folgenden Dateien. Stand ist der 28. Dezember 2026.

1. [IANA-Verzeichnis als CSV](https://www.iana.org/assignments/service-names-port-numbers/service-names-port-numbers.csv) mit TCP- und UDP-Dienstnamen ohne feste Portzuweisung. SHA-256 der verwendeten CSV-Datei `08e85b238aa44e45ebff71b075ed81b07831682d620287fea6e50562580118a8`.
2. [Home Assistant · Zeroconf](https://github.com/home-assistant/core/blob/15b63721ff87ac36ee45d8239945de469cb154ae/homeassistant/generated/zeroconf.py)
3. [Avahi · Diensttypen](https://github.com/avahi/avahi/blob/2fa5b55b75331c87e1c6cc4884857ec394b631c5/service-type-database/service-types)
4. [network_tools · mDNS](https://github.com/osociety/network_tools/blob/04b92864823f3c291fbaa195feaf99c7f1b7538a/lib/src/mdns_scanner/list_of_srv_records.dart)

Für eine Aktualisierung die vier Dateien lokal bereitstellen. Im Entwicklungsklon den neuen Katalog zunächst separat erzeugen und die Abweichungen prüfen.

```sh
python3 -B tools/build_discovery_catalog.py service-names-port-numbers.csv zeroconf.py service-types list_of_srv_records.dart > /tmp/b1-registry.py
diff -u app/discovery/registry.py /tmp/b1-registry.py
```

Weitere Referenzen sind die [UPnP-Gerätespezifikationen der Open Connectivity Foundation](https://openconnectivity.org/developer/specifications/upnp-resources/upnp/), [Home Assistant · SSDP](https://github.com/home-assistant/core/blob/15b63721ff87ac36ee45d8239945de469cb154ae/homeassistant/generated/ssdp.py) und die [Hinweise zu PrusaLink und OctoPrint](https://github.com/HoffmanEngineering/printlog-bridge/blob/main/docs/adapters.md).
