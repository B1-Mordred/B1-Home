# Tasmota, Luftqualität und Wasser

JARVIS übernimmt ausgewählte Messwerte eines einzelnen Tasmota-Geräts aus dem lokalen MQTT-Broker. Ein eigener Empfänger läuft neben diesem Broker. Die Quelle bleibt lesend. Der Empfänger sendet keine Befehle und benötigt keine Herstellercloud. Die optionale Geräteumgebung auf B1 muss bereits eingerichtet sein.

## Einrichtung

1. Im Tasmota-Broker einem eigenen Benutzer ausschließlich Leserechte für die drei exakten Themen `tele/luft/SENSOR`, `tele/luft/STATE` und `tele/luft/LWT` geben. Hier ist `luft` der Beispielname des Geräts. Das Standardformat der Themen und TLS auf Port 8883 sind erforderlich.
2. Auf B1 für jedes Gerät einen eigenen [MQTT-Sender](JARVIS-13.0.md#mqtt-meldungen-einrichten) anlegen, zum Beispiel mit `./b1 mqtt-add bad-luft Allgemein`. Den angezeigten Zugang sicher verwahren und den Sender über den regulären Gerätestart aktivieren.
3. Das aktuelle lokale Image `b1-home-nodes:1` verwenden. Nur die beiden öffentlichen CA-Zertifikate in den eingebundenen Ordner legen. Die Zertifikate der beiden Broker müssen zu den angegebenen privaten IP-Adressen passen. Der Empfänger fragt beide Passwörter verdeckt ab.
4. Adressen und die genaue Groß- und Kleinschreibung der tatsächlich gemeldeten Felder anpassen. Das Beispiel nimmt zwei Sensoren am selben Tasmota-Gerät an.

```sh
docker run --rm -it --pull never --read-only --cap-drop ALL --security-opt no-new-privileges \
  -v "$PWD:/certs:ro" b1-home-nodes:1 app.nodes.tasmota \
  --source 192.168.10.8 --ca /certs/quelle.crt --user jarvis-lesen --topic luft \
  --alias bad-luft --b1 192.168.10.9 --b1-ca /certs/b1.crt \
  --channel SCD40.CO2 --channel SCD40.Temperature --channel SCD40.Humidity \
  --channel PMS5003.PM2.5 --channel PMS5003.PM10
```

5. Unter **Projekte → Geräte → Hausautomation** den Alias dem Raum zuordnen und die Werte kontrollieren. Für aktuelle Messwerte ist Stufe 3 erforderlich. Nach 90 Sekunden ohne neuen Messwert gilt er als veraltet. Ein Gerät mit selteneren Messungen zeigt zwischendurch Lücken. Ein Verbindungsverlust beendet den Empfänger. Zum Beenden Strg+C drücken.

## Wassermelder

Für einen eigenen Melder im Beispiel ein separates Thema und einen eigenen B1-Alias einsetzen. Anstelle der `--channel`-Angaben `--water Switch1 --wet ON` verwenden, falls der Eingang bei Wasser tatsächlich `ON` meldet. Bei umgekehrtem Kontakt `--wet OFF` wählen. Auch zusammen mit Messkanälen möglich. Erst die trockene Anzeige und die Testfunktion des Melders prüfen. Ein Relaiszustand wie `POWER` gilt nicht als Wassermeldung.

Die Oberfläche unterscheidet **Wasser erkannt**, **Wassermelder trocken** und **Wassermelder ohne aktuellen Messwert**. Alte gespeicherte Messmeldungen beim Abonnieren lösen keine aktuelle Anzeige aus. Ein Offline-Zustand entwertet die Werte. Die Anzeige ersetzt keinen örtlichen Alarm und löst selbst keine Ventilsteuerung aus.

## Messkanäle

| Ausgewählte Felder | Verarbeitung |
| --- | --- |
| Temperature, Humidity, Pressure | Temperatur mit TempUnit C oder F, relative Feuchte in Prozent und Druck mit PressureUnit hPa |
| CO2, eCO2, TVOC | Gemessenes CO₂ und geschätztes CO₂-Äquivalent getrennt in ppm, TVOC ausschließlich in ppb |
| PM1, PM2.5, PM10 | Partikelkonzentrationen in µg/m³ |
| Illuminance, Battery | Beleuchtung in Lux und Batteriestand in Prozent |
| ENERGY.Power, ENERGY.Total, ENERGY.Voltage, ENERGY.Current | Leistung in W, Zählerstand in kWh, Spannung in V und Strom in A |

Jede Messgröße pro Alias höchstens einmal auswählen. Ein Index ohne passende Einheit ist kein Konzentrationswert. Bei Zigbee-Sensoren nutzt der [Zigbee2MQTT-Empfänger](ZIGBEE.md) die gemeldeten Eigenschaften und Einheiten. Kennwort, Thema, Gerätenamen und freie Textfelder der Quelle werden nicht als Messwerte weitergeleitet. Zur dauerhaften Stilllegung außerdem die Senderfreigabe in B1 und die Leseberechtigung im Quellbroker entfernen.

Die Zuordnung basiert auf der Tasmota-Dokumentation zu [MQTT](https://tasmota.github.io/docs/MQTT/) und [JSON-Meldungen](https://tasmota.github.io/docs/JSON-Status-Responses/).
