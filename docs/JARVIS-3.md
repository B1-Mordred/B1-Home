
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

[Ausführliche Anleitung mit Beispielen, Einstellungen und Grenzen](PHASE-11.md)

Unter **Arbeit → Abläufe** können bis zu acht Schritte kombiniert werden. Der getippte Chatbefehl `/ablauf` mit einem Auftrag erstellt einen Vorschlag. Das lokale Modell ist über **Mit lokaler KI planen** zuschaltbar. Nur der angemeldete Benutzer startet eine Ausführung.

| Werkzeug | Funktion und Grenzen |
|---|---|
| Dateien | Rekursive Suche und Sortierung nach Typ, Endung und Datum. Bis zu 500 Verschiebungen je Durchgang mit Konfliktprüfung und gemeinsamer Rücknahme. |
| Office | DOCX, XLSX und PPTX erstellen, ergänzen, gezielt ändern und formatieren. PDF-Export über LibreOffice. Änderungen an Office-Dokumenten werden als neue Kopie abgelegt. |
| CAD | FreeCAD und OpenSCAD für Einzelteile und Baugruppen, Lochkreise, Ergänzungen, Ausschnitte, STEP-Import, B1-Parameter, Volumen, Stückliste und technische Dokumentation. |
| Browser | Öffentliche Seiten lesen und auf einer isolierten Kopie interagieren. Clientseitige Formulare mit mehreren Schritten und Kontrollpunkten. Keine angemeldeten Sitzungen oder Formularübermittlung. |
| Desktop | Eigener Docker-Bildschirm mit zwei Textfenstern, Maus, Tastatur und Fensterauswahl. Optional gezielte Einzelaktionen in ausgewählten X11-Editoren auf B1. |
| Git | Lokale Vorschläge mit mehreren Dateien, Python-Tests unter Prozessbeschränkungen, Branch, Patch und Bundle. Übernahme nur nach Freigabe und erfolgreichen Tests. |
| GitHub | Optional einen oder mehrere Quelltexte auf einem neuen Branch als Entwurfs-PR bereitstellen. |
| Linux | Diagnose im Container. Auf Wunsch Terminaldiagnose auf B1 und kontrollierter Neustart fehlgeschlagener, freigegebener Benutzer-Units. |
| Docker | Status, Auslastung und Steuerung vorhandener Dienste über Einzelaufträge. Zusätzliche Ziele und Wiederherstellung nur innerhalb der festgelegten Grenzen. |
| VS Code und Codex | Optionale Delegation, Rückgabe und Basisabgleich mit den ausgewählten Projektdateien. Die lokale Alternative funktioniert ohne beide Hostprogramme. |

**Beispiel für eine Konstruktion** · Lege einen Ring mit Außendurchmesser 90 mm, Höhe 20 mm und Bohrung 70 mm unter `Ring-01.scad` an. Wähle diese Datei aus, lade die Maße und exportiere sie unter einem neuen Namen als STEP. Die Geometrieprüfung im Worker ersetzt keine technische Freigabe für eine Fertigung.

**Dokumentgrenzen** · Bis zu 5 MiB für ein zu ergänzendes Office-Dokument und jedes erzeugte Produkt, 40.000 Zeichen für neue Inhalte. Bis zu 1.000 Tabellenzeilen mit 60 Spalten oder 30 Folien mit jeweils höchstens neun Textzeilen. Neue Tabellenwerte sind standardmäßig Text. Bei der gezielten Zellbearbeitung sind Zahlen möglich. Unter anderem werden aktive Inhalte, Makros, externe Beziehungen, eingebettete Objekte und Tabellenformeln bei der Bearbeitung gesperrt. Ein Import als Projektdatei ist keine Sicherheitsprüfung der Originaldatei. Prüfe fremde Dokumente vor dem Öffnen auf dem Host.

