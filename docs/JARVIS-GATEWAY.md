# JARVIS-Gateway mit CC2652P7 und Infrarot

Ein klassischer ESP32-WROOM verbindet einen TI-Koordinator mit Zigbee2MQTT auf B1. Gleichzeitig kann JARVIS damit Fernbedienungen anlernen und gespeicherte Tasten senden. Pro ESP wählst du beim Firmwarebau Ethernet oder WLAN. Für Dauerbetrieb empfiehlt sich Ethernet. Das Gateway benötigt weder Home Assistant noch ein Tuya-Konto.

Der Aufbau hat zwei unabhängige Datenwege. JARVIS prüft die ESP-Firmware, empfängt Status und bedient IR über den B1-Gerätebroker mit TLS. Zigbee2MQTT spricht das serielle ZNP-Protokoll des CC2652P7 über TCP. Ein eigener lokaler MQTT-Broker trennt die Zigbee-Themen von den ESP-Geräten.

**Vor dem Anschluss** eine feste DHCP-Zuordnung für B1 und eine weitere für den ESP einrichten. Der ESP akzeptiert als einzige Gegenstelle die als `B1_IOT_ADDRESS` hinterlegte private IPv4-Adresse von B1. Auf einem B1 mit mehreren Netzwerkkarten muss genau diese Adresse beim ESP ankommen. Der Port 6638 überträgt unverschlüsselte Koordinatordaten. Die Quelladresse authentifiziert keinen Prozess. Für diesen Weg ein vertrauenswürdiges, isoliertes Gerätenetz verwenden, nur B1 zulassen und keine Portfreigabe ins Internet anlegen. Ein lokaler Prozess auf B1 mit Zugriff auf diesen Port könnte den Koordinator direkt bedienen.

## Stückliste und Anschlussplan

