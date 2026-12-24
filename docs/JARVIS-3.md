
# JARVIS 3.0 auf B1

Die Phasen 11 und 12 erweitern den lokalen [Arbeitsbereich](ARBEITSBEREICH.md). Anmeldung, Projektwechsel, [Autonomiestufen](JARVIS-2.md) und B1-Hub bleiben erhalten. Die Standardinstallation benötigt auf dem Notebook weder ein zweites System noch Zugangsdaten für einen Cloud-Dienst. Der CPU-Chat bleibt unabhängig von der GPU. Codeprüfungen benötigen das lokale Analysemodell.

## Aktualisieren und starten

Bei einer Neuinstallation nach der [Installationsanleitung](../README.md) vorgehen. Für einen bestehenden Checkout erst den bisherigen Stand einschließlich der Arbeitsdateien sichern. Das getrennte Backup des Tresorschlüssels prüfen. Lokale Änderungen erhalten und fremde Docker-Projekte unangetastet lassen. Im B1-Home-Verzeichnis nach Abschluss laufender Aufträge ausführen.

```sh
./b1 stop
git pull --ff-only
./b1 configure
./b1 test
./b1 backup
./b1 install
./b1 browser-test
./b1 work-check
./b1 smoke
./b1 login
```

`./b1 test` baut das Web-Image. `./b1 install` baut auch den Anwendungsdienst. Für die neuen Funktionen müssen `b1-home-web:3` und `b1-home-studio:3` aus demselben Checkout stammen. Das erste Öffnen ergänzt Tabellen in der bestehenden SQLCipher-Datenbank. Es werden keine neuen externen Verbindungen freigegeben.

**Ohne Netz** startet `./b1 offline` die bereits installierten Dienste mit den vorhandenen Images und Modellen. Der Befehl stoppt zuerst die Adapter für externe KI, Recherche, GitHub und persönliche Verbindungen. Auch Codex-Aufträge sind bei diesem Start gesperrt. Die bisherigen Freigaben bleiben gespeichert. `./b1 start` verwendet sie wieder. Für eine Erstinstallation ohne Downloads ist der [Offline-Import](BETRIEB.md) mit vorab bereitgestellten Images und Modelldateien vorgesehen.

## Erste Schritte

Öffne nach der Anmeldung **Arbeit → Mein Tag**. Lege in einem Testprojekt einen Termin mit Anfang und Ende an. Erstelle eine Aufgabe mit hoher Priorität und eine offene Entscheidung. Wähle jeweils unter „Verknüpfen mit“ den Termin. „Vorbereiten“ zeigt beides mit weiteren Projektinformationen. Im Chat funktionieren die getippten Kurzbefehle `/heute`, `/termine`, `/aufgaben`, `/entscheidungen`, `/post` und beispielsweise `/vorbereiten 1` für Termin 1. Diese Befehle lesen die Daten direkt im aktiven Projekt. Sie benötigen weder KI noch Websuche und gelangen nicht ins Skill-Training.

Unter **Arbeit → Anwendungen** einen neuen Namen ohne Endung eintragen und das gewünschte Werkzeug öffnen. Die neuen Dateien liegen unter `.local/workspace/<Projekt>/Ergebnisse/` und lassen sich über „Dateiablage“ herunterladen. Eine erneute Verwendung desselben Namens mit derselben Endung wird abgelehnt. Die Funktion „Protokoll“ zeigt auch ältere Aktionen und bietet für geeignete Änderungen „Rückgängig“ an.

## Phase 11 · Anwendungen

