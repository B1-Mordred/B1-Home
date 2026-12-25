# JARVIS 8.0 · Gespräch und Recherche auf B1

**Ab [JARVIS 8.5](JARVIS-8.5.md)** brauchen auch bisherige Browser- und USB-Mikrofone eine eigene Webfreigabe. Die Anleitung beschreibt die automatische Recherche bei Wissenslücken und die Anzeige der erkannten Stilregeln.

Alle Modelle, die Sprecherprüfung, die Auswertung und die Sprachsynthese laufen auf B1. Für aktuelle öffentliche Informationen braucht der getrennte Recherchedienst Internetzugang. Die neuen Rechte sind bei bestehenden Profilen aus. Der Betrieb mit `./b1 offline` bleibt vollständig lokal. Für JARVIS 8.0 ist kein weiteres Modell nötig.

## Bestehende Installation aktualisieren

Den lokalen Stand und eigene Änderungen zuerst prüfen. Einen aktiven ALSA-Listener vor dem Update anhalten. Die folgenden Befehle setzen eine eingerichtete B1-Installation mit Sprachmodellen voraus. Die Sicherung enthält keine Browserfreigaben. Den Tresorschlüssel getrennt aufbewahren.

```sh
cd /srv/b1-home
git status --short
./b1 backup
git switch main
git pull --ff-only origin main
./b1 speakers-install
./b1 test
```

