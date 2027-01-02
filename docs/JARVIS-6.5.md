# JARVIS 6.5 · Wohnung, ESP und lokale Automatik

### Offline-Bau auf einem vorbereiteten B1

Der ESP8266-Bau prüft die drei vorbereiteten Bibliotheksverzeichnisse vor jedem Lauf
und verwendet einen eigenen temporären Paketindex. Das Alter des allgemeinen
PlatformIO-Caches spielt dafür keine Rolle. Fehlt eine Datei oder weicht ihr Inhalt ab,
bricht der Bau ab. Die Firmware auf dem Gerät bleibt unverändert.

Für einen Werkzeugwechsel zuerst Versionen, Pfade und Prüfsummen in
`app/nodes/offline.py` mit einem geprüften Image abgleichen und beide Boards mit
abgelaufenem HTTP-Cache ohne Netz kompilieren. Eine neue Werkzeugkette erfordert
ein neu vorbereitetes ESP-Image. Weder den globalen Cache verlängern noch einen
Netzzugang für den laufenden Baudienst einrichten.

Unter **Projekte → Geräte** richtest du einen Raum und ein Gerät ein, prüfst die Verdrahtung und verfolgst dessen Rückmeldungen. Alle Berechnungen laufen auf B1 oder dem zugeordneten ESP. Die Geräteerweiterung ist zunächst aus. Sie benötigt weder einen Cloud-Zugang noch Home Assistant. Für eine vorhandene Home-Assistant-Installation gilt weiter die getrennte Freigabe des bisherigen Adapters. Dieser Adapter bleibt im Offline-Modus abgeschaltet.

Das [JARVIS-Gateway](JARVIS-GATEWAY.md) verbindet den klassischen ESP32 mit einem CC2652P7, Infrarot und wahlweise einem W5500. Die Ethernet-Variante funktioniert ohne WLAN-Profil.

Für den [IR-Hub mit ESP32 oder XIAO Smart IR Mate](IR-HUB.md) gelten eigene Anschlüsse und Tastenfreigaben.

## Auf B1 einrichten

Eine vorhandene lokale Installation von B1-Home mit aktivem Gedächtnis und Arbeitsbereich wird vorausgesetzt. Für eine neue Installation zuerst die [Grundinstallation](../README.md) abschließen. B1 benötigt eine feste private IPv4-Adresse, die das ESP-WLAN erreichen kann. In `.env` genau einen Eintrag `B1_IOT_ADDRESS` setzen, etwa `B1_IOT_ADDRESS=192.168.65.2`. Diese Beispieladresse durch die eigene B1-Adresse ersetzen. Keine WLAN-Passwörter in `.env` eintragen.

### Einmalige Vorbereitung

```sh
./b1 backup
./b1 nodes-install
./b1 nodes-wifi
./b1 offline-devices
```

`nodes-install` baut Webdienst, MQTT-Dienst und Werkzeugkette. Nur die Vorbereitung braucht Paketquellen. Die Installation kompiliert die Standard- und IR-Profile mit synthetischen Zugangsdaten und wiederholt die Builds ohne Netzwerk. Das kann mehrere Minuten dauern und benötigt mehrere GiB freien Docker-Speicher. `nodes-wifi` fragt SSID und Passwort verdeckt im Terminal ab. Erst danach wird echte Firmware gebaut. Die Werkzeuge verwenden ESPHome 2026.12.2 und esptool 5.7.0. Der Build-Container erhält höchstens zwei CPUs und 5 GiB RAM.

**Vorbereitung auf einem anderen Rechner** ist mit einem Linux-amd64-Rechner und derselben numerischen UID und GID möglich. Aus demselben Checkout `./b1 nodes-install` ausführen und die drei Images über einen vertrauenswürdigen Datenträger übertragen. Auf dem Ziel die Integrität gegen einen separat verifizierten Stand prüfen. Die bestehende B1-Grundinstallation mit Modellen bleibt erforderlich.

```sh
docker image save -o b1-geraete.tar b1-home-web:3 b1-home-nodes:1 b1-home-esp:1
# Auf B1 im passenden Checkout
docker image load -i b1-geraete.tar
./b1 nodes-wifi
./b1 offline-devices
```

Der Start verwendet die lokalen Images mit `--no-build --pull never`. `./b1 offline-devices-cameras` kombiniert sie mit separat freigegebenen Kameras. Die normalen Befehle `./b1 offline` und `./b1 start` beenden die Geräteerweiterung. Der normale Start kann andere bereits freigegebene Adapter aktivieren. Für reinen Offline-Betrieb einen der Offline-Befehle nutzen.

