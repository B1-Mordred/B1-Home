# Auf B1 mit JARVIS arbeiten

Für die neuen Funktionen und Freigabegrenzen gilt die [Anleitung zu JARVIS 2.0](JARVIS-2.md). Der Arbeitsbereich ist in der angemeldeten Weboberfläche unter **Arbeit** verfügbar. Wähle vorher in **Gedächtnis & Skills** ein Projekt. Der Bereich setzt ein aktives lokales Gedächtnis voraus. Die Oberfläche kennt einen Besitzer. Projekte trennen Daten nach Thema, alle Projekte teilen sich denselben Anmeldecode.

## Rechtewechsel bei geöffneten Dateien

Ändern sich die Projektrechte, schließt JARVIS bei der nächsten Statusprüfung auch die Anwendungen und Abläufe. Geladene Quelltexte und Desktopvorschauen werden verworfen. Speichere eigene Entwürfe vor einer geplanten Änderung der Freigaben.

## Zeitpläne für Python-Skills prüfen

Unter **Automatik → Zeitpläne** zeigt eine ausgesetzte Python-Regel den Grund. Über den Versionsnamen gelangst du zum zugehörigen Skill. Prüfe dort **Zusätzliche Rechte dieser Version → In bestätigten Regeln**. Ein Entzug sperrt die Ausführung. Ist der Termin bereits verstrichen und die Regel pausiert, kann sie erst nach erneuter Freigabe und ausdrücklichem **Fortsetzen** wieder laufen. Ein manuell gesetzter Pausenstatus bleibt erhalten.

## Ein erster Auftrag

1. Wähle das Projekt **Atlas**. Öffne **Arbeit → Werkzeuge** und schreibe zwei Zeilen in das Textfeld. Verwende etwa „Atlas nutzt Orion.“ und „Orion enthält Kupfer.“. Gib als Ziel `Material.md` an. Prüfe den vollständigen Inhalt und bestätige.
2. Öffne **Wissen**, gib den Ordner frei und klicke auf „Jetzt einlesen“. Suche nach „Atlas“. Im Wissensgraph lassen sich Begriffe anklicken. Die Angaben führen zur Datei und zum Textabschnitt zurück.
3. Frage im Chat `/wissen Was enthält Orion?`. Wenn die Modelle nicht antworten oder keine gültigen Belegnummern liefern, zeigt JARVIS die gefundenen Passagen direkt an.
4. Öffne **Aufträge**. Verwende „Bestimme das Material von Orion und nenne dann eine offene Frage“. Wähle „Projektquellen als Belege verlangen“. Setze „Kupfer“ als Prüfbegriff. Starte den Auftrag und öffne „Details“. Prüfe Belege und Antwort. Über „Zur Dateiablage“ übernimmst du das Ergebnis in den Editor. Erst die bestätigte Vorschau schreibt es in den Projektordner.
5. Lege unter **Automatik** eine Regel für „Dateiänderung“ an. Wähle „Projektfrage“ und gib „Was hat sich für Orion ergeben?“ ein. Beim nächsten erkannten Wechsel startet eine neue Auswertung des aktuellen Index. Ein vollständiger Versionsvergleich wird dadurch nicht erzeugt.

### Fehler im Projektformular korrigieren

Bei einer abgelehnten Aktion erscheint der Hinweis im Formular. Der Fokus springt zum betroffenen Feld oder zur auslösenden Schaltfläche. Die Eingaben für den Entwurf bleiben erhalten. Korrigiere den Wert und starte die Prüfung erneut. Beim Wechsel in einen anderen Bereich verschwindet die alte Meldung.

* Unter **Projekte → Anwendungen** zuerst einen **neuen Namen ohne Endung** für die Office-Ausgabe eintragen. Prüfe Titel und Inhalt vor dem Erstellen.
* Für **Projekttext für Office übernehmen** zuerst im isolierten Desktop Text erzeugen.
* Unter **Mein Tag** muss das Ende eines Termins nach dem Beginn liegen. Alle Zeiten beziehen sich auf Berlin. Prüfe nach der Korrektur die Vorschau.

### Chatbefehle