Für Raumterminals zusätzlich `./b1 terminals-install` ausführen. Für einen Oberflächentest steht `./b1 browser-test` bereit. Der erste Imagebau kann Paketquellen benötigen. Für ein getrenntes Zielnetz die [Offline-Übertragung](JARVIS-4.1.md#auf-b1-aktualisieren) verwenden.

Danach eine zur Installation passende Startvariante wählen.

| Gewünschter Umfang | Ohne Internet | Mit öffentlicher Suche |
|---|---|---|
| B1, Browser und USB | `./b1 offline` | `./b1 web` |
| Zusätzlich LAN-Terminals | `./b1 offline-terminals` | `./b1 web-terminals` |
| Zusätzlich eingerichtete Geräte, Kameras und Terminals | `./b1 offline-devices-cameras-terminals` | `./b1 web-devices-cameras-terminals` |

Nur tatsächlich eingerichtete Zusatzdienste einschalten. Ein vorhandener optionaler Sauger wird wie bisher mit dem Zusatz `--valetudo` gestartet. Die [Anleitung für den Sprachdialog](SPRACHDIALOG.md) beschreibt die Einrichtung der Stimmen und die Browserfreigabe. Die [Raumterminal-Anleitung](JARVIS-7.5.md) beschreibt die Kopplung.

## Freigaben erteilen

In **Stimmen** das gewünschte Profil bearbeiten. Den Eingang auswählen und **Dialog & Recherche · 8.0** aufklappen. Für Änderungen ist die bestehende Besitzerfreigabe erforderlich. Anschließend die Stimmprüfung wieder aktivieren. Die folgenden Stufen sind Mindestwerte. Die niedrigste Grenze aus Rolle, Eingang, Station, Projekt, Werkzeug und globaler Obergrenze gilt. Ein Notstopp und der Privatmodus sperren die betroffenen Funktionen.

| Stufe | Umfang | Zusätzliche Voraussetzungen |
|---|---|---|
| 0 | Eingang gesperrt | Keine |
| 1 | Lokale Einzelfragen | Freigegebener Spracheingang |
| 2 | Kurze Rückfragen, auf Wunsch situativer Ausdruck | Für Verlauf **Gespräch und Rückfragen** und Gedächtnis ab 2 |
| 3 | Längerer Verlauf und Übergabe | Jeweils separat auswählen, Gesprächsrecht und Gedächtnis ab 3 |
| 3 | Ausdrückliche Websuche | **Websuche**, Recherche ab 3 und Startvariante mit Webzugang |
| 3 | Belege von lokaler KI auswählen lassen | Zusätzlich **Quellen mit lokaler KI auswählen** und Planung ab 3 |
| 3 | Lokales Analysemodell bei komplexen Fragen | **Komplexe Fragen lokal analysieren**, Planung ab 3 und betriebsbereites lokales Qualitätsmodell |
| 4 | Automatische öffentliche Websuche | Adminprofil, **Websuche** und **Automatische Websuche**. Sprache, Recherche und Regeln ab 4. Am LAN-Terminal zusätzlich dessen Stufe und die dortigen Projektgrenzen beachten. |

Am Browser lässt sich Websuche für den Haupteingang und die drei zusätzlichen USB-Plätze einzeln sperren. Die Nummern entsprechen der aktuellen Reihenfolge der ausgewählten Eingänge. Nach einem Gerätewechsel die Zuordnung prüfen. Ein Platz ist keine Hardware-Identität. Wer einem Browser grundsätzlich keinen Netzzugriff erlauben will, entzieht dem gesamten Eingang das Webrecht oder startet offline.

## 21.1 bis 21.3 · Webdialog

Nach „Suche im Internet nach Teleskopen“ sind zum Beispiel „Welche Quellen?“, „Was ist mit dem zweiten Treffer?“, „Welches Angebot ist günstiger?“, „Wie viel spare ich?“, „Und inklusive Versand?“ und „Welches würdest du persönlich nehmen?“ möglich. Für solche Rückfragen muss auch der Gesprächskontext erlaubt sein. Die Zusatzfragen nutzen die bereits abgerufenen Belege. Einfache Sachfragen können über Wörter aus einem Beleg zur passenden Fundstelle führen. Für neue Informationen eine neue vollständige Frage stellen.

- **21.1** JARVIS vergleicht eindeutig genannte Europreise mit Dezimalrechnung, kann Versionsnummern und Angaben zur Verfügbarkeit gegenüberstellen und nennt die jeweiligen Quellen. Die Ersparnis ist die Spanne vom niedrigsten zum höchsten genannten Preis. Uneindeutige Preise, verschiedene Ausstattungen und unbekannte Versandkosten begrenzen die Aussagekraft.
- **21.2** Nur mit der zusätzlichen Erlaubnis erkennt B1 eigenständige Aktualitätsfragen zu Versionen, Preisen, Wetter und Nachrichten. Beispiele sind „Welche Version von FreeCAD ist aktuell?“ und „Wie wird das Wetter morgen in München?“. Das Suchwort entsteht ausschließlich aus der aktuellen Äußerung. Kurze Sprachproben, überlappende Sprache oder ein altes Gespräch können keine automatische Suche auslösen.
- **21.3** Bei freigegebener KI-Auswertung erhält das lokale Kurzchatmodell ausschließlich die öffentliche Suchfrage und bis zu sechs gefilterte Belegsätze. Es wählt zwei Quellen und ein Vergleichsmerkmal. B1 akzeptiert nur gültige Nummern verschiedener Hosts und bekannte Merkmale. Es prüft die Angaben und bildet den Vergleich selbst. Bei ungültiger Ausgabe oder Ausfall bleibt die regelbasierte Auswertung verfügbar. Die Belege erscheinen mit Links im Browser. Verschiedene Hosts garantieren keine unabhängigen Quellen.

Nur der Suchdienst ruft öffentliche Seiten ab. Der Anbieter erhält den Suchbegriff und die öffentliche IP-Adresse. Auch ein gefilterter Suchbegriff kann persönliche Angaben enthalten. Für vertrauliche Gespräche die automatische Recherche ausgeschaltet lassen. Sprachaufnahmen, Stimmprofile, Gesprächsverlauf und private Projektangaben werden keiner Suche automatisch beigefügt. Webbelege gehen weder an das persönliche Gesprächsgedächtnis noch an die Befehlsausführung.

## 21.4 bis 21.6 · Gesprächsfluss

- **21.4** Standardmäßig bleiben bis zu drei Frage-Antwort-Paare drei Minuten seit dem letzten Beitrag im RAM. Mit **Längerer Verlauf** sind es bis zu zwölf Paare und zehn Minuten. Frühere Erwähnungen von Personen, Produkten und Themen werden anhand der aktuellen Frage und der letzten Beiträge ausgewählt. Der Kontext bleibt begrenzt. Die bisherigen Desktop- und ALSA-Profile mit einfachem Gesprächsrecht teilen weiterhin den kurzen B1-Verlauf nach vollständiger Prüfung. Zusätzliche USB-Plätze, Kameras, LAN-Terminals sowie Eingänge mit erweitertem Verlauf oder Übergabe verwenden getrennte Verläufe.
- **21.5** Das Rückfragefenster bleibt zwölf Sekunden offen. Jede Äußerung braucht eine neue Stimmprüfung. Höchstens zwei kurze Rückfragen dürfen auf eine vollständige Stimmprobe folgen. „Warum?“, „Genauer“, „Ein Beispiel“ oder „Kürzer“ sind im laufenden Gespräch möglich. Der Browser hält für den Beginn einer kurzen Rückfrage höchstens einen vorherigen Audioblock von 80 ms für maximal 400 ms bereit. Er wird nur am selben Eingang mit demselben Rückfragetoken verwendet. Die Schwellen für Stimmprüfung, Wiedergabeerkennung und Echo bleiben gleich.
- **21.6** „Noch einmal“ wiederholt die bereinigte letzte Gesprächsantwort. „Nein, ich meinte den Abendstern“ ersetzt die vorherige Runde nach einer erfolgreichen Antwort. „Anderes Thema, wie funktioniert ein Dynamo?“ beginnt ein neues Thema. „Stopp“ schließt das Rückfragefenster eines Gesprächs. „Gespräch beenden“ verwirft den Sprachverlauf und offene Übergaben dieser Person im Projekt. Für das Unterbrechen laufender Wiedergabe gelten weiterhin die bestehenden Freigaben für Gegensprechen. Eine Unterbrechung kann keinen Gerätebefehl auslösen.

## 21.7 und 21.8 · Modell und Ausdruck

**21.7** Kurze Fragen gehen an `chat-default`. Bei komplexeren Fragen kann die freigegebene lokale Analyse über `chat-quality` antworten. JARVIS berücksichtigt Ressourcen, Modellstatus und die Art der Sprachprobe. Der getrennte Planerzugang nimmt nur System- und Benutzernachrichten an. Es gibt keine Agentensitzung. Bei Überlastung, Zeitüberschreitung oder fehlender Verfügbarkeit kann JARVIS einmal lokal zum Kurzchat wechseln. Abgewiesene Werkzeugaufrufe lösen keinen zweiten Versuch aus.

**21.8** Das gewählte Persönlichkeitsprofil bestimmt den Stil und die Obergrenze für Sarkasmus. **Situativer Ausdruck** unterstützt kurze Rückfragen, spielerische Themen und sachliche Korrekturen. Piper passt Tempo und Variation pro Gesprächsantwort innerhalb der vorhandenen Grenzen an. „Langsamer“ oder „Schneller“ spricht dieselbe letzte Antwort mit angepasstem Tempo. Gespeicherte Stimmen, Lautstärke, Aktivierungstext und Mikrofoneinstellungen bleiben unverändert.

## 21.9 · Gespräch in einen anderen Raum mitnehmen

1. An beiden Eingängen für dieselbe Person **Gespräch und Rückfragen** sowie die Übergabe freigeben. Ein LAN-Terminal braucht zusätzlich eine aktive, vom Besitzer freigegebene Ansicht und Stimmabfrage. Bei Kameras sind die Raumverknüpfung und eine einzelne anwesende Person erforderlich.
2. Am Ausgangspunkt „Gespräch mitnehmen“ sagen. Am Ziel innerhalb einer Minute „Gespräch hier fortsetzen“ sagen. Beide Äußerungen benötigen vollständige Stimmproben. Das Ziel muss ein anderer Eingang sein.
3. Nach erfolgreicher Übergabe kann die Person dort weiterfragen. Der alte Eingang verliert diesen Verlauf. Es werden nur normale Dialogbeiträge übertragen. Suchberichte, Projektinhalte aus Werkzeugen, Aktionen und Berechtigungen bleiben ausgeschlossen. Eine Übergabe gilt einmalig.
4. Ein LAN-Terminal prüft jede weitere Frage vollständig und darf aus dem übernommenen Gespräch keine Geräte- oder Projektbefehle starten. Ohne aktive Übergabe bleibt es bei seinen freigegebenen Raum- und Suchfunktionen. Bei Trennung, Ablauf oder Widerruf entfällt der Zugriff.

## 21.10 · Qualität auf B1 prüfen

**Stimmen → Dialogqualität** zeigt pro Projekt die letzten 120 erfassten Versuche seit dem Start. Angezeigt werden Antworten, Median, 95. Perzentil, unterbrochene Rückfragen, Modellwechsel und Fehlerkategorien. Die Zeitmessung reicht von der Verarbeitung der Stimmprobe bis zur Textantwort. Es werden weder Stimmen noch Texte, Namen oder einzelne Profilkennungen in diese Messreihe übernommen. Hinweise zu unsicheren Proben und langen Laufzeiten ändern keine Sicherheitseinstellung.

Die Tests in `tests/test_jarvis80.py`, `tests/test_final_answer.py` und `checks/speaker_browser.py` verwenden lokale Testdienste. Zur Abnahme am eigenen B1 eine Preisfrage mit anschließender Quellenfrage, einen Sprecherwechsel und eine abgelaufene Übergabe testen. Im Offlinebetrieb darf keine Anfrage den Suchdienst erreichen. Bei einem verifizierten Beitrag muss genau eine bereinigte Antwort erscheinen und bei eingeschalteter Wiedergabe einmal gesprochen werden.
