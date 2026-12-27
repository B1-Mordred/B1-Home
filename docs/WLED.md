# WLED-Licht auf B1

Die Lichtsteuerung ist als **unkritisch** eingestuft und ab Werk aktiv. Nach der einmaligen Zuordnung schalten berechtigte Personen ab Stufe 2 direkt per Sprache oder unter **Arbeit → Geräte → WLED**. JARVIS benötigt dafür keinen zusätzlichen Freigabeschalter, Cloud-Dienst, MQTT-Broker, Home Assistant oder Modellserver.

## Einmalig einrichten

1. Den ESP32 mit WLED im lokalen Netz einrichten. WLED muss die korrekte Pixelzahl, den LED-Typ, die Farbreihenfolge und bei RGBW den separaten Weißkanal kennen. Warmweiß nutzt ausschließlich diesen Kanal. Die Farbtemperatur bestimmt der Streifen. Bei der HALO-Eckleuchte geht die Sprachsteuerung von einem Start unten aus. Für das Beispiel mit 28 logischen Pixeln liegen 1–14 unten und 15–28 oben. Vorhandene Lichtbilder vor dem ersten Schalten in WLED sichern.
2. Dem Controller im Router eine feste private IPv4-Adresse zuordnen. In der lokalen `.env` die Zeile `B1_WLED_DEVICES` ergänzen oder ersetzen. Die folgenden Adressen sind Beispiele. Für eine Leuchte genügt der erste Eintrag.

   ```dotenv
   B1_WLED_DEVICES=ecke=192.168.65.40,regal=192.168.65.41
   ```

3. Nach dem Update im Installationsverzeichnis das Web-Image aktualisieren und lokal starten. Der Bau kann wie bisher Paketquellen benötigen. Für ein abgeschottetes System das fertig gebaute Image vorab übertragen. Der Offline-Start lädt keine Images nach.

   ```sh
   ./b1 test
   ./b1 offline
   ```

4. **Arbeit → Geräte → Leuchten und Grenzen** öffnen. Als Kennung beispielsweise `ecke` und als Namen `Eckleuchte` eintragen. **Neue Leuchte zuordnen** wählen, MAC-Adresse und Pixelzahl am Controller vergleichen und mit dem lokalen Anmeldecode bestätigen. Die Vorgaben sind Stufe 2 und 60 % Höchsthelligkeit. Jede Kennung und jede MAC-Adresse kann nur einem Projekt gehören.
5. Mit **Status lesen** und **Vorschau** beginnen. Anschließend eine geringe Helligkeit einstellen und mit **Direkt schalten** die Farbe, Richtung und die Taste **Aus** prüfen. JARVIS vergleicht den gemeldeten Zustand mit dem Auftrag. Das Ergebnis ist keine optische Messung.

Die Option `B1_WLED_ENABLED` hat auch bei einer vorhandenen `.env` ohne diesen Eintrag den Standardwert `true`. `./b1 start` und die lokalen Offline-Varianten starten den Dienst automatisch mit dem Arbeitsbereich. Ohne Adressen bleibt der Dienst aus und es gibt keinen Netzwerkscan. Zum Abschalten die Leuchten zuerst ausschalten, dann `B1_WLED_ENABLED=false` eintragen und `./b1 offline` aufrufen. `./b1 stop` beendet auch das Gateway. Der zuletzt gesetzte Zustand kann im ESP32 fortbestehen.

## Sprache

Das bereits eingerichtete Aktivierungswort voranstellen. Jede Aktion braucht einen vollständigen Befehl und ein erkanntes Stimmprofil. Beispiele für die Eckleuchte sind

- „Stelle die Eckleuchte auf 30 Prozent Warmweiß.“
- „Schalte die Eckleuchte aus.“
- „Starte ein blaues Lauflicht von unten nach oben an der Eckleuchte.“
- „Beleuchte nur die obere Hälfte an der Eckleuchte.“
- „Mach unten rot und oben warmweiß an der Eckleuchte.“
- „Aktiviere die Kinoatmosphäre an der Eckleuchte.“
- „Schalte die Eckleuchte in 15 Minuten aus.“ (Stufe 3)

Bei mehreren Leuchten immer einen Namen nennen. Für beliebige Namen funktioniert beispielsweise „Stelle WLED Regal auf Blau“ oder „WLED Status am Regal“. Bei genau einer zugeordneten Leuchte reicht „Starte das Lauflicht“. Einschalten ohne Farbangabe wählt Warmweiß, bei RGB-Streifen Weiß aus RGB. Ohne Prozentangabe startet ein neues Lichtbild aus einem Farbbefehl bei höchstens 30 %. Dimmen allein lässt die laufenden Effekte unverändert und setzt eine eingeschaltete Leuchte voraus.

Unter **Stimmen → Bearbeiten** ist das eigene Recht **WLED-Licht direkt steuern** für neue Profile ab Stufe 2 vorausgewählt. Bestehende Profile ab Stufe 2 erhalten es automatisch, sofern keine Prüfung ihrer bisherigen Rechte aussteht. Ein explizit entferntes Recht bleibt entfernt. Die Prüfung gilt für jeden zugelassenen Eingang. Raumterminals benötigen wie bisher mindestens Stufe 3 für den Terminalbetrieb und einen privaten Raum. Unbekannte oder unsichere Stimmen, kurze Anschlussantworten, Überschneidungen und mehrdeutige Ziele lösen keine Lichtaktion aus. Der bisherige Vorschlagsweg für Home Assistant bleibt getrennt.