| Eingabe | Wirkung |
| --- | --- |
| `/wissen Welche Abmessungen hat die Welle?` | Sucht im freigegebenen Projektwissen und zeigt Belegstellen. Funktioniert auch mit „Durchsuche meine Unterlagen …“. |
| `/auftrag Vergleiche die Varianten und erstelle dann eine Prüfliste` | Beginnt eine lokal gespeicherte Aufgabe. Für verpflichtende Dokumentbelege, Werkzeuge und Prüfkriterien die Maske „Aufträge“ verwenden. |
| `/werkzeug Entferne Duplikate und sortiere die Zeilen` | Erstellt und testet einen Python-Entwurf. Vor dem Einsatz unter „Python-Skills“ prüfen und freigeben. |
| `/skill Liste aufräumen: Text` | Führt genau die aktive Version mit dem eingegebenen Text aus. Für mehrere Zeilen eignet sich das Textfeld im Arbeitsbereich. |
| „Vergiss meine alte Adresse“ | Öffnet die Gedächtnissuche mit dem Suchbegriff. Die passende Angabe auswählen und das Vergessen bestätigen. |

Projektbefehle sind von der Websuche getrennt. Ihre Ergebnisse werden zum Schutz vor fremden Anweisungen nur angezeigt. Eingefügte Fremdtexte starten keine Projektbefehle. Verwende für eigene mehrzeilige Eingaben die Masken. Sprachzugriff setzt die ausdrückliche Browserfreigabe für Spracheingaben im Gedächtnis voraus. Aufträge und neue Werkzeugentwürfe erfordern eine Texteingabe. Der separate ALSA-Dienst hat keinen Zugang. Die öffentlichen Suchtreffer bleiben außerhalb von Planung und Lernen.

## 1 · Projektwissen und Quellen

Der lokale Arbeitsordner ist `.local/workspace/<Projekt>/` relativ zum Checkout. Der Installer erstellt das Stammverzeichnis. Beim Freigeben entsteht der Projektordner. Über **Wissen → Datei hinzufügen** kannst du PDF, DOCX, XLSX, PPTX, TXT, MD, CSV, RST und JSON als **neue** Dateien bis 8 MiB übernehmen. PPTX bleibt außerhalb des Suchindex.

Für **HTML** wähle unter **Wissen** bei Bedarf **Ordner freigeben**. Lege die Datei mit der Endung `.html` oder `.htm` direkt im angezeigten Projektordner ab und wähle **Jetzt einlesen**. Der Browserimport für HTML ist gesperrt. Weitere zugelassene Text- und Quellcodedateien lassen sich ebenfalls im Projektordner ablegen. Versteckte Dateien, typische Geheimnisdateien, Verknüpfungen, Sonderdateien und Mehrfachverlinkungen werden ausgeschlossen. Die genauen Namen und Endungen regelt [workspace.py](../app/workspace.py).

Nach einem bestätigten Import aktualisiert JARVIS bei freigegebenem Ordner den Index für durchsuchbare Formate. Ohne Freigabe bleibt die Datei im Projektordner und die Oberfläche zeigt den nächsten Schritt an. Verwirfst du die Vorschau, bleibt die Auswahl erhalten und der Import löst keinen Suchlauf aus.

Die Ordnerfreigabe gilt bis zum Widerruf. Der Dienst liest neue und veränderte Dateien in kleinen Gruppen und entfernt verschwundene Quellen aus dem Index. Eine Prüfung startet etwa alle 35 Sekunden. Bei großen Beständen kann der Aufbau länger dauern. „Aktualisieren“ zeigt den Stand der Vektoren. Nach einem Ausfall des Lesedienstes „Fehler erneut prüfen“ verwenden. Einzelne persönliche Notizen musst du für jedes Projekt separat auswählen. Beim Löschen einer Notiz entfernt der Dienst auch ihre verknüpften Fundstellen.

| Format | Beleg und Grenzen |
| --- | --- |
| PDF | Textschicht mit Seitenzahl, maximal die ersten 300 Seiten. Für Scans lässt sich ein Ausschnitt über die einmalige Bildschirmfreigabe lesen. |
| DOCX | Absatznummern einschließlich Tabellenabsätzen im Dokumentkörper. Keine Makros oder externen Inhalte. |
| XLSX | Blatt, Zeile und Zelladresse. Gespeicherte Zellwerte, keine Neuberechnung von Formeln. |
| Text und Code | Zeile oder Zeilenbereich. UTF-8. Quellcode wird als Text gelesen. |
| HTML | Statischer Artikeltext. Aktive Inhalte werden verworfen. |

