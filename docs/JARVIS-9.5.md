# JARVIS 9.5 auf B1

## Installation und Betrieb

Die neuen Funktionen laufen in den vorhandenen Docker-Diensten auf B1. Es gibt keinen zusätzlichen Server, Modellwechsel oder neuen Netzwerkdienst. Die bisherigen Freigaben, Autonomiestufen und Audioeinstellungen bleiben erhalten. Für den vollständig lokalen Betrieb die bisherige Offline-Variante beibehalten. Die öffentliche Suche braucht nur bei tatsächlicher Nutzung eine Internetverbindung.

1. Vor dem Wechsel eine [Updatesicherung mit Rückweg](UPDATESICHERUNG.md) anlegen. Den bisherigen Startmodus und die verwendeten Gerätevarianten festhalten.
2. Im bestehenden Checkout auf `main` den Stand mit `git pull --ff-only origin main` aktualisieren. Eigene lokale Änderungen vorher prüfen.
3. Mit `./b1 speakers-install` die passenden Web- und Sprachimages bauen. Bei einem älteren Stand als 9.0 auch die [Aktualisierung der Inventarfunktionen](JARVIS-9.0.md) beachten. Bei Bedarf die Images auf einem Rechner mit Netzzugang bauen und mit den vorhandenen Modellen bereitstellen.
4. Zum Start dieselbe [Gerätevariante](JARVIS-8.0.md) wählen wie bisher. Beispiele sind `./b1 offline` und `./b1 offline-terminals`. Wer bewusst die optionale Recherche betreibt, behält die entsprechende Webvariante bei. Danach den Browser neu laden und unter **Stimmen → Dialogqualität** prüfen.

## Beispiel für die Werkstatt

Im aktiven Projekt „Montierung“ sind zehn M3-Schrauben erforderlich. Acht liegen im Lager, zwei davon sind für ein anderes Projekt reserviert. Den Bedarf mit dem betreffenden Artikel im [Inventar](INVENTAR.md) verknüpfen.

1. „Kann ich am Wochenende meine Montierung fertigbauen?“ prüft die Stückliste und die längsten freien Zeitfenster des lokalen Kalenders zwischen 9 und 18 Uhr. Vier Schrauben fehlen. Ohne bekannte Bauzeit gibt JARVIS keine Fertigstellungszusage.
2. „Welche Alternativen gibt es im Lager?“ zeigt verfügbare, selbst hinterlegte Ersatzartikel. Die mechanische Eignung muss man selbst prüfen.
3. „Was würde das kosten?“ erzeugt bei ausreichenden Freigaben eine Vorschau der öffentlichen Suchbegriffe. Erst die konkrete angezeigte Phrase innerhalb einer Minute löst die Abfrage aus. Ohne Netz bleibt die lokale Stückliste nutzbar.
4. „Reserviere schon mal das vorhandene Material“ erzeugt einen Vorschlag für die tatsächlich verplanbaren Originalartikel. Nach erneuter Aktivierung bestätigt dieselbe Person am selben Eingang mit der angesagten Buchungsphrase. Hier werden sechs Schrauben reserviert. Die Gesamtmenge im Lager bleibt acht.

## Funktionsumfang und Grenzen

