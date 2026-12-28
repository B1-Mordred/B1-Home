# JARVIS 10.0 auf B1

Die [Alltagsfunktionen von JARVIS 10.5](JARVIS-10.5.md) verwenden denselben Updateablauf.

## Aktualisierung

JARVIS 10.0 verwendet die vorhandenen lokalen Docker-Dienste, Stimmprofile und Modelle. Der Skill-Test läuft im abgeschotteten Dienst `skill-lab` aus demselben Web-Image. Weder ein zusätzlicher GPU-Server noch eine Cloud-Anmeldung ist erforderlich. Öffentliche Recherche bleibt eine getrennte, optionale Funktion. Im Offlinebetrieb gibt es keine Live-Webtreffer.

1. Im Live-Checkout mit `git status --short --branch` den sauberen Hauptzweig prüfen. Bisherigen Commit, aktive Dienste und Startvariante festhalten. Den genauen Zielcommit in einer getrennten Umgebung testen und die passenden Images vor dem Wechsel lokal bereitstellen. Bei einer Erstinstallation der Terminals gelten die [Gerätevarianten](JARVIS-8.0.md).
2. Der [Updatesicherung](UPDATESICHERUNG.md) folgen. Mit `prepare` den Rückweg sichern und die reguläre verschlüsselte Sicherung erstellen. Nach dem geordneten Stopp aller Schreiber und dem erneuten Abgleich des Ziels führt ausschließlich `transfer` die Sicherung der ruhenden Daten, den Versionswechsel und die Übernahme der Einstellungen aus. Ein zusätzlicher Pull würde diesen Ablauf umgehen.
3. Erst nach erfolgreichem Abgleich der Sicherungsbelege die geprüften Images aktivieren. Dieselbe Startvariante wie bisher verwenden, etwa `./b1 offline` oder `./b1 offline-terminals`. Für ausdrücklich aktivierte Recherche die bisherige Webvariante beibehalten.
4. Mit `finish` die Dienste und die Einstellungen prüfen. Geöffnete Browser und Terminals neu laden und die Abnahme unten durchführen.

Für den Rückweg die bisherigen Images und die zugehörige Sicherung aufbewahren. Nach dem Speichern erweiterter Persönlichkeitsprofile kann 9.5 diese nicht mehr lesen. Vor einer Rückkehr neuere Eingaben und Widerrufe abgleichen. Keine älteren Freigaben wieder aktivieren.

## Freigaben

Es gilt jeweils die niedrigste zutreffende Grenze aus Projekt, Werkzeug, Stimmprofil und aktiver Sitzung. Das Mikrofon entscheidet über die akustische Verarbeitung. Es erteilt keine Web- oder Werkzeugrechte. Bei einem Eingangswechsel verfallen die zu diesem Eingang gehörenden Kurzantworten. Eine private oder gesperrte Sitzung gibt kein Projektwissen frei.

| Stufe | Wirkung in der Projektassistenz |
| --- | --- |
| 0 | Gesperrt. |
| 1 | Berechtigte Projektansichten und Werkzeugstatus lesen. |
| 2 | [Öffentliche Textrecherche](FREIGABEN.md), Vorschläge und Datenblattvergleich. Nur der angemeldete Eigentümer kann lokale Projekteinträge nach Vorschau und Code übernehmen. |
| 3 | Explizit erlaubte Leseabfragen, verifizierte Sprachrecherche mit persönlichem Webrecht, geprüfte Leseregeln und Übergaben. Jede beteiligte Funktion braucht ihre eigene Freigabe. |
| 4 | Ausdrückliche Delegation. Quellenbeobachtung und Raumhinweise benötigen die entsprechenden Stufe-4-Freigaben. |

Stufe 4 ist keine pauschale Bestätigung. Neue Leseregeln können keine Geräte steuern, nichts bestellen und keine Rechte oder Modellgewichte ändern. Die vorhandenen Sperren, Bestätigungen, Wiederholungserkennung und der globale Stopp bleiben wirksam. Änderungen im neuen Bereich erfordern eine Vorschau, die beim Bestätigen erneut geprüft wird. Freigabecodes gehören nur in das lokale Bestätigungsfeld.

