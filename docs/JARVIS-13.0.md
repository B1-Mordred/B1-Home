# JARVIS 13.0 · Hausautomation

Öffne **Projekte → Geräte → Hausautomation**. Auf dem Grundriss wählst du einen Raum aus. Die Liste zeigt die dortigen Geräte, ihre Funktionen und freigegebene Messwerte. Für einen ersten Test genügen zwei [WLED-Leuchten](WLED.md). Alle Entscheidungen fallen lokal auf B1. Es gibt keine Abhängigkeit von einem externen Modell, einem zweiten Server oder einer Herstellercloud.

## Update auf B1

Bei vorhandener Installation im Installationsverzeichnis ausführen.

```sh
./b1 backup
git pull --ff-only
./b1 test
./b1 offline
```

`./b1 test` baut das Web-Image einschließlich der WLED-Dienste neu. Für MQTT auch `./b1 nodes-install` ausführen und als letzten Schritt `./b1 offline-devices` statt `./b1 offline` verwenden. Bei weiteren Diensten die bisherige kombinierte Offline-Variante beibehalten. Vorbereitung und Git-Abruf können Netz benötigen. Für einen abgeschotteten Rechner den geprüften Stand und die passenden Images vorab übertragen.

`B1_HOME_AUTOMATION=true` ist auch bei alten `.env`-Dateien voreingestellt. `false` deaktiviert die Zentrale und den neuen Sensor-Dauerbetrieb beim nächsten Start. `B1_AUTOMATION_ENABLED=false` sperrt Hintergrundregeln. Der Lichtadapter behält seine eigenen Schalter. Der lokale Betrieb startet keinen zusätzlichen offenen Netzwerkdienst. Der optionale MQTT-Broker braucht die bereits vorgesehene Geräteinstallation.

## Erste Szene für die HALO-Leuchten

1. Im WLED-Bereich die Eckleuchte und den Ring benennen. Unter **Gruppenszenen → Szene erstellen** den Namen `kino` eingeben.
2. An der Eckleuchte **Dauerlicht**, Warmweiß und 15 % wählen. Am Ring ein gespeichertes Lichtbild oder Blau mit 8 % wählen. Alle anderen Leuchten auf **Auslassen** belassen.
3. **Szene prüfen** anklicken. Die Vorschau zeigt Raum, Ziel, Helligkeit und Lichtbild. Die Speicherung mit Anmeldecode schaltet noch kein Licht.
4. Über **Starten** oder „Hey Jarvis, aktiviere die Gruppenszene Kino“ auslösen. Das persönliche WLED-Sprachrecht gilt auch für Gruppen. Für die Nacht lässt sich eine zweite Szene `nacht` mit **Ausschalten** für die gewünschten Leuchten speichern.
5. Mit **Verbindungen prüfen** die Rückmeldung der eingerichteten Leuchten ohne Schaltbefehl prüfen.

Pro Projekt gibt es bis zu 24 Szenen mit je 1 bis 12 unterschiedlichen Controllern. Für jedes Ziel gelten seine eigene Helligkeitsgrenze, Hardware und Autonomiestufe. Gespeicherte Lichtbilder können einzelne Abschnitte und Effekte enthalten. Bei geänderten Grenzen, Zuordnungen oder Lichtbildern muss die Szene erneut geprüft werden. Zum Ersetzen die abhängigen Regeln und die Szene entfernen, anschließend neu anlegen.

## Regeln für den Alltag

Wähle unter **Regeln → Regel erstellen** eine Uhrzeit oder einen Messkanal, ein Zeitfenster und eine Szene. **Simulieren** wertet die Bedingung ohne Schaltbefehl aus. Der optionale Testwert gilt ausschließlich für diese Simulation. Für Zahlen sind Komma und Punkt als Dezimaltrennzeichen möglich. Nur ein leeres Feld verwendet die aktuelle freigegebene Messung. Bei einem Schaltsignal stehen 1 und 0 für aktiv und inaktiv. Für **Dauerregel prüfen** ist bei Sensoren ein echter, aktueller Messwert nötig. Erst die bestätigte Vorschau aktiviert die Regel.