| Phase | Verhalten |
| --- | --- |
| 24.1 | Die lokale Erkennung ordnet übliche Formulierungen, Artikel, Synonyme, Varianten wie „B M E 280“ und eigene Aliase zu. Bei einem möglichen Schreibfehler fragt JARVIS nach. Für Buchungen bleibt eine eindeutige Zuordnung erforderlich. |
| 24.2 | Bis zu acht Verweise, davon bis zu drei Artikel, gelten jeweils zwei Minuten. „Wo liegen die Schrauben von vorhin?“ funktioniert auch nach einem Wechsel zum Kalender. Werkzeugdaten werden beim Abruf neu gelesen. Freigabewörter und Buchungen sind keine wiederholbaren Leseaufträge. |
| 24.3 | Bei bis zu drei Vorschlägen kann man „die ersten“ sagen. „Nein, die anderen“ wechselt bei genau einem übrigen Treffer. „Nimm doch nur zwei“ ändert die Menge eines offenen Einzelvorschlags und ersetzt dessen Bestätigungsphrase. |
| 24.4 | Eine lokale Schätzung aus leisen Zeitfenstern dämpft gleichmäßige Störgeräusche bei kurzen Rückfragen. Die Rohaufnahme bleibt Grundlage für Sprachaktivität, Echoprüfung und Schutz vor synthetischen Stimmen. Ab drei Messungen fließen Pegel und Übersteuerung des Eingangs in die Auswahl ein. Maximal zwölf Messwerte gelten 15 Minuten. Der Abstand zum geschätzten Grundgeräusch ist ein Richtwert. |
| 24.5 | Eingänge konkurrieren innerhalb von 320 ms. Ein laufender Dialog hat bei ähnlicher Qualität Vorrang. Die Antwort geht zum gewählten Eingang und seinem zugeordneten Ausgang. Bis zu drei zeitversetzt aktive Kanäle können die Stimmprüfung vorbereiten. Werkzeugaufrufe und Antworten werden nacheinander verarbeitet. Die globale Echopause gilt weiter. |
| 24.6 | JARVIS kann bis zu drei lokale Leseaufträge verbinden, etwa „Welche Termine habe ich heute und was sind meine offenen Aufgaben und haben wir noch M3-Schrauben?“ Die Rechte werden vor der ersten Abfrage geprüft. Erlaubt sind Kalender, Aufgaben, Projektwissen und ausgewählte Inventarabfragen. Die Wochenendplanung verbindet zusätzlich die Werkstatt. |
| 24.7 | Die Stückliste zeigt verfügbare und gebundene Mengen. Eine Sammelreservierung wird vollständig mit neu geprüften Daten gebucht oder verworfen. Für bis zu drei offene Stückartikel vergleicht JARVIS Einzelbestellungen mit Packungsgrößen, explizitem Versand und angegebenen Lieferzeiten. Unbekannte Lieferzeiten bleiben offen. |
| 24.8 | Quellenkarten zeigen Stand und Gegenprüfung. JARVIS kennzeichnet gleiche Webseiten oder Texte und Widersprüche bei benannten Messwerten gleicher Einheit. Beim Preisvergleich prüft er zusätzlich hinterlegte Artikeleigenschaften. Ein Widerspruch verhindert die Gesamtschätzung. Ein Datum gilt nur mit ausdrücklicher Kennzeichnung. Angebote mit unplausiblem, mehrdeutigem oder über 30 Tage altem Stand entfallen. Unbekannte Aktualität wird ausgewiesen. |
| 24.9 | „Merke dir langsamere Sprache“, „Merke dir deutliche Pausen“, „Merke dir erst das Ergebnis“ oder „Merke dir trockenen Humor“ nutzen bestehende persönliche Freigaben pro Eingang. „Vergiss meine Vorlieben“ löscht diese Angaben. Humor bleibt an den Profilregler und die Gesprächssituation gebunden. Werkzeugantworten und Freigaben verwenden feste Texte. Der Browser zeigt den bereinigten Volltext und kann bei passenden freien Antworten auf Wunsch nur den ersten Satz vorlesen. Die Sprachausgabe bleibt auf 380 Zeichen begrenzt. |
| 24.10 | Beim Start und stündlich im Leerlauf laufen zehn zusätzliche lokale Prüfungen. Die Diagnose zeigt Laufzeiten, Werkzeugzähler und Hinweise zur Aufnahme. „Warum hast du gerade nicht auf mich reagiert?“ nennt nach Stimmprüfung die letzte erkannte Fehlerkategorie am selben Eingang innerhalb von drei Minuten. Bei einer nie eingetroffenen Aufnahme kann B1 keine Ursache feststellen. |

## Freigaben

Es gilt die jeweils niedrigste Grenze von Projekt, Werkzeug und erkanntem Nutzer. Bestehende Gerätefreigaben begrenzen Transport und Arbeitsplatz. Ein bestimmtes Mikrofon verleiht keine zusätzlichen Werkzeugrechte.

| Stufe | Wirkung für die neuen Funktionen |
| --- | --- |
| 0 | Kein Zugriff auf den gesperrten Bereich. Privatmodus, Notstopp und Widerruf bleiben wirksam. |
| 1 | Lokale Leseansicht, getippte Leseanfragen und einfache Statusauskunft innerhalb der Freigaben. |
| 2 | Befristeter Kontext bei freigegebenem Gedächtnis. Änderungen im Arbeitsbereich erfordern Vorschau und lokalen Code. |
| 3 | Verifizierte persönliche Lesezugriffe und ausdrücklich erlaubte Recherche. Werkstatt, Kalender, Projektwissen, Vorlieben und Recherche erfordern ihre jeweiligen Rechte. |
| 4 | Sprachbuchung mit Administratorprofil, Inventar- und Buchungsrecht, frischer Stimmprüfung und einmaliger Phrase. Die separate automatische öffentliche Recherche behält ihre eigene Freigabe und ihre bisherigen Grenzen. |