**Lokaler Git-Patch oder Bundle** · Unter **Anwendungen → Entwicklung · Git und GitHub** zuerst die Projektdatei auswählen und **Projekttext öffnen**. Den Text bearbeiten, einen neuen Ergebnisnamen angeben und die Vorschau prüfen. Nach einem Dateiwechsel oder einer zwischenzeitlichen Änderung den Entwurf separat sichern, die richtige Datei neu öffnen und die eigenen Änderungen abgleichen. **Abbrechen** beim Ersetzen behält den Entwurf. Das Ergebnis landet in `Ergebnisse/`, die Originaldatei bleibt unverändert.

## Phase 12 · Persönlicher Assistent

Die [Anleitung zu Phase 12](PHASE-12.md) beschreibt Einrichtung, Projektgrenzen, Abnahme und unterstützte Kalenderformate.

- **Kalender** verwendet die Zeitzone Europe/Berlin. Kalenderansicht, Konfliktprüfung, freie Zeiten, Serien, Ausnahmen und ganztägige Termine funktionieren lokal. ICS-Dateien lassen sich gruppenweise importieren. Der optionale CalDAV-Abgleich zeigt Konflikte vor einer Übernahme in die gewählte Richtung.
- **Aufgaben und Entscheidungen** erhalten Priorität und optional Fälligkeit, Kontakt, Ort und einen Bezug zu einem Eintrag. Überfällige und kurzfristige Aufgaben steigen in der Liste auf. Abgeschlossene Einträge können erneut geöffnet werden. Vor endgültigem Löschen sind Verknüpfungen zu lösen.
- **Späte Speicherantwort** · Nur der bestätigte Stand wird gespeichert. Änderst du das Formular während des Speicherns, bleiben deine neueren Eingaben als Entwurf geöffnet und benötigen eine eigene Prüfung.
- **Unklare Speicherantwort** · Nach einem Verbindungsabbruch prüft B1 neue Karten anhand einer eigenen Kennung. Fehlt der Abgleich noch, ruft **Speichern prüfen** zunächst den Bestand ab. Bei einer gespeicherten Karte kannst du den aktuellen Stand vergleichen und Änderungen prüfen. Für eine absichtliche zweite Karte wähle **Neuer Eintrag**.
- **Kartenwechsel** · Willst du eine geänderte Karte durch einen anderen Entwurf ersetzen, fragt B1 nach. **Abbrechen** erhält die Eingaben, auch beim Anlegen eines Termins über die Zeitachse. **Zurücksetzen** leert den Entwurf direkt.
- **Rückgängig im Protokoll** · Die Rücknahme einer früheren Aktion erhält offene Eingaben in **Mein Tag**. Prüfe vor dem Speichern erneut, ob die bearbeitete Karte und ihre Verknüpfungen noch bestehen.
- **Gelöschte Karte** · Fehlt das bearbeitete Original inzwischen, kannst du den **Entwurf verwerfen** oder den **Entwurf als neue Karte übernehmen**. Die neue Karte erhält nach deiner Bestätigung eine eigene Kennung. Verknüpfungen müssen neu gewählt werden.
- **Blockierte Löschung** zeigt verknüpfte Karten auch außerhalb des gewählten Filters an. Öffne jede betroffene Karte, wähle unter **Verknüpfen mit** die Option **Keine Verknüpfung** und bestätige das Speichern. Prüfe danach die Löschung erneut.
- **Parallele Bearbeitung** schützt den neueren Stand. Über **Aktuellen Stand vergleichen** siehst du die gespeicherte Fassung. Abbrechen behält deinen Entwurf und seine bisherige Version. Bestätige den Vergleich, wenn du den Entwurf auf Grundlage der angezeigten Version erneut prüfen willst. Vergleiche alle Felder und übernimm gewünschte Änderungen selbst. Erst **Speichern prüfen** und deine abschließende Bestätigung ersetzen die gespeicherte Fassung.
- **Erinnerungen** erscheinen über das Hinweissystem unter „Automatik“. Dafür müssen B1 und der Webdienst laufen, die Automatik aktiv und Regeln sowie das betreffende Werkzeug auf mindestens Stufe 2 sein. Bei ausgeschaltetem Notebook gibt es keine Benachrichtigung. Abgelaufene Termine werden beim nachträglichen Prüfen übersprungen.
- **Tagesübersicht** kann täglich ab einer gewählten Uhrzeit erscheinen. Auf Stufe 4 erstellt die ausdrücklich eingerichtete Variante zusätzlich eine Vorbereitung für den nächsten Termin und legt beides als `Ergebnisse/Tagesplan-JJJJ-MM-TT.txt` ab. Diese Tagespläne werden von der automatischen Indexierung ausgeschlossen. Die Ausgabe kann persönliche Informationen enthalten. Eine Änderung der Autonomierechte entfernt den Zeitplan.
- **E-Mail** arbeitet standardmäßig lokal mit EML-Dateien bis 1 MiB. Der Import übernimmt Betreff, Absender und Text. Er lädt keine Bilder nach und führt keine Anhänge aus. Ein Klick auf „Antwort entwerfen“ übernimmt Empfänger und Betreff. Das kleine Sprachmodell formuliert bei Bedarf die eingegebenen Stichpunkte. Beim EML-Export bleibt der Versand beim Nutzer.
- **Mailarchiv und Zusagen** erlauben größere Bestände unabhängig von den Posteingangskarten. Die lokale Volltext- und Vektorsuche liefert Quellen. JARVIS markiert mögliche Verpflichtungen als überprüfbare Vorschläge.
- **Tagesplanung** berücksichtigt Arbeitszeit, Aufwand und Fristrisiko. Die lokale KI kann Vorschläge priorisieren. Die Terminvorbereitung bezieht Projektwissen und Mails ein. Über `/tagesplan`, `/fristen`, `/besprechung 1` und `/mailsuche Angebot` sind diese Funktionen auch direkt erreichbar.
- **Datenschutz** · Pro Projekt sind bis zu 500 Karten vorgesehen. Gespeicherte Einträge bleiben bis zum Löschen erhalten. Die Löschung des Projektgedächtnisses umfasst Karten, Archiv, Protokoll und Freigaben für diese Funktionen. Arbeitsdateien, exportierte Nachrichten, bereits erzeugte Hinweise, ältere Sicherungen und externe Kopien separat prüfen.

