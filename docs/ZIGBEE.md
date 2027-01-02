# Zigbee2MQTT mit JARVIS verbinden

Für einen eigenen Koordinator auf B1 siehe [JARVIS-Gateway mit CC2652P7](JARVIS-GATEWAY.md). Die folgende Anleitung betrifft ausschließlich den getrennten Lesezugang.

Der optionale Empfänger übersetzt die Messungen eines freigegebenen Zigbee-Geräts für den [lokalen B1-Broker](JARVIS-13.0.md#mqtt-meldungen-einrichten). Zigbee2MQTT und der Zigbee-Koordinator bleiben auf ihrem bisherigen Rechner. JARVIS schaltet keine Funkgeräte an, öffnet kein Anlernfenster und sendet nichts an den Zigbee-Broker.

Für die aktive Steuerung kompatibler Geräte gibt es den separaten [Tuya-Adapter](TUYA.md#zigbee2mqtt-aktiv-bedienen) mit eigenem Brokerkonto. Die folgenden Leserechte bleiben unverändert.

## Einrichtung

1. Prüfe, ob Zigbee2MQTT die Geräteübersicht und die Zustände im lokalen MQTT-Broker veröffentlicht. Erstelle dort einen Lesezugang für `zigbee2mqtt/bridge/devices`, den genauen Gerätenamen und dessen Unterthema `availability`. Die Verbindungen zu beiden Brokern erfordern TLS mit gültigem Zertifikat für die jeweilige private IPv4-Adresse auf Port 8883.
2. Nutze das aktuelle, lokal vorbereitete Image `b1-home-nodes:1` aus der [Geräteeinrichtung](JARVIS-6.5.md). Für den Empfänger wird nur ein eigener Ordner mit den öffentlichen CA-Zertifikaten `zigbee.crt` und `b1.crt` benötigt. Die öffentliche B1-CA liegt unter `.local/nodes/broker/ca.crt`. Keine Schlüssel oder sonstigen Projektordner einhängen.
3. Starte die Inventur am lokalen Terminal im Ordner mit den beiden CA-Zertifikaten. Ersetze die Beispieladressen und den Benutzernamen. Der Dialog fragt das Passwort verdeckt ab.

```sh
docker run --rm -it --pull never --read-only --cap-drop ALL --security-opt no-new-privileges \
  -v "$PWD:/certs:ro" b1-home-nodes:1 app.nodes.zigbee \
  --source 192.168.10.8 --ca /certs/zigbee.crt --user jarvis-lesen --inventory
```

Die Ausgabe zeigt IEEE-Kennung, Namen und nutzbare Messfelder. Die vollständige Zuordnung bleibt im Terminal. Falls das Basisthema anders heißt, ergänze zum Beispiel `--base wohnung`. Der Empfänger verwendet einzelne Themensegmente ohne Schrägstriche oder Platzhalter. Ungültige oder mehrdeutige Gerätezuordnungen werden verworfen.

4. Lege für jedes gewünschte Gerät auf B1 einen eigenen Sender an, etwa `./b1 mqtt-add flur-fenster Allgemein`. Bewahre das einmalig angezeigte Kennwort geschützt auf. Aktiviere den Sender beim nächsten regulären Start mit dem Geräteprofil. Eine Kennung niemals einem anderen Gerät zuweisen. Bei einem Austausch die Freigabe mit `./b1 mqtt-remove flur-fenster` widerrufen und erneut einrichten.
5. Starte den Empfänger für eine ausgewählte IEEE-Kennung und einen registrierten B1-Alias. Er fragt die beiden Kennwörter im Terminal ab. Sie stehen weder in Kommandozeilenargumenten noch in den Messmeldungen.

```sh
docker run --rm -it --pull never --read-only --cap-drop ALL --security-opt no-new-privileges \
  -v "$PWD:/certs:ro" b1-home-nodes:1 app.nodes.zigbee \
  --source 192.168.10.8 --ca /certs/zigbee.crt --user jarvis-lesen \
  --ieee 0x0011223344556677 --alias flur-fenster --b1 192.168.10.9 --b1-ca /certs/b1.crt
```

6. Prüfe in **Projekte → Geräte → Hausautomation** den Eintrag und ordne ihn dem Raum zu. Mit Strg+C endet diese Sitzung. Bei Verbindungsverlust den Empfänger erneut starten. Er speichert die beiden eingegebenen Kennwörter nicht dauerhaft. Der B1-Broker behält die eigene Senderregistrierung im bestehenden geschützten Gerätespeicher.

## Freigegebene Messungen

Bei Luftsensoren werden auch PM1, PM2,5 und PM10 in µg/m³, Luftdruck in hPa, CO₂-Äquivalent in ppm und flüchtige organische Stoffe in ppb unterstützt. Der Empfänger übernimmt keine einheitenlosen VOC-Indizes als Konzentrationen. Wasser, trockener Kontakt und fehlende Messung erscheinen getrennt.

| Gerät | Werte und Grenzen |
| --- | --- |
| Tür, Fenster | Ein geschlossener Kontakt entspricht „Kontakt offen · Nein“. Den Sensor einmal geöffnet und geschlossen prüfen. |
| Bewegung, Leck, Taster | Bewegung und Wassermeldung als Wahrheitswert. Unterstützte Tastenereignisse ergeben einen Impuls bis zur Freigabe oder für höchstens zwölf Sekunden. |
| Klima und Licht | Temperatur, Feuchte, CO₂, Beleuchtungsstärke in Lux. |
| Zähler | Momentanleistung und Zählerstand. Die Shelly-Kostenhistorie gilt nur für den Shelly-Adapter. |
| Thermostat | Isttemperatur und gemeldeter Sollwert von 4 bis 35 °C. Keine Änderung der Heizleistung. |
| Rollladen | Gemeldete Position von 0 bis 100 Prozent. Vor einer späteren Steuerfreigabe Richtung, Endlagen und Stopp am Gerät prüfen. |
| Gerätezustand | Batterie, Funkqualität und aktuelle Erreichbarkeit, sofern gemeldet. |

Nur die im Inventar explizit lesbar gemeldeten Felder mit passenden Einheiten werden verarbeitet. Retain-Werte aus dem Messkanal lösen keine Zustandsänderung aus. Ein Offline-Ereignis verwirft die Messungen sofort. Nach spätestens 90 Sekunden ohne neue Meldung ist ein Messwert unbekannt. Das kann bei batteriebetriebenen Geräten im Ruhezustand häufig vorkommen. Eine Meldung nach einer Lücke dient in der Regelsteuerung als neuer Ausgangswert. Die Anzeige ersetzt keine eigenständige Alarmanlage.

Quellen für die Protokollzuordnung sind [MQTT-Themen](https://www.zigbee2mqtt.io/guide/usage/mqtt_topics_and_messages.html), [Geräteeigenschaften](https://www.zigbee2mqtt.io/guide/usage/exposes.html) und [Verfügbarkeit](https://www.zigbee2mqtt.io/guide/configuration/device-availability.html).
