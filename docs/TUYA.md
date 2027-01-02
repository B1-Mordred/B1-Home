# Tuya und Smart Life auf B1

JARVIS kann kompatible Geräte lokal über WLAN, einen Tuya-Hub, Zigbee2MQTT oder Bluetooth LE bedienen. Der optionale Cloud-Zugang ist ein eigener Verbindungsweg. Home Assistant wird dafür nicht benötigt. Der Adapter ist ab Werk aus. Bei der Erkennung wird kein Ausgang geschaltet.

## Mit einem WLAN-Gerät beginnen

Sobald ein noch unbenanntes Gerät gemeldet ist, führt **Verwaltung → Tuya → Im Geräteverzeichnis einrichten** im Adminzugang direkt zur Liste. Bei einer offenen Zuordnung kommst du zuerst zu deinem Entwurf zurück. Das Öffnen löst keinen Gerätebefehl aus.

1. Vor dem Update die [B1-Sicherung mit Rückweg](UPDATESICHERUNG.md) durchführen. Auf dem Zielsystem im Projektverzeichnis die Images mit `./b1 tuya-install` vorbereiten. Dafür werden Paketquellen benötigt. Für den Offline-Betrieb die vorbereiteten Images `b1-home-web:3` und `b1-home-tuya:1` verwenden.
2. Mit `./b1 tuya-on` die lokale Konfiguration prüfen und das Modul für den nächsten Start aktivieren. Dann das bisherige Startprofil verwenden, etwa `./b1 offline`. Bei einem kombinierten Geräteprofil die bisherigen Optionen beibehalten. Geräteverzeichnis, Sensoradapter, Arbeitsbereich und Hausautomation müssen aktiv sein.
3. Mit dem B1-Anmeldecode anmelden oder **[Verwaltung → Adminzugang](VERWALTUNG.md#adminzugang)** mit dem persönlichen Code öffnen. Unter **Projekte → Geräte → Geräteverzeichnis** nach Tuya filtern. Eine passende WLAN-Meldung erscheint automatisch. Der Fund ist erst ein Hinweis. Bei **Einrichten** oder **Benennen** einen eindeutigen Namen und einen Raum speichern. Eine konfigurierte Verbindung ohne frische Rückmeldung erscheint mit unbekanntem Status.
4. Ohne Adminzugang im lokalen Browser auf Projektstufe 4 **Geräteeinrichtung** freigeben. Im Bereich **Tuya · Geräte und Kanäle** das Gerät wählen. Bei einem direkt gemeldeten Gerät mit Protokoll 3.4 oder 3.5 die eigene Tuya-Geräte-ID und den 16-stelligen Local Key eingeben. Nur das bestätigte Profil auswählen. **Nur lesen** ist die Voreinstellung. Bei älteren Protokollen, fehlenden Meldungen, Hubs oder abweichender Belegung ist eine feste Zuordnung erforderlich.
5. Mit **Kanäle einrichten** die Vorschau prüfen und mit dem B1-Anmeldecode bestätigen. Im persönlich entsperrten Adminprofil kannst du stattdessen die eigene Admin-PIN verwenden. Die Zugangsdaten des Geräts brauchst du weiterhin. Der erste Zugriff fragt den Zustand ab. Bei falscher Zuordnung keine weiteren Befehle erteilen. Zum Profilwechsel die Bindung lösen und neu einrichten.
6. Als Admin kannst du die erlaubten Kanäle direkt bedienen. Ein Nur-Lese-Profil bleibt schreibgeschützt. Für den regulären Browserzugang unter **Bedienung und Automatik** die Liste neu laden und den gewünschten Kanal einzeln für **Dieser Browser** erlauben. Dafür müssen Projekt, Hausautomation, Geräte und Smart Home mindestens Stufe 3 erreichen. Mit **Status lesen** beginnen. Ein- und Ausschalten sowie Dimmen erfordern Bestätigung. Bei unklarer Rückmeldung zuerst am Gerät prüfen. Ein gesendeter Befehl kann bereits gewirkt haben.

Bei einem über die WLAN-Schnelleinrichtung gebundenen Gerät zeigt das Verzeichnis das bestätigte Profil, solange die Zuordnung zur aktuellen Meldung passt. Eine geänderte Adresse oder ein anderes Protokoll erfordert bei dieser Schnelleinrichtung eine neue Prüfung. Für feste Zuordnungen gilt die konfigurierte Adresse. Widersprüchliche Ankündigungen ändern sie nicht und belegen keine Erreichbarkeit. Dasselbe Gerät bleibt über seine konfigurierte Tuya-ID dem bisherigen Projekt zugeordnet, auch beim Wechsel des Verbindungswegs. Die alte Bedienfreigabe gilt nicht für den neuen Weg.

**Local Key auf B1 speichern** ist freiwillig. Mit Häkchen liegt der Schlüssel in der lokalen SQLCipher-Datenbank für Gerätefreigaben, an Projekt und Bindung gekoppelt. Ohne Häkchen bleibt er nur im Speicher des Webdienstes. Bei erneuter Anmeldung des Geräts in der Hersteller-App kann sich der Schlüssel ändern. Nur eigene, autorisierte Geräteschlüssel verwenden. Sie gehören weder in den Chat noch in Sprachbefehle, Git oder Projektbeschreibungen. Der Assistent beschafft keine Schlüssel. Für die Erstbereitstellung kann ein Herstellerkonto erforderlich sein.

## Funktionen nach Verbindung

| Verbindung | Einrichtung | Grenzen |
|---|---|---|
| WLAN | Der Empfänger lauscht auf Tuya-Meldungen an UDP 6666, 6667 und 7000. Feste private IPv4-Adresse bei Bedarf hinterlegen. | Direkte Einrichtung aus frischer Meldung bei 3.4/3.5. Feste Zuordnung bei 3.1 bis 3.5. Eine geänderte Adresse oder Gerätebeschreibung kann erneute Bindung erfordern. |
| Zigbee2MQTT | Bereits gekoppeltes Gerät, separater MQTT-Zugang über TLS und feste Zuordnung von IEEE-Adresse zu Gerätename | Nur freigegebene Eigenschaften. Ein schlafender Sensor kann erst nach seiner nächsten Meldung lesbar sein. |
| Bluetooth LE | BlueZ auf B1, Bluetooth-Adapter, `B1_TUYA_BLE=true` in `.env` und passender Geräteeintrag | Experimentell für bereits eingerichtete Tuya-BLE-Geräte mit Protokoll 3 und stabiler Adresse. Nur konfigurierte MAC-Adressen mit Tuya-ID erscheinen als BLE-Gerät. Ein BLE-Signal zur reinen WLAN-Einrichtung genügt nicht. |
| Tuya-Hub und BLE Mesh | IP, ID, Protokoll und Local Key des Hubs sowie Geräte-ID und Node-ID des Untergeräts | Nur Hubs, die das Untergerät über die lokale Tuya-Schnittstelle erreichbar machen. Keine direkte Mesh-Kopplung. |
| Tuya Cloud | Ein eigener Tuya-Entwicklerzugang, Gerätezuordnung und explizite Online-Freigabe | Nur unterstützte Status- und Befehlscodes. Keine Anmeldung mit dem Smart-Life-Passwort. Kein automatischer Wechsel aus dem LAN. |

## Feste Zuordnungen

Die Dienste `gateway` und `beacons` starten nach der Aktivierung mit dem gewählten Geräteprofil. Beide verwenden `unless-stopped`. Der passive Empfänger bindet alle drei UDP-Ports an allen IPv4-Schnittstellen. Er versucht eine fehlende Bindung erneut und meldet erst bei vollständigem Empfang Bereitschaft. Feste Zuordnungen funktionieren davon unabhängig. `./b1 status` zeigt den Zustand beider Dienste. Weder Cloud noch Bluetooth sind dafür erforderlich. Die festen Zuordnungen sind in der [Sicherungsübersicht](SICHERUNGSINVENTAR.md) beschrieben.

Die optionale Datei `.local/tuya/config/devices.json` auf B1 mit Dateirechten `0600` für den Benutzer des Dienstes anlegen. Das Verzeichnis wird durch die B1-Einrichtung erzeugt. Ohne Datei funktioniert die passive WLAN-Erkennung. Bis zu 128 Geräte sind konfigurierbar. Nach Änderungen `./b1 tuya-on` und das gewünschte Startprofil erneut ausführen. Die folgenden IDs und Adressen sind Beispiele. Nur die tatsächlich benötigten Einträge übernehmen.

```json
{
  "devices": [
    {
      "via": "wifi", "id": "beispiel001", "ip": "192.168.10.31", "version": "3.3",
      "profile": "plug", "model": "Messsteckdose",
      "fields": {"on": "1", "watts": "19", "volts": "20", "amps": "18"},
      "scale": {"watts": 0.1, "volts": 0.1, "amps": 0.001}
    },
    {
      "via": "wifi", "id": "beispiel002", "ip": "192.168.10.32", "version": "3.5",
      "profile": "relay", "fields": {"on": ["1", "2", "3", "4"]}
    },
    {
      "via": "mesh", "id": "beispiel003", "ip": "192.168.10.33", "version": "3.4",
      "gateway": "beispielhub1", "node": "0012", "profile": "light"
    },
    {
      "via": "ble", "id": "beispiel004", "mac": "AA:BB:CC:DD:EE:FF",
      "uuid": "beispieluuid0001", "profile": "sensor",
      "fields": {"temperature": "1", "humidity": "2", "battery": "4"},
      "scale": {"temperature": 0.1}
    }
  ]
}
```

Die Geräte-ID eines Untergerätes steht in `id`, die ID des Hubs in `gateway`. Für andere vom Hub unterstützte Untergeräte `"via": "gateway"` verwenden. Der Local Key wird in der Oberfläche eingetragen. Das BLE-Modul erhält durch einen separaten D-Bus-Proxy nur die Freigabe für BlueZ. Zugriffsrechte des B1-Benutzers auf BlueZ müssen vorhanden sein.

### Datenpunkte und Funktionen

Die Nummern unterscheiden sich zwischen Geräten. Bei einer unbekannten Belegung mit `"profile": "observe"` beginnen. **Status lesen** zeigt bis zu 32 einfache numerische oder boolesche Werte. Die Werte nach einer manuellen Bedienung vergleichen und mit dem Herstellerprofil abgleichen. JARVIS erzeugt aus unbekannten Datenpunkten keine automatischen Schaltbefehle.

| Profil | Verfügbare Bedienung |
|---|---|
| `plug`, `relay`, `fan`, `appliance` | Ein und Aus über bestätigte boolesche Datenpunkte. Für Steckdosen und Relais bis zu acht separat freizugebende Kanäle. Für `appliance` die Belegung ausdrücklich hinterlegen. |
| `light` | Schalten, Dimmen von 1 bis 100 Prozent und gemeinsamer Aufruf mit einer bestehenden WLED-Gruppenszene. Beim WLAN-Standardprofil sind dies DP 20 und 22 mit Maximum 1000. |
| `sensor`, `meter` | Lesen und überwachen. Temperatur, Feuchte, Helligkeit, Bewegung, Kontakt, Wasser, Batterie, CO₂, PM2,5 sowie elektrische Messwerte je nach Modell. |
| `thermostat`, `cover` | Standardmäßig nur lesen. Eine explizite Zusatzfreigabe erlaubt ganze Sollwerte von 8 bis 28 °C oder Öffnungswerte von 0 bis 100 Prozent unter lokaler Aufsicht. |

`fields` ersetzt die Vorgaben vollständig. `scale` multipliziert den Rohwert. Für Energie nur einen kumulativen Zähler auf `wh` abbilden. Bei mehreren Ausgängen haben gemeinsame Messwerte eine eigene Freigabe. Die Helligkeitsgrenze lässt sich über `maximum` anpassen. Für einen freigegebenen Thermostat etwa `"fields":{"setpoint":"8"},"scale":{"setpoint":0.1},"adjust":"setpoint"` verwenden, sofern DP 8 nachweislich Sollwerte in Zehntelgrad annimmt. Entsprechend setzt `"adjust":"position"` einen bestätigten und lesbaren Positionsdatenpunkt voraus. Die Richtung der Prozentwerte am Gerät prüfen. Positionssteuerung per Cloud ist gesperrt.

Eine Änderung an Heizung oder Rollladen musst du im lokalen Browser mit dem B1-Anmeldecode oder im persönlich entsperrten Adminprofil mit der eigenen PIN bestätigen. Dafür genügt dein aktiver Adminzugang. Ohne ihn brauchst du die lokale Einrichtung auf Projektstufe 4 und ein separates Browserrecht für das Gerät. Eine Bewegung kann länger als die Rückmeldefrist dauern. Vor einem weiteren Befehl den Endzustand prüfen. Türschlösser, Alarmanlagen, Tore, Kamerastreams, beliebige Infrarotcodes und sicherheitskritische Verbraucher haben keine generische Schaltfreigabe. Sie dürfen keinem Steckdosenprofil zugeordnet werden.

## Zigbee2MQTT aktiv bedienen

Beim [JARVIS-Gateway mit eigenem Broker](JARVIS-GATEWAY.md#ein-gerät-anlernen) liegen die Zigbee-Zuordnungen separat in `.local/gateway/client/devices.json`. Nur bei einem externen Broker den folgenden Kontoeintrag verwenden.

Der bestehende [Zigbee-Empfänger](ZIGBEE.md) bleibt rein lesend. Der Tuya-Dienst verwendet ein separates Konto am Quellbroker auf Port 8883. Die CA nach `.local/tuya/config/zigbee.crt` kopieren. Das Serverzertifikat muss für die private IPv4-Adresse gültig sein.

```json
{
  "zigbee": {"host":"192.168.10.20","user":"jarvis-tuya","password":"ERSETZEN","base":"zigbee2mqtt"},
  "devices": [
    {"via":"zigbee","id":"0x0011223344556677","name":"Flurlicht","profile":"light"},
    {"via":"zigbee","id":"0x1122334455667788","name":"Flurkontakt","profile":"sensor"}
  ]
}
```

- Der Einrichtungscheck lädt die angegebene CA auch ohne Verbindung zum Broker. Eine fehlende oder ungültige CA verhindert die Aktivierung dieses Profils.
- Nur lesbare, im aktuellen Geräteinventar deklarierte Felder mit passenden Einheiten liefern Messwerte. Für den Zähler sind Wh und kWh zulässig. Bedingungen in der Hausautomation verwenden kWh und für die Spannung Volt. Bei Zigbee muss eine ausdrücklich angegebene Skalierung zur gemeldeten Einheit passen.
- Leserecht für `zigbee2mqtt/bridge/devices`, den genauen Gerätenamen unter dem Basisthema und dessen Unterthema `availability` einrichten.
- Für Abfragen nur das jeweilige Unterthema `get` beschreibbar machen. Für gewünschte Aktoren zusätzlich das genaue Unterthema `set` erlauben. Keine Schreibrechte für die Bridge erteilen.
- Als Tuya gemeldete Geräte erscheinen im Verzeichnis. Ein Auftrag erfordert die genaue Zuordnung von IEEE-Adresse und Name. Die vom Gerät veröffentlichten Zugriffsmerkmale müssen den Schreibzugriff gestatten. JARVIS prüft Schalten und Dimmen getrennt. Für ausschließlich lesbare Kanäle ist eine Messüberwachung möglich, eine Schaltregel bleibt gesperrt. Änderungen an der Zuordnung entwerten vorbereitete Aufträge. Eine gespeicherte MQTT-Meldung gilt nicht als frische Bestätigung. Beim Senden verliert der alte Messwert seine Gültigkeit. Bleibt die Bestätigung aus, benötigt **Status lesen** eine neue Meldung oder eine erfolgreiche Abfrage. Eine gemeldete Trennung oder geänderte Zuordnung entfernt den bisherigen Messwert auch aus den Bedingungen für Hausregeln. Die Rückmeldung stammt von der Bridge und kann ihren geschätzten Zustand wiedergeben.

## Cloud nur bei Bedarf

In `.env` ausdrücklich `B1_TUYA_CLOUD=true` setzen und die freigegebenen Geräte in die lokale Datei aufnehmen. Beispiel für das mitteleuropäische Rechenzentrum und einen Schalter.

```json
{
  "cloud": {"region":"eu","client":"ERSETZEN","secret":"ERSETZEN"},
  "devices": [{"via":"cloud","id":"beispiel005","profile":"plug","fields":{"on":"switch_1"}}]
}
```

Nur bei Online-Start mit aktivierter Webfunktion, etwa `./b1 web`, kann der Adapter dann für diese Geräte die Tuya-API kontaktieren. Dabei gehen Gerätestatus und Befehle über Tuya. Die Offline-Profile deaktivieren diesen Weg auch bei gesetzter Option. Bereits im Gerät selbst aktivierte Herstellerverbindungen sind davon unabhängig. Die Zugangsdaten für Broker und Cloud liegen im geschützten Konfigurationsordner im Klartext und sind separat sicher aufzubewahren.

## Sprache, Raumplan und Regeln

Das Stimmprofil benötigt das persönliche Tuya-Recht und die Freigabe des jeweiligen Kanals. Für die Suche ist zusätzlich das Geräteverzeichnis erforderlich. Ein autorisiertes Adminprofil kann einen eindeutigen neuen Fund auf Nachfrage benennen. Schlüssel und Bestätigung gehören in den lokalen Browser.

- „Suche Tuya-Geräte.“
- „Wie ist der Status von Tuya Tisch?“
- „Schalte die Tuya-Steckdose Tisch ein.“
- „Dimme Smart Life Leselicht auf 35 Prozent.“
- „Was hat Tuya Drucker diese Woche verbraucht?“

Schaltvorschläge innerhalb von 60 Sekunden unter **Stimmen** prüfen und bestätigen. Der Wochenwert zählt erfasste Differenzen innerhalb der Kalendertage seit Montag. Messpausen und nicht zugeordnete Differenzen über Mitternacht werden kenntlich gemacht. Ein Tages- oder Monatswert setzt aufgezeichnete Zählerstände voraus.

Das Geräteverzeichnis zeigt ein schematisches 3D-Modell. Über die Verknüpfung im Wohnungsplan ist ein eigenes Objekt verwendbar. Die Anzeige nutzt aktuelle Messungen, ohne beim Öffnen zu schalten. Für **Messwerte überwachen**, **Täglich schalten** oder **Standby abschalten** die Automatik für diesen Kanal gesondert freigeben. Bei aktiver Überwachung stehen passende Messwerte der Hausautomation als Bedingungen zur Verfügung. Beim kombinierten Dimmen startet die WLED-Szene nach der bestätigten Tuya-Änderung. Eine teilweise ausgeführte Szene wird nicht automatisch zurückgesetzt.

## Deaktivieren und prüfen

Für eine neue Regel prüft JARVIS bei Vorschau und Bestätigung die aktuelle Bindung am Gateway. Diese Prüfung sendet keinen Gerätebefehl. Die Überwachung schaltet Messwerte für Hausregeln frei. Eine einzelne Statusabfrage genügt dafür nicht. Auf dem Grundriss bleibt das physische Gerät auswählbar. Seine Messkanäle sind keine zusätzlichen Geräte.

Eine Regel beenden oder das Recht des Kanals widerrufen. **Bindung lösen** entfernt Bedienrechte, Regeln, gespeicherten Local Key und den Messverlauf der Bindung. `./b1 tuya-off` stoppt die Tuya-Dienste und hebt die Startfreigabe auf. Gespeicherte Einstellungen und Freigaben bleiben dabei erhalten. Der physische Schaltzustand bleibt unverändert.

Für die erste Prüfung ein unkritisches Gerät verwenden. Status vor und nach manueller Bedienung vergleichen, einen bestätigten Schaltvorgang am Gerät kontrollieren, dann das Browserrecht widerrufen und erneut prüfen. Ein Ausfall des Gateways, ein Gerätewechsel und ein fehlendes Recht müssen neue Aufträge verhindern.

Technische Grundlagen sind [TinyTuya](https://github.com/jasonacox/tinytuya), [tuya-ble](https://pypi.org/project/tuya-ble/), [Zigbee2MQTT-Eigenschaften](https://www.zigbee2mqtt.io/guide/usage/exposes.html) und [MQTT-Themen](https://www.zigbee2mqtt.io/guide/usage/mqtt_topics_and_messages.html). Die automatisierten Tests verwenden simulierte Geräte. Die Eignung eines konkreten Modells muss am Zielsystem geprüft werden.