Der Broker bindet TCP 8883 nur an die konfigurierte LAN-Adresse. Er benötigt keine Verbindung ins Internet. Den Zugang am Netz auf das eigene Gerätenetz begrenzen und keine Portweiterleitung ins Internet einrichten. Für physisch vom Internet getrennten Betrieb B1 und die Boards in einem Netz ohne WAN betreiben. Der Broker hat eine Docker-Bridge für eingehende LAN-Verbindungen. Ein Offline-Start ist keine systemweite Firewall.

### USB-Auswahl

```sh
./b1 nodes-scan
./b1 nodes-usb /dev/ttyUSB0
```

Der erste Befehl listet serielle USB-Kandidaten auf B1 auf, ohne sie zu öffnen. Im zweiten Befehl den ermittelten Anschluss einsetzen. Ein stabiler Link unter `/dev/serial/by-id/` ist möglich. Zulässig sind ausschließlich aufgelöste `ttyUSB`- oder `ttyACM`-Zeichengeräte. Der USB-Dienst erhält genau einen Port. Ein Browser auf einem anderen Rechner reicht seinen lokalen USB-Port nicht durch. Nach Umstecken die Auswahl auf B1 wiederholen.

**Vor der ersten Abfrage die Last physisch trennen.** Ein Reset oder Bootloader-Start kann Pins beeinflussen. Chipfamilie und Basis-MAC sind auslesbar. Platinenvariante, Verdrahtung, Versorgung und zulässige elektrische Last müssen am Aufbau kontrolliert werden. Der Anschlussplan enthält GPIO-Nummern. Die Auswahl ist auf unterstützte Profile begrenzt.

## Erste Inbetriebnahme mit der LED-Eckleuchte

1. **Grundriss bearbeiten** öffnen. Den Raum mit Breite, Tiefe und Position in cm anlegen. Objekte und Geräte werden relativ zur linken oberen Raumecke platziert. Ein vorhandener Raum lässt sich über seinen Namen aufrufen. Änderungen pausieren zugeordnete Geräte.
2. Unter **ESP per USB einrichten** den Chip abfragen und die genaue Boardvariante prüfen. Die Zuordnung läuft nach fünf Minuten ab. **Beispiel · LED-Eckleuchte** lädt LED-Treiber, Licht-, Temperatur-, Strom- und Bewegungssensor. Nur tatsächlich montierte Bauteile auswählen. Das Beispiel begrenzt PWM auf 60 %.
3. **Anschlussplan anzeigen**. I²C-Adressen und GPIOs mit dem Aufbau abgleichen. Nur getrennt geschützte Kleinspannungs-Treiber mit definiertem AUS-Zustand, Pulldown und unabhängigem Lastabschalter verwenden. Keine Last direkt am GPIO. Die Freigabe ist ein zusätzlicher Eingang, offen bedeutet AUS. Er ersetzt keine unabhängige Schutzschaltung.
4. Bestätige Profil und Lastschutz. Ordne das Gerät mit lokalem Anmeldecode dem Projekt zu. Unter **Firmware, Selbsttest und Wiederherstellung** die Firmware erstellen. Der Build erzeugt noch keinen Schreibvorgang am USB-Port.
5. Für die Inbetriebnahme unter **Autonomie** Projekt, Smart Home, Geräte und Räume sowie Firmware und USB auf mindestens 3 freigeben. Die Gerätestufe ebenfalls explizit auf 3 setzen. Jede Rechteänderung pausiert vorhandene Geräte und verwirft offene Aufträge.
6. Das Image anhand von Zeitpunkt und SHA-256 auswählen. Bestehende Firmware geht beim Schreiben verloren. JARVIS liest die vorhandene Fremdfirmware nicht aus. Nur fortfahren, wenn das Überschreiben gewünscht ist und eine ggf. nötige Sicherung vorliegt.
7. **Flashen prüfen** bestätigen. JARVIS verifiziert Signatur, Projektbindung, Bauteilprofil, MAC, Chipfamilie und Flashgröße und prüft nach dem Schreiben den Inhalt. Die gleiche serielle Verbindung bleibt bis zum Reset offen. Den USB-Port während eines Schreibvorgangs nicht trennen. Die einmalige Wiederherstellung benötigt Stufe 4 und eine andere aktive, bereits geprüfte Version für dasselbe Gerät. Beim ersten Image bleibt diese Option gesperrt. Nach einem Versionswechsel die Auswahl erneut prüfen.
8. Erst zwei frische Meldungen mit passender Version, fehlerfreien Sensoren, freigegebenem Eingang und ausgeschalteten Ausgängen schließen den Test ab. Die Prüfung hat 90 Sekunden Zeit. Den Freigabeeingang nur bei unabhängig abgeschalteter Last und geprüftem Aufbau betätigen. Der Selbsttest bestätigt die Software-Rückmeldung. Die reale Funktion und der physische Lastschutz benötigen eine separate Abnahme.
9. Nach Abschluss `./b1 nodes-detach` ausführen. Für einen beaufsichtigten Ausgangstest die reale Last erst nach der elektrischen Prüfung verbinden. Einen kleinen freigegebenen Sollwert wählen, Wirkung und Abschaltung prüfen. Danach den Funkkontakt unter kontrollierten Bedingungen unterbrechen und die Abschaltung am realen Aufbau nachmessen.