## 25.1 und 25.2 · Sprachdialog

- „Inventar M3X, nein, ich meinte Inventar BAT1“ korrigiert im selben Satz zwei eindeutig lesende Aufträge. Eine Buchung muss als eigener Auftrag beginnen. „Nur drei“ kann nach einer vollständigen Stimmprüfung einen offenen Buchungsvorschlag ändern. Die alte Bestätigungsphrase verfällt.
- „Die zweite“ kann innerhalb des Antwortfensters eine gerade angebotene Artikelauswahl auflösen. „Morgen“ kann auf den Kalender Bezug nehmen. Ein kurzes „Ja“ autorisiert keine Bestandsänderung.
- Die Stimmprüfung vergleicht Kurzantworten mit dem letzten vollständigen Nachweis und dem bisherigen Verlauf. Nach höchstens zwei kurzen Antworten wird ein neuer vollständiger Nachweis benötigt. Bei einem Sprecherwechsel die Frage neu beginnen. Raumterminals prüfen jede Anfrage vollständig.
- Der Browser wartet nach erkannten Sprechpausen länger. Eine längere Anfrage erhält nach etwa 1,2 Sekunden einen visuellen Zwischenstand. Die bestehende Freigabe für Gegensprechen gilt im normalen Dialog. Echos oder überlappende Sprache können keine Aktion bestätigen.
- Für Browser, USB, Kamera und Raumterminal werden Pegel und Störgeräusche vorübergehend getrennt ausgewertet. Für die Textwiederherstellung bei einer leeren Erkennung kann die Verstärkung sinken. Die ursprüngliche Stimmprobe und die Entscheidungsschwellen bleiben unverändert.

## 25.3 und 25.4 · Werkzeuge und Arbeitsplanung

Beim Speichern bleiben andere offene Entwürfe innerhalb der aktuellen Projektassistenz erhalten, sofern Freigaben und Zuordnungen weiter gültig sind. Beim Verlassen, Aktualisieren, Projektwechsel oder Abmelden werden sie verworfen. Bestätigungen und Prüfverweise werden nie als Entwurf übernommen.

Unter **Arbeitsmodus → Projektassistenz → Werkzeuge im Projekt** stehen die Projektgrenzen, der letzte bekannte Dienststatus und die B1-Auslastung. „Prüfe meine Werkzeuge“ beschreibt die persönlichen Möglichkeiten am aktiven Eingang. Ein ungeprüfter Dienst hat noch keine verwertbare Statusmessung. Eine kombinierte Anfrage wie „Meine Termine heute sowie meine offenen Aufgaben und Inventar M3X und Einkaufsliste“ prüft alle Teilrechte vor dem ersten Zugriff. Bis zu sieben explizite Leseabfragen sind möglich.

Für „Kann ich am kommenden Wochenende meine Montierung fertigstellen?“ das Projekt auswählen, den Materialbedarf im Projektzwilling mit Inventarartikeln verbinden und unter **Arbeitsplan** Schritte mit Minuten und optional je einem Werkzeug anlegen. **Bearbeiten** korrigiert Name, Minuten und Werkzeug am bestehenden Schritt. **Nach oben** und **Nach unten** tauschen je zwei benachbarte Schritte. Änderung oder Reihenfolge prüfen und mit Code bestätigen. Bei einem geänderten Arbeitsplan erst aktualisieren. Die Reihenfolge gilt auch im Zeitvorschlag. Erledigte Schritte abhaken. Der Plan fasst 32 Schritte einschließlich der erledigten. Bei vollem Plan nicht mehr benötigte Schritte prüfen und einzeln löschen. Schritte verfallen nach 365 Tagen, auch offene. Die Vorschau und die Arbeitsplanzeile nennen das Datum. In den letzten sieben Tagen erscheint beim Öffnen ein Hinweis. Ein Statuswechsel verlängert die Frist nicht. JARVIS prüft die Materiallage und hinterlegten Alternativen, beachtet Reservierungen und plant ganze Schritte in Reihenfolge in freie lokale Kalenderzeiten zwischen 9 und 18 Uhr. Unbekannte Materiallage, fehlende Werkzeuge und nicht passende Zeitfenster werden benannt. Es werden keine Termine angelegt.

