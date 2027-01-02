# IR-Fernbedienungen mit JARVIS

Für den kombinierten Betrieb mit Zigbee2MQTT und optionalem Ethernet den [Anschlussplan des JARVIS-Gateways](JARVIS-GATEWAY.md) verwenden. Die IR-Tasten und Sprachrechte bleiben gleich.

Ein Hub im Wohnzimmer kann Tasten für den Receiver, den Fernseher und weitere Geräte speichern lassen. JARVIS hält die Pulsfolgen im verschlüsselten Projektgedächtnis auf B1. Der ESP32 sendet und empfängt optisch. Am Pioneer VSX-531 bleiben Gehäuse und RMC-Leitung unberührt.

**Voraussetzungen.** Der Betrieb braucht das lokale WLAN und den B1-Gerätedienst mit MQTT über TLS. ESPHome dient als Werkzeug zum Firmwarebau. Weder Home Assistant noch ein Internetdienst werden zur Steuerung benötigt. Für die einmalige Vorbereitung der Docker-Images sind Paketquellen oder vorbereitete Images erforderlich.

## Hardware auswählen

| Aufbau | IR-Sender | Lernempfänger |
| --- | --- | --- |
| ESP32 DevKit, klassischer ESP32 mit mindestens 4 MiB Flash | GPIO 25 über MOSFET | GPIO 27, aktiv Low |
| Seeed XIAO Smart IR Mate mit ESP32-C3 | D1, GPIO 3, eingebaut | D2, GPIO 4, eingebaut |