| Werkzeug | Funktion und Grenzen |
|---|---|
| Dateien | Dateinamen suchen, Dateien umbenennen oder in Unterordner verschieben. Relativ zum aktiven Projekt, höchstens 8 MiB je Datei, keine Verzeichniswechsel über `..`, keine symbolischen oder mehrfach verlinkten Dateien. Die Endung bleibt erhalten. Für die Inhaltssuche den Ordner unter „Wissen“ freigeben. |
| Office | DOCX mit Absätzen und `## `-Überschriften, XLSX mit Semikolon als Spaltentrenner und PPTX mit `---` zwischen Folien. Ein vorhandenes Dokument kann als neue Kopie um eine Seite, ein Blatt oder weitere Folien ergänzt werden. „Als PDF“ rendert die neue Fassung in LibreOffice. Kein interaktiver Zugriff auf geöffnete Office-Fenster. |
| CAD | Platte oder Ring in Millimetern mit mittiger Bohrung. FreeCAD erzeugt FCStd und STEP, OpenSCAD liefert den parametrischen Quelltext oder STL. „Maße aus B1-SCAD laden“ prüft den Aufbau, bevor du Werte ändern und eine neue Version erstellen kannst. Beliebige Makros und Fremdskripte werden nicht ausgeführt. |
| Browser | Lokales HTML oder öffentliche HTTPS-Adresse ohne URL-Parameter öffnen, Links einzeln verfolgen und sichtbare Textfelder des ersten Formulars ausfüllen. Chromium prüft eine offline rekonstruierte Kopie ohne JavaScript oder Original-Aktion. Online ist eine vom Besitzer ausgelöste GET-Suche am selben Host unter `/search` oder `/suche` möglich. Keine Logins, Zahlungen, Bestellungen oder allgemeinen POST-Anfragen. |
| Git | Projekttext laden, mit dem lokalen Analysemodell prüfen und eine bearbeitete Fassung als Patch oder Git-Bundle ausgeben. Git verwendet für Original und Änderung ein temporäres Repository ohne Hooks. Ein Bundle hat eine eigene Historie. Einen Patch vor dem Übernehmen im Zielprojekt mit `git apply --check` prüfen. |
| GitHub | Optional einen Text aus einem fest konfigurierten Repository lesen und die neue Fassung als Entwurfs-PR bereitstellen. Siehe Freigaben unten. |
| Linux | Kernel, Architektur, Laufzeit, Systemlast, verfügbaren Speicher laut `/proc` und freien Platz des Projektlaufwerks anzeigen. Die Werte stammen aus der Containersicht. |
| Docker | Über einen einmaligen Auftrag den Status eines vorhandenen B1-Dienstes im Terminal anzeigen oder ihn starten, stoppen oder neu starten. Zulässig sind `studio`, `voice`, `encoder` und `skill-lab`. |
| VS Code und Codex | Einen Auftrag als Text übergeben, die Antwort zurücklesen und mit dem lokalen Modell prüfen. Der Benutzer muss das jeweilige Hostprogramm für diese optionale Funktion installiert haben. |

**Beispiel für eine Konstruktion** · Lege einen Ring mit Außendurchmesser 90 mm, Höhe 20 mm und Bohrung 70 mm unter `Ring-01.scad` an. Wähle diese Datei aus, lade die Maße und exportiere sie unter einem neuen Namen als STEP. Die Geometrieprüfung im Worker ersetzt keine technische Freigabe für eine Fertigung.

**Dokumentgrenzen** · Bis zu 5 MiB für ein zu ergänzendes Office-Dokument und jedes erzeugte Produkt, 40.000 Zeichen für neue Inhalte. Bis zu 1.000 Tabellenzeilen mit 60 Spalten oder 30 Folien mit jeweils höchstens neun Textzeilen. Neue Tabellenwerte sind Text. Unter anderem werden aktive Inhalte, Makros, externe Beziehungen, eingebettete Objekte und Tabellenformeln bei der Bearbeitung gesperrt. Ein Import als Projektdatei ist keine Sicherheitsprüfung der Originaldatei. Prüfe fremde Dokumente vor dem Öffnen auf dem Host.

## Phase 12 · Persönlicher Assistent

- **Kalender** verwendet die Zeitzone Europe/Berlin. Die Vorschau weist auf Überschneidungen hin. Nicht eindeutige oder übersprungene Ortszeiten beim Zeitwechsel werden abgelehnt. Einzeltermine lassen sich als ICS exportieren oder in Gruppen bis 30 importieren. Serien, ganztägige Ereignisse, eingebettete Alarme und Einladungsantworten werden nicht automatisch übernommen.
- **Aufgaben und Entscheidungen** erhalten Priorität und optional Fälligkeit, Kontakt, Ort und einen Bezug zu einem Eintrag. Überfällige und kurzfristige Aufgaben steigen in der Liste auf. Abgeschlossene Einträge können erneut geöffnet werden. Vor endgültigem Löschen sind Verknüpfungen zu lösen.
- **Erinnerungen** erscheinen über das Hinweissystem unter „Automatik“. Dafür müssen B1 und der Webdienst laufen, die Automatik aktiv und Regeln sowie das betreffende Werkzeug auf mindestens Stufe 2 sein. Bei ausgeschaltetem Notebook gibt es keine Benachrichtigung. Abgelaufene Termine werden beim nachträglichen Prüfen übersprungen.
- **Tagesübersicht** kann täglich ab einer gewählten Uhrzeit erscheinen. Auf Stufe 4 erstellt die ausdrücklich eingerichtete Variante zusätzlich eine Vorbereitung für den nächsten Termin und legt beides als `Ergebnisse/Tagesplan-JJJJ-MM-TT.txt` ab. Diese Tagespläne werden von der automatischen Indexierung ausgeschlossen. Die Ausgabe kann persönliche Informationen enthalten. Eine Änderung der Autonomierechte entfernt den Zeitplan.
- **E-Mail** arbeitet standardmäßig lokal mit EML-Dateien bis 1 MiB. Der Import übernimmt Betreff, Absender und Text. Er lädt keine Bilder nach und führt keine Anhänge aus. Ein Klick auf „Antwort entwerfen“ übernimmt Empfänger und Betreff. Das kleine Sprachmodell formuliert bei Bedarf die eingegebenen Stichpunkte. Beim EML-Export bleibt der Versand beim Nutzer.
- **Datenschutz** · Pro Projekt sind bis zu 500 Einträge vorgesehen. Gespeicherte Einträge bleiben bis zum Löschen erhalten. Die Löschung des Projektgedächtnisses umfasst Karten, Protokoll und Freigaben für diese Funktionen. Arbeitsdateien, exportierte Nachrichten, bereits erzeugte Hinweise, ältere Sicherungen und externe Kopien separat prüfen.