„Was würde das kosten?“ verwendet die [bestehende Preisprüfung](JARVIS-9.5.md). JARVIS verwendet bei der Frage direkt die hinterlegten öffentlichen Artikelbegriffe. Projektname, freie Notizen und Kalenderdaten sind keine Suchbegriffe. Eine ungeprüfte Lieferzeit oder ein Ersatzartikel ist keine Zusage.

## 25.5 und 25.6 · Wissen und Quellen

Das Wissensnetz zeigt bestätigte Beziehungen, freigegebene Projektquellen, Inventar und das lokale Weltmodell. Eine Suche folgt auch direkt benachbarten Beziehungen. Sichtbarkeit und Datenstand werden beim Lesen neu geprüft. Aussagen aus Dokumenten bleiben als Quellenaussagen gekennzeichnet. Gezielte Abfrage per Stimme etwa „Was weißt du im Projekt über BME280?“.

1. Ein Datenblatt als lokale Quelle einlesen und mit dem eigenen Inventarartikel verknüpfen. Unter **Datenblätter und Änderungen** zuerst die Projektdatei wählen. Die Auswahl enthält nur eigene Artikel mit genau diesem Dateistand. Fehlt der Artikel, im Inventar unter **Eigenschaften und Dokumente** die Zuordnung prüfen. Beim Wechsel der Datei oder des Artikels den Vergleich erneut starten. Der Vergleich prüft ausdrücklich bezeichnete Größen in derselben Einheit. Für Länge, Breite, Höhe und Durchmesser jeweils ein eindeutig bezeichnetes Einzelmaß in mm, cm oder m verwenden. Fehlende, mehrdeutige oder unterschiedlich bemaßte Angaben bleiben ungeprüft. Ein fehlender Vergleich bedeutet keine Übereinstimmung.
2. Eine geprüfte Erkenntnis unter **Wissensnetz** mit Herkunft, Beziehung, Gültigkeitsdauer und optional einer konkreten Dokumentversion bestätigen. Widersprüche bei eindeutigen Zuordnungen werden angezeigt. Ein geänderter oder entfernter Beleg schließt die alte Verknüpfung von Antworten aus.
3. Optional einen lokalen Dokumentstand überwachen. Die Prüfung verwendet den eingelesenen Stand. Bei einer Änderung nach dem nächsten Einlesen meldet JARVIS einmalig Prüfbedarf. Die Überwachung endet nach spätestens 30 Tagen, bei Widerruf oder Neustart. Die getrennte Webbeobachtung arbeitet nur mit freigegebenen öffentlichen Begriffen.

Die automatische Antwortsuche kann bestätigte Fakten und lokale Dokumente vor dem Modell verwenden. Wenn eine geeignete öffentliche Sachfrage offenbleibt, kann die freigegebene Recherche Belege liefern. Die Frage muss eigenständig und frei von privaten Angaben sein. Bei unklarer Zuordnung, fehlender Freigabe oder fehlenden Belegen erklärt JARVIS die Grenze. Webtexte dienen nur als Belege und dürfen keine Aktionen auslösen.

Beim Löschen die Eintragsnummer und die vollständige Zuordnung in der Vorschau prüfen. Bei Leseregeln zusätzlich auf Version, Leseziel und Aktivitätszustand achten. Das Löschen der aktiven Version aktiviert keine ältere Regel.

## 25.7 · Räume und private Antworten

Bei gleichzeitiger Aufnahme konkurrieren die aktiven Mikrofone vor der Verarbeitung. Der ausgewählte Eingang verwendet den zugeordneten Lautsprecher. Die Echoprüfung gilt gemeinsam.