Es gelten 8 MiB je Datei, bis zu 500 indexierbare Dateien, sechs Unterverzeichnisebenen und 25.000 betrachtete Verzeichniseinträge je Projekt. Die [Dateiabläufe](PHASE-11.md) arbeiten unabhängig vom Index mit bis zu 500 Verschiebungen je Durchgang. Weitere Grenzen betreffen extrahierte Textmenge, Abschnitte und die Größe komprimierter Office-Inhalte. Nur Daten in diesen Ordner legen, die JARVIS lokal verarbeiten darf.

SQLite FTS5, E5-Vektoren und ein lokaler Beziehungsgraph liefern die Fundstellen. Der Graph erkennt sprachliche Muster wie „nutzt“, „enthält“, „gehört zu“ und „benötigt“. Er berücksichtigt direkte Beziehungen und eine weitere Verbindung. Er kann Zusammenhänge übersehen oder falsch zuordnen. Die Nummern in einer Antwort werden mit den mitgelieferten Belegen abgeglichen. Dieser Test prüft die Existenz der Referenz. Die inhaltliche Aussage ist anhand der Fundstelle zu prüfen.

Für den automatischen Kurzchat lässt sich die Suche bei passenden Begriffen für das laufende Gespräch einschalten. Ein neues Gespräch oder Kontextwechsel setzt die Option zurück. Die ausdrückliche Abfrage über `/wissen` nutzt auch semantische Treffer. B1 behandelt Dokumente als ungeprüftes Material, verarbeitet sie in separaten Modellaufrufen ohne Werkzeuge und übernimmt die Ergebnisse nicht automatisch als Erinnerungen oder Trainingsdaten.

## 2 · Ziele, Teilaufgaben und Ergebnisprüfung

LFM3 schlägt bis zu zwölf Teilfragen, Abhängigkeiten und lokale Modellrouten vor. Der Dienst prüft die Struktur und erlaubt nur Verweise auf frühere Schritte. Bei unbrauchbarer Ausgabe greift eine regelbasierte Zerlegung. Der erste Schritt kann eine ausgewählte Datei mit einer Anwendung und einem freigegebenen Python-Skill vorbereiten. Bei einem ausdrücklich freigegebenen Auftrag der Stufe 4 kann der Dienst die Anwendung und einen eindeutig passenden freigegebenen Skill selbst wählen. Die Eingabedatei bestimmt der Besitzer. Keine Modellausgabe darf selbst ein Werkzeug starten oder ein Ziel für Schreibzugriffe festlegen.

Übernommene Zwischenergebnisse sind begrenzt. Bei einer unvollständigen Kurzantwort oder ungültigen Quellenangabe versucht der Planer die lokale Qwen4-Route über Strata. Die normale Analyse im Chat bleibt bei Hermes. Der Planer hat ein eigenes Router-Konto ohne Werkzeuge. Für die Schlussprüfung können durch Kommas getrennte Pflichtbegriffe vorgegeben werden. „Abgeschlossen“ bedeutet, dass die formalen Prüfungen bestanden sind. „Prüfung offen“ oder „Belege fehlen“ erfordern eine Prüfung der Details.

Ein Auftrag darf gleichzeitig laufen, maximal zwanzig Minuten. Die Warteschlange fasst einschließlich laufender Aufträge zwanzig Einträge. Er lässt sich abbrechen oder wiederholen. Nach einem Neustart kann der Dienst bei Stufe 4 mit unveränderten Freigaben an gespeicherten Prüfpunkten fortfahren. Andere unterbrochene Aufträge bleiben sichtbar. Ziele, Teilantworten und verwendete Auszüge bleiben im Projekt, bis du den Auftrag oder das Projektgedächtnis löschst. Auch nach Entzug einer Ordnerfreigabe können ältere Aufträge bereits übernommene Auszüge enthalten.

## 3 · Werkzeuge und Dateifreigaben

Der Texteditor zeigt die Größe in UTF-8-Bytes. Text und erzeugte Patchdatei dürfen jeweils höchstens 128.000 Bytes groß sein. Ein Umlaut belegt meist zwei Bytes, ein Emoji oft vier. Größere Zieldateien bleiben geschützt. Für eine gekürzte Kopie einen neuen Namen wählen und die Vorschau prüfen.

