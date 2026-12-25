# Wohnungsvermessung mit Valetudo

JARVIS vergleicht die Innenmaße vorhandener B1-Räume mit der lokalen Valetudo-Karte. Du siehst vor jeder Änderung, was der Sauger gemessen hat, welche Werte belastbar erscheinen und wo eine Handmessung sinnvoll ist. Der Sauger startet durch die Vermessung keine Fahrt. Auch bei voller Autonomie bleibt die Übernahme deine Entscheidung.

## Auf B1 aktualisieren

Bei bereits eingerichtetem Valetudo zuerst laufende Geräteaufträge abschließen und den Datenbestand sichern. Im Verzeichnis von B1-Home auf `main` ausführen.

```sh
git pull --ff-only
./b1 valetudo-install
./b1 valetudo-test
./b1 offline-valetudo
```

Der Neubau aktualisiert **Webdienst und Gateway**. Bestehende Konten und Zertifikate bleiben erhalten. Für einen neuen Roboter zuerst [MQTT mit TLS einrichten und das Gerät binden](VALETUDO.md). Wer ESP-Geräte mitbetreibt, nutzt beim Start die bestehende Kombination, z. B. `./b1 offline-devices --valetudo`.

Für einen vom Internet getrennten B1 die zum selben Commit gehörenden Images wie in der [Installationsanleitung](VALETUDO.md#vorbereitung-und-start) auf einem anderen Rechner bauen und lokal übertragen. Nur die Vorbereitung benötigt Quellen und Pakete. Zur Laufzeit arbeiten Broker, Webdienst, Auswertung und Dateierstellung auf B1. Es gibt keinen zusätzlichen Port und keine externe Karten-, KI- oder Export-API. Sweet Home 3D wird nur zum Öffnen der Datei benötigt.

## Erste Messreihe

1. **Projekte → Geräte → Grundriss bearbeiten** öffnen. Für jedes interessierende Valetudo-Segment einen rechteckigen Raum mit geschätzten Anfangsmaßen und ungefähr richtiger Lage anlegen. Überschneidungen vermeiden.
2. Unter **Valetudo** den Roboter wählen. Alle zu vermessenden Räume zunächst eindeutig mit ihrem jeweiligen Segment auf der aktuellen Etagenkarte verbinden.
3. **Wohnung vermessen und als Sweet Home 3D exportieren → Mit Grundriss vergleichen** öffnen. Ohne gespeicherte Messfahrt erhältst du eine unverbindliche Live-Vorschau. Prüfe Raumzuordnung und Ausrichtung.
4. **Messreihe beginnen** mit deinem lokalen Anmeldecode bestätigen. Dann mindestens zwei vollständige Reinigungen separat starten, möglichst mit geöffneten Türen, freigeräumten Wandabschnitten und unveränderter Station. Alternativ kannst du jede abgeschlossene Fahrt mit **Letzte Fahrt erfassen** einzeln speichern.
5. Nach der Rückkehr zur Station eine frische Kartenmeldung abwarten. **Mit Grundriss vergleichen** erneut wählen. Für die Lageanpassung sollten Basisraum und Nachbarräume in denselben Fahrten erfasst sein.
6. Bei Bedarf Ausrichtung und Referenzstrecken eintragen. Nach jeder Änderung neu vergleichen. Die Nummern in der Zeichnung entsprechen den Raumkarten. Der gestrichelte Umriss zeigt den bisherigen Plan. Türkis steht für unveränderte Maße, Gelb für Änderungen, Koralle für Prüfbedarf. Gründe und Werte stehen auch im Text.
7. Gewünschte Räume einzeln markieren, **Auswahl prüfen und übernehmen** wählen und die Liste mit alten und neuen Maßen und Positionen kontrollieren. Erst der Anmeldecode schreibt die Auswahl in einer Transaktion. Bei Konflikten bleibt der Plan unverändert.

### Was als Fahrt zählt

Der Roboter muss eine Valetudo-Karte der Version 2 mit Rastergröße, Segmenten, Position und auswertbaren Wandkanten liefern. Eine Fahrt zählt für einen Raum nur, wenn während der Reinigung eine frische Kartenmeldung die Roboterposition in diesem Segment zeigt. Nach dem Andocken ist eine weitere Karte erforderlich. Aktualisierungen derselben Fahrt, gespeicherte MQTT-Meldungen beim Verbindungsaufbau und Fahrten ohne passende Positionsdaten ergeben keine weiteren Stimmen.

Wenn eine Fahrt fehlt, zuerst die Live-Position, Segmentnamen, Aktualität von Status und Karte und den Verlauf im Gerätebereich prüfen. Bei unvollständiger Telemetrie kann die Zählung ausbleiben. Nach einem Etagen- oder Kartenwechsel die Zuordnungen prüfen. Einige Modelle liefern keine eindeutige Kartenkennung. Zwei gleich aufgebaute Karten lassen sich dann unter Umständen nicht unterscheiden. Vor einem Etagenwechsel die Messreihe pausieren und den bisherigen Stand exportieren.

## Maße richtig lesen

- **Breite und Tiefe** werden getrennt beurteilt. Die Auswertung ermittelt die Hauptrichtung der Wände, richtet die Karte daran aus und sucht lange Wandlinien am äußeren Segmentrand. Nur in mindestens zwei der letzten drei Raumbeobachtungen übereinstimmende Maße einschließlich der neuesten können übernommen werden. Ein schwach belegtes Maß bleibt im Plan unverändert.
- **Qualität** wird anhand der Wandabdeckung und des mit Segmentzellen gefüllten Anteils am Rechteck beurteilt. Als Mindestwerte gelten 25 % pro gegenüberliegender Wand und 68 % Flächenfüllung. Die Übereinstimmungstoleranz ist der größere Wert aus 10 cm und zwei Rasterzellen. Diese Filter begrenzen den Einfluss temporärer Hindernisse. Ein dauerhaft verdeckter Wandabschnitt kann trotzdem falsch erfasst sein.
- **Kalibrierung** ist optional. Nach mindestens zwei Fahrten zwei oder drei unterschiedliche bestätigte Strecken von Wand zu Wand in ganzen Zentimetern eingeben. Geeignet sind z. B. Breite und Tiefe im Wohnzimmer und die Flurbreite. JARVIS bildet den Median der Verhältnisse von Handmaß zu Kartenmaß. Faktoren außerhalb 0,85 bis 1,15 oder mit mehr als vier Prozentpunkten Abstand werden abgelehnt. Die Restabweichung zeigt pro Strecke das kalibrierte Kartenmaß abzüglich Handmaß.
- **Lage** bleibt standardmäßig erhalten. Mit Lageanpassung bleibt die linke obere Ecke des Basisraums fest. Bei mehrdeutiger Orientierung die Drehung ausdrücklich wählen. Kann eine Vierteldrehung Breite und Tiefe vertauschen, sperrt JARVIS die betroffenen Vorschläge bis zur Klärung. JARVIS prüft die relativen Abstände in mindestens zwei gemeinsamen Fahrten. Die Übernahme mehrerer angrenzender Räume kann gemeinsam möglich sein, auch wenn eine Einzeländerung den alten Nachbarraum schneiden würde.
- **Flächen** unterscheiden sich konzeptionell. Die Vorschlagsfläche ist Breite mal Tiefe. Die kartierte Fläche besteht aus den Segmentzellen und kann z. B. durch Einbaumöbel kleiner sein. Die Ansicht zeigt die beobachteten Maße und Flächen im Verlauf mit Zeitstempel.
- **Änderungen** erscheinen ab vier Beobachtungen eines Raums. Der Vergleich stabiler früher und aktueller Werte markiert Maßänderungen ab mindestens 15 cm und drei Rasterzellen sowie Änderungen der kartierten Fläche ab mindestens 0,5 m² und 10 %. Beides sind Prüfhinweise. Die Ursache kann auch eine geänderte Segmentierung sein.
- **Durchgänge** sind wiederholt beobachtete Wandlücken von etwa 55 bis 135 cm. Ihre Seite hängt von der gewählten Drehung ab. Erst vor Ort prüfen und bei Bedarf als Tür im B1-Plan anlegen.

Ein Raster von 5 cm beschreibt die Auflösung. Es garantiert keine Messgenauigkeit. Wiederholte Fahrten können dieselbe intern fortgeschriebene Karte liefern. Vor Möbelkauf oder Zuschnitt immer nachmessen. L-förmige Räume, schräge Einzelwände, Glas, Spiegel und bodentiefe Möbel können die Schätzung verfälschen. B1 führt weiterhin Rechtecke. Höhe, Wandstärke, Fenster und die Art von Möbeln lassen sich aus diesen Daten nicht verlässlich ermitteln.

## Freigaben, Rücknahme und Datenschutz

| Stufe | Verhalten |
|---|---|
| 0 | Kein Zugriff auf Vermessung und Export |
| 1 | Vorschau und Vergleich für bereits zugeordnete Räume |
| 2 bis 4 | Zusätzlich Erfassung, Pause, Löschen, Übernahme, Rücknahme und Export jeweils nach Vorschau und Anmeldecode |

Die niedrigste Grenze aus den [Valetudo-Freigaben](VALETUDO.md) gilt. Der aktive Privatmodus, ein Notstopp und der Fernbetrieb sperren die Funktion. Eine Freigabe zur Sammlung endet spätestens nach 30 Tagen, beim Neustart, Verbindungsverlust oder einem Widerruf. **Pausieren** beendet nur die Sammlung. Zum Anhalten des Saugers **Stopp** verwenden.

- B1 speichert pro Projekt und Roboter die letzten zwölf Auswertungen im lokalen Projektspeicher. Enthalten sind abgeleitete Raumwerte, Winkel, Wandabdeckung, mögliche Durchgänge, Zeit und eine zufällige Fahrtkennung. Rohkarte und Fahrwege werden für die Vermessung nicht archiviert. Freigabedauer und Speicherdauer sind getrennt. Die Werte bleiben nach der Pause erhalten.
- Jede Bestätigung ist einmalig und 60 Sekunden gültig. B1 berechnet die Vorschläge selbst und prüft Raumzuordnung, Datenstand, Freigaben, Kollisionen sowie Möbel- und Gerätepositionen. Laufende B1-Saugeraufträge, Hausroutinen und betroffene Gerätearbeiten können die Übernahme blockieren.
- Bei Übernahme oder Rücknahme pausieren die Geräte der geänderten Räume. Die Anwesenheitswerte dieser Räume werden verworfen. Saugerregeln und laufende Messfreigaben im Projekt enden. Für den messenden Roboter bleibt die Segmentzuordnung bestehen. Bei weiteren Robotern die betroffenen Räume neu zuordnen. Möbel und Geräte behalten ihre relativen Koordinaten.
- **Letzte Übernahme rückgängig machen** stellt die vorherigen Raumrechtecke wieder her, sofern der Grundriss seitdem unverändert ist. Frühere Gerätefreigaben bleiben aus. **Verlauf löschen** entfernt Messwerte, gespeicherte Kalibrierung und Rücknahmestand dieses Roboters. Bestätigte Raummaße bleiben erhalten. Beim Löschen der Bindung oder des Projekts wird der Messverlauf ebenfalls entfernt.

## Sweet Home 3D

Im Abschnitt **Sweet Home 3D · .sh3d** Höhe und Stärke der Wände prüfen und **Grundriss herunterladen** bestätigen. `B1-Grundriss.sh3d` enthält den gesamten bestätigten B1-Plan, auch Räume ohne Roboterzuordnung. Eine offene Vorschau geht nicht in die Datei ein. Das Ergebnis lässt sich als eigenes Projekt öffnen. Eine vorhandene Sweet-Home-3D-Datei bleibt unangetastet.

- Übertragen werden benannte Räume, Wandstücke, Maßlinien für Breite und Tiefe sowie beschriftete 2D-Umrisse der eingetragenen Objekte. Deckungsgleiche Wände werden nur einmal ausgegeben. Bündig anliegende, entlang der Wand ausgerichtete B1-Türobjekte erzeugen einen Ausschnitt. Bei bloß vermuteten Durchgängen bleibt die Wand geschlossen.
- Die Wandachsen liegen auf den Raumkonturen. Die Vorgaben 250 cm Höhe und 10 cm Stärke lassen sich ändern. Die lichte Weite zwischen den dargestellten Wandflächen kann dadurch kleiner als das B1-Maß sein. Für den Ausbau die Wandachsen in Sweet Home 3D anhand echter Wandstärken nachbearbeiten.
- Die Datei enthält ein eigenständiges `Home.xml` mit Zentimeterkoordinaten, ohne externe Ressourcen, Zugangsdaten, Live-Karte oder Fahrverlauf. Der Download enthält private Wohnungsdaten und ist unverschlüsselt. Geschützt ablegen.

## Reproduzierbare Prüfungen

`./b1 test` prüft unter anderem synthetische Karten, Kalibrierung, Verlauf, Freigaben, Rücknahme und den XML-Aufbau. `./b1 browser-test` erfasst im lokalen Testsystem zwei simulierte Fahrten, setzt Referenzmaße, bestätigt die Übernahme und prüft den Download. `./b1 valetudo-test` prüft mit TLS-Mosquitto und simulierten Geräten auch die Reihenfolge der Karten- und Statusmeldungen.