## Autonomie und Sicherheitsgrenzen

Der kleinste Wert aus `B1_AUTONOMY_MAX`, Projekt, allen beteiligten Werkzeugen und dem Auftrag gilt. Neue Werkzeuge und Aufträge beginnen auf 2. Die bestehende Obergrenze eines Projekts bleibt erhalten. Änderungen an Rechten erfordern den lokalen Anmeldecode. Es gibt keine Rechtevergabe durch ein Modell.

| Stufe | Verhalten der neuen Funktionen |
|---|---|
| 0 · Beobachten | Lesen, lokale Diagnose, Kalenderansicht und öffentliche Lesezugriffe bei eingeschalteter Recherche. |
| 1 · Entwerfen | Zusätzlich Entwürfe für Abläufe, E-Mails und Code sowie isolierte Browser- und Desktop-Interaktionen. |
| 2 · Kontrolliert | Nach einer einmaligen Vorschau und Bestätigung Änderungen im Projekt vornehmen. Die Freigabe gilt 90 Sekunden und ist an Sitzung, Projekt und Berechtigungsstand gebunden. |
| 3 · Rücknehmbar | Ausdrücklich gestartete rücknehmbare Einzelschritte, darunter ein Fokusblock, Sortierungen und neue Ausgaben. Codeausführung weiterhin mit Freigabe und Anmeldecode. |
| 4 · Erweitert | Zusätzlich rücknehmbare Kombinationen wie mehrere Fokusblöcke, CAD mit Dokumentation oder die tägliche Terminvorbereitung mit Ablage. Automatische KI-Planungshinweise sind separat aktivierbar. Alle beteiligten Werkzeuge müssen Stufe 4 erlauben. |