**Bildschirm einmalig lesen** beendet die Freigabe nach einem Bild. Prüfe den erkannten Text in der separaten Vorschau. **Am Cursor einfügen** lässt den übrigen Text stehen. **Editortext ersetzen** übernimmt die gesamte Vorschau. Zielpfad und geöffneter Dateistand bleiben für die spätere Speicherprüfung erhalten. **Vorschau verwerfen**, ein Bereichswechsel oder eine neue Aufnahme entfernt die Vorschau. Bei leerem Ergebnis und Abbruch bleiben die Eingaben unverändert.

Beim Bearbeiten einer geöffneten Textdatei behalten Speichern am ursprünglichen Pfad und Git-Patch die UTF-8-Kennung (BOM) und Zeilenenden bei. Bei gemischten Zeilenenden ist dafür dieselbe Anzahl von Umbrüchen nötig. Speichere bei geänderter Zeilenzahl eine Kopie unter neuem Namen. Neue Dateien verwenden LF und keine BOM.

Vor dem Ersetzen oder Schließen eines bearbeiteten Texts fragt JARVIS nach. **Abbrechen** behält Text und Ziel. Das gilt auch beim Tippen während der Lesezeit. **Bestätigen** verwirft den Entwurf. Beim Wechsel zwischen Werkzeugen im selben Projekt bleibt er erhalten. Bei Widerruf, Abmeldung oder einem erzwungenen Projektwechsel werden flüchtige Daten aus der Ansicht entfernt.

Auch offene Karten unter **Mein Tag**, Office-Texte und geänderte Git-Quelltexte lösen beim Verlassen der Projektansicht eine Rückfrage aus. Das gilt für **Schließen**, **Esc**, **Tastatur** und den Wechsel zum Gespräch. Mit **Abbrechen** kannst du weiterarbeiten. Erst das bestätigte Verlassen verwirft alle offenen Eingaben. Speichere wichtige Entwürfe vor dem Neuladen des Browsers.

- **Dateien** lassen sich lesen, als Text bearbeiten und nach einer einmaligen Vorschau schreiben. Schreibformate sind TXT, MD, CSV, JSON und PATCH. Die Freigabe ist an Projekt und Sitzung gebunden, gilt 90 Sekunden und kann einmal verwendet werden. Bei geänderten Dateiinhalten verwirft der Dienst den Schreibversuch. Prüfe die Vorschau besonders beim Ersetzen. Es gibt keine automatische Dateiversionierung.
- **Anwendungen** laufen im isolierten Docker-Dienst `studio`. Er kann mit Poppler PDF-Text extrahieren, Markdown mit Pandoc konvertieren und mit `wc` Zeilen, Wörter und Bytes zählen. Laufende Verarbeitung lässt sich abbrechen. Die Oberfläche hat keinen Zugriff auf die Shell oder beliebige Programme des Hostsystems.
- **Browser** nutzt Chromium lokal für eine passive Leseansicht von HTML-Dateien. Der Dienst durchsucht sichtbaren Text und bietet lokale HTML-Links innerhalb des Projekts an. Er verwendet kein persönliches Browserprofil, keine Webseitenanmeldungen und keine aktiven Seitenprogramme. Die öffentliche HTTPS-Recherche bleibt ein separater Dienst.
- **Git** erzeugt aus dem ursprünglichen Text einer Projektdatei und dem geänderten Editorinhalt einen lokalen Unified Diff. Wähle den ursprünglichen Pfad ohne Leerzeichen und „Git-Patch erstellen“. Prüfe den Patch vor der Übernahme in eine Arbeitskopie. Der Dienst führt keine Repository-Skripte aus.

Öffne die vollständige Quelle mit **Datei lesen**. Der Dienst prüft ihren Stand vor der Patchvorschau und beim Bestätigen. Bei einer zwischenzeitlichen Änderung bleibt dein Entwurf im Editor. **Aktuellen Stand vergleichen** lädt den aktuellen Text der ursprünglichen Quelle in ein zweites, schreibgeschütztes Feld. Der Vergleich ändert die Patchgrundlage nicht. Sichere deinen Entwurf unter einem neuen Namen, öffne das aktuelle Original und übernimm nur deine beabsichtigten Änderungen.

### Optionaler GitHub-Zugang

Der gesamte Arbeitsbereich kann ohne GitHub betrieben werden. Nur wenn du einen externen Zugang möchtest, trägst du `B1_GITHUB_REPO` und `B1_GITHUB_BRANCH` in `.env` ein. Beispielwerte sind `B1-Mordred/B1-Home` und `main`. Der Branchname darf keinen Schrägstrich enthalten.

