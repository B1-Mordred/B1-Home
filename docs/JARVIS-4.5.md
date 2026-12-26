# JARVIS 4.5 · Situationsbewusstsein auf B1

JARVIS beantwortet Fragen zu freigegebenen Räumen, verknüpft Beobachtungen und kann eine persönliche Erinnerung in einen anderen Raum mitnehmen. Alle Entscheidungen und Modelle laufen in den Docker-Containern auf B1. **Nach dem Update sind alle neuen Funktionen gesperrt.** Bestehende Kameraansichten, Sprachprofile und Stationen erhalten keine weiteren Rechte.

## Update und Betrieb ohne Internet

Vor dem Update die lokale Konfiguration und den getrennt aufbewahrten Tresorschlüssel sichern. Bestehende Sprach- und Kamerafreigaben zuerst unter **Stimmen → Sofort sperren** beenden. Einen laufenden ALSA-Listener mit `./b1 listener-off` anhalten. Im bestehenden Checkout mit lokalem KI-Profil ausführen.

```sh
git status --short
git pull --ff-only
./b1 configure
./b1 test
./b1 backup
./b1 cameras-install
./b1 browser-test
```

Der einmalige Bau aktualisiert die Images für Weboberfläche, Sprache und Kameras. Er prüft die Modellgewichte und führt YuNet und SFace mit synthetischen Testdaten auf der CPU aus. Bei einer Erstinstallation zuerst [B1 einrichten](../README.md). Für ein System ohne Internet auf einem vorbereiteten Linux-amd64-Rechner aus demselben Commit bauen und zusätzlich zum [Offline-Bestand](BETRIEB.md#offline-import) die drei Images übertragen.

```sh
docker image save -o b1-45.tar b1-home-web:3 b1-home-voice:1 b1-home-cameras:4
```

Auf B1 mit `docker image load -i b1-45.tar` einlesen. Schlüssel, Kamera-Zugangsdaten und biometrische Referenzen bleiben auf B1. Nach der Einrichtung startet `./b1 offline-cameras` mit den genehmigten Zielen im LAN und ohne externe Adapter. Ohne Kameras bleibt B1 über `./b1 offline` nutzbar. Es werden keine Modelle beim Start nachgeladen. Für die neuen Kamerafunktionen ist weder ein weiterer KI-Rechner noch ein Cloudkonto nötig.

## Gezielt freigeben

1. Unter **Arbeit → Autonomie** nur die benötigten Grenzen setzen. Für die lokale Objekterkennung müssen Arbeitsbereich und **Sehen** aktiv sein. Die 4.5-Funktionen brauchen keine zusätzliche Freigabe der Browser-Webcam.
2. Vor Änderungen `./b1 cameras-off` ausführen. In `.local/cameras.json` bei jedem gewünschten Gerät die Liste `allow` gemäß [Kameraeinrichtung](PHASE-14.md#erste-einrichtung-auf-b1) ergänzen. Die Räume innerhalb eines Projekts eindeutig benennen. Anschließend `./b1 cameras-on` ausführen und die angezeigten Ziele kontrollieren. Diese Einwilligung in die möglichen Gerätefunktionen öffnet keine Liveansicht.
3. [B1](http://127.0.0.1:8787) neu laden und anmelden. **Arbeit → Räume** öffnen, den lokalen Anmeldecode eingeben, Kamera und maximale Stufe auswählen. **Livebild**, **Objekte erkennen** und die tatsächlich benötigten Zusatzfunktionen wählen. **Verbindung prüfen und starten** zeigt vor dem Öffnen die Auswahl.
4. Zum Verbinden von Räumen mehrere Kameras in derselben Ansicht öffnen. Bei einem Wechsel des Bereichs, Schließen des Tabs oder nach spätestens 15 Minuten enden die interaktiven Verbindungen. Bis zu vier Kameras sind gleichzeitig möglich.

Für **Ungewöhnliche Ereignisse melden** zuerst **Livebild**, **Objekte erkennen** und **Anwesenheit** wählen. Trage ganze Zahlen ein. Für Beginn und Ende der Ruhezeit sind jeweils 0 bis 23 Uhr möglich, für **Maximale Personenzahl** 1 bis 10 und für **Aufenthalt ab Minuten** 1 bis 60. Bei einem fehlenden oder ungültigen Wert führt **Verbindung prüfen und starten** zum ersten betroffenen Feld. Kontrolliere anschließend die Vorschau. Erst die Bestätigung fordert eine Verbindung an.

Beim erneuten Öffnen von **Räume** und beim Wechsel der Kamera oder des Projekts gelten wieder die Vorgaben von 22 bis 7 Uhr, höchstens zwei Personen und zehn Minuten. Gleiche Anfangs- und Endstunden schalten die Ruhezeit aus.

Eine minimale Liste für Anwesenheit und die Gegenstandssuche ohne Mikrofon ist

```json
["video", "detect", "presence", "locate"]
```

Für den freiwilligen Gesamtausbau mit Ton, Übergabe, Raumsignalen und zusätzlicher Gesichtsprüfung kann ein Gerät diese Rechte anbieten. Jede einzelne Verbindung bleibt auf die dort gewählte Teilmenge beschränkt.

```json
["video", "detect", "presence", "locate", "link", "events", "listen", "wake", "identify", "talk", "answer", "face", "chime"]
```

| Mindeststufe | Kamerarecht | Wirkung |
| --- | --- | --- |
| 0 | Kein Zugriff | Kein Stream und keine Auswertung. Das Inventar ist sichtbar. |
| 1 | `video` | Interaktives Livebild nach Freigabe. |
| 2 | `detect` mit `presence` oder `locate` | Anwesenheit oder letzte Sichtungen in der geöffneten Verbindung. **Kameras und Räume** und **Sehen** müssen die Stufe erlauben. |
| 3 | `link` | Mögliche Raumwechsel und persönliche Übergabe. Erfordert `presence` und freigegebene Regeln. |
| 3 | `events` | Ungewöhnliche Beobachtungen unter **Räume** und ein neutraler Hinweis auf B1. Erfordert `presence` und Regeln. |
| 3 | `face` | Zusätzlicher Gesichtsvergleich für ausgewählte Stimmprofile. Erfordert `presence`, `listen`, `wake`, `identify`, Sprachbefehle und die persönliche Einwilligung. |
| 4 | `chime` | Neutraler gesprochener Hinweis bei freigegebenen Ereignissen, Anwesenheit und Rückkanal außerhalb der Ruhezeit. Erfordert `events` und `talk`. |
| 4 | Separate Stationsfreigabe | Befristete Bildauswertung an ausgewählten Sprachstationen ohne geöffneten Browser. Kein automatischer Wiederanlauf der Bildauswertung. |

Globale Höchststufe, Projekt, Werkzeuge, Gerätefreigabe und Verbindungsstufe müssen zusammenpassen. Für die Sprache gelten zusätzlich die [Rollen und Grenzen](JARVIS-4.1.md#rollen-und-befehle) des erkannten Profils. Auch Stufe 4 hebt keine Sperren auf. Eine Beobachtung kann weder PTZ noch Licht, Türen, externe Nachrichten oder andere Aktionen auslösen. Die gesonderten Funktionen zur Nachführung aus 4.0 bleiben eigenständig.

## Was die Raumübersicht zeigt

- **Anwesenheit** setzt mindestens drei aufeinanderfolgende Treffer desselben lokalen Objekttracks mit einem Modellwert ab 0,65 für die aktuelle Sichtung und zwei stabile Zählungen voraus. Ein leerer Raum wird erst nach mindestens drei Beobachtungen über zwei Sekunden gemeldet. Bei unsicherer Erkennung oder mehr als fünf Sekunden ohne frische Auswertung wird der Zustand unbekannt. Modellwerte sind keine kalibrierten Wahrscheinlichkeiten.
- **Möglicher Raumwechsel** verknüpft den Weggang einer einzelnen Person und die anschließende Ankunft einer einzelnen Person in einem anderen, zuvor leeren Raum innerhalb von 45 Sekunden. Nur ein eindeutiger Ausgang bei aktuellen Daten aus beiden Räumen kommt infrage. Das bleibt eine Vermutung. Es gibt keine Identifizierung anhand des Wegs. Der Hinweis ist nur so lange sichtbar, wie beide Verbindungen freigegeben sind. Die Sprachauskunft setzt zusätzlich die Profilrechte für beide Kameras voraus.
- **Gegenstand finden** zeigt je Kamera und unterstützter Klasse die letzte bestätigte Sichtung mit Alter, Position im Bild und Modellwert. Bei mehreren ähnlichen Gegenständen ist die Zuordnung mehrdeutig. Die [Objektliste](../app/cameras/detect.py) stammt aus dem vorhandenen YOLOX-Modell. Gesichter und Personen erscheinen nicht in der Gegenstandsliste.
- **Ungewöhnliche Ereignisse** sind nachvollziehbare Regeln. Vorgaben sind Anwesenheit von 22 bis 7 Uhr, mehr als zwei Personen oder ein belegter Raum ab zehn Minuten. Die Uhrzeit richtet sich nach Europe/Berlin. Gleiche Anfangs- und Endstunde schalten die Ruhezeit aus. Die Werte sind für die interaktive Verbindung einstellbar. Bei aktiver Gegenstandssuche und einem gewählten Sachziel meldet B1 zusätzlich, wenn es nach einer Sichtung mindestens 15 Sekunden aus dem Bild bleibt.
- **Benachrichtigungen** werden bei einer neu erfüllten Bedingung ausgelöst. Pro Kamera gibt es höchstens einen Eintrag in zwei Minuten. Die verschlüsselte Projektablage enthält dafür nur einen allgemeinen Hinweis. Details verbleiben in der Raumübersicht. Während der Ruhezeit, bei laufender Sprachverarbeitung oder ohne erkannte Anwesenheit bleibt die automatische Durchsage aus. Die ältere Meldung zu einem einzelnen Ziel und die neuen Ereignisregeln sind getrennte Auswahlmöglichkeiten.

Im Arbeitsspeicher bleiben höchstens 32 Ereignisse je Kamera und eine Sichtung je Objektklasse für höchstens 15 Minuten. Beim Ende der Verbindung werden diese Daten verworfen. Ein Verbindungsabbruch kann daher die Übersicht zurücksetzen. Kein Ereignis ist ein Nachweis für Einbruch, Diebstahl oder einen Notfall.

## Raumbezogene Gespräche

Unter **Stimmen → Bearbeiten** für das gewünschte Profil **Raumauskünfte** ab Stufe 3 aktivieren. Für jede Kamera ist eine aktive Freigabe der benötigten Bilddaten erforderlich. Unter **Arbeit → Räume** auch die zugehörigen Bildrechte setzen. Für gesprochene Antworten aus einer Kamera die [Sprechererkennung und den Rückkanal](JARVIS-4.2.md) einrichten. Die Fragen gehen an die lokale Befehlsauswertung. Die Antworten gelangen weder in den Modellverlauf noch in eine automatische Werkzeugausführung.

| Beispiel nach „Hey Jarvis“ | Voraussetzung und Ergebnis |
| --- | --- |
| „Welche Räume sind belegt?“ | Nennt Räume mit bestätigter Anwesenheit. |
| „Gibt es Raumhinweise?“ | Nennt bis zu zwei aktuelle Auffälligkeiten oder mögliche Wechsel. |
| „Wo ist meine Fernbedienung?“ | Meldet die letzte passende Sichtung. |
| „Merke dir den Schlüssel auf dem Regal.“ | Persönliche Ortsnotiz bei aktiver Gegenstandssuche, Gesprächsrecht und einzeln erkannter Person vor der Kamera. „Wo ist mein Schlüssel?“ kennzeichnet die Antwort ausdrücklich als eigene Notiz. Die Notiz verfällt spätestens nach 15 Minuten oder beim Trennen der Quelle. |
| „Erinnere mich im Arbeitszimmer an den Einkauf.“ | Merkt einen kurzen Text für dieselbe Stimme vor. Eine frische Aktivierung ist erforderlich. |
| „Erst im Arbeitszimmer.“ | Verschiebt einen angebotenen Auftragsauszug oder die letzte freie Dialogantwort. |
| „Was wolltest du mir sagen?“ | Ruft die vorgemerkte Erinnerung einmalig im Zielraum ab. |

### Beispiel vom Wohnzimmer ins Arbeitszimmer

1. Beide Räume desselben Projekts mit **Anwesenheit**, **Raumwechsel verknüpfen** und Stimmprüfung öffnen. Im Profil je Kamera **Raumauskünfte**, **Gespräch und Rückfragen**, **Projektwissen** und **Auftragsergebnisse vorlesen** aktivieren. Für den Morgenüberblick im Wohnzimmer zusätzlich **Kalender** erlauben. Die Werkzeuge **Kalender**, **Aufträge** und **Dateien** müssen die jeweiligen Zugriffe ab Stufe 3 erlauben.
2. „Hey Jarvis, guten Morgen.“ B1 nennt den nächsten lokalen Termin. Wenn ein in den letzten 24 Stunden angelegter Auftrag abgeschlossen ist, bietet B1 einen kurzen Auszug an.
3. „Erst im Arbeitszimmer.“ B1 merkt sich die Auftragsreferenz bis zu drei Minuten im Arbeitsspeicher. Es wird kein Ergebnis in einen anderen Raum übertragen.
4. Im Arbeitszimmer erneut „Hey Jarvis“ sagen und z. B. „Bist du da?“ fragen. Nach erfolgreicher Prüfung und außerhalb der Ruhezeit erinnert B1 diskret an die Vormerkung. Erst „Lies die Zusammenfassung vor“ liest bis zu 280 Zeichen aus dem weiterhin verfügbaren Auftrag vor. Bei mehreren erkannten Personen, unklarer Zuordnung oder fehlenden Rechten bleibt der Inhalt gesperrt.

Es gibt je Profil und Projekt eine Vormerkung. Eine neue Vormerkung ersetzt die alte. **Gespräch beenden** verwirft den persönlichen Kontext und die Ortsnotizen. Die Übergabe endet beim Schließen einer beteiligten Verbindung oder bei Widerruf. Personen außerhalb des Bildes können Ausgaben mithören. Nutze dafür nur geeignete Räume und Projekte.

## Optional Gesicht und Stimme gemeinsam prüfen

1. Einwilligung der betroffenen Person einholen. Ein vorhandenes Stimmprofil unter **Stimmen** bearbeiten. **Gesicht zusätzlich prüfen** ausschließlich bei den vorgesehenen Kameras einschalten. Speichern und mit Code erneut für die Anmeldung aktivieren. Bis zur Einrichtung sind die Profilbefehle an diesen Kameras gesperrt.
2. In **Arbeit → Räume** eine interaktive Kamera mit `face` und den zugehörigen Rechten öffnen. Unter **Gesicht und Stimme gemeinsam prüfen** das Profil und die Kamera auswählen, Einwilligung bestätigen, Code eingeben und **Einrichtung starten** wählen.
3. Die Person steht allein und gut beleuchtet vor der Kamera. Für jede der drei Proben „Hey Jarvis“ sagen, kurz warten und die fünf angezeigten Wörter sprechen. Die Haltung leicht ändern. Die Einrichtung verfällt nach drei Minuten. Bei einer abgelehnten Probe Abstand, Licht und Bildschärfe prüfen.
4. Für spätere Befehle muss die Kamera den Gesichtsabgleich ausdrücklich erlauben. Fehlt diese Freigabe oder die Referenz, bleibt das betreffende Profil dort gesperrt. **Referenz löschen** erfordert den Code und beendet laufende Freigaben. Das Entfernen des letzten Gesichtshäkchens oder des Profils löscht ebenfalls die Referenz.

Erst die erfolgreiche Stimmprüfung löst einen einzelnen Vergleich mit dem zugeordneten Profil aus. Eine Kamera sucht keine Namen in einer Gesichtsdatenbank. YuNet und SFace laufen im netzlosen Kameracontainer. Es werden ein frisches, ausreichend scharfes Einzelgesicht und genau eine stabil erkannte Person benötigt. Die drei Referenzvektoren liegen in der mit SQLCipher verschlüsselten Stimmablage. Bilder und Ton werden nicht archiviert. Der Browser erhält keine Vergleichsvektoren. Bei fehlender Übereinstimmung gibt es keinen Rückfall auf reine Stimmprüfung am geschützten Eingang.

Die Kombination ist kein Nachweis der Lebendigkeit. Fotos, abgespielte Stimmen, ähnliche Personen, schwaches Licht und schlechte Kamerawinkel können das Ergebnis verfälschen. Sensible Aktionen erfordern weiterhin die vorgesehene Bestätigung am B1. Eine abweichende Berechtigung an einem anderen Mikrofon bleibt eigenständig.

## Auswertung ohne offenen Browser

Unter **Stimmen → Sprachstationen im Dauerbetrieb** bei der betreffenden Kamera Stufe 4 auswählen. Auch **Sehen**, **Kameras und Räume**, **Regeln**, **Sprachbefehle** und das Projekt müssen 4 erlauben. **Bildauswertung** öffnen, die Funktionen einzeln auswählen, die zusätzliche Zustimmung erteilen und mit Code starten. Änderungen an der Auswahl setzen die Zustimmung zurück.

Die Bildauswertung läuft höchstens 60 Minuten mit erneut geprüften Kamera-Verbindungen von höchstens 15 Minuten. Der Kameradienst überträgt für die Auswertung nur die Erkennungsdaten und gegebenenfalls den angeforderten Gesichtsvektor an den lokalen Koordinator. Die Station sendet kein Livebild zum Browser. Nach Fristablauf oder Neustart bleibt höchstens die separat genehmigte Audioverbindung aktiv. Die zusätzliche Bildfreigabe wird nie gespeichert. Eine automatische Erneuerung der Stunde ist ausgeschlossen.

**Privatsphäre · alle Kameras stoppen** und **Stimmen → Sofort sperren** widerrufen laufende Stationen einschließlich Wiederanlauf. Abmeldung der steuernden Sitzung, Projektwechsel, Privatschaltung, Projektstopp und Änderungen der zugehörigen Rechte beenden betroffene Freigaben. Mit `./b1 cameras-off` schaltest du die Kameradienste am B1 ab. Kamerainterne Aufzeichnung und Herstellerzugriffe sind separat zu prüfen.

## Abnahme auf B1

- `./b1 test`, `./b1 browser-test`, `./b1 cameras-test` und nach dem Offline-Start `./b1 smoke` ausführen. Für die Softwaretests werden synthetische Daten und simulierte Geräte verwendet.
- Je Raum mit und ohne Person prüfen. Kamera trennen und prüfen, dass ein Verbindungsabbruch keine Abwesenheit meldet. Bei zwei möglichen Ausgangsräumen darf kein eindeutiger Wechsel behauptet werden.
- Ein Testobjekt sichtbar platzieren und entfernen. Ruhezeit, Überbelegung und Wiederholungsschutz mit ungefährlichen Testdaten prüfen. Eine Übergabe mit einer fremden Stimme und bei fehlender Zielberechtigung muss gesperrt bleiben.
- Mit einer, zwei und vier Kameras jeweils mindestens fünf Minuten testen. Gleichzeitig eine lokale Sprachfrage und einen KI-Auftrag starten. Unter **Räume** Auswertungen pro Sekunde und das 95. Perzentil der Erkennungsdauer der letzten höchstens 40 Messungen ablesen. Antwortzeit und Unterbrechungen zusätzlich beobachten. Die Anzeige misst die Objekterkennung einschließlich Wartezeit im Kameradienst. Sie misst keine vollständige Ende-zu-Ende-Latenz.
- Den Privatsperrschalter während laufender Erkennung prüfen. Nach einem Neustart kontrollieren, dass keine Bildauswertung fortgesetzt wird.

Die Modellversionen, Quellen und Prüfsummen stehen im [Dockerfile](../deploy/Dockerfile). Die mitgelieferten Lizenzen für [YuNet](../deploy/licenses/LICENSE.yunet) und [SFace](../deploy/licenses/LICENSE.sface) liegen auch im Kameracontainer.