**Projekt stoppen** behält die gespeicherten Werkzeuggrenzen bei. Der Stopp setzt die Projektstufe und damit alle wirksamen Werkzeugstufen auf 0, entzieht offene Freigaben und bricht laufende Aufträge im Webdienst ab. Bereits an externe Dienste übergebene Nachrichten, bereits gestartete Hostprogramme oder erfolgte Containeraktionen kann JARVIS damit nicht zurückholen. Die Standardoptionen für Automatik und Dateizugriff bleiben separate Grenzen.

**Rücknahme** ist für unveränderte Karten, Importe, Verschiebungen und neue Produkte sieben Tage möglich. Änderungen an Dateien oder Versionen blockieren eine veraltete Rücknahme. Endgültiges Löschen, Versand, GitHub, Geräte und Hostaktionen sind von der automatischen Rücknahme ausgenommen. Das lokale Aktionsprotokoll speichert Status, Zeit, Ziel oder Kennung. Inhaltliche Vorversionen für die Rücknahme werden gesondert in der verschlüsselten Datenbank vorgehalten. Das Protokoll ist kein manipulationssicheres externes Archiv.

**Fremdinhalte** gelten als Daten. Webtexte, Formulare und Nachrichten erteilen keine Rechte und lösen keine Werkzeuge aus. Die Websuche übermittelt öffentliche Suchbegriffe, die Navigation den gewählten Pfad. Der Lesedienst prüft DNS-Antworten und Redirects. Der Anwendungsdienst hat weder Netzwerk noch Projektordner, Zugangsdaten oder Docker-Socket. Git, Office und CAD laufen mit festen Aufrufparametern in temporären Verzeichnissen. Prüfe weiter jede Ausgabe, bevor du sie auf dem Host verwendest.

## Freiwillige Verbindungen

### Terminalfreigabe auf B1

Bestätige die angezeigte Aktion in der Oberfläche mit deinem lokalen Anmeldecode. Führe innerhalb von 180 Sekunden im Projektverzeichnis den dort erzeugten Befehl `./b1 host <Kennung>` aus. Erst nach Sichtprüfung und Eingabe von `FREIGEBEN` verbraucht das Terminal den Auftrag. Es gibt keinen permanenten Hostdienst. Der Docker-Socket bleibt ausschließlich auf dem Host.

VS Code öffnet eine temporäre Datei mit deaktivierten Erweiterungen. Antworte darin und schließe das Fenster. Für die optionale Codex CLI ist zusätzlich `B1_CODEX_ENABLED=true` in `.env` und ein normaler Neustart erforderlich. Der CLI-Aufruf verwendet einen temporären Arbeitsordner, einen lesenden Sandbox-Modus und kann Daten an den konfigurierten Anbieter übertragen. Nur für dafür geeignete Aufträge freigeben. Ein lesender Hostprozess kann je nach Hostkonfiguration weitere Dateien lesen. Keine unkontrollierten Web- oder Mailinhalte hineinkopieren.

Eine erfolgreiche Textrückgabe bis 48.000 Byte ist nach „Aktualisieren“ unter Anwendungen für höchstens 24 Stunden abrufbar. „Lokal prüfen“ verarbeitet bis zu 20.000 Zeichen. Die Rückgabe wird weder ausgeführt noch automatisch in Dateien übernommen. Bei aktiver Bearbeitung vor dem Schließen eigene benötigte Kopien sichern.

### GitHub