## Effekte und Lichtbilder

- **Dauerlicht** und **Lauflicht** gelten für den gewählten Pixelbereich. Außerhalb setzt JARVIS die Pixel auf Schwarz. **Zwei Farben** teilt den Streifen an der angegebenen Position.
- **Eigene Abschnitte** teilt den ganzen Streifen zusammenhängend auf. Pro Abschnitt sind Endpixel, Farbe, Dauerlicht oder eine von zwei Laufrichtungen wählbar. **Aus** als Abschnittsfarbe lässt den betreffenden Teil dunkel. Tempo und Intensität gelten für alle Lauflichter im Entwurf. Die Obergrenze ist das Minimum aus 32, Pixelzahl und Segmentlimit des Controllers. Die Oberfläche zählt ab 1 und einschließlich Endpixel. Intern beginnt der Bereich bei 0 und endet vor dem Stoppwert.
- Zum Speichern zuerst das gewünschte Lichtbild in WLED oder JARVIS anzeigen. Unter **Lichtbilder und Zeitaufträge** beispielsweise `Kinoatmosphäre` eingeben und **Aktuelles Licht speichern** bestätigen. JARVIS speichert bis zu zwölf lokale Lichtbilder je Leuchte. Auch beim Import eines WLED-Presets speichert es nur die geprüften Werte. Spätere Änderungen am Preset erfordern eine erneute Übernahme.
- Unterstützt sind lineare Streifen mit zusammenhängenden Abschnitten, Dauerlicht und Chase (Effekt 28). Freie Makros, Playlists, Matrix-Layouts und andere Effekte werden nicht als Lichtbilder übernommen. Normale Lichtbefehle ersetzen die bisherigen Segmente. Bei aktivem Live-Eingang, Nachtlicht oder einer Playlist zuerst die andere Steuerung beenden.

## Grenzen und Autonomie

| Stufe | Zulässige Nutzung |
| --- | --- |
| 0 | Lichtaktionen gesperrt. Die Aus-Taste bleibt für eine gebundene Leuchte im lokalen Arbeitsbereich verfügbar. |
| 1 | Gerätestatus und Vorschau im Arbeitsbereich |
| 2 | Direkte Bedienung einschließlich Lichtbildern und Sprache ohne Einzelbestätigung |
| 3 | Einmalig nach 1–180 Minuten ausschalten |
| 4 | Ein gespeichertes Lichtbild einmalig nach 1–180 Minuten starten, nach Vorschau und Bestätigung mit Anmeldecode |

Die niedrigste zulässige Stufe aus globaler Grenze, Projekt, WLED, Geräten, Smart Home und Leuchte entscheidet. Für Sprache kommen Sprachstufe und Profil hinzu. Zeitaufträge brauchen außerdem die Freigabe für Regeln und aktive Automatisierung. Je Leuchte bleibt höchstens ein Zeitauftrag im Arbeitsspeicher. Ein neuer Zeitauftrag ersetzt den bisherigen. Schalten über JARVIS, geänderte Freigaben, Projektwechsel, Privatmodus und Neustart verwerfen offene Aufträge. Es gibt kein nachträgliches Ausführen verpasster Termine. Änderungen an Geräten, Grenzen und gespeicherten Lichtbildern erfordern den Anmeldecode. Der globale Notstopp verwirft alle Aufträge und versucht, alle gebundenen Leuchten auszuschalten.

## Netzwerk und Fehlerfälle

Das Gateway verwendet das vorhandene Image `b1-home-web:3` als eigenen Docker-Dienst in `wled.yaml`. Der Webdienst sieht nur den lokalen Unix-Socket. Das Gateway hat keinen veröffentlichten Port und keinen Zugriff auf den Datentresor. Es akzeptiert bis zu 32 feste private IPv4-Ziele und spricht nur die [WLED-JSON-API](https://kno.wled.ge/interfaces/json-api/) über HTTP auf Port 80 an. Ausschließlich GET auf `/json/si` und GET oder POST auf `/json/state` sind vorgesehen. Umleitungen, Proxys und frei eingegebene URLs sind ausgeschlossen. Die MAC-Prüfung dient der Zuordnung und kann keine kryptografische Geräteauthentifizierung leisten. Den Zugriff auf WLED im vertrauenswürdigen lokalen Netz auf die benötigten Geräte begrenzen.

Bei veränderter Hardware oder Pixelzahl die Zuordnung prüfen und nach Bedarf erneuern. Ein Schreibversuch wird bei einem Timeout nicht wiederholt. „Nicht bestätigt“ bedeutet, dass der tatsächliche Zustand offen ist. Bei unterbrochener Verbindung kann das Licht weiterlaufen. Direkt am Gerät nachsehen. Die Helligkeitsgrenze in JARVIS ist eine Bediengrenze. Die elektrische Auslegung und die Strombegrenzung des Controllers müssen unabhängig davon zum Aufbau passen.

Die automatisierten Tests verwenden simulierte Controller, lokale HTTP-Antworten und synthetische Sprachproben. Für die Funktionsprüfung am realen Streifen zuerst die Zuordnung und Richtung testen und anschließend die Abschaltung am Gerät kontrollieren.
