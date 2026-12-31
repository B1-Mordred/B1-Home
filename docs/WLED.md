# WLED-Licht auf B1

**Die lokale Erkennung ist standardmäßig aktiv.** JARVIS findet WLED-Controller per mDNS. Ein Eintrag mit IP-Adresse ist für diese Geräte überflüssig. Licht ist als unkritisch eingestuft. Berechtigte Personen können ab Stufe 2 direkt schalten. Erkennen und Benennen verändern den Lichtzustand nicht. Für die Bedienung jede Leuchte unter **Projekte → Geräte** [einzeln freigeben](WERKZEUGSTUFEN.md#bedienung-und-automatik).

## Einrichtung mit niedrigen Werkzeuggrenzen

Über **[Geräte als Admin](VERWALTUNG.md#geräte-als-admin)** kannst du die Leuchten direkt einrichten und bedienen. Unter **Projekte → Geräte → Lokale Geräteeinrichtung · Stufe 4** kannst du für fünf Minuten die Zuordnung freigeben. Die Vorschau der Kopplung prüft die Verbindung zum ausgewählten Controller. Name, Raum, Helligkeitsgrenze und Gerätestufe einzeln prüfen und die Zuordnung mit dem lokalen Anmeldecode bestätigen. Eine Umbenennung kann die bisherige Gerätegrenze beibehalten, auch wenn WLED inzwischen niedriger eingestellt ist. Der [Überblick zu den Werkzeugstufen](WERKZEUGSTUFEN.md) erläutert, wie sich das auf die Bedienung auswirkt.

## Nach dem Update

1. B1 und den Controller ins gleiche lokale IPv4-Netz bringen. In WLED einen mDNS-Namen setzen, falls mDNS deaktiviert wurde. Für mehrere Controller eindeutige Namen verwenden. Pixelzahl, LED-Typ, Farbreihenfolge und Weißkanal in WLED prüfen. Bestehende Lichtbilder vor dem ersten Schalten sichern.
2. Im aktualisierten B1-Home-Verzeichnis das Web-Image einmal neu bauen und danach wie gewohnt lokal starten.

   ```sh
   ./b1 test
   ./b1 offline
   ```

   Das Image enthält die Python-Pakete für mDNS. Der Bau kann Paketquellen benötigen. Für ein abgeschottetes System vorher das fertig gebaute Image übertragen. Der Offline-Start lädt keine Pakete oder Images nach.
3. Das gewünschte Projekt öffnen. Unter **Projekte → Geräte → WLED** werden neue Geräte nach dem ersten Suchlauf sichtbar. Die Liste zeigt RGB oder RGBW, Pixelzahl, gemeldete Effekte und den Verbindungsstatus. Für eine unverbindliche Kontrolle **Status lesen** oder **Vorschau** wählen.
4. Zum Benennen als verifizierter Administrator „Suche WLED-Leuchten“ sagen. JARVIS nennt die vorläufige Bezeichnung und Pixelzahl und fragt nach Name und Raum. Antworte zum Beispiel mit „Eckleuchte im Wohnzimmer“. In der Oberfläche lassen sich Name und Raum unter **Leuchten und Grenzen → Auswahl ändern** bearbeiten.

### Welches Projekt erhält die Leuchte?

**Nur erkennen und manuell zuordnen** lässt sich vor dem ersten Start im Installationsverzeichnis einrichten. Lege im privaten Ordner `.local/wled` eine leere Datei namens `manual-only` an. Bei einer Neuinstallation den Ordner vorher mit `mkdir -p -m 700 .local/wled` anlegen. Die Webanwendung liest diese Vorgabe bei jeder Zuordnung. Sie übersteht einen Neustart. Auch bei `B1_AUTOMATION_ENABLED=false` bleiben Funde ohne automatische Zuordnung. Die Oberfläche zeigt **Zuordnung nur manuell**. Der Suchdienst darf weiter die lokalen Geräteinformationen prüfen. Eine Bedienung eines neuen Fundes setzt die manuelle Zuordnung mit Anmeldecode voraus. Bestehende Bindungen und Ausschlüsse bleiben erhalten. Wenn du die Datei entfernst und die Automatik aktiv ist, können offene Funde bereits beim nächsten Suchlauf automatisch zugeordnet werden.

Bei genau einem aktiven lokalen Projekt mit mindestens Stufe 2 legt JARVIS den Controller dort automatisch an. Aktive Sitzungen und der verifizierte Sprachbetrieb bestimmen das Projekt. Die vorläufigen Namen lauten „Leuchte eins“, „Leuchte zwei“ und so weiter. Die Vorgaben sind **Stufe 2 und 60 % Höchsthelligkeit**. Die Erkennung vergibt keine zusätzlichen Sprachrechte. Wenn kein Projekt aktiv ist oder mehrere gleichzeitig aktiv sind, wartet die Zuordnung. Bei gesperrtem Projekt, Privatmodus und Notstopp erfolgt keine automatische Aufnahme in dieses Projekt.

Unter **Leuchten und Grenzen** lassen sich offene Funde gezielt übernehmen. Den gewünschten Controller auswählen, **Kennung übernehmen** anklicken, Name und Raum angeben und mit **Neue Leuchte zuordnen** bestätigen. Vergleiche bei der manuellen Zuordnung die MAC-Adresse und die Pixelzahl. Jeder Controller gehört höchstens einem Projekt. Eine gelöschte Zuordnung bleibt von der Automatik ausgenommen, bis der Controller ausdrücklich wieder zugeordnet wird.

JARVIS fragt beim nächsten passenden kurzen Informationsdialog einmal nach einer neuen Leuchte. Es gibt keine Durchsage in einen leeren Raum. „Suche WLED-Controller“ wiederholt die Frage. Die Antwort ist bis zu 45 Sekunden an Projekt, Stimmprofil, Eingang und Sprachsitzung gebunden. Bei erlaubtem Gesprächskontext ist eine direkte Antwort im üblichen Rückfragefenster möglich. Andernfalls erneut mit dem Aktivierungswort beginnen. JARVIS prüft die Stimme vollständig. Ein Benutzerwechsel, eine unsichere Aufnahme oder eine geänderte Gerätezuordnung berechtigen zu keiner Namensänderung.

## Optionale Einstellungen

Eine Wiederherstellung aus einer älteren Sicherung behält die aktuellen WLED-Zuordnungen und Ausschlüsse. Ist ein früher zugeordneter Controller heute nicht mehr gebunden, bleibt er für die automatische Aufnahme gesperrt. Die erneute manuelle Zuordnung erfordert den Anmeldecode.

Die Vorgaben gelten auch für ältere Installationen ohne WLED-Zeilen in der `.env`. Änderungen werden mit dem nächsten lokalen Start wirksam.

| Variable | Vorgabe | Bedeutung |
| --- | --- | --- |
| `B1_WLED_ENABLED` | `true` | Bei `false` bleiben der gesamte WLED-Dienst und die Erkennung aus. |
| `B1_WLED_MDNS` | `true` | Bei `false` verwendet das Gateway nur feste Ziele. |
| `B1_WLED_INTERFACE` | leer | Optional auf eine LAN-Schnittstelle wie `enp2s0` begrenzen. |
| `B1_WLED_DEVICES` | leer | Optional feste Ziele für Netze ohne Multicast, etwa `ecke=192.168.65.40,regal=192.168.65.41`. |

`./b1 start` und die Offline-Varianten starten die Erkennung mit dem lokalen Arbeitsbereich. Im Remote-Modus bleibt sie aus. Bei abgeschaltetem mDNS und leerer Geräteliste bleibt auch das Gateway aus. Bestehende manuelle Zuordnungen bleiben erhalten. Meldet sich eine bereits bekannte MAC-Adresse unter einer neuen IP-Adresse, verwendet das Gateway nach Prüfung die neue Adresse. Name, Raum, Grenzen und Lichtbilder bleiben gespeichert. Zum Abschalten die Leuchten zunächst ausschalten. Nach `./b1 stop` kann der letzte Zustand auf dem ESP32 fortbestehen.


## Sprache

Ein vollständig erkannter „Notstopp“ bleibt auch während der Rückfrage nach Name und Raum möglich. Dafür gelten dieselbe Stimmprüfung und dasselbe Recht für Projektaufträge wie außerhalb der Rückfrage.

Das bereits eingerichtete Aktivierungswort voranstellen. Jede Aktion braucht einen vollständigen Befehl und ein erkanntes Stimmprofil. Beispiele für die Eckleuchte sind

- „Stelle die Eckleuchte auf 30 Prozent Warmweiß.“
- „Schalte die Eckleuchte aus.“
- „Stelle die Eckleuchte im Wohnzimmer auf Blau.“
- „Starte ein blaues Lauflicht von unten nach oben an der Eckleuchte.“
- „Beleuchte nur die obere Hälfte an der Eckleuchte.“
- „Mach unten rot und oben warmweiß an der Eckleuchte.“
- „Aktiviere die Kinoatmosphäre an der Eckleuchte.“
- „Schalte die Eckleuchte in 15 Minuten aus.“ (Stufe 3)

Bei mehreren Leuchten einen eindeutigen Namen oder Raum nennen. „WLED im Wohnzimmer aus“ funktioniert bei genau einer zugeordneten Leuchte im Wohnzimmer. Für beliebige Namen funktioniert beispielsweise „Stelle WLED Regal auf Blau“ oder „WLED Status am Regal“. Bei genau einer zugeordneten Leuchte reicht „Starte das Lauflicht“. Einschalten ohne Farbangabe wählt Warmweiß, bei RGB-Streifen Weiß aus RGB. Ohne Prozentangabe startet ein neues Lichtbild aus einem Farbbefehl bei höchstens 30 %. Dimmen allein lässt die laufenden Effekte unverändert und setzt eine eingeschaltete Leuchte voraus.

Unter **Stimmen → Bearbeiten** ist das eigene Recht **WLED-Licht direkt steuern** für neue Profile ab Stufe 2 vorausgewählt. Bestehende Profile ab Stufe 2 erhalten es automatisch, sofern keine Prüfung ihrer bisherigen Rechte aussteht. Ein explizit entferntes Recht bleibt entfernt. Die Prüfung gilt für jeden zugelassenen Eingang. Raumterminals benötigen wie bisher mindestens Stufe 3 für den Terminalbetrieb und einen privaten Raum. Unbekannte oder unsichere Stimmen, kurze Anschlussantworten, Überschneidungen und mehrdeutige Ziele lösen keine Lichtaktion aus. Der bisherige Vorschlagsweg für Home Assistant bleibt getrennt. Für Sprachbefehle die gewünschte Leuchte zusätzlich für das konkrete Profil freigeben.

## Mehrere Controller gemeinsam schalten

Unter **Projekte → Geräte → Hausautomation** lassen sich einzelne Lichtbilder, Farben, Dimmen und Ausschalten in einer [Gruppenszene](JARVIS-13.0.md) kombinieren. „Hey Jarvis, aktiviere die Gruppenszene Kino“ startet sie mit dem persönlichen WLED-Recht.

## Effekte und Lichtbilder

Warmweiß verwendet den separaten Weißkanal. Die Farbtemperatur bestimmt der Streifen. Bei der HALO-Eckleuchte geht die Sprachsteuerung von einem Start unten aus. Für das Beispiel mit 28 logischen Pixeln liegen 1–14 unten und 15–28 oben.

- **Dauerlicht** und **Lauflicht** gelten für den gewählten Pixelbereich. Außerhalb setzt JARVIS die Pixel auf Schwarz. **Zwei Farben** teilt den Streifen an der angegebenen Position.
- **Eigene Abschnitte** teilt den ganzen Streifen zusammenhängend auf. Pro Abschnitt sind Endpixel, Farbe, Dauerlicht oder eine von zwei Laufrichtungen wählbar. **Aus** als Abschnittsfarbe lässt den betreffenden Teil dunkel. Tempo und Intensität gelten für alle Lauflichter im Entwurf. Die Obergrenze ist das Minimum aus 32, Pixelzahl und Segmentlimit des Controllers. Die Oberfläche zählt ab 1 und einschließlich Endpixel. Intern beginnt der Bereich bei 0 und endet vor dem Stoppwert.
- Zum Speichern zuerst das gewünschte Lichtbild in WLED oder JARVIS anzeigen. Unter **Lichtbilder und Zeitaufträge** beispielsweise `Kinoatmosphäre` eingeben und **Aktuelles Licht speichern** bestätigen. JARVIS speichert bis zu zwölf lokale Lichtbilder je Leuchte. Auch beim Import eines WLED-Presets speichert es nur die geprüften Werte. Spätere Änderungen am Preset erfordern eine erneute Übernahme.
- Unterstützt sind lineare Streifen mit zusammenhängenden Abschnitten, Dauerlicht und Chase (Effekt 28). Freie Makros, Playlists, Matrix-Layouts und andere Effekte werden nicht als Lichtbilder übernommen. Normale Lichtbefehle ersetzen die bisherigen Segmente. Bei aktivem Live-Eingang, Nachtlicht oder einer Playlist zuerst die andere Steuerung beenden.

## Grenzen und Autonomie

| Stufe | Zulässige Nutzung |
| --- | --- |
| 0 | Lichtaktionen gesperrt. Der globale Notstopp bleibt verfügbar. |
| 1 | Gerätestatus und Vorschau im Arbeitsbereich |
| 2 | Direkte Bedienung einschließlich Lichtbildern und Sprache mit passender Gerätefreigabe |
| 3 | Einmalig nach 1–180 Minuten ausschalten |
| 4 | Ein gespeichertes Lichtbild einmalig nach 1–180 Minuten starten, nach Vorschau und Bestätigung mit Anmeldecode |

Mit persönlichem Adminzugang gelten für Handbedienung und Gruppenszenen die Zuordnung und Grenzen jeder Leuchte. Für reguläre Einzelrechte gelten die globale Grenze, Projekt, Gerätestufe und persönliche Gerätefreigabe. Für die Automatik zählen zusätzlich die Einzelzulassung der Leuchte für Automatik und die Werkzeuggrenzen für WLED, Geräte und Smart Home. Für Sprache kommen Sprachstufe und Profil hinzu. Zeitaufträge brauchen außerdem die Freigabe für Regeln und aktive Automatisierung. Je Leuchte bleibt höchstens ein Zeitauftrag im Arbeitsspeicher. Ein neuer Zeitauftrag ersetzt den bisherigen. Schalten über JARVIS, Projektwechsel, Privatmodus und Neustart verwerfen offene Aufträge. Wenn du nur das persönliche Browser- oder Stimmrecht entziehst, bleibt ein bereits eingerichteter Ausschalttimer bestehen. Um ihn zu stoppen, brich den Zeitauftrag ab. Bei Fälligkeit prüft JARVIS die ursprüngliche Automatikfreigabe der Leuchte und die Projektversion erneut. Nach einem Widerruf dieser Automatikfreigabe bleibt der alte Auftrag auch bei erneuter Freigabe wirkungslos. Es gibt kein nachträgliches Ausführen verpasster Termine. Manuelle Geräteverwaltung, Änderungen an Grenzen und das Speichern oder Löschen von Lichtbildern erfordern den Anmeldecode. Die erstmalige Namens- und Raumzuordnung per Sprache ist verifizierten Administratoren vorbehalten. Der globale Notstopp verwirft alle Aufträge und versucht, alle gebundenen Leuchten auszuschalten.

## Netzwerk und Fehlerfälle

Die beiden Dienste in `wled.yaml` verwenden das lokale Image `b1-home-web:3`. Nur der mDNS-Dienst `announcements` nutzt das Netzwerk des Linux-Hosts. Er fragt beim Start und jeweils 30 Sekunden nach Ende eines Suchlaufs ausschließlich `_wled._tcp.local.` ab. Er hat keinen Zugriff auf den Datentresor oder den Steuersocket. Pro Runde werden höchstens 32 Ankündigungen verarbeitet. Die Suche prüft Port 80, eine lokale IPv4-Adresse im direkt angeschlossenen privaten Netz und die MAC-Adresse im TXT-Eintrag. Widersprüchliche Zuordnungen werden verworfen. Die kleine lokale Ergebnisdatei wird atomar ersetzt. Nach 75 Sekunden ohne Aktualisierung verwirft das Gateway die dynamischen Adressen.

Das getrennte Gateway `lights` liest die Ergebnisse und prüft die Hardwareangaben über die [WLED-JSON-API](https://kno.wled.ge/interfaces/json-api/). Erlaubt sind GET auf `/json/si`, `/json/eff` und `/json/state` sowie POST auf `/json/state`. Beim Erkennen werden ausschließlich Lesezugriffe ausgeführt. Vor dem Schalten wird die Zuordnung nochmals geprüft. Die Firmware-Effektliste dient zur Anzeige. Die Liste darf die erlaubten Befehle nicht erweitern. Der Webdienst verwendet weiterhin den Unix-Socket. Es gibt keine öffentliche Portfreigabe, Subnetzsuche, Websuche, Cloud, MQTT- oder Home-Assistant-Abhängigkeit.

Ein Fund beweist keine kryptografische Geräteidentität. mDNS und lokales HTTP setzen ein vertrauenswürdiges Netz voraus. Bei fehlenden Geräten prüfen, ob der Controller den WLED-Dienst samt MAC-Adresse ankündigt, UDP 5353 im LAN funktioniert und das Gateway den Controller per HTTP erreicht. Gast-WLAN, Client-Isolation oder separate VLANs können das verhindern. Bei mehreren Netzwerkkarten die passende Schnittstelle festlegen. Falls nötig, eine feste Zuordnung verwenden. Die Suche lässt sich unabhängig von den festen Geräten deaktivieren.

Bei veränderter Hardware oder Pixelzahl die Zuordnung prüfen und nach Bedarf erneuern. Ein Schreibversuch wird bei einem Timeout nicht wiederholt. „Nicht bestätigt“ bedeutet, dass der tatsächliche Zustand offen ist. Bei unterbrochener Verbindung kann das Licht weiterlaufen. Direkt am Gerät nachsehen. Die Helligkeitsgrenze in JARVIS ist eine Bediengrenze. Die elektrische Auslegung und die Strombegrenzung des Controllers müssen unabhängig davon zum Aufbau passen.

Die automatisierten Tests verwenden simulierte Controller, lokale HTTP-Antworten und synthetische Sprachproben. Für die Funktionsprüfung am realen Streifen zuerst die Zuordnung und Richtung testen und anschließend die Abschaltung am Gerät kontrollieren.

## Weitere Gerätetypen

Der gemeinsame Baustein [app/nodes/discovery.py](../app/nodes/discovery.py) übernimmt Auswahl der Schnittstellen, DNS-SD-Abfrage, lokale Adressprüfung und Erkennung von Konflikten. Jeder Adapter definiert seinen eigenen Diensttyp, Port, Identitätsnachweis und seine Freigaberegeln. Die Registrierung eines Suchprofils allein gibt keine Steuerbefehle frei.

Das [WLED-Profil](../app/wled/mdns.py) arbeitet unabhängig vom [Geräteverzeichnis in JARVIS 12.0](JARVIS-12.0.md). Beide verwenden den gemeinsamen mDNS-Baustein. Für WLED bleiben die automatische Zuordnung und Stufe 2 aktiv. Kameras, Mikrofone und Roboter benötigen weiterhin eine separate Freigabe.

Bei **Eigener Farbton** beginnt eine neu geöffnete Projektansicht mit RGB `#0088ff`, Weiß 0, Tempo 115 und Intensität 110. Für RGBW ist eine ganze Zahl von 0 bis 255 im Weißkanal erforderlich. Bei reinen RGB-Leuchten bleibt der Weißwert 0. Die Vorschau prüft die gleichen Eingaben wie das Schalten und sendet keinen Gerätebefehl.