## Autonomie und Sicherheitsgrenzen

Der kleinste Wert aus `B1_AUTONOMY_MAX`, Projekt, allen beteiligten Werkzeugen und dem Auftrag gilt. Neue Werkzeuge und Aufträge beginnen auf 2. Die bestehende Obergrenze eines Projekts bleibt erhalten. Änderungen an Rechten erfordern den lokalen Anmeldecode. Es gibt keine Rechtevergabe durch ein Modell.

| Stufe | Verhalten der neuen Funktionen |
|---|---|
| 0 · Beobachten | Lesen, lokale Diagnose, Kalenderansicht und öffentliche Lesezugriffe bei eingeschalteter Recherche. |
| 1 · Entwerfen | Zusätzlich Vorschläge für E-Mails, Codeprüfung und lokales Ausfüllen eines Formulars. |
| 2 · Kontrolliert | Nach einer einmaligen Vorschau und Bestätigung Änderungen im Projekt vornehmen. Die Freigabe gilt 90 Sekunden und ist an Sitzung, Projekt und Berechtigungsstand gebunden. |
| 3 · Rücknehmbar | Nur auf ausdrücklichen Wunsch neue Office-, CAD- und Git-Produkte im Ergebnisordner anlegen. Erfordert Stufe 3 auch für Dateien und das jeweilige Werkzeug. |
| 4 · Erweitert | Zusätzlich den begrenzten täglichen Ablauf mit Terminvorbereitung und Ablage einrichten. Erfordert Stufe 4 für Regeln, Kalender, Aufgaben, Mail und Dateien. |

**Projekt stoppen** setzt die Stufe auf 0, entzieht offene Freigaben und bricht laufende Aufträge im Webdienst ab. Bereits an externe Dienste übergebene Nachrichten, bereits gestartete Hostprogramme oder erfolgte Containeraktionen kann JARVIS damit nicht zurückholen. Die Standardoptionen für Automatik und Dateizugriff bleiben separate Grenzen.

**Rücknahme** ist für unveränderte Karten, Importe, Verschiebungen und neue Produkte sieben Tage möglich. Änderungen an Dateien oder Versionen blockieren eine veraltete Rücknahme. Endgültiges Löschen, Versand, GitHub, Geräte und Hostaktionen sind von der automatischen Rücknahme ausgenommen. Das lokale Aktionsprotokoll speichert Status, Zeit, Ziel oder Kennung. Inhaltliche Vorversionen für die Rücknahme werden gesondert in der verschlüsselten Datenbank vorgehalten. Das Protokoll ist kein manipulationssicheres externes Archiv.

**Fremdinhalte** gelten als Daten. Webtexte, Formulare und Nachrichten erteilen keine Rechte und lösen keine Werkzeuge aus. Die Websuche übermittelt öffentliche Suchbegriffe, die Navigation den gewählten Pfad. Der Lesedienst prüft DNS-Antworten und Redirects. Der Anwendungsdienst hat weder Netzwerk noch Projektordner, Zugangsdaten oder Docker-Socket. Git, Office und CAD laufen mit festen Aufrufparametern in temporären Verzeichnissen. Prüfe weiter jede Ausgabe, bevor du sie auf dem Host verwendest.

## Freiwillige Verbindungen

### Terminalfreigabe auf B1

Bestätige die angezeigte Aktion in der Oberfläche mit deinem lokalen Anmeldecode. Führe innerhalb von 180 Sekunden im Projektverzeichnis den dort erzeugten Befehl `./b1 host <Kennung>` aus. Erst nach Sichtprüfung und Eingabe von `FREIGEBEN` verbraucht das Terminal den Auftrag. Es gibt keinen permanenten Hostdienst. Der Docker-Socket bleibt ausschließlich auf dem Host.