| Ziel | Bedingung | Aktion |
| --- | --- | --- |
| HALO beim Betreten | Anwesenheit im Wohnzimmer wird zwischen 18 und 23 Uhr aktiv | Szene `abend` |
| Tageslicht berücksichtigen | Lux-Wert fällt unter 45 lx | Szene `leselicht` |
| Bei Tageslicht dimmen | Lux-Wert steigt über 100 lx | Szene `tagsüber` mit **Dimmen** |
| Filmstart | Ein eingerichteter MQTT-Kanal `playing` wechselt von OFF auf ON | Szene `kino` |
| Zur Schlafenszeit | Täglich um 23 Uhr | Szene `nacht` |

Ein Raum meldet Bewegung oder kombinierte, bereits erlaubte Anwesenheitssignale. Der Raumstatus ist kein Nachweis dafür, wer zu Hause ist. Bei widersprüchlichen oder abgelaufenen Meldungen bleibt der Zustand unbekannt. Die Ankündigung eines Fernsehers allein verrät keinen Filmstart. Aktoren außerhalb der WLED-Leuchten können keine Ziele dieser Regeln sein.

Die Sensorregeln reagieren auf einen Zustandswechsel. Beim Start und nach einer Datenlücke erfasst JARVIS zuerst den Ausgangszustand. Eine neue Bedingung muss über mehrere Prüfungen mindestens vier Sekunden lang erfüllt sein. Für den Rückweg gilt ein Abstand von 5 % des Grenzwertes, mindestens 0,5 Einheiten. Das vermeidet Flackern bei kleinen Schwankungen. Gleiche Anfangs- und Endzeit bedeuten ganztägig. Zeiten gelten in **Europe/Berlin**. Zeitregeln laufen höchstens einmal am Kalendertag. Verpasste Uhrzeiten werden nicht nachgeholt.

## Freigaben und Autonomie