Mit `./b1 github-on` gibst du das konkrete Ziel im Terminal frei. `./b1 github-off` beendet den Adapter und entfernt die lokale Freigabe. Eine Änderung am Ziel erfordert erneute Freigabe. Öffentliches Lesen ist ohne Token möglich. Für private Inhalte oder Schreibzugriffe ein auf genau dieses Repository begrenztes Token in `.local/keys/github-token` ablegen. Dateirechte auf `600` setzen. Nur die benötigten Inhaltsrechte vergeben. Schlüssel wechseln, indem du den Adapter vor der Änderung ausschaltest und danach wieder aktivierst.

Die Oberfläche liest nach eigenem Auftrag einzelne Textdateien über die GitHub-API. Ein Export überträgt nach Bestätigung den gezeigten Text als MD, TXT oder PATCH unter `docs/b1-home/` auf einem neuen Branch. Prüfe den Export auf vertrauliche Daten. Filter können Geheimnisse übersehen. Der Export löst keinen Merge oder Schreibzugriff auf den Basisbranch aus. [JARVIS 3.0](JARVIS-3.md) bietet zusätzlich eine getrennt zu bestätigende Funktion für Entwurfs-PRs. Ein Branch kann auf GitHub vorhandene Workflows auslösen.

## 4 · Ausführbare Python-Skills

Eine wiederholt gestellte getippte Aufgabe mit erkannten Textoperationen kann im Leerlauf einen neuen Entwurf auslösen. Alternativ ein Ziel in „Python-Skills“ eingeben. Die lokale KI wählt Verarbeitungsschritte. Bei einem Ausfall greift die regelbasierte Zuordnung. Der Compiler erzeugt eigenständigen Python-Code aus maximal sieben zugelassenen Operationen wie Bereinigung, Sortierung, Duplikatentfernung, Spaltenauswahl und Zählen. Es gibt keinen allgemeinen Code-Upload.

**Beispiel für einen eigenen Skill** · „Liste aufräumen“ als Namen verwenden. Als Ziel „Duplikate entfernen und alphabetisch sortieren“ eingeben. Testeingabe mit drei Zeilen `B`, `A` und `B`. Erwartete Ausgabe mit zwei Zeilen `A` und `B`. Nach der Prüfung den Code ansehen und aktivieren.

Der Dienst `skill-lab` hat keinen Netzwerkzugang. Python läuft in einem getrennten Prozess mit Zeit- und Speichergrenzen. Nur Text gelangt hinein und wieder heraus. Der Dienst vergleicht Ergebnisse mit einer getrennten Referenzberechnung, festen Testfällen und früheren Beispielen. Das Websystem prüft das Ergebnis nochmals. Eine ungültige Ausführung kann die Version sperren und den Vorgänger reaktivieren. Neue Versionen mit gleichem Namen benötigen erneut Freigabe. Die rein beratenden [Ablauf-Skills](GEDAECHTNIS.md) werden weiterhin automatisch optimiert.

## 5 · Automatik und aktuelle Situation

Regeln können einmalig, im festen Intervall oder bei einer Dateiänderung, einem ausgefallenen Dienst oder dem Abschluss eines Auftrags auslösen. Unterstützt sind lokale Hinweise, Analyseaufträge, Projektfragen und bereits freigegebene Python-Versionen mit festem Texteingang. Automatik darf keine Dateien veröffentlichen, Rechte erteilen oder Aktionen bestätigen. Eine Endlosschleife aus Auftragsabschluss und neuem Analyseauftrag ist gesperrt.

Für **Dateiänderung** benötigst du die Freigabe **Wissen → Ordner freigeben** im selben Projekt und mindestens Stufe 2 für **Dateien**. Entfernst du den Index, zeigt **Automatik** die betroffenen eingeschalteten Regeln als **Ausgesetzt** an. Du kannst sie weiterhin pausieren oder löschen. Vorgemerkte Dateiänderungen verfallen beim Entzug der Freigabe. Nach erneuter Freigabe können neu erkannte Änderungen einschließlich des erneuten Einlesens eine Regel auslösen. Eine von dir pausierte Regel bleibt inaktiv.