## Unterstützte Hardware

| Funktion | Klassischer ESP32 DevKit · esp32dev | ESP8266 · NodeMCU v2 |
|---|---|---|
| SDA / SCL | GPIO 21 / 22 | GPIO 4 / 5 |
| Digitaler Bewegungseingang | GPIO 27 | GPIO 16 |
| Freigabekontakt gegen GND | GPIO 32 | GPIO 14 |
| PWM für LED-Treiber | GPIO 25 | GPIO 12 |
| PWM für Kleinlüfter | GPIO 26 | GPIO 13 |
| Digitale Anzeige | GPIO 33 | GPIO 13 |

Für beide Profile wird mindestens 4 MiB Flash vorausgesetzt. Beim ESP8266 schließen Lüfter und Anzeige einander aus. Die Logik verwendet 3,3 V. Unterstützt sind BME280 bei 0x76 oder 0x77, BH1750 bei 0x23 oder 0x5C und INA219 bei 0x40 oder 0x41 mit 0,1-Ohm-Shunt. Messbereich, Genauigkeit und Platzierung vor Verwendung prüfen. Die Temperaturgrenze verwendet den Messort des BME280. Das Verfahren ist ungeeignet für Netzspannung, Türschlösser, Heizung, Alarmschutz und andere sicherheitskritische Funktionen. Zusätzliche Boards oder Treiber erfordern ein geprüftes Profil und einen neuen Offline-Build. Es gibt keinen freien YAML-, C++- oder Shell-Eingang.

## Autonomie und Freigaben