| Teil | Ausführung |
| --- | --- |
| ESP | [ESP32-DevKitC mit WROOM-32](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32/esp32-devkitc/user_guide.html), mindestens 4 MiB Flash, GPIO 16 und 17 frei. Keine WROVER-Platine mit PSRAM, kein C3 oder S3 für dieses Profil. |
| Zigbee | [CC2652P7](https://www.ti.com/product/CC2652P7) auf einer Trägerplatine mit 3,3-V-UART, passender Antenne und [Z-Stack-Koordinator-Firmware](https://github.com/Koenkk/Z-Stack-firmware/tree/master/coordinator/Z-Stack_3.x.0). Das Image muss ausdrücklich für Platine und Funkfrontend passen. |
| Ethernet, optional | [W5500-Modul](https://esphome.io/components/ethernet/) mit RJ45, Übertragern, herausgeführtem Interrupt und Reset. SPI mit 20 MHz. |
| IR-Sender | TSAL6200, AO3400A, 100 Ω / 0,5 W, 220 Ω und 100 kΩ |
| IR-Empfänger | TSOP38238 mit 100 nF direkt an der Versorgung |
| Versorgung | Geregelte Kleinspannung, USB-Datenkabel und zum Strombedarf der Module passender 3,3-V-Regler. Spitzenlast von Funk, Ethernet und IR zusammen berücksichtigen. |

Spannungsfrei verdrahten. Die GPIOs arbeiten mit 3,3 V. Versorgung und Pinansicht anhand der konkreten Trägerplatinen prüfen. Bei externer Modulversorgung die Masse verbinden und eine Rückspeisung in den USB-Anschluss vermeiden. Antennenbereiche freihalten und die SPI-Leitungen kurz halten.

| ESP32 | Gegenstelle |
| --- | --- |
| GPIO 16, RX2 | TXD des CC2652P7 |
| GPIO 17, TX2 | RXD des CC2652P7 |
| GPIO 25 | Über 220 Ω an das Gate des AO3400A, 100 kΩ vom Gate nach GND. Source an GND. Drain an die Kathode der TSAL6200, Anode über 100 Ω an 5 V. |
| GPIO 27 | TSOP38238 Pin 1 OUT. Pin 2 an GND, Pin 3 an 3,3 V. |
| GPIO 18, 19, 23 | W5500 SCK, MISO, MOSI in dieser Reihenfolge |
| GPIO 21, 22, 26 | W5500 CS, INT, RST in dieser Reihenfolge |
| GND | Gemeinsame Masse aller Module |

Die [IR-Bauanleitung](IR-HUB.md#eigener-sender-mit-lernempfänger) enthält Datenblätter und den ersten Test am Receiver. IR-Sendediode und Lernempfänger optisch gegeneinander abschirmen. Für WLAN das Ethernet-Modul weglassen.

**Der CC2652P7 ist ein eigener Mikrocontroller.** Vor dem Verbinden die vom Platinenhersteller dokumentierte ZNP-Firmware als Koordinator mit 115200 Baud, 8N1, ohne RTS/CTS prüfen oder mit dessen Werkzeug separat aufspielen. Auf einer Platine mit USB-UART-Adapter die zweite TX-Quelle nach Herstelleranleitung abtrennen. JARVIS flasht nur den ESP. Die Drahtbrücke hat keinen Bootloader-, Reset- oder Updatezugriff auf den TI-Chip. Ein bereits verwendetes Zigbee-Netz vor einem Wechsel einschließlich Koordinator-Backup sichern.

## B1 vorbereiten

Die folgenden Schritte sind für die freigegebene lokale Installation vorgesehen. Bei einem Update zuerst die [Updatesicherung mit Rückweg](UPDATESICHERUNG.md) und die [separaten Gerätebestände](SICHERUNGSINVENTAR.md) prüfen. Die bestehende Startvariante für Kameras, Terminals und Valetudo beibehalten.

1. In `.env` die private B1-Adresse als `B1_IOT_ADDRESS` setzen. Die folgenden Beispiele verwenden für den **ESP** die reservierte Adresse `192.168.65.4`. Das interne Docker-Netz `172.30.65.0/28` muss frei sein.
2. Für eine neue Zigbee-Installation die Images vorbereiten. Nur dieser Vorbereitungsschritt erfordert Paketquellen oder einen bereits gefüllten lokalen Vorrat. `gateway-install` baut Webdienst, Gerätebroker, Firmwarewerkzeug und Tuya-Adapter und lädt Zigbee2MQTT 2.15.0. Für die WLAN-Variante statt `nodes-lan` den interaktiven Befehl `nodes-wifi` ausführen. `nodes-lan` belässt ein vorhandenes WLAN-Profil unangetastet.

```sh
./b1 gateway-install
./b1 nodes-lan
./b1 gateway-setup 192.168.65.4
./b1 tuya-on
./b1 offline-devices
./b1 nodes-scan
```

3. `gateway-setup` bereitet ein **neues** Netz vor. Die Einrichtung verweigert bereits belegte Verzeichnisse. Eine vorhandene externe Zigbee-Konfiguration in `.local/tuya/config/devices.json` bleibt erhalten und sperrt die parallele lokale Zuordnung. Für ein bestehendes Netz siehe unten.
4. Über `./b1 nodes-usb /dev/ttyUSB0` den zuvor geprüften ESP-Anschluss freigeben. Unter **Projekte → Geräte → ESP per USB einrichten** den USB-Chip prüfen. Unter **Zigbee2MQTT und Infrarot** die passende Variante auswählen. Den Raum, die Position und mindestens Gerätestufe 3 setzen. Den erzeugten Anschlussplan mit dem Aufbau abgleichen. Nur das passende signierte Image nach eigener Bestätigung schreiben. Die [USB-Anleitung](JARVIS-6.5.md) erklärt Freigaben, Rücklesen und Wiederherstellung.
5. Zwei gültige Rückmeldungen abwarten. Bei **Bereit** mit `./b1 nodes-detach` den USB-Zugriff beenden. Im Gerätebereich müssen für das aktive Projekt die Stufen für Geräte und Smart Home mindestens 3 betragen. Unter **CC2652P7** muss „wartet auf Zigbee2MQTT“ erscheinen.
6. Erst jetzt den Koordinator verbinden. Das Geräteprofil startet den lokalen Broker und den Adapter. Der Funkdienst erhält einen eigenen Startbefehl. Nach einem B1-Neustart gegebenenfalls zuerst die Geräteprüfung wiederholen.

```sh
./b1 gateway-start
./b1 gateway-list
```

Beim ersten Start erzeugt Zigbee2MQTT eine Netzwerkkennung und einen Netzwerkschlüssel. Der Start kann länger dauern. Eine bestätigte leere Liste ist bei einem neuen Netz normal. „TCP verbunden“ allein belegt nur den Socket. Bei einer funktionsfähigen Funkplatine müssen die UART-Zähler in beiden Richtungen steigen.

## Ein Gerät anlernen

1. Im lokalen B1-Terminal mit `./b1 gateway-join 60` das Netz für eine Minute öffnen. Zulässig sind 60 oder 120 Sekunden sowie 0 zum Schließen. Während des Fensters können auch andere Geräte in Reichweite beitreten.
2. Den gewünschten Sensor oder Aktor gemäß seiner Anleitung in den Kopplungsmodus versetzen. Das Fenster mit `./b1 gateway-join 0` schließen. Bei unklarer Rückmeldung die volle Zeit abwarten und das Inventar kontrollieren. Der Bedienbefehl wird nicht automatisch wiederholt.
3. `./b1 gateway-list` zeigt unterstützte Geräte mit IEEE-Adresse und erkannten Messfeldern. Im Geräteverzeichnis erscheinen auch kompatible Produkte anderer Hersteller unter dem Tuya-Adapter. Die Meldung allein verleiht keine Schaltrechte.
4. Für den gewählten Sensor die lokale Datei `.local/gateway/client/devices.json` mit Rechten `0600` bearbeiten. Sie enthält eine Liste. Die Beispieladresse durch die angezeigte IEEE-Adresse ersetzen. Für eindeutige Brokerrechte bleibt der Zigbee2MQTT-Name gleich der IEEE-Adresse. Einen sprechenden Namen in JARVIS vergeben.

```json
[
  {"via":"zigbee","id":"0x0011223344556677","name":"0x0011223344556677","profile":"sensor"}
]
```

5. Mit `./b1 gateway-stop` den Koordinator geordnet lösen. Dann `./b1 tuya-on` zur Prüfung und erneut das bisherige Geräteprofil starten. Dabei werden die Brokerrechte für die eingetragenen Geräte neu erstellt. Nach der ESP-Prüfung erneut `./b1 gateway-start` ausführen. Im [Geräteverzeichnis](TUYA.md#zigbee2mqtt-aktiv-bedienen) Raum, Profil, Benutzer und zulässige Kanäle einzeln bestätigen. Ein schlafender Sensor muss für die erste Messung eventuell geweckt werden.

Je nach [Gerätemodell](https://www.zigbee2mqtt.io/supported-devices/) sind Eigenschaften unterschiedlich. Tuya-WLAN, Bluetooth und Bluetooth Mesh haben eigene Verbindungswege. Die Zigbee-Kopplung läuft am lokalen Terminal. Für freigegebene Schaltvorschläge und IR-Tasten ist Sprachbedienung möglich.

## Infrarot parallel verwenden

Im Gerätebereich das Gateway auswählen und **Infrarot → Fernbedienungen** öffnen. Beispielsweise „Receiver“, „Leiser“ und 38 kHz wählen. Während der zwölf Sekunden die Originaltaste einmal drücken. Die Aufnahme prüfen, bestätigen und der gewünschten Stimme diese einzelne Taste freigeben. Anschließend „Drücke Leiser am Receiver im Wohnzimmer“ testen. Die Hub-Bestätigung bedeutet, dass der Sendebefehl angenommen wurde. Eine Rückmeldung des Pioneer über den optischen Weg gibt es nicht.

## Bestehendes Zigbee2MQTT auf B1

Bei vorhandener Instanz nur `./b1 nodes-install`, das gewünschte Netzwerkprofil und die ESP-Einrichtung verwenden. Den vorhandenen Broker nach [Tuya](TUYA.md) oder mit dem [reinen Lesezugang](ZIGBEE.md) anbinden. Vor einer Koordinatormigration das alte Datenverzeichnis und die Zigbee2MQTT-Sicherung prüfen. Nach geordnetem Stopp nur den Adapterabschnitt anpassen. Niemals zwei Instanzen am selben Koordinator betreiben.

```yaml
serial:
  port: tcp://192.168.65.4:6638
  adapter: zstack
  baudrate: 115200
  rtscts: false
```

JARVIS erkennt die Ankündigung `_b1-znp._tcp` im lokalen Netz. Sie liefert einen Hinweis und keine automatische Vertrauensstellung. Für [Zigbee2MQTT](https://www.zigbee2mqtt.io/guide/configuration/adapter-settings.html) wird die reservierte IP fest eingetragen.

## Betrieb und Fehlerdiagnose

| Anzeige oder Ereignis | Prüfung |
| --- | --- |
| Gesperrt | Geräteprüfung, Stufen, Privatmodus und B1-MQTT prüfen. Ein frischer Status allein hebt eine Pause nicht auf. |
| Wartet auf Zigbee2MQTT | Prüfen, ob die reservierte ESP-IP und die von B1 verwendete Quelladresse stimmen. Dann den Dienst starten. |
| TCP verbunden, nur TX steigt | Stromversorgung und GND prüfen. UART kreuzen, Baudrate und Koordinator-Firmware prüfen. |
| Unterbrechungen steigen | Der Zähler erfasst auch getrennte Clients. Ethernet, Versorgung und eine mögliche zweite Instanz prüfen. |
| Kein IR-Empfang | GPIO 27, Empfängerorientierung, Trägerfrequenz und optische Abschirmung prüfen. |
| Keine Schaltbestätigung | Echten Zustand prüfen. Modell, Schreibrecht und Verfügbarkeit in Zigbee2MQTT kontrollieren. |

Bei Gerätestopp oder getrennter MQTT-Verbindung sperrt die Firmware den TCP-Zugang. Ohne erneuerte Freigabe endet die Verbindung nach rund zehn Sekunden. Das schaltet bereits betätigte Geräte nicht aus. Lokale Zigbee-Bindungen und ein bereits offenes Anlernfenster können weiterwirken. Vor Wartung das Anlernfenster schließen und `./b1 gateway-stop` ausführen. Die gemeinsame Quelle kann Geräte mehrerer Projekte versorgen. Eine Pause des ESP betrifft diese gesamte Quelle.

`./b1 tuya-off` beendet auch die übrigen Tuya-Dienste. Danach löst `./b1 gateway-off` die lokale Brokerzuordnung ohne Datenlöschung. `./b1 gateway-on` bindet eine vorhandene Einrichtung erneut ein. Für einen IP-Wechsel erst den Funkdienst stoppen und ausschließlich die Zeile `serial.port` in der privaten `.local/gateway/data/configuration.yaml` ändern. Netzwerkschlüssel, Zertifikate, Sicherungen und Firmware niemals in Git übernehmen.

## Prüfung im Entwicklungsklon

- `tests/test_universal_gateway.py` prüft Profilgrenzen, mDNS, USB-Zuordnung, Freigaben, IR-Lernen, Sprachbedienung und Widerruf an simulierten Geräten.
- `checks/nodes_docker.py` prüft den getrennten Broker mit Mosquitto auf Loopback. `checks/nodes_browser.py` prüft die Profilauswahl im Browser.
- `checks/znp_bridge.cpp` prüft den tatsächlichen Transportcode mit Teilübertragungen und simuliertem UART. Das Firmware-Image baut beide Varianten vor und wiederholt den Bau ohne Netz.
- Vor Dauerbetrieb am realen Aufbau einen Sensor, einen ungefährlichen Aktor und eine IR-Taste testen. Während der IR-Aufnahme eine Sensoränderung auslösen, anschließend Gerätestopp, Wiederanlauf und Ausfall der Netzwerkverbindung prüfen.
