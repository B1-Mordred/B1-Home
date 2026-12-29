# Standort und lokale Auskünfte

Unter **Arbeit → Standort** legst du pro Projekt einen Hauptstandort und bis zu acht eigene Terminalstandorte an. Bei der Installation ist kein Ort eingetragen. Ohne gespeichertes Profil startet kein Standortabruf. Für [allgemeine öffentliche Recherchen](FREIGABEN.md) ist kein Standort nötig.

## Einrichten

Bei wirksamer Projektstufe 4 und Standortstufe 0 oder 1 öffnet **Standort lokal einrichten** das Formular nach Eingabe des Anmeldecodes. Gib den Code zum Speichern erneut ein. Dieser Zugang erlaubt nur lokale Profile. JARVIS zeigt vor der Codeprüfung keine Standortdaten an. Die Einrichtung erlaubt weder Wetter- noch Routenabrufe und gibt den Ort nicht für den Chat frei.

1. Aktualisiere Web und bei aktiviertem Webzugriff auch den Recherchedienst aus demselben Checkout nach der [Updateanleitung](JARVIS-10.0.md#aktualisierung). Lade den Browser neu. Der lokale Betrieb einschließlich der Sonnenberechnung funktioniert ohne Internet.
2. Wähle dein Projekt. Prüfe unter **Arbeit → Autonomie** die gewünschten Stufen. Die Vorschau zeigt, ob du Standortabrufe neu bestätigen musst.
3. Trage unter **Standort** Ort, zweistelliges Länderkürzel und Zeitzone ein. Für Deutschland ist `Europe/Berlin` voreingestellt. Straße und PLZ sind optional. Die PLZ hilft lokal bei gleichnamigen Orten. Für ein anderes Land gib die dort gültige Zeitzone an.
4. Für den genauen Standort trägst du Breite und Länge in Dezimalgrad ein. Alternativ übernimmt der Browser auf Knopfdruck seine aktuelle Position einmalig. Prüfe Genauigkeit und Ort, besonders bei der Einrichtung eines anderen Geräts. Der Browser kann hierfür eigene Standortdienste verwenden. Es gibt keine laufende Ortung. Die Straßenadresse wird nicht extern in Koordinaten umgewandelt.
5. Prüfe die Vorauswahl. JARVIS wählt für neue Profile den höchsten erlaubten Abrufmodus. Du kannst jederzeit auf **Auf Abruf** oder **Nur lokal** wechseln. Wetter, Luftqualität mit Pollen und Lokalnachrichten sind für den Onlinebetrieb vorausgewählt. Ein deutscher Kreisschlüssel aktiviert zusätzlich die BBK-Warnungen. Du kannst jeden Dienst einzeln abwählen. Die Sonnenzeiten berechnet B1 selbst, sobald Koordinaten oder eine eindeutige Ortsmitte vorliegen.
6. Über **Standort speichern** siehst du die Empfänger und den Umfang der Übertragung. Trage deinen lokalen Anmeldecode ein und speichere. Damit dürfen die eingeschalteten Funktionen die nötigen Angaben verwenden. Weitere Freigabedialoge entfallen. Beim bloßen Ausfüllen des Formulars startet kein Anbieterabruf.
7. Im Automatikmodus beginnt der Abruf nach dem Speichern. Der Dienst aktualisiert fällige Quellen auch bei geschlossenem Browser. Die geöffnete Ansicht zeigt je Quelle den Stand in Ortszeit, Fehler und den nächsten geplanten Versuch. Unter **Standort bearbeiten** kannst du mit dem Code die privaten Felder einsehen und ändern.

### Freigaben

| Funktion | Erforderlich |
|---|---|
| Profil lokal einrichten, Sonnenzeiten und Ort im lokalen Textchat | Projekt und Standort ab 2. Zum Speichern, Bearbeiten und Löschen zusätzlich der lokale Anmeldecode. |
| Manuell öffentliche Quellen aktualisieren | Projekt, Standort und Webbeobachtung ab 2 sowie aktiver Recherchedienst. Die eigenen GPS-Koordinaten für Wetter und Luft erfordern weiterhin Stufe 3. Auf Stufe 2 wird die Ortsmitte verwendet. |
| Automatisch öffentliche Quellen aktualisieren | Projekt, Standort, Webbeobachtung und Regeln auf 4 sowie aktive Automatisierung und aktiver Recherchedienst |
| Sonnenuntergang als rein lokaler Hinweis | Eigene Koordinaten, Automatikmodus, alle öffentlichen Quellen abgewählt, Projekt, Standort und Regeln auf 4 sowie aktive Automatisierung |
| Verifizierte Stimme | Persönliches Leserecht **Standort**, Projekt, Stimmprofil, Standort und Sprecher ab 3. Für externe Auskünfte zusätzlich das persönliche Recht **Websuche** und Webbeobachtung ab 3. |
| Sprachterminal | Zusätzlich Terminalfreigabe ab 3 und gültige Kopplung. In gemeinsam genutzten Räumen bleibt die persönliche Standortauskunft gesperrt. |

Bei älteren Projekten ohne eigene Standortgrenze übernimmt JARVIS für die Onlinefunktionen die vorhandene Projekt- und Recherchegrenze. Eine ausdrücklich gesetzte Standortgrenze bleibt erhalten. Sind Onlinezugriff oder Automatik gesperrt, zeigt die Einrichtung den Grund. Ein lokal gespeichertes Profil bleibt auch bei später verfügbarem Internet lokal. Frühere Einstellungen und abgewählte Dienste bleiben bei einem Update erhalten.

Das Recht **Standort** wird bestehenden Stimmprofilen nicht automatisch hinzugefügt. Die Freigabe gehört zur Person und gilt unabhängig vom verwendeten Mikrofon. Die Stimmabfrage liest den gespeicherten Stand. Sie löst keine zusätzliche Standortübermittlung aus. Für ein bestimmtes Raumterminal trägst du den bei der Kopplung verwendeten Namen unter **Neues Terminal** ein. Ohne eigenes Profil verweist das Terminal auf den Hauptstandort. Ein normales Browserfenster verwendet den Hauptstandort.

## Daten und Aktualisierung

| Auskunft | Daten an den Anbieter | Intervall im Automatikmodus |
|---|---|---|
| Öffentliche Ortsmitte | Ortsname und Land an [Open-Meteo / GeoNames](https://open-meteo.com/en/docs/geocoding-api), bei aktiviertem Ziel auch dessen Name und Land | 30 Tage |
| Wetter, gefühlte Temperatur, Wind, Feuchte, Niederschlag und UV-Index | Ortsmitte an [Open-Meteo](https://open-meteo.com/en/docs) | 30 Minuten |
| Europäischer Luftqualitätsindex, PM2,5 und verfügbare Pollenarten | Ortsmitte an [Open-Meteo](https://open-meteo.com/en/docs/air-quality-api), Daten von CAMS ENSEMBLE | 1 Stunde |
| Lokale Schlagzeilen der letzten drei Tage | Ort und Land an Google News RSS, deutschsprachige Ausgabe | 1 Stunde |
| Warnmeldungen in Deutschland | Fünfstelliger Kreisschlüssel an [BBK](https://warnung.bund.de/) | 10 Minuten |
| Verkehr auf einer deutschen Autobahn | Autobahnkennung wie A96 an [Autobahn GmbH](https://verkehr.autobahn.de/). B1 filtert im Umkreis von 50 km Luftlinie. | 15 Minuten |
| Abfahrten in Deutschland | Öffentliche EVA-Nummer der Haltestelle und Abfragezeit an [bahn.de](https://int.bahn.de/) | 5 Minuten |
| Umgebungssuche | Ausgewählte Kategorie und Ort an den vorhandenen Suchdienst, je nach Einrichtung Brave Search oder DuckDuckGo mit Wikipedia als Ersatz | 6 Stunden |
| Luftlinie zum Ziel im selben Land | Berechnung auf B1 zwischen den beiden ermittelten Ortsmitten | Bei jeder Anzeige |
| Fahrstrecke und geschätzte Fahrzeit mit dem Auto | Beide **öffentlichen Ortsmitten** an [OSRM](https://project-osrm.org/), © [OpenStreetMap-Mitwirkende](https://www.openstreetmap.org/copyright) | Über **Fahrzeit abrufen** oder nach gesonderter Freigabe alle 24 Stunden, ohne Live-Verkehr |
| Sonnenaufgang, Sonnenuntergang und Tageslicht | Lokale Näherung aus Koordinaten, Datum und Zeitzone. Gelände und Gebäude bleiben unberücksichtigt. | Bei jeder Anzeige |

**GPS bei Wetter und Luft.** Wenn du Koordinaten einträgst, verwendet JARVIS sie beim Speichern eines neuen Onlineprofils für die ausgewählten Wetter- und Luftdaten bei Open-Meteo. Wähle die GPS-Option ab, um dafür die öffentliche Ortsmitte zu verwenden. Die anderen Anbieter erhalten keine privaten GPS-Koordinaten. Die lokale Sonnenberechnung nutzt den eingetragenen Punkt auch bei abgewählter GPS-Option. Bei mehreren Treffern prüft B1 die PLZ und gegebenenfalls die Nähe zu den hinterlegten Koordinaten lokal. Bleibt die Zuordnung unklar, werden abhängige Auskünfte ausgesetzt. Die übrigen Quellen laufen weiter.

**Fahrzeit.** Die Route ist anfangs ausgeschaltet. Wählst du bei der Einrichtung im Automatikmodus „Luftlinie und Fahrzeit“ und trägst den Zielort ein, ist die tägliche OSRM-Abfrage voreingestellt. Du kannst die tägliche Abfrage abwählen und die Fahrzeit nur auf Abruf berechnen lassen. In beiden Fällen nutzt B1 eine vorhandene Auskunft 24 Stunden lang. Eine Änderung der Projektrechte oder das Stoppen der Abrufe widerruft auch die tägliche Abfrage. [Kartenfehler bei OpenStreetMap melden](https://www.openstreetmap.org/fixthemap).

Für die Onlinefunktionen benötigt B1 ausgehende Verbindungen über den bestehenden isolierten Recherchedienst. Die Anbieter sehen die an sie gesendeten Angaben und die öffentliche IP-Adresse. Auch Ortsname, Haltestelle und Zielort können Rückschlüsse auf den Standort erlauben. Beachte die Nutzungsbedingungen von [GeoNames](https://www.geonames.org/), [Open-Meteo](https://open-meteo.com/) und der übrigen Anbieter. Öffentliche Schnittstellen können sich ändern, fehlen oder zeitweise ausfallen.

## Auskünfte und Hinweise

[JARVIS 10.5](JARVIS-10.5.md) kombiniert die gespeicherten Stundenwerte mit persönlichen Rückfragen, Fahrzeiten, Terminen oder Raumwerten. Bestehende Wetterprofile erhalten die Stundenwerte beim ersten erfolgreichen Abruf nach dem Update.

Beispiele im automatischen Textchat oder mit freigeschalteter Stimme sind „Kennst du deinen genauen Standort?“, „Wie wird das Wetter morgen?“, „Wann geht die Sonne unter?“, „Wie ist die Luftqualität?“, „Welche Warnungen gibt es?“, „Lokale Nachrichten“, „Nächste Abfahrten“ und „Wie lange fahre ich zum Ziel?“. Bei der Frage nach seinem Standort nennt JARVIS nur den hinterlegten Ort. Adresse und Koordinaten bleiben in der geschützten Bearbeitungsansicht. Die Standortauskunft verwendet feste Antwortformate und übergibt die abgerufenen Texte weder an Sprachmodelle noch an ausführbare Werkzeuge. Für andere Orte und ausdrückliche Websuchen gelten die normalen Suchregeln.

Optional meldet JARVIS eine Tagesprognose mit mindestens 65 % Niederschlagswahrscheinlichkeit, Tiefstwerte bis 0 °C, den Sonnenuntergang innerhalb der ersten Stunde oder vorliegende Warnmeldungen. Pro Bedingung, Profil und lokalem Kalendertag gibt es höchstens einen Projekthinweis. Die Hinweise schalten keine Geräte. Amtliche Warnkanäle und den aktuellen Aushang des Verkehrsbetreibers weiterhin direkt prüfen.

## Ausfälle, Widerruf und Löschen

- B1 speichert das Profil und den letzten nutzbaren Stand pro Quelle in der verschlüsselten Projektdatenbank der regulären Installation. Beim Neustart übernimmt der Dienst die Fälligkeiten. Bei Fehlern wächst die Wartezeit von einer Minute bis höchstens zum normalen Intervall oder sechs Stunden. Bei einem Ausfall des Routendiensts wartet B1 mindestens eine Stunde. Bei voller Auslastung des lokalen Recherchedienstes werden automatische Anfragen nach einer Minute erneut versucht. Veraltete Daten bleiben in der Ansicht markiert. JARVIS gibt sie nicht als aktuelle Sprachauskunft aus.
- **Abrufe stoppen und Daten leeren** verwirft wartende Abrufe, stoppt weitere Übermittlungen, entfernt den Anbieterstand und setzt GPS-Freigabe und Hinweise zurück. Das private Profil bleibt erhalten. Bereits übermittelte Anfragen lassen sich nicht zurückholen.
- Wenn du bei gleicher Projektstufe ab 2 ausschließlich Werkzeuggrenzen erhöhst, behält jedes bisher gültige Standortprofil seine gewählten Optionen. Hauptstandort und Terminals werden einzeln geprüft. Ein bisher gesperrtes oder veraltetes Profil bleibt lokal. Beim Wechsel der Projektstufe, Rechteentzug oder Stopp entfallen externe Abrufe, präzise Nutzung, automatische Routen und Warnungen. Siehe [Projektgrenzen](JARVIS-2.md). Wähle zum Fortsetzen den gewünschten Abrufmodus und speichere das Profil erneut. **Standort löschen** entfernt das Profil mitsamt den abgerufenen Daten. Bereits erstellte allgemeine Projekthinweise und frühere Sicherungen haben ihren eigenen Lebenszyklus.

## Abnahme auf B1

Die Tests in `tests/test_location.py` und `checks/location_browser.py` laufen über `./b1 test` und `./b1 browser-test` mit künstlichen Standorten und simulierten Diensten. Für die Live-Prüfung zunächst ohne Straße und GPS einen eindeutigen Ort wählen, die Zeitstempel prüfen und nach dem ersten Intervall erneut vergleichen. Im Offlinebetrieb mit eigenen Koordinaten die Sonnenzeiten prüfen. Abschließend einen Abruf stoppen und kontrollieren, dass die Anbieterdaten auch nach einem Neustart leer bleiben.

Bei **Nur lokal** blockieren unvollständige Onlinequellen das Speichern nicht. Ein Wechsel der Abrufart im offenen Formular erhält den Entwurf. Beim lokalen Speichern entfallen unvollständige Quellen und ungültige Zusatzfelder. Vollständige Quellen bleiben als inaktive Auswahl gespeichert. Für einen Abruf musst du einen Onlinebetrieb erneut freigeben.
