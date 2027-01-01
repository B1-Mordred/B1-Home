# Valetudo auf B1

JARVIS steuert bis zu acht Roboter im lokalen Netz. Der Adapter nutzt die [MQTT-Schnittstelle von Valetudo](https://valetudo.cloud/pages/integrations/mqtt/). Auf dem Gerät muss Valetudo bereits laufen. Prüfe vor dem Kauf das exakte Modell in der [Kompatibilitätsliste](https://valetudo.cloud/pages/general/supported-robots.html). Die Handelsbezeichnung oder ein Pluszeichen für die Station reicht dafür nicht. Die Roborock-Originalsoftware des Q10 S5+ wird hierüber nicht angesprochen.

## Den Roboter im Heimnetz erkennen

Die [Gerätesuche](JARVIS-12.0.md#einen-saugroboter-vor-der-mqtt-einrichtung-finden) läuft unabhängig vom MQTT-Gateway. Unter **Projekte → Geräte** erscheint ein aktueller Valetudo-Fund automatisch im **Geräteverzeichnis** und unter **Saugroboter**. Die Modellangabe **Eureka E20 Evo Plus** stammt aus der mDNS-Meldung. Bei einer reinen SSDP-Antwort ist nur der Gerätetyp erkennbar. Beides erlaubt noch keine Steuerung.

## Einen Fund in JARVIS einrichten

Wenn der Valetudo-Dienst auf B1 läuft, kannst du den Roboter im Browser einrichten. Mit persönlichem Adminzugang darf die Projektstufe für die KI auf 0 bleiben. Die Einrichtung führt weder eine Fahrt noch einen Ortungston aus.

1. Melde dich mit dem B1-Anmeldecode an und wähle **Verwaltung → Gerät einrichten**. Du kannst auch **[Adminzugang](VERWALTUNG.md#adminzugang)** mit deinem persönlichen Code öffnen und **Zum Geräteverzeichnis** wählen. Alternativ gib unter **Projekte → Geräte** die **lokale Geräteeinrichtung** auf Projektstufe 4 mit dem Anmeldecode für fünf Minuten frei. Die Projekt- und Werkzeuggrenzen bleiben erhalten.
2. Wähle am gewünschten LAN-Fund **Einrichten**. Überprüfe bei mehreren gleichen Geräten die Herkunft und die angezeigte Fundkennung. Bei Bedarf zuvor mit **Benennen** und einem Raum unterscheiden. Die LAN-Meldung beweist keine MQTT-Identität. JARVIS wählt eine aktuelle Kennung nur vor, wenn genau ein in diesem Projekt angelegter Zugang genau diesem Fund zugeordnet ist. Eine einzelne ungebundene Meldung oder ein gleicher Name reicht dafür nicht. Bei einem Wechsel des Treffers oder einer abgelaufenen Meldung erneut prüfen. Keine Vorauswahl koppelt den Sauger.
3. **Zugang vorhanden** – Wähle eine aktuelle, ungebundene MQTT-Kennung aus oder trage die bekannte Kennung ein. Eine früher mit `./b1 valetudo-add` angelegte Kennung bleibt gültig. Falls der Roboter bereits mit B1 verbunden ist, kannst du direkt zu Schritt 5 gehen.
4. **Noch kein Zugang** – Öffne **Neuen MQTT-Zugang anlegen** und wähle eine freie Kennung. Erzeuge in einem sicheren Browserfenster das Roboterpasswort. Es bleibt höchstens zwei Minuten im Formular. Sichere es jetzt, bestätige die Sicherung und prüfe die Vorschau. Erst mit dem Anmeldecode wird der Zugang für dieses Projekt und diesen Fund gespeichert. Übertrage die angezeigten [Verbindungsdaten](#am-roboter) und das gesicherte Passwort in die lokale Valetudo-Oberfläche des Roboters. JARVIS öffnet keine vom Fund gemeldete URL.
5. Wähle **Verbindung prüfen**. JARVIS prüft die frische Statusmeldung am Broker. Ein gespeicherter Altwert genügt nicht. Vergleiche die Kennung am Gerät. Bestätige **Auf Stufe 2 binden** mit dem Anmeldecode. Der Sauger erscheint unter **Gekoppelt**.
6. Ordne im Gerätebereich die Räume zu. Für die manuelle Bedienung ohne Adminzugang brauchst du eine eigene Browserfreigabe. Sprachsteuerung und automatische Regeln benötigen jeweils eigene Freigaben.

Beim Verwerfen der Vorschau wird kein Konto angelegt. Schließen nach bestätigter Anlage lässt den Zugang bestehen. Bei unklarer Rückmeldung zuerst mit der bereits gesicherten Kennung die Verbindung prüfen. Kein zweites Konto anlegen. **Bindung löschen** trennt nur die Zuordnung. Ohne aktuellen LAN-Fund lässt sich ein früher im Terminal angelegter Zugang unter **Roboter und Freigabe → Vorhandene MQTT-Kennung** binden. Bei über die Oberfläche erstellten Zugängen sind das ursprüngliche Projekt, derselbe LAN-Fund und eine frische Meldung erforderlich.

**MQTT-Geräteabfrage nicht verfügbar** bedeutet, dass die Abfrage des lokalen Gateways fehlgeschlagen oder veraltet ist. Prüfe, ob Webdienst und Valetudo aus demselben Aktualisierungsstand stammen. Bei **Noch keine aktuelle MQTT-Meldung** die [Einstellungen des Roboters](#am-roboter) prüfen.

Bei gesperrter automatischer Anzeige kannst du als bestätigter Besitzer die bekannte Kennung selbst eingeben und die Verbindung prüfen. Zur Projekttrennung merkt sich B1 im verschlüsselten Arbeitsbereich ausschließlich Prüfwerte für die Zuordnung zwischen Fund und Projekt. So bleibt ein angelegter Zugang auch bei einem Start ohne Valetudo reserviert. Nach einer Zugangsänderung am ausgeschalteten Gateway wird dieser Schutz beim nächsten erfolgreichen Abgleich mit dem Gateway aktualisiert. Eine Reservierung erteilt keine Steuerrechte.

Manche Kennungen mit langen Ziffernfolgen bleiben in der Liste ausgeblendet. Trage in diesem Fall die bekannte Kennung selbst ein. Wechselt die Ankündigung zwischen mDNS und SSDP, kann derselbe Roboter unter einer anderen Fundkennung erscheinen. Warte für einen bereits angelegten Zugang auf die ursprüngliche Ankündigung. B1 überträgt die Zuordnung nicht anhand einer gemeinsamen IP-Adresse.

## Vorbereitung und Start

Vorausgesetzt wird ein installiertes B1-Home mit lokalem Speicher und Arbeitsbereich. Beim Update zuerst den bisherigen Datenstand sichern. In `.env` bei `B1_IOT_ADDRESS` die feste private IPv4-Adresse **des B1** eintragen. Im Geräte-VLAN nur den vorgesehenen Robotern und ggf. dem Melder TCP 8884 zu B1 erlauben. Internetzugriff für diese Geräte am Router sperren. Der Adapter benötigt weder Home Assistant noch den ESP-Broker oder einen Herstellerzugang.

Im Projektverzeichnis in einem lokalen Terminal ausführen.

```sh
./b1 valetudo-install
./b1 valetudo-test
./b1 offline-valetudo
```

- Die Installation baut Webdienst und Gateway. Nur die Vorbereitung der Images benötigt Paketquellen. Auf einen vollständig abgeschotteten B1 lassen sich die vorbereiteten Images `b1-home-web:3` und `b1-home-valetudo:1` zusammen mit den regulären [B1-Images](JARVIS-6.5.md) übertragen. Der Offline-Start baut und lädt keine Images.
- Der Test läuft in einem Wegwerfcontainer mit isoliertem Netzwerk, eigener CA und simulierten Geräten. Er sendet keine Befehle an echte Roboter.
- Die Kennung darf 1 bis 31 Kleinbuchstaben, Ziffern und Bindestriche enthalten und muss mit einem Buchstaben oder einer Ziffer beginnen. Beim ersten Start mit neuer, leerer Valetudo-Ablage initialisiert der netzlose Einrichtungscontainer den Kontoschlüssel. Bei fehlendem Schlüssel in einem bestehenden Bestand zuerst die getrennte Sicherung prüfen.
- Das Gateway liest die verschlüsselten Konten und den Schlüssel schreibgeschützt. Nur der Dienst `vacuum-setup` ohne Netzwerk nimmt über einen getrennten lokalen Socket neue Konten an. Vorhandene Kennungen werden nicht überschrieben. Während einer aktiven Fahrt unter JARVIS keine Zugänge anlegen. Neue Zugänge aus der Oberfläche werden ohne Neustart des Brokers übernommen.
- Falls ein separater Melder sein eigenes Passwort braucht, kann ein Betreiber vor dem Start stattdessen `./b1 valetudo-add sauger` verwenden. Beide Passwörter werden dann einmalig getrennt im Terminal angezeigt. Für in der Oberfläche angelegte Kennungen bleibt der Melderzugang auf B1. Verwende dafür bei Bedarf `./b1 valetudo-signal`.
- Der kombinierte Start ist z. B. mit `./b1 offline-devices --valetudo` oder `./b1 offline-devices-cameras-terminals --valetudo` möglich. Die vorhandenen Freigaben der übrigen Dienste bleiben erforderlich. `./b1 offline` startet wieder ohne diese Zusatzdienste. `./b1 valetudo-off` fährt nur den Saugerdienst herunter.

### Am Roboter

Die lokale Valetudo-Oberfläche öffnen und MQTT einrichten. Für das Beispiel gelten diese Einstellungen.

| Einstellung | Wert |
|---|---|
| Host und Port | Private B1-Adresse aus `.env`, TCP 8884 |
| TLS | Ein, Zertifikatsprüfung aktiv lassen |
| Vertrauensanker | PEM-Inhalt der nach dem ersten Start erzeugten `.local/valetudo/broker/ca.crt` |
| Benutzer | `robot-sauger` mit dem zugehörigen Passwort |
| Kennung und Topic-Präfix | `sauger` und `valetudo` |
| Home-Assistant-Erkennung | Aus |
| Optional exponierte Fähigkeiten | Nur bei Bedarf aktivieren, z. B. manuelle Stationsentleerung, sofern vorhanden |

Warten, bis der Roboter seinen Status und seine Karte erneut sendet. Veraltete Werte aus dem MQTT-Speicher reichen zum Start nicht. Bei fehlender Verbindung Kennung, Präfix, Uhrzeit, Zertifikatskette und B1-Adresse prüfen. Niemals den Kontoschlüssel, den privaten Serverschlüssel oder den Melderzugang auf dem Roboter hinterlegen.

## Wohnungsvermessung

Unter **Projekte → Geräte → Wohnung vermessen** kannst du zugeordnete Räume über mehrere Fahrten vermessen, mit manuellen Referenzstrecken kalibrieren und mit dem Grundriss vergleichen. Jede Übernahme und der lokale Sweet-Home-3D-Export erfordern deine Bestätigung. Siehe [Messablauf, Grenzen und Rücknahme](VERMESSUNG.md).

## Erste Reinigung unter Aufsicht

1. **Projekte → Geräte → Roboter und Freigabe** öffnen. Die Kennung `sauger` zunächst auf Stufe 2 an genau ein Projekt binden. Vorschau mit dem lokalen B1-Anmeldecode bestätigen. MQTT-Passwörter gehören ausschließlich in die jeweiligen Clients.
2. Im B1-Grundriss einen Raum anlegen. Den passenden Kartenausschnitt in der Live-Karte prüfen und das Valetudo-Segment dem B1-Raum zuordnen. Der Punkt im B1-Grundriss kennzeichnet den Raum symbolisch. Die genaue Position, Station, Fahrwege und gemeldeten Sperrflächen stehen in der Roboterkarte.
3. Für eine Zone zwei gegenüberliegende Ecken in die Karte klicken oder die Zentimeterkoordinaten eintragen und einen Namen vergeben. Jede Seite muss 25 bis 2.000 cm lang sein. Sperrzonen im Roboter bleiben maßgeblich. Eine eingezeichnete Reinigungszone ist keine Sicherheitsgrenze.
4. Ein einzelnes Ziel wählen und **Simulieren**. Die Vorschau löst keine Bewegung aus. Erst danach die Gerätestufe auf 3 setzen. Mit aktivem Adminzugang ist keine einzelne Browserfreigabe nötig. Mit **Reinigung prüfen** Ziel und Betriebsart bestätigen. **Alles starten / Weiter** verwendet das Gesamtprogramm bzw. setzt den pausierten Auftrag fort.
5. Statusänderung am Gerät beobachten. **Stopp** beendet die JARVIS-Freigabe sofort und fordert den Roboter zum Anhalten auf. Bei ausbleibender Rückmeldung direkt am Roboter stoppen. Eine Netzwerkverbindung kann keinen physischen Not-Aus garantieren.

Bei einem Wechsel von Karte, Etage oder Raumaufteilung alle Zuordnungen neu prüfen. B1 vergleicht Kartengröße, Raster, verfügbare Kartenkennungen, Segment-IDs und bei Räumen auch den Segmentnamen. Manche Modelle melden keine stabile Kartenkennung. Zwei gleich strukturierte Karten können dann ununterscheidbar sein. Bei solchen Geräten nur eine feste Karte für die Automatik nutzen. Nach manuellen Änderungen des B1-Grundrisses enden die Projektaufträge und das betroffene Segment muss neu zugeordnet werden.

## Rechte und Bedienung

Für automatische Reinigung gilt die niedrigste Grenze aus Installation, Projekt, **Smart Home**, **Geräte und Räume**, **Valetudo · Saugroboter**, **Regeln** und Gerätestufe. Dazu für diesen Roboter ausdrücklich die [Automatik freigeben](WERKZEUGSTUFEN.md#bedienung-und-automatik) und eine Regel bestätigen. Das Werkzeug Smart Home öffnet hier keine Verbindung zu Home Assistant.

**Manuelle Fahrbefehle** verlangen immer mindestens Gerätestufe 3 und die Bestätigung des konkreten Auftrags. Mit persönlichem Adminzugang darf die Projektstufe auf 0 bleiben. Ohne Adminzugang brauchst du zusätzlich eine persönliche Gerätefreigabe für diesen Zugang und mindestens Projektstufe 3. Die folgende Tabelle beschreibt die wirksame Gerätestufe. Die Automatik hat immer eigene Voraussetzungen.

| Stufe | Wirkung |
|---|---|
| 0 | Kein Lesen oder Starten. Der globale Notstopp bleibt verfügbar. |
| 1 | Aktuelle Karte, Status, Wartung und Simulation bereits eingerichteter Ziele |
| 2 | Binden, begrenzen, zuordnen und entfernen mit Vorschau und Anmeldecode |
| 3 | Einmalig bestätigte Gerätebefehle. Die Vorschau verfällt nach 60 Sekunden. |
| 4 | Zusätzlich eine ausdrücklich bestätigte, zeitlich begrenzte Raum- oder Zonenregel pro Roboter |

Unter **Geräte** stehen die Gründe für gesperrte Aktionen direkt beim Saugerstatus. **Pause** ist während einer Fahrt oder Reinigung möglich, **Absaugen** nur an einer bereiten Station mit angedocktem Sauger. Während der Reinigung ist kein neuer Start möglich. Bei **Pausiert** setzt **Alles starten / Weiter** den Auftrag fort. Für **Reinigung prüfen** dazu **Gesamte Wohnung** und **Wie eingestellt** wählen.

Nach mehr als 75 Sekunden ohne aktuellen Fahrstatus zeigt JARVIS das Alter der letzten Meldung. Das kann auch bei unverändertem Zustand vorkommen. Eine neue Statusmeldung auf derselben Verbindung gibt die Bedienung nach erneuter Prüfung wieder frei. Weder ein neuer Akkustand noch eine vom Broker gespeicherte Meldung genügt. Die Bindung bleibt bestehen. Bei einer getrennten Verbindung prüfe den MQTT-Zugang und die Verbindung zum Broker. **Stopp** bleibt separat erreichbar. Ändert sich der Zustand während der Vorschau, prüft JARVIS bei der Bestätigung erneut und verwirft die veraltete Vorschau. Vor einer neuen Freigabe den aktuellen Zustand prüfen.

JARVIS wertet die vom Gerät veröffentlichten Funktionen und zulässigen Stufen aus. Unterstützt werden Start, Fortsetzen, Pause, Stopp, Rückkehr zur Station, Ortungston, manuelles Absaugen, Raum, Zone, Saugstufe, Wassermenge und Betriebsart. Für eine kombinierte Aktion wartet JARVIS auf die Rückmeldung zum Moduswechsel, bevor die Reinigung beginnt. Die Station muss für das manuelle Absaugen bereit sein. Eine MQTT-Übertragung gilt noch nicht als bestätigte Ausführung. Beim Ortungston ist die akustische Kontrolle erforderlich.

Unter **Stimmen** für das gewünschte Profil das Saugerrecht sowie mindestens Stufe 3 für Sprachbefehle freigeben. Die Sprachsteuerung wählt nur bei genau einem berechtigten Roboter. Bei mehreren Geräten die Auswahl in **Geräte** nutzen. Beispiele sind „Sauger Status“, „Wo ist der Saugroboter?“, „Zeige die Saugerkarte“, „Sauge bitte den Flur“, „Wische die Zone Esstisch“, „Saugstufe auf hoch“, „Wassermenge auf niedrig“, „Pausiere die Reinigung“ und „Schicke den Saugroboter zur Station“. Ein ausdrücklicher Saug- oder Wischmodus muss elektronisch unterstützt werden. „Reinige den Flur“ belässt die aktuelle Betriebsart.

Ein verifiziertes „Stoppe den Saugroboter“ wirkt direkt. Sonstige Aktionen aus Sprache sind Vorschläge unter **Stimmen** und brauchen den Anmeldecode am B1. Unbekannte oder überlappende Stimmen, Rückfragen und LAN-Terminals erhalten keine Aktionsfreigabe. Ein Sprachmodell darf keine MQTT-Themen oder Nutzdaten formulieren.

## Lautsprecher und Nachtruhe

Unter **Projekte → Geräte** den gebundenen Roboter auswählen und **Lautsprecher und Nachtruhe** aufklappen. Die Lautstärke betrifft die Ansagen des Roboters. Motor, Gebläse und Stationsabsaugung bleiben unverändert. Je nach Gerät können Suchton und Warnsignale auch bei 0 % hörbar bleiben.

**Voraussetzung für die Lautstärke** ist die optionale [MQTT-Funktion für den Lautsprecher](https://valetudo.cloud/pages/integrations/mqtt/#speaker-volume-control-speakervolumecontrolcapability). Aktiviere in Valetudo bei den optionalen MQTT-Funktionen `SpeakerVolumeControlCapability`, falls dein Modell sie anbietet. JARVIS prüft die gemeldete Schreibfreigabe und wartet auf einen aktuellen Messwert. Ein gespeicherter Altwert im Broker genügt nicht. Valetudo kann [gleiche Messwerte unterdrücken](https://github.com/Hypfer/Valetudo/blob/master/backend/lib/mqtt/MqttController.js). Daher bleibt die Lautsprechereinstellung bei unveränderter Verbindung gültig, wenn JARVIS Bereitschaft, Zustand und Lautstärke live empfangen hat. Die Fahrfreigabe bleibt an einen frischen Status gebunden. Störungshinweise funktionieren auch ohne Lautsprechersteuerung.

1. **Lautstärke** zwischen 0 und 100 % wählen und **Übernehmen** drücken. Das Verschieben des Reglers sendet noch keinen Befehl. Für die manuelle Änderung genügt **Adminzugang** im aktuellen Tab auch bei Projektstufe 0. Ohne Admin-Freigabe gelten die persönliche Bedienfreigabe und die Projektgrenze ab 3. In beiden Fällen sind die Gerätegrenze ab 3 und die Bestätigung am B1 nötig.
2. **Stummschalten** setzt die Ansagen auf 0 %. Prüfe den bisherigen und den gewünschten Wert in der Vorschau. Die Bestätigung gilt für genau einen Versand. Erst eine neue passende Meldung innerhalb von 45 Sekunden bestätigt die Änderung.
3. **Wiederherstellen** zeigt den gemerkten Wert an, solange der Roboter stumm ist. JARVIS speichert den letzten positiven Wert vor einer bestätigten Stummschaltung direkt bei der Bindung. Ein unbekannter Wert wird nicht geschätzt. Du kannst jederzeit selbst einen neuen Wert wählen.
4. **Nachtruhe** ist anfangs aus. Beginn und Ende wählen, **Nachtruhe prüfen** und die Vorschau bestätigen. Vorgeschlagen wird täglich 22 bis 7 Uhr nach Berliner Ortszeit. Bei der Zeitumstellung im Herbst gilt für den Beginn die erste, für das Ende die zweite gleichlautende Uhrzeit. Im Frühjahr gilt nach dem Sprung die dann erreichte Uhrzeit. Voraussetzung sind die eingeschaltete Automatik, die eigene Automatikfreigabe für diesen Sauger und Stufe 4 für Projekt, Gerät, Geräte und Räume, Smart Home, Sauger und Regeln. Eine Abwesenheitsmeldung ist für den Ton nicht erforderlich. **Beenden** widerruft den Zeitplan ohne Lautstärkeänderung.
5. Mit **Störungen melden** die zusätzliche Anzeige im eigenen Projekt aktivieren. Für diese Einstellung und das Beenden der Nachtruhe brauchen der einzelne Roboter, das Projekt und die Werkzeuge für Geräte, Smart Home und Sauger jeweils mindestens Stufe 2. Die manuelle Admin-Freigabe ändert diese Grenzen nicht. Nur lokale Browser mit einer eigenen Bedienfreigabe für diesen Sauger erhalten automatisch einen Hinweis zu Gerät oder Station. Ein vorübergehender Adminzugang allein reicht dafür nicht. Für eine Ansage im Vordergrund zusätzlich **Vorlesen**, den lokalen Sprachdienst, Automatik und die Werkzeugstufe 3 für Sprache aktivieren. Während eines gemeldeten Telefonats, in der Nachtruhe und in der allgemeinen Ruhezeit unterbleibt die Ansage. Im Privatmodus und beim Notstopp bleibt die Weitergabe gesperrt. **Meldungen beenden** lässt die bisherige Ablage von Projekthinweisen bestehen.

Auch „Schalte den Saugroboter stumm“, „Saugerlautstärke auf 25 Prozent“ und „Saugerlautstärke wiederherstellen“ bereiten mit dem persönlichen Saugerrecht einen Vorschlag vor. Unter **Stimmen** binnen einer Minute bestätigen. Diese Befehle ändern keine Reinigungsregel.

**Wann wird der Ton wieder eingeschaltet?** Nur wenn JARVIS die nächtliche Stummschaltung selbst bestätigt hat, der Sauger weiter unverändert stumm ist und die Freigabe noch gilt. Ein vorher stummer Sauger bleibt stumm. Manuelle Änderungen gehen vor. Bei fehlender Bestätigung, Verbindungsverlust oder Neustart bleibt das automatische Einschalten gesperrt. Dann den Zustand am Gerät prüfen und bei Bedarf **Wiederherstellen** wählen. Die Einstellungen bleiben pro Bindung gespeichert. Wird die Automatikfreigabe widerrufen oder ersetzt, muss der Zeitplan erneut bestätigt werden. Ein Gerätestopp beendet die Nachtruhe.

## Abwesenheit und Telefonate

Die Abwesenheitsregel ist nach jedem Start aus. Zusätzlich müssen **Regeln** auf 4 sowie `B1_AUTOMATION_ENABLED=true` gesetzt sein. Raum oder Zone, Modus, Wochentage, Zeitfenster und Höchstdauer wählen. Bei Geräten ohne elektronische Moduswahl den Aufsatz vor Ort prüfen und die aktuellen Einstellungen separat freigeben. Ein direkter Fahr- oder Reinigungsbefehl hebt eine bestehende Abwesenheitsregel auf.

Ein vertrauenswürdiger lokaler Melder muss **beide** Zustände ausdrücklich liefern. Weder Bewegungsstille noch ein fehlender Messwert gelten als Abwesenheit. JARVIS liest keine Telefoninhalte. Ohne Melder funktionieren bestätigte Einzelaufträge, eine automatische Telefonpause erfordert das Gesprächssignal.

- Der Melder verwendet für das Beispiel `signal-sauger`, seinen eigenen Schlüssel und dieselbe CA. Er veröffentlicht alle 10 bis 15 Sekunden ausschließlich auf `b1/presence/sauger` mit QoS 0 und ohne Retain. Das JSON enthält genau `ts` als aktuelle Unixzeit in ganzen Sekunden, `away` als booleschen Wert für bestätigte Abwesenheit aller Bewohner und `call` als booleschen Gesprächsstatus.
- Alternativ kann ein lokaler Messdienst auf B1 pro Zeile dasselbe JSON an `./b1 valetudo-signal sauger` leiten. Der Befehl nutzt den Melderzugang innerhalb des laufenden Containers. Keine Passwörter auf der Kommandozeile. Ein Beispiel für eine einzelne **Anwesenheitsmeldung** ist unten angegeben.
- Wenn ein Eingang unbekannt ist, keine Abwesenheit melden. Bei Rückkehr unmittelbar `away=false` senden. Zeitstempel müssen je Gerät steigen. Neue Messungen müssen jünger als 15 Sekunden sein, die Toleranz für vorgehende Uhren beträgt drei Sekunden. Nach 45 Sekunden ohne frisches Signal erlischt der Nachweis.

```sh
printf '{"ts":%s,"away":false,"call":false}\n' "$(date +%s)" | ./b1 valetudo-signal sauger
```

Der Start erfordert mindestens 120 Sekunden bestätigte Abwesenheit ohne Telefonat, keine widersprechenden lokalen Anwesenheitssignale, den angedockten Roboter und mindestens 50 % Akku. Ein ausdrücklich aktivierter Kameraeingang ohne eindeutigen Leerstand blockiert ebenfalls. Das Zeitfenster liegt zwischen 06 und 22 Uhr in Berlin. Die Laufzeit beträgt 5 bis 120 Minuten, höchstens bis zum Fensterende. Es gibt maximal einen automatischen Startversuch je Bindung und Kalendertag. Dieser wird vor dem Versand gespeichert. Die Freigabe gilt höchstens sieben Tage und endet bei Neustart, Verbindungsverlust, Rechteänderung, Projektwechsel oder Privatsphäre.

Ein Telefonat pausiert eine bestätigte manuelle Reinigung. Bei einer automatischen Reinigung entziehen ein Telefonat, Rückkehr oder Signalausfall die Freigabe und lösen einen Stoppversuch aus. Es gibt keinen automatischen Wiederanlauf. Fremde Zeitpläne auf dem Roboter gesondert deaktivieren, falls ausschließlich JARVIS starten soll.

## Daten, Ausfälle und Abnahme

- B1 betreibt einen separaten Mosquitto mit TLS und individuellen Zugriffslisten. Das Websystem besitzt nur den lokalen Unix-Socket. Nur der Gateway-Prozess kann fest definierte Befehle ohne Retain senden. Ein Roboter kann weder den Melder noch ein anderes Gerät ansprechen. Keine freien MQTT-Themen, Shellbefehle, externen URLs oder Firmwareeingriffe über die Oberfläche.
- Die Live-Karte bleibt im Arbeitsspeicher. Bei freigegebener Vermessung bleiben bis zu zwölf abgeleitete Auswertungen je Roboter lokal gespeichert. Raum- und Zonenzuordnungen, Gerätegrenzen und die letzten 80 Ereignisse pro Projekt liegen im lokalen Projektspeicher. Hinweise zu Fehlern, niedrigem Akku und fälliger Wartung erscheinen zusätzlich in der JARVIS-Ablage. B1 setzt keine Wartungszähler zurück.
- Statuswerte gelten höchstens 75 Sekunden. Manuelle Starts benötigen mindestens 20 % Akku. Bleibt die erwartete Rückmeldung länger als 45 Sekunden aus, beendet JARVIS den Auftrag ohne erneuten Start. Der Gateway überwacht aktive Reinigungen unabhängig vom Webprozess und versucht bei fehlender Erneuerung nach 12 Sekunden einen Stopp. Bei Stromausfall, Funkverlust oder nicht reagierendem Gerät kann der Roboter weiterfahren.
- Verschlüsselte Gerätezugänge unter `.local/valetudo/accounts`, Brokerzertifikate unter `.local/valetudo/broker` und den Schlüssel unter `.local/valetudo/keys` separat geschützt sichern. Den Schlüssel getrennt vom Kontobestand aufbewahren. Die normale Projektsicherung ersetzt diese Sicherungen nicht. Die CA ist an die B1-Adresse gebunden.
- Bei aktiviertem Modul beide Dienste und ihren Wiederanlauf prüfen. Die optionale leere Markierungsdatei `.local/valetudo.autostart` setzt für beide beim nächsten ausdrücklichen Valetudo-Start die Neustartregel `unless-stopped`. Ein bewusster Stopp bleibt wirksam. Der Marker startet das Modul nicht selbst. Die Dateien unter `.local/valetudo/setup/` sind flüchtige Sockets.
- Zur Entfernung zuerst **Stopp**, danach **Bindung löschen**, `./b1 valetudo-off` und `./b1 valetudo-remove sauger`. Das entfernt beide Brokerzugänge. Für einen Passwortwechsel anschließend neu anlegen und neu binden.
- Vor der ersten unbeaufsichtigten Nutzung jeweils unter Aufsicht Stopp, Abbruch des Melders, Telefonat, Wiederanlauf von B1 und Verhalten bei WLAN-Verlust am konkreten Modell prüfen. Zusätzliche Tests bieten `./b1 test`, `./b1 browser-test` und `./b1 valetudo-test`.