Für Regeln gilt die niedrigste Grenze für das Projekt, die globale Autonomie, **Hausautomation**, **Geräte und Räume**, Smart Home, das passende Werkzeug und das konkrete Gerät. Jede beteiligte Leuchte benötigt die [Automatikfreigabe](WERKZEUGSTUFEN.md#bedienung-und-automatik). Nach dem erstmaligen Freigeben oder einem Entzug die bisherige Regel nochmals ausdrücklich aktivieren. Bei einer neuen Kopplung die Szene neu prüfen. Für **Freigegebene Gruppenszene** unter WLED reicht die persönliche Bedienfreigabe für alle enthaltenen Leuchten ab Stufe 2. Die Verwaltung von Szenen und Regeln hat eigene Grenzen.

| Stufe | Umfang |
| --- | --- |
| 0 | Kein Zugriff auf die Hausautomation. |
| 1 | Übersicht bereits erlaubter Geräte und Zustände. |
| **2 · Standard** | Direktes Licht, Gruppenszenen, Raumzuordnung und Simulation. Vorschläge bei freigegebenem Gedächtnis. |
| 3 | Explizit bestätigte dauerhafte Lichtregeln. Dafür auch **Regeln**, WLED, Leuchten und Quellen auf mindestens 3 stellen. |
| 4 | Optionaler HTTP-Dauerbetrieb sowie selbstständig geprüfte und angepasste Dimmregeln für ausreichend freigegebene Leuchten. |

**Manuelle Bedienung hat Vorrang.** Nach einer manuellen Lichtaktion in JARVIS bleibt die Leuchte 30 Minuten für die Automatik gesperrt. Laufende WLED-Zeitaufträge werden nicht ersetzt. Gleichzeitig fällige Regeln mit gemeinsamen Leuchten werden ausgelassen. Es gelten bis zu 32 Regeln pro Projekt, höchstens 24 Auslösungen je Regel und Tag und mindestens eine Minute zwischen Auslösungen.

JARVIS prüft alle Leuchten vor dem ersten Schreibzugriff und kontrolliert danach jede Rückmeldung. Mehrere Controller lassen sich nicht atomar schalten. Bei einem Fehler bleiben bereits bestätigte Änderungen bestehen. Die Anzeige nennt den Teilzustand. Ein unklarer Schreibvorgang wird nicht wiederholt. Die Regel pausiert bis zur erneuten Freigabe. Für aktive Regeln prüft JARVIS die beteiligten Controller etwa alle fünf Minuten lesend und meldet Ausfall und Wiederkehr.

**Pausieren** stoppt die gewählte Regel. **Regeln & Lernen pausieren** sperrt die vorhandenen Regeln und löscht den Lernverlauf. Die Leuchten behalten ihren aktuellen Zustand. Dauerhafte Sensormessungen haben eigene Stopptasten. Bei Rechteänderung, Privatmodus und Notstopp werden aktive Regeln pausiert. Das Löschen des Projekts entfernt auch dessen Szenen, Regeln, Zuordnungen, Verlauf und Adapterbibliothek.

## Lernen und Dauerbetrieb

JARVIS speichert bei freigegebenem Gedächtnis pro Leuchte höchstens neun bestätigte manuelle Tageswerte. Die letzte geeignete Einzelbedienung eines Tages zählt. Schaltungen von Gruppen, Regeln und Zeitaufträgen liefern keine Trainingsdaten. Für Sprache sind zusätzlich ein Administratorprofil mit persönlichen Präferenzen und die relevanten Freigaben auf Stufe 4 nötig.

Nach drei unterschiedlichen Tagen mit höchstens 30 Minuten zeitlicher Streuung und fünf Prozentpunkten Helligkeitsunterschied erscheint ein Vorschlag. Auf Stufe 3 ist die Übernahme manuell. Auf Stufe 4 darf JARVIS mit der zusätzlichen Einzelfreigabe **Dimmregeln automatisch lernen und anpassen** und entsprechend freigegebenem Gedächtnis, Regelwerk und Licht automatisch eine Dimmregel anhand des mittleren der drei sortierten Werte anlegen und anpassen. Zuvor prüft JARVIS eine passende und eine unpassende Uhrzeit. Automatisch erzeugte Regeln dürfen eine eingeschaltete Leuchte ausschließlich dunkler stellen, höchstens auf 40 %. Geänderte Gewohnheiten können die Regel pausieren.

Für [HTTP-Sensoren](JARVIS-12.5.md) gibt es zusätzlich zu Einzeltest und Sitzung die Option **Dauerbetrieb freigeben**. Sie benötigt Stufe 4 einschließlich Planung, Sensoradaptern, Hausautomation und Regeln. Die alte Sitzungsfreigabe wird niemals automatisch erweitert. Nach einer erfolgreichen Messung speichert JARVIS die Zuordnung zur Gerätekennung, Adresse, Adapterversion und zum Berechtigungsstand. Rohmessungen bleiben im Arbeitsspeicher. Nach einem Neustart wartet JARVIS bis zu 90 Sekunden auf den passenden Fund. Identitätswechsel, fehlende oder ungültige Daten, Projektwechsel und Widerruf beenden den Dauerbetrieb. Bei einem gesperrten Sensor die Freigabe erneut prüfen. Die aktive Version lässt sich im Sensorbereich stoppen.

## MQTT-Meldungen einrichten

Für [Tasmota, Luftqualität und Wassermelder](TASMOTA.md) gibt es einen getrennten Empfänger mit einzeln ausgewählten Messfeldern.

Für bereits an Zigbee2MQTT angemeldete Geräte gibt es einen [Empfänger für einzelne Geräte](ZIGBEE.md).

Der [lokale Gerätebroker](JARVIS-6.5.md) unterstützt zusätzlich angemeldete Sensoren mit einem begrenzten MQTT-Discovery-Profil. Der Broker ist optional. Er wird mit `./b1 offline-devices` gestartet. Für die Ersteinrichtung `B1_IOT_ADDRESS` in `.env` auf die private IPv4-Adresse von B1 setzen und die Schritte für `nodes-install` und `nodes-wifi` aus der Geräteanleitung verwenden.

Einmalig auf B1 ein Konto für den Sender einrichten. Beispiel für das Projekt `Allgemein` und einen Sensor im Wohnzimmer.

```sh
./b1 mqtt-add wohnzimmer-fenster Allgemein
./b1 offline-devices
```

Kennwort bei der einmaligen lokalen Anzeige direkt am Sender eintragen. Das Konto heißt `mqtt-wohnzimmer-fenster`. Der Sender muss die vorhandene lokale CA `.local/nodes/broker/ca.crt` und MQTT über TLS auf Port 8883 unterstützen. Zugangsdaten gehören weder in den Chat noch in Git. Bis zu 32 zusätzliche Konten werden beim Brokerstart eingelesen. Nach `./b1 mqtt-remove wohnzimmer-fenster` den Gerätebetrieb neu starten, um auch den Brokerzugang zu entfernen.

**Beispiel für Lux**. Der Sender veröffentlicht seine Konfiguration unter `homeassistant/sensor/wohnzimmer-fenster/lux/config`.

```json
{
  "device_class": "illuminance",
  "unit_of_measurement": "lx",
  "state_topic": "b1/sensors/wohnzimmer-fenster/lux/state"
}
```

Auf dem angegebenen Statuskanal anschließend nur den Messwert senden, beispielsweise `32.5`. Nach jeder neuen Verbindung die Konfiguration erneut senden. Statuswerte ohne Retain senden. Alte, beim Abonnieren zugestellte Retain-Werte werden verworfen. Ein Messwert gilt höchstens 90 Sekunden. Konfigurationsfelder für Befehle, Code, Vorlagen und fremde Statusthemen sind gesperrt.

| Discovery-Typ | Kanal | device_class | Einheit oder Werte |
|---|---|---|---|
| sensor | lux | illuminance | lx |
| sensor | temperature | temperature | °C |
| sensor | humidity | humidity | % |
| sensor | co2 | carbon_dioxide | ppm |
| binary_sensor | motion | motion | ON oder OFF |
| binary_sensor | playing | running | ON oder OFF |

Die Kennung `wohnzimmer-fenster` wird bei einem eindeutigen Treffer automatisch dem vorhandenen Raum Wohnzimmer zugeordnet. Ein ausdrücklicher Raum am Gerät hat Vorrang. Eine abweichende Zuordnung ist für freie Leuchten und MQTT-Quellen auf der Karte möglich. JARVIS importiert keine beliebigen fremden Broker und führt keine MQTT-Befehle aus.

## Umsetzung und Tests

Die Phasen 31.1–31.3 umfassen [Geräte und Räume](../app/automation/catalog.py) sowie [MQTT](../app/nodes/telemetry.py). 31.4 ergänzt die [Dauerfreigabe](../app/adapters/manager.py). 31.5–31.9 verbinden [Bedingungen](../app/automation/logic.py), [Szenen, Gewohnheiten und Diagnose](../app/automation/engine.py). 31.10 bietet die [interaktive Karte](../app/static/house.js). Die Tests verwenden [simulierte Geräte](../tests/test_house.py), [lokales Mosquitto mit TLS](../checks/nodes_docker.py) und [Chromium](../checks/nodes_browser.py). Für den ersten Test auf B1 eine unkritische Leuchte und einen Sensor auswählen und Messwerte vor der Regelfreigabe mit dem Gerät vergleichen.