VS Code öffnet eine temporäre Datei mit deaktivierten Erweiterungen. Antworte darin und schließe das Fenster. Für die optionale Codex CLI ist zusätzlich `B1_CODEX_ENABLED=true` in `.env` und ein normaler Neustart erforderlich. Der CLI-Aufruf verwendet einen temporären Arbeitsordner, einen lesenden Sandbox-Modus und kann Daten an den konfigurierten Anbieter übertragen. Nur für dafür geeignete Aufträge freigeben. Ein lesender Hostprozess kann je nach Hostkonfiguration weitere Dateien lesen. Keine unkontrollierten Web- oder Mailinhalte hineinkopieren.

Eine erfolgreiche Textrückgabe bis 48.000 Byte ist nach „Aktualisieren“ unter Anwendungen für höchstens 24 Stunden abrufbar. „Lokal prüfen“ verarbeitet bis zu 20.000 Zeichen. Die Rückgabe wird weder ausgeführt noch automatisch in Dateien übernommen. Bei aktiver Bearbeitung vor dem Schließen eigene benötigte Kopien sichern.

### GitHub

Die [Einrichtung von GitHub](ARBEITSBEREICH.md#optionaler-github-zugang) bleibt maßgeblich. Für Entwurfs-PRs braucht das auf das Zielrepository begrenzte Token Schreibrechte für Inhalte und Pull Requests. Freigegeben sind einzelne bestehende Textdateien unter `src/`, `lib/`, `app/`, `tests/` oder `docs/`. Vorschau, Anmeldecode und erneuter Abgleich der Quelldatei sind erforderlich. Es entstehen ein neuer Branch und ein Entwurfs-PR. Ein Push kann CI starten. Bei einem Fehler kann der Branch bereits bestehen. Vor einem erneuten Versuch auf GitHub prüfen.

### Mail und Home Assistant

Die Datei `.local/connections.json` wird ausschließlich im optionalen Dienst `connect` als Nur-Lese-Datei eingehängt. Schütze sie mit Modus `600` und sichere sie separat. Das normale Datenbank-Backup enthält diese Datei nicht. Das folgende Beispiel verwendet Platzhalter. Nicht benötigte Abschnitte weglassen.

```json
{
  "project": "Allgemein",
  "mail": {
    "account": "ich@example.org",
    "imap": "imap.example.org",
    "smtp": "smtp.example.org",
    "password": "SEPARATES_APP_PASSWORT",
    "recipients": ["test@example.org"]
  },
  "home": {
    "url": "https://home.example.org:8123",
    "token": "SEPARATER_ZUGANG",
    "entities": ["light.schreibtisch"]
  }
}
```

`./b1 links-on` bindet die Terminalfreigabe an den Inhalt der Konfiguration. Nach Änderungen ist eine neue Freigabe nötig. `./b1 links-off` stoppt den Dienst. Vor einem Profilwechsel zuerst ausschalten. Der aktive Adapter bedient nur das angegebene Projekt. Eine Wiederherstellung entfernt GitHub- und Verbindungsfreigaben, Terminalaufträge, Tagespläne für die Zukunft und Rücknahmedaten.

- IMAP über TLS auf Port 993 liest nach Freigabe höchstens die letzten fünf Nachrichten aus dem Posteingang ohne Lesemarkierung. Der Abgleich erfolgt beim Abruf. SMTP über TLS auf Port 465 sendet je Bestätigung nur an eine freigegebene Einzeladresse. Der Entwurf wird vor der Übergabe geschlossen. Bei einem Verbindungsabbruch zuerst im Mailkonto nachsehen. Keine automatische Wiederholung.
- Home Assistant verwendet HTTPS mit gültigem Zertifikat auf Port 443 oder 8123. Nur einzeln aufgeführte `light.`- und `switch.`-Entitäten werden gelesen oder ein- und ausgeschaltet. Jede Aktion erfordert Bestätigung und Anmeldecode. Nur unkritische Verbraucher freigeben. Ein Schalter kann andere Automatisierungen auslösen. Keine sicherheitsrelevanten Geräte eintragen.

## Abnahme auf dem Notebook

Der [Codex-Auftrag](../CODEX.md) beschreibt die lokalen Hardwaretests. `./b1 work-check` erzeugt u. a. DOCX, XLSX, PPTX, PDF, FCStd, STEP, SCAD, STL, Git-Bundle und Patch mit synthetischen Daten. `./b1 browser-test` prüft unter anderem die Vorschau, die Tagesübersicht und die Rücknahme. Die automatisierten Tests verwenden für optionale externe Schreibzugriffe Testdaten und Simulationen. Eine erfolgreiche CI belegt keine GPU-Leistung auf B1.