Die Ausführung erfordert laufende B1-Dienste. Verpasste Intervalle werden zusammengefasst. Ein festes 24-Stunden-Intervall folgt der Zeitdauer, bei Zeitumstellungen kann sich die Ortszeit verschieben. Die Anzeige erfolgt in der Weboberfläche. Eine Regel wirkt auch nach Abmeldung oder während eines privaten Gesprächs weiter, bis sie pausiert oder gelöscht wird. Private Gesprächsinhalte gelangen nicht in diese Regeln.

Die Übersicht meldet unter anderem unlesbare Quellen, offene Aufgaben und wartende Entwürfe. Für eine konkrete Situation kannst du im Browser einmalig ein Fenster oder einen Bildschirm freigeben. Die Aufnahme endet nach dem ersten Bild. Tesseract erkennt lokal deutschen und englischen Text. Prüfe den Text und entferne bei Bedarf vertrauliche Teile vor „Situation einschätzen“. Bild und Ausgabe werden dabei nicht als dauerhafte Einträge gespeichert. Kein dauerhaftes Mitschneiden und keine Fernsteuerung des Desktops.

## Betrieb und Rechte

| Variable in `.env` | Voreinstellung | Auswirkung bei `false` |
| --- | --- | --- |
| `B1_WORKBENCH_ENABLED` | `true` | Schaltet den gesamten Arbeitsbereich einschließlich Hintergrundregeln ab |
| `B1_FILE_WRITES` | `true` | Sperrt Import und Schreiben im Projektordner |
| `B1_PYTHON_ENABLED` | `true` | Schaltet ausführbare Skills ab |
| `B1_AUTOMATION_ENABLED` | `true` | Stoppt Regeln und automatische Hinweise |
| `B1_SKILLS_ENABLED` | `true` | Schaltet beide Skill-Arten ab |
| `B1_MEMORY_ENABLED` | `true` | Schaltet Gedächtnis und Arbeitsbereich ab |

Die Umschaltung auf externe KI deaktiviert den Arbeitsbereich. Der private Modus sperrt den Zugriff aus dem jeweiligen Gespräch. Die Arbeitsdatenbank liegt mit SQLCipher verschlüsselt in `.local/state/memory.sqlite`. Die Archivfrist von 90 Tagen gilt nicht für Index, Aufträge, Regeln und Programme. Die Oberfläche hält je Projekt die letzten 100 Hinweise und 300 Protokolleinträge vor. Das Projektgedächtnis zu löschen entfernt auch die Arbeitsdaten aus der aktiven Datenbank. Die Originaldateien, separate Notizen, vorhandene Sicherungen und schon veröffentlichte GitHub-Inhalte bleiben bestehen. `./b1 backup` enthält die SQLite-Daten und Zugangsdaten. Sichere `.local/workspace` bei Bedarf gesondert.

`./b1 work-check` prüft mit synthetischen Beispielen Dokumente, Fundstellen, Beziehungen, lokale Anwendungen, OCR, Chromium, Python und Terminverarbeitung. Der Test berührt keine persönlichen Arbeitsdateien oder Datenbanken. Eine reale Bildschirmfreigabe, die Leistungsfähigkeit von Qwen4 und die Hardwareabnahme müssen auf B1 geprüft werden.

Beim Löschen nennt die Vorschau den Bestand und die Zahl ungelesener Hinweise im Projekt. Spätere Eingänge bleiben auch nach einer Bestätigung erhalten.

**Angezeigte als gelesen markieren** gilt nur für die in der Ansicht geladenen Hinweise. Sind diese inzwischen aus der Aufbewahrung gefallen, zuerst die Projektansicht aktualisieren.

Unter **Aufträge** zeigt die Übersicht die Gesamtzahl im Projekt. **Ältere Aufträge** lädt jeweils bis zu 50 weitere Ergebnisse. In **Automatik** zeigen **Ältere Hinweise** und **Ältere Aktionen** jeweils bis zu 30 weitere Einträge. Die Grenzen bleiben bei 100 Hinweisen und 300 Aktionen. Die Zahl ungelesener Hinweise umfasst das ganze Projekt. **Aktualisieren** beginnt wieder bei den neuesten Einträgen. Das separate Protokoll dient der Rücknahme.

Unter **Wissen** liest JARVIS beim Öffnen, über **Aktualisieren** und vor **Notiz einbeziehen** die Notizen neu ein. Ist die Auswahl inzwischen entfallen, wähle eine andere Notiz. Bei Verbindungsfehlern bleibt die Freigabe gesperrt.