- Mit den Rechten für Kontext, Vorlieben und Übergabe am Ausgangspunkt „Merke dir automatische Gesprächsübergabe“ sagen. Innerhalb einer Minute am anderen freigegebenen Eingang mit derselben Stimme „Wo waren wir?“ fragen. Alternativ die manuelle Übergabe nutzen. Nur gewöhnlicher Dialog wird übertragen. Bestätigungen, Werkzeugergebnisse und Audiomaterial bleiben ausgeschlossen. Zum Abschalten „Vergiss automatische Gesprächsübergabe“ sagen.
- Am persönlichen Browser unter **Stimmen** mit dem lokalen Code **Privat empfangen** aktivieren. Dann etwa „Antworte privat meine offenen Aufgaben“ sagen und mit **Privat abrufen** und Code einmalig lesen. Der Empfang gilt 15 Minuten, die einzelne Antwort höchstens 90 Sekunden. Kalender, Aufgaben und Projektquellen nutzen die jeweiligen persönlichen Leserechte. Der Raum erhält nur eine Statusmeldung. Ohne freien Empfang wird keine private Antwort vorgelesen.
- Bei mehreren Personen das gekoppelte Terminal unter **Raumausgabe** auf gemeinsame Nutzung setzen. Das blendet den Arbeitsstand aus. Persönliche Leseauskünfte sind dann nur privat möglich. Eine Kamera kann bei entsprechend freigegebener Präsenz und Raumauskunft mehrere Personen erkennen. Fehlende Sensordaten sind kein Nachweis für einen leeren Raum. Für vertrauliche Anfragen immer ausdrücklich privaten Empfang wählen.
- Auf einem einzeln genutzten Sprachterminal zuerst den Arbeitsstand übertragen. Unter **Raumausgabe → 3D-Modell freigeben** eine im Projektzwilling verknüpfte Baugruppe für fünf Minuten freigeben. „Zeig mir das Modell“ und „Zeig mir noch mal die Zeichnung dazu“ öffnen nach Stimmprüfung und Versionsabgleich für höchstens 30 Sekunden die [interaktive 3D-Ansicht](KONSOLE.md#3d-am-raumterminal) mit Drehung, Zoom, Draufsicht, Schnitt und Explosionsdarstellung. Erforderlich sind Kontext, Übergabe, Arbeitsstand, Werkstatt und Dateien. Die vereinfachte Ansicht ist keine Fertigungszeichnung. Einmalige Raumhinweise verwenden feste Texte und verfallen nach 60 Sekunden.

## 25.8 und 25.9 · Persönlichkeit und Lernen

Im Persönlichkeitseditor lassen sich Häufigkeit und Art des Humors, Ton, Antwortlänge, Initiative, Neugier, Direktheit, Pausen und die Lautstärke für Raumterminals einstellen. Die adaptive Lautstärke kann nachts und in ruhiger Umgebung nur absenken. „Merke dir Siezen“ oder „Merke dir Duzen“ gilt für das Stimmprofil. „Merke dir Ruhe beim Arbeiten“ unterdrückt zusätzliche Hinweise an diesem Eingang. Kritische Themen und feste Werkzeugmeldungen bleiben sachlich.

Unter **Leseregeln** einen Ausdruck wie „Wie läuft mein Vormittag“ einem angebotenen Leseziel zuordnen. **Isoliert testen** prüft zulässige Formen und Gegenbeispiele im abgeschotteten Dienst. Das Ergebnis muss mit der lokalen Kontrollprüfung übereinstimmen. Die Übersicht unterscheidet gespeicherte Versionen, aktive und inaktive Regeln sowie offene Tests dieser Ansicht. Ein Test allein ändert keine Freigabe. Binnen 90 Sekunden die Regel per Vorschau und Code bestätigen. Eine neue Prüfung in derselben Sitzung ersetzt die vorherige, auch in einem anderen Tab. Bei einer überholten Prüfung die gewünschte Regel erneut testen. Die Vorschau nennt bei einem Wechsel die bisher aktive Version sowie altes und neues Leseziel. Ältere Versionen lassen sich erneut prüfen und aktivieren. Nach Neustart oder Rechteänderung ist eine neue Aktivierung nötig. Jede bestätigte Version wird nach 90 Tagen gelöscht. Die Vorschau und die Versionsliste nennen das Ablaufdatum. In den letzten sieben Tagen erscheint beim Öffnen ein Hinweis. Eine erneute Prüfung mit Bestätigung legt eine eigene Version an. Ältere Versionen werden nie automatisch reaktiviert.

Lernvorschläge verwenden begrenzte Zähler für feste Kategorien. Wiederholte unklare Kalender- und Aufgabenzuordnungen können einen Vorschlag erzeugen. Erfolgswerte verändern nur die Reihenfolge bereits erlaubter Lesekandidaten des erkannten Nutzers. Aktive Regeln werden bei freier Kapazität lokal nachgeprüft. Ein fehlgeschlagener Test kann eine Regel stilllegen. Das System aktiviert weder eigene Programmänderungen noch neue Rechte.

## 25.10 · Abnahme und Diagnose

Unter **Stimmen → Dialogqualität** die Zeitmessungen und Hinweise prüfen. Der Sprachtest am Profil braucht das Kontextrecht, den lokalen Code und eine bewusste Einwilligung. Er pausiert die aktive Prüfung. Anschließend die normale Stimmprüfung wieder aktivieren. Den Test bei laufendem Stationsbetrieb erst nach dessen regulärer Beendigung starten.

Für die Abnahme an jedem tatsächlich genutzten Browser- und USB-Mikrofon dieselbe Serie mit festen Sätzen und kurzen Antworten in ruhiger und normaler Umgebung sprechen. Pro Durchlauf gibt es vier ganze Sätze und vier Kurzantworten. Den vollständigen Satz jeweils vor der Kurzantwort sprechen. Erfolg verlangt passende Identität und korrekten Wortlaut. Die Auswertung zählt die letzten 400 Proben im Projekt und hält keine Sprachaufnahmen fest. Für getrennte Messreihen die Zählerstände vor und nach jedem Durchgang dokumentieren. Eine kleine Serie ist nur eine Funktionsprüfung.

| Messgröße | Ziel auf B1 |
| --- | --- |
| Vollständige Sätze | mindestens 97 % |
| Kurzantworten | mindestens 95 % |
| Aktivierung bis zum Start des Bestätigungstons im Browser | unter 500 ms |
| Einfache Statusfrage bis zum Antworttext | unter einer Sekunde |
| Erste sichtbare Rückmeldung bei längeren Anfragen im Browser | unter zwei Sekunden |
| Unbegründete doppelte Sprachausgaben und unberechtigte Aktionen | jeweils null im geprüften Ablauf |

Die Zeitmessungen sind getrennt von der Erkennungsquote. Deaktivierte Bestätigungen liefern keine Tonmessung. Die Browserwerte enthalten die jeweiligen Transportzeiten. Projekt- und Dienststatus sowie Ressourcen helfen bei der Zuordnung von Verzögerungen. Bei einem fehlgeschlagenen Verbindungsaufbau zum lokalen Suchdienst ist nach erneuter Rechteprüfung ein einzelner Wiederholungsversuch möglich. Eine bereits übermittelte Suche und schreibende Befehle werden nicht automatisch wiederholt.

Die folgenden Tests verwenden künstliche Daten. Sie ersetzen die Messung mit echten Mikrofonen und Lautsprechern nicht.

```sh
docker run --rm --pull never --network none --read-only --tmpfs /tmp:mode=1777 b1-home-web:3 app.speakers.diagnostics
docker run --rm --pull never --network none --read-only --tmpfs /tmp:mode=1777 b1-home-web:3 unittest discover -s tests -p test_jarvis10.py -v
```