Beim IR Mate reicht das USB-Datenkabel. Die Firmware ersetzt die Werksfunktionen, einschließlich der bisherigen Bedienung per Touch und der Anbindung an die ESPHome-API. Vor dem Überschreiben den Rückweg zur [Seeed-Werksfirmware](https://wiki.seeedstudio.com/XIAO_IR_Mate_Smart_IR_Remote/) prüfen und vorhandene Konfigurationen getrennt sichern. Die Chipabfrage erkennt einen C3, aber keine bestimmte Trägerplatine. Die Zuordnung D1 und D2 ist im [XIAO-Pinplan](https://wiki.seeedstudio.com/XIAO_ESP32C3_Getting_Started/) dokumentiert.

### Eigener Sender mit Lernempfänger

Ein Vorschlag für einen einzelnen, gerichteten Sender an geregelten 5 V aus USB. Nur spannungsfrei verdrahten. Die IR-LED erhält ihren Strom über den Treiber. Alle genannten Massen gehören zum selben Aufbau. Es gibt keine elektrische Verbindung zum AV-Receiver.

| Bauteil | Anschluss |
| --- | --- |
| [AO3400A](https://www.aosmd.com/products/mosfets/low-voltage-mosfets-12v-30v/ao3400a) auf passendem Adapter | Source an GND. Gate über 220 Ω an GPIO 25. Zwischen Gate und GND 100 kΩ als Pulldown. |
| [Vishay TSAL6200](https://www.vishay.com/docs/81010/tsal6200.pdf), 940 nm | Vom 5-V-Anschluss über 100 Ω mit 0,5 W an die Anode. Kathode an Drain des MOSFET. |
| [Vishay TSOP38238](https://www.vishay.com/docs/82491/tsop382.pdf), 38 kHz | Pin 1 OUT an GPIO 27, Pin 2 an GND, Pin 3 an 3,3 V. Pinansicht im Datenblatt beachten. |
| Keramikkondensator 100 nF | Direkt zwischen Versorgung und GND des Empfängers. |

Bei angenommenen 1,3 V an der LED ergeben sich während eines eingeschalteten Trägerimpulses rund 37 mA. Nur die 3,3-V-Logik an die GPIOs führen. Die LED auf den Empfänger des Zielgeräts ausrichten, den Lernempfänger gegen direktes Licht der Sendediode abschirmen. Keine IR-Leistungsstrahler oder fokussierenden Linsen einsetzen. Reichweite und Strom am realen Aufbau prüfen.

## B1 und Hub verbinden

1. Die vorhandenen [Gerätedienste und Sicherungen](JARVIS-6.5.md) prüfen. Die feste private IPv4-Adresse von B1 in der lokalen Konfiguration unter `B1_IOT_ADDRESS` setzen. Das ESP-WLAN muss B1 auf TCP 8883 erreichen können.
2. Mit dem aktualisierten Checkout Webdienst, Broker und Firmwarewerkzeuge vorbereiten. Eine vorhandene WLAN-Konfiguration kann weiterverwendet werden. Für bereits eingerichtete Kameras, Terminals und Valetudo die passende Kombination des vorhandenen Offline-Starts beibehalten.

   ```sh
   ./b1 backup
   ./b1 nodes-install
   ./b1 nodes-wifi
   ./b1 offline-devices
   ./b1 nodes-scan
   ```

3. Den tatsächlich angezeigten Anschluss mit `./b1 nodes-usb /dev/ttyUSB0` freigeben. Ein XIAO kann zum Beispiel als `/dev/ttyACM0` erscheinen.
4. Unter **Projekte → Geräte** den Raum anlegen und die Geräteeinrichtung freigeben. Unter **ESP per USB einrichten** zuerst **USB-Chip prüfen**, dann **IR-Hub vorbereiten** wählen. Passendes Board, Verdrahtung, Position im Raum und Gerätestufe ab 3 prüfen. Das Profil belegt das Board exklusiv. Der ESP8266 wird für IR nicht unterstützt.
5. **Anschlussplan anzeigen**, Aufbau bestätigen, **Gerät zuordnen** und Firmware erstellen. Für das Schreiben die Stufen für Projekt, Geräte, Smart Home sowie Firmware und USB gemäß der Geräteanleitung prüfen. Nur die passende signierte Version nach Prüfung der Vorschau ausdrücklich flashen.
6. Zwei frische Meldungen der erwarteten Firmware abwarten. Bei **Bereit** mit `./b1 nodes-detach` den USB-Zugriff schließen. Danach reicht eine USB-Stromversorgung. Nach einem Neustart von JARVIS oder einer Pause bei Bedarf die Geräteprüfung erneut starten.

**Erkennung.** Eine passende ESPHome-mDNS-Meldung des IR Mate im selben Netz erscheint als Einrichtungshinweis. Dafür muss die Werksfirmware bereits im WLAN sein und den passenden Namen oder die Projektkennung ankündigen. Ein leeres DevKit wird über USB eingerichtet. Nach der Zuordnung erkennt B1 beide Varianten anhand der Gerätebindung und ihrer MQTT-Meldungen. Eine LAN-Ankündigung löst weder Flashen noch Befehle aus. Beliebige fremde Hub-Protokolle wie Broadlink oder Tuya sind nicht Teil dieses Treibers.

## Erste Taste am Pioneer testen

1. Den IR-Hub wählen, **Infrarot · Fernbedienungen** öffnen und die Geräteeinrichtung aktivieren. Als Fernbedienung **Receiver**, als Taste **Leiser** und zunächst **38 kHz** eintragen.
2. **12 Sekunden anlernen** wählen. Die Originalfernbedienung zum Lernempfänger richten und die Taste einmal kurz drücken. Den Pioneer während der Aufnahme bei Bedarf optisch abschirmen.
3. Vorschau mit Hub, Taste, Trägerfrequenz und Anzahl der Signalabschnitte prüfen. Mit dem Anmeldecode speichern. Pro Hub sind insgesamt 128 Tasten möglich. Gleiche Fernbedienung und gleicher Tastenname ersetzen die Aufnahme und löschen deren bisherige Freigaben.
4. Unter **Gespeicherte Taste** die gewünschte Taste auswählen. Wird sie gelöscht oder wechselt der Hub, bleibt **Einmal senden** bis zur erneuten Auswahl gesperrt. Zum Senden die Taste für den Browser freigeben oder den bestätigten Geräteadministrator verwenden und **Einmal senden** wählen. Die Wirkung am Pioneer prüfen. Bei ausbleibender Bestätigung zuerst den Gerätezustand kontrollieren. JARVIS wiederholt nie automatisch.
5. Für Sprachbedienung das persönliche Stimmprofil mit Geräterecht und Stufe ab 3 sowie die Projektstufen für Sprache, Geräte und Smart Home prüfen. Unter **Geräte** die einzelne **IR-Taste** für diese Stimme freigeben. Eine Browserfreigabe gilt getrennt. Es gibt keine Freigabe für Zeitpläne oder autonome Ausführung.

| Gespeicherte Fernbedienung und Taste | Beispiel nach dem Aktivierungswort |
| --- | --- |
| Receiver · Leiser | „Drücke Leiser am Receiver im Wohnzimmer.“ |
| Receiver · HDMI 1 | „Drück die Taste HDMI eins am Receiver.“ |
| Fernseher · Stumm | „Drücke Stumm auf der Fernbedienung Fernseher.“ |

Bei einem eindeutigen Treffer darf der Raum entfallen. Bei mehreren Treffern einen Raum nennen oder unterschiedliche Namen für die Fernbedienungen wählen. Vorherige Gesprächsinhalte und freie Modellvorschläge führen keine Tasten aus. Ein Wechsel des Hub-Raums widerruft die bisherigen Tastenfreigaben.

## Was die Rückmeldung aussagt

Der Hub bestätigt nur die Annahme eines Sendebefehls. Eine IR-Fernbedienung liefert keine verlässliche Rückmeldung über Lautstärke, Eingang oder Betriebszustand. Ein Gerätestopp blockiert weitere Sendungen. Eine bereits übertragene Taste bleibt wirksam. Für eine Umschalttaste wie Power daher einen Namen wie **Power** verwenden und keine getrennten Ein- und Ausschaltfunktionen ableiten.

- Übertragen werden die gemessenen Impuls- und Pausenzeiten. Der demodulierende Empfänger ermittelt keine Trägerfrequenz. 36, 38, 40 und 56 kHz sind als Sendefrequenzen wählbar. Für andere Frequenzen kann ein dazu passender Lernempfänger nötig sein.
- 55 ms Ruhe beenden die Aufnahme. Der Hub nimmt 7 bis 301 abwechselnde Signalabschnitte mit maximal 300 ms Gesamtdauer und 120 ms Impulszeit an. Manche mehrteiligen Codes, Wechselbits, lange Zustandsrahmen und gedrückt gehaltene Tasten sind damit nur eingeschränkt nutzbar. Funk- und Bluetooth-Fernbedienungen lassen sich auf diesem Weg nicht anlernen.
- Nur für unkritische Unterhaltungselektronik einsetzen. Optisch erreichbare Geräte desselben Typs können gemeinsam reagieren.

## Technische Prüfung

`app/nodes/ir_firmware.py` erzeugt das optische Profil. `app/nodes/ir_wire.py` ordnet die Antworten einer einzelnen Anfrage zu. Der Broker erlaubt einem Hub nur das eigene Rückmeldethema `b1/<Gerät>/ir`. Versionsprüfung, eine einmalige Kennung aus der Statusmeldung und eine Auftragsnummer begrenzen veraltete Befehle. B1 akzeptiert aus dem Browser nur gespeicherte Tastenkennungen zum Senden. Die Pulsfolgen werden im normalen Status und in den Ereignissen nicht ausgegeben.

`tests/test_ir_hub.py` simuliert USB, den optischen Teil und den MQTT-Transport. `checks/nodes_docker.py` enthält den ergänzenden Test mit lokalem Mosquitto für die vorbereitete Containerumgebung. Die Firmwareprüfung und die Statusmeldungen können den optischen Funktionstest am echten Gerät nicht ersetzen.