Die [Einrichtung von GitHub](ARBEITSBEREICH.md#optionaler-github-zugang) bleibt maßgeblich. Für Entwurfs-PRs braucht das auf das Zielrepository begrenzte Token Schreibrechte für Inhalte und Pull Requests. Freigegeben sind einzelne bestehende Textdateien und geprüfte Entwicklungsänderungen mit mehreren Dateien unter `src/`, `lib/`, `app/`, `tests/` oder `docs/`. Vorschau, Anmeldecode und erneuter Abgleich der Quelldatei sind erforderlich. Es entstehen ein neuer Branch und ein Entwurfs-PR. Ein Push kann CI starten. Bei einem Fehler kann der Branch bereits bestehen. Vor einem erneuten Versuch auf GitHub prüfen.

### Mail, CalDAV und Home Assistant

Die Datei `.local/connections.json` wird ausschließlich im optionalen Dienst `connect` als Nur-Lese-Datei eingehängt. Schütze sie mit Modus `600` und sichere sie separat. Das normale Datenbank-Backup enthält diese Datei nicht. Das folgende Beispiel verwendet Platzhalter. Nicht benötigte Abschnitte weglassen.

```json
{
  "project": "Allgemein",
  "mail": {
    "account": "ich@example.org",
    "imap": "imap.example.org",
    "smtp": "smtp.example.org",
    "password": "SEPARATES_APP_PASSWORT",
    "folders": ["INBOX", "Sent"],
    "recipients": []
  },
  "calendar": {
    "url": "https://calendar.example.org/dav/ich/privat/",
    "username": "ich",
    "password": "SEPARATES_KALENDER_PASSWORT"
  },
  "home": {
    "url": "https://home.example.org:8123",
    "token": "SEPARATER_ZUGANG",
    "entities": ["light.schreibtisch", "sensor.raumtemperatur", "fan.buero"]
  }
}
```

`./b1 links-on` bindet die Terminalfreigabe an den Inhalt der Konfiguration. Nach Änderungen ist eine neue Freigabe nötig. `./b1 links-off` stoppt den Dienst. Vor einem Profilwechsel zuerst ausschalten. Der aktive Adapter bedient nur das angegebene Projekt. Eine Wiederherstellung entfernt GitHub- und Verbindungsfreigaben, Terminalaufträge, Tagespläne für die Zukunft und Rücknahmedaten.

- IMAP über TLS auf Port 993 liest ohne Lesemarkierung. Der Kurzabruf liest die letzten fünf Nachrichten, das Archiv liest bei Bedarf erlaubte Ordner schrittweise bis zum aktuellen Stand. SMTP über TLS auf Port 465 sendet je Bestätigung nur an eine freigegebene Einzeladresse. Der Entwurf wird vor der Übergabe geschlossen. Bei einem Verbindungsabbruch zuerst im Mailkonto nachsehen. Keine automatische Wiederholung.
- CalDAV benötigt eine konkrete HTTPS-Kalenderadresse mit abschließendem Schrägstrich. Lesen und Schreiben erfordern jeweils eine Freigabe. Die [Abgleichregeln](PHASE-12.md#caldav-in-beide-richtungen) behandeln gleichzeitige Änderungen und Löschungen.
- Home Assistant verwendet HTTPS mit gültigem Zertifikat auf Port 443 oder 8123. Zulässig sind bestimmte Sensoren, Lichter, Schalter, boolesche Helfer und Lüfter aus der expliziten Liste. Sensoren sind ausschließlich lesbar. Unterstützte Lichter und Lüfter können prozentual eingestellt werden. Jede Aktion erfordert Bestätigung und Anmeldecode. Nur unkritische Verbraucher freigeben. Ein Schalter kann andere Automatisierungen auslösen. Keine sicherheitsrelevanten Geräte eintragen.

## Abnahme auf dem Notebook

Der [Codex-Auftrag](../CODEX.md) beschreibt die lokalen Hardwaretests. `./b1 work-check` erzeugt u. a. DOCX, XLSX, PPTX, PDF, FCStd, STEP, SCAD, STL, Git-Bundle und Patch mit synthetischen Daten. `./b1 browser-test` prüft unter anderem die Vorschau, die Tagesübersicht und die Rücknahme. Die automatisierten Tests verwenden für optionale externe Schreibzugriffe Testdaten und Simulationen. Eine erfolgreiche CI belegt keine GPU-Leistung auf B1.

Die Ansicht „Autonomie und Werkzeuge“ zeigt die aktiven Grenzen auch nach
Änderungen in einem weiteren Browser. Eigene Entwürfe bleiben im selben
Projekt beim Aktualisieren erhalten. „Änderungen an Grenzen verwerfen“
lädt die gespeicherten Werte zurück. Erst die bestätigte Vorschau speichert.
Beim Schließen fragt JARVIS auch vor dem Verwerfen eines neuen Auftragsziels
oder der direkt bearbeiteten Ablaufschritte nach.