Eine leere Transkription darf nach vollständiger Stimmprüfung für klar erkennbare lokale Leseanfragen einmal erneut ausgewertet werden. Unklare Bestätigungen, Schreibvorgänge und Netzaufrufe werden auf diesem Weg nie ausgeführt. Die bisherigen strengeren Regeln für kurze Rückfragen bleiben wirksam. Der zuletzt erkannte Fehler und die Kalibrierung liegen im Arbeitsspeicher. Sie enthalten keine Aufnahmen, Transkripte oder Stimmprofile.

Bei der Inventarrecherche dürfen nur die explizit hinterlegten öffentlichen Begriffe mit „Preis Versand“ das System verlassen. Mengen, Projekt, Lagerorte und Termine bleiben lokal. Suchantworten sind Daten und erteilen keine Befugnisse. JARVIS löst keine Bestellung aus. Die [Preisfrage](FREIGABEN.md) genügt für den Abruf. Eine Bestandsbuchung benötigt weiterhin eine separate Bestätigung.

## Reproduzierbare Prüfung auf B1

Die folgenden Befehle verwenden das bereits gebaute Webimage ohne Netzwerk und ohne Produktionsdaten.

```sh
docker run --rm --pull never --network none --read-only --tmpfs /tmp:mode=1777 b1-home-web:3 app.speakers.diagnostics
docker run --rm --pull never --network none --read-only --tmpfs /tmp:mode=1777 b1-home-web:3 unittest discover -s tests -p test_jarvis95.py -v
```

Der erste Lauf meldet zehn bestandene Prüfungen. Der zweite legt nur temporäre Testprojekte an und simuliert Sprachprofile, Modell und Webbelege. Für die vollständigen Prüfungen stehen `./b1 test` und `./b1 browser-test` zur Verfügung. Beim Imagebau können Downloads erforderlich sein.

Den akustischen Praxistest an den tatsächlich eingesetzten Eingängen getrennt durchführen.

1. Je Eingang dreimal eine normale Frage stellen. Im Bereich **Dialogqualität** die Messwerte aktualisieren. Bei Übersteuerung oder starkem Hintergrundgeräusch den Aufbau prüfen.
2. Mit demselben Sprecher je zehnmal eine Kalenderfrage und eine kurze Rückfrage wie „Und morgen?“ stellen. Für einen Vergleich vor und nach dem Update Abstand, Gerät, Wortlaut und Geräuschkulisse beibehalten. Ausfälle und Antwortzeiten vergleichen. Die Echo- und Wiederholungspausen abwarten.
3. Bei zwei hörenden Terminals eine gemeinsame Frage sprechen. Es darf nur eine Ausgabe am gewählten Ausgang erfolgen. Eine andere Person darf keine laufende Bestätigung übernehmen.
4. Im Testprojekt die Mengenänderung und den alten Bestätigungssatz ausprobieren. Die alte Phrase darf nichts buchen. Für die positive Gegenprobe einen neuen Vorschlag erzeugen und genau einmal bestätigen. Danach Reservierungen und Journal prüfen.

## Rückfragen zu Kalender und Aufgaben

„Wie viele Aufgaben habe ich morgen?“ zählt offene Aufgaben mit Fälligkeit
am gewählten lokalen Kalendertag. Ohne Tag zählen auch überfällige und
undatierte Aufgaben. „Welche denn?“ übernimmt die Auswahl.

„Habe ich heute noch Termine?“ nennt spätere Beginnzeiten und ganztägige
Einträge. „Welche Termine habe ich heute?“ umfasst auch frühere und laufende
Termine. Bei Überschneidungen über Mitternacht nennt JARVIS beide Tage.
Mit „Die nächsten drei“ die kurze Liste fortsetzen. Die Rückfrage nutzt
den gültigen Gesprächsbezug und liest die aktuelle Auswahl erneut. Wenn
Einträge zwischenzeitlich geändert wurden, die Liste neu beginnen.