Für einen direkten Ausgangstest das ESP-Gerät [persönlich freigeben](WERKZEUGSTUFEN.md#bedienung-und-automatik). Bei Projekt- und Gerätestufe ab 3 sind direkte Befehle mit Bestätigung unabhängig von den KI-Werkzeugstufen möglich. Für automatische Ausgaben die Automatik je Gerät gesondert erlauben und die konkrete Regel bestätigen. Ihre bisherigen Ablauf- und Sicherheitsgrenzen bleiben erhalten. Für die folgenden technischen und autonomen Wege gelten die Werkzeugstufen.

Wirksam ist die niedrigste Grenze aus System, Projekt, Smart Home, Geräte und Räume, Gerätestufe und den beteiligten Werkzeugen. Die Standardgrenze für neue Werkzeuge ist 2. Der lokale Besitzer bestätigt Änderungen mit einer einmaligen Vorschau und seinem Anmeldecode. Sie verfällt nach 90 Sekunden. Das Sprachmodell kann diesen Weg weder aufrufen noch die Grenzen erhöhen.

| Stufe | Zulässiger Umfang |
|---|---|
| 0 | Status vorhandener Geräte lesen und stoppen. Kein automatischer Wiederanlauf. |
| 1 | Anschlussplan und Regelvorschläge prüfen, Regelbedingungen auf aktuellen Daten simulieren. |
| 2 | Räume, Zuordnung und geprüften Firmware-Build nach Bestätigung verwalten. Kein Schreiben auf das Board. |
| 3 | USB-Schreiben und manuelle Rückkehr mit eigener Bestätigung. Begrenzter Ausgangstest und ausdrücklich aktivierte, reversible Licht- oder Lüfterregel. |
| 4 | Werte innerhalb einer bereits genehmigten Obergrenze absenken. Bei einem Firmwarewechsel optional einmalige USB-Rückkehr zum zuvor geprüften Image. |

**Gerät stoppen** sperrt das Gerät ohne erneuten Code. Der globale Notstopp setzt die Projektgrenzen auf 0 und entfernt Regeln und Wiederherstellungsfreigaben. Der Dienst fordert AUS an und erneuert keine Befehle mehr. Ein bereits begonnener Flashvorgang kann noch zu Ende schreiben. Ein Stoppsignal ist keine physische Trennung. Bei Gefahr den unabhängigen Abschalter verwenden. Nach Neustart, Wiederherstellung oder Rechtewechsel muss ein Gerät erneut geprüft und jede Regel neu freigegeben werden. `./b1 nodes-off` beendet die Zusatzdienste einschließlich USB. Mit `./b1 offline` zusätzlich die Weboberfläche ohne Geräteerweiterung starten.

## Verhalten im Alltag

- **Anwesenheit** nutzt frische Bewegungssignale im Raum. Die optionale Kamerabedingung braucht eine aktive, gleichnamige Kamera im selben Projekt mit Erkennung und Anwesenheit sowie passenden Freigaben. Ein eingezeichnetes Kamerasymbol erteilt keine Rechte. Fehlende erforderliche Kameradaten oder widersprüchliche Beobachtungen sperren die Automatik. Es werden keine Aufnahmen in den Raumplan übernommen.
- **Stimme** braucht mindestens Stufe 3 im geprüften Stimmprofil sowie die Berechtigung „Raumstatus, Anwesenheit und Gerätestopp“. Raumstatus und Präsenz müssen am Raum aktiviert sein. Beispiele sind „Raumstatus Wohnzimmer“, „Ich bin im Wohnzimmer“ und „Gerätestopp Eckleuchte“. Beim Kameramikrofon muss der Raum zur Quelle passen. Ein Sprachhinweis gilt 45 Sekunden. Er kann keinen Aktor allein starten. Weder Firmware- noch Rechteänderungen sind Sprachbefehle.
- **Lernen** betrachtet bei freigegebenem Gedächtnis höchstens neun bestätigte manuelle Werte je Ausgang. Bei ähnlichen Werten, Bewegungsmeldungen und Uhrzeiten entstehen Vorschläge aus drei Tests. „Gelernten Vorschlag laden“ füllt die Eingaben. „Simulieren“ prüft den momentanen Zustand ohne Gerätebefehl. Erst die bestätigte Regelfreigabe macht den Entwurf wirksam.
- **Begrenzte Automatik** benötigt zusätzlich das Werkzeug Regeln und aktivierte Automatisierung. Je Gerät ist ein Ausgang gleichzeitig möglich. Zeitfenster gelten in Europe/Berlin. Die Regel läuft 24 Stunden, verlangt mindestens fünf Sekunden erfüllte Bedingungen und pausiert nach einer Ausgabe 60 Sekunden. Ausgaben dauern 15 bis 600 Sekunden. Licht reagiert auf die untere Lux-Schwelle, der Lüfter auf die Temperatur mit 2 °C Hysterese. Fehlende Bewegung, Budgetende und ungültige Daten beenden die Ausgabe. Die digitale Anzeige ist nur manuell testbar.
- **Energie und Wartung** verwenden bei vorhandenem INA219 gemessene Leistung und die Zeit zwischen gültigen Meldungen. Messlücken werden nicht aufgefüllt. Der Wh-Wert ist ein Tagesindikator mit ausgewiesener Messzeit. Ein Budget von 0 deaktiviert die Wh-Grenze. Das Limit ist keine elektrische Schutzgrenze. JARVIS zeigt steigende Temperatur oder Stromaufnahme, wiederholte Ausfälle und fehlende Wirkung an. Die lineare Hochrechnung über höchstens 16 Messungen ist ein Hinweis. Sie löst keine eigenständige Reparatur aus.

## Sicherheit, Daten und Wiederherstellung

Der lokale Broker nutzt pro Gerät eigene zufällige Zugangsdaten und getrennte MQTT-Themen. Der ESP32 prüft die lokale CA und den Servernamen. Das ESP8266-Profil verwendet den von ESPHome unterstützten SHA-1-Zertifikatsfingerabdruck. Für neue Aufbauten ist das ESP32-Profil vorzuziehen. Änderungen der Brokeradresse oder des Zertifikats erfordern eine geplante Neuprovisionierung. Die Firmware enthält die zum Verbinden nötigen WLAN- und Gerätegeheimnisse. Gegen physischen Zugriff auf den Flash schützt die Signaturprüfung des USB-Dienstes nicht. Hardware-Secure-Boot und eFuses werden nicht verändert.

Alle vier Sekunden (beim IR-Hub jede Sekunde) sendet das Gerät eine neue Kennung und seinen Zustand. Die einmalige Kennung, Firmwareversion und Rückmeldung begrenzen Wiederholungen und veraltete Befehle. Befehle werden ohne Retain und ohne Offline-Warteschlange gesendet. Die Firmware prüft ihre Freigabe alle 100 ms. Bei Verbindungsverlust, fehlenden Pflichtmesswerten, Grenzüberschreitung oder Ablauf der 15-Sekunden-Freigabe setzt sie die Ausgänge auf AUS. Zeitangaben gelten bei funktionierender Firmware. Bei fehlender Quittung oder Soll/Ist-Abweichung pausiert B1. Störungen des Brokers können weitere Geräte pausieren.

Das vorhandene verschlüsselte Projektgedächtnis hält Räume, Gerätestände, Regelparameter, Tageswerte und die letzten 100 Geräteereignisse je Projekt. Der Webdienst sieht nur lokale Unix-Sockets. WLAN-Profil, Gerätekonten, Ed25519-Signaturschlüssel und Firmware-Binärdateien liegen separat mit AES-GCM verschlüsselt vor. Der Broker braucht seinen TLS-Schlüssel lokal mit restriktiven Dateirechten. Der USB-Dienst erhält den öffentlichen Prüfschlüssel und den Entschlüsselungsschlüssel für Images. Nur der Build-Dienst kann signieren. Ein kompromittierter Linux-Administrator mit Zugriff auf Schlüssel und Daten ist außerhalb dieser Trennung.

**Sicherung** umfasst neben `./b1 backup` ein gesondertes, geschütztes Backup von `.local/nodes/` bei gestoppten Diensten. `.local/device-keys/` wie `.local/vault/master` separat sichern. Der normale Projektsnapshot enthält weder diese Geräteschlüssel noch die Firmwarearchive. Nur zusammenpassende Stände wiederherstellen und betroffene Konten nach Widerruf nicht aus alten Sicherungen reaktivieren. Beim Entfernen eines Geräts werden Brokerzugang und gespeicherte Images über eine lokale Löschwarteschlange entfernt, sobald beide Dienste erreichbar sind. Der physische Flash bleibt erhalten. Vor Weitergabe gesondert löschen und bei Verdacht auf Verlust die Zugangsdaten wechseln.

**Rückkehr zur geprüften Version** setzt denselben Chip, dieselbe Projektbindung, dasselbe Bauteilprofil und ein lokal signiertes, bereits getestetes Image voraus. Nur bei ausdrücklicher Vorabfreigabe auf Stufe 4 und weiter angeschlossenem USB-Port erfolgt nach einem fehlgeschlagenen Rückmeldetest ein einzelner Rückkehrversuch. Bei abgewiesenem Image, Schreibfehler, fehlendem USB oder erneutem Fehlschlag bleibt das Gerät gesperrt. Die erste Installation hat keinen geprüften Vorgänger.

## Nachweis der Phasen

| Phase | Prüfung |
|---|---|
| 18.1 | Geräteinventar, USB-Kandidaten, Projektbindung und Löschwarteschlange |
| 18.2 | Erkennen von ESP32 und ESP8266, Ablehnung eines Boardwechsels |
| 18.3 | ESPHome-Codegenerierung, vollständiger Offline-Build, Signatur und Schreibprüfung |
| 18.4 | Messbereiche, GPIO-Konflikte, Freigabekontakt und Ausgabegrenzen |
| 18.5 | Wohnungsgrundriss, Geometrie, Möbel und technische Ausstattung |
| 18.6 | Widersprüchliche Kamera-, Bewegungs- und Sprachhinweise |
| 18.7 | Vorschläge aus bestätigten Beispielen und Simulation ohne Schalten |
| 18.8 | Trendwarnungen, fehlende Messwerte und ausbleibende Quittungen |
| 18.9 | Licht- und Lüfterregeln, Zeitfenster, Tagesbudget und Stufenlimits |
| 18.10 | Einmalige Rückkehr, Notstopp, Widerruf und Neustart |

`./b1 test` und `./b1 browser-test` verwenden synthetische Eingaben. Der GitHub-Workflow prüft außerdem Mosquitto mit zwei simulierten Clients, beide Firmware-Builds und einen simulierten seriellen Transport. Erst die Abnahme am realen Board kann USB-Reset, WLAN, TLS auf dem Chip, Messwerte, Lastwirkung und Fehlerabschaltung bestätigen.

### Technische Referenzen

- [ESPHome · MQTT und TLS](https://esphome.io/components/mqtt/)
- [ESPHome · Kommandozeile](https://esphome.io/guides/cli/)
- [Espressif · esptool](https://docs.espressif.com/projects/esptool/en/latest/esp32/esptool/basic-commands.html)
- [Mosquitto · Konfiguration und Zugriffslisten](https://mosquitto.org/man/mosquitto-conf-5.html)
