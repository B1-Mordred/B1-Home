# JARVIS auf B1 · Sprachmodus und Arbeitsmodus

Nach der [lokalen Anmeldung ohne Code](SPRACHDIALOG.md) startet JARVIS im Sprachmodus. Erst ein freigegebener Browsereingang mit aktiver Stimmprüfung startet das Mikrofon automatisch. **JARVIS** oben links öffnet den Schnellzugriff mit **Vollbild**. **Projekte** ersetzt den Einstieg „Arbeit“ aus älteren Anleitungen.

## Bedienung

| Ziel | So geht es |
| --- | --- |
| Sprechen | Auf das Mikrofon tippen, sprechen und erneut tippen. „Ich höre zu“ und die Welle zeigen die Aufnahme. Der Pegel stammt aus der laufenden Aufnahme. |
| Zuhören per Aktivierungswort | In **Einstellungen → Audio** das gewünschte Mikrofon auswählen. Bei aktiver Stimmprüfung sind Aktivierungswort und Vorlesen voreingestellt und getrennt abschaltbar. |
| Sprachstil und Stimme | **Einstellungen → Stimme & Persönlichkeit** öffnen. Sprechtempo am Bogen des Lichtrings oder am Regler ändern. Tonfall, Antwortlänge und Humor stehen direkt daneben. **Weitere Optionen** öffnet die Profildetails. Mit **Hörprobe** prüfen und **Übernehmen** wählen. [Aktivierungstext und weitere Stimmen](SPRACHDIALOG.md#stimme-und-persönlichkeit) |
| Tippen | **Tastatur** wählen oder im Sprachmodus direkt losschreiben. Auf schmalen Bildschirmen im Verlauf scrollen, unten die Nachricht eingeben und **Senden** antippen. Eingabe sendet, Umschalt + Eingabe erzeugt eine neue Zeile. |
| Antwort lesen | Den Antwortauszug oder **Gespräche** wählen. **Suchen** filtert das offene Gespräch lokal und aktualisiert die Treffer schon während einer Antwort. Mit **Escape** oder **Suche schließen** siehst du wieder alle Beiträge. Bei unterstützten Fragen zu JARVIS führt ein Link zur passenden Einstellung. |
| Verwalten | **[Verwaltung](VERWALTUNG.md)** öffnet die Suche nach System, Geräten, Inventar, Nutzern und Berechtigungen. **JARVIS → Inventar** führt direkt zur Suche im Bestand. |
| Arbeiten | **Projekte** öffnet fünf Gruppen um den Lichtring. Über den Projektnamen gelangst du zur bestehenden Projektwahl. In der Projektleiste mit Tab oder Umschalt+Tab vor- und zurückgehen. Mit Eingabe oder Leertaste öffnen. |
| Tag planen | **Mein Tag** zeigt die offenen Einträge chronologisch in Berliner Ortszeit. Einen Titel antippen, um zum Eintrag zu springen. Die Pfeile wechseln den Tag. **+ Termin** öffnet einen Entwurf für den gewählten Tag. |
| Räume bedienen | [Räume](RAUMPLAN.md) zeigt den Grundriss in 2D, 3D oder als Skizze. Raum auswählen und bei Bedarf **Raum öffnen** wählen. **Ebenen** steuert die Anzeige. Unter **Licht bedienen** sind Helligkeit und Farbe Zielwerte. **Licht einstellen** fordert die Änderung mit den bestehenden WLED-Freigaben an. Für die zusätzliche Kameraansicht muss der Kameradienst eingerichtet sein. |
| Zurück | Der kleine Lichtring und **JARVIS → Sprachmodus** führen direkt zurück. Escape schließt zuerst das offene Menü, den Dialog oder den Arbeitsbereich. Im reinen Sprachmodus verwirft Escape eine laufende manuelle Aufnahme. |
| Freigaben prüfen | Die gelbe Anzeige öffnet die anstehende Prüfung im Kontrollzentrum. Jede Ablage erfordert weiterhin ihre eigene Bestätigung. Die angezeigte Stufe führt zu den Autonomiegrenzen. |
| Stoppen | **Notstopp** oben rechts stoppt projektübergreifend. Beim Öffnen von **Projekte** liegt der Fokus auf der Überschrift. Mit Tab erreichst du **Projekt stoppen**. Diese Taste setzt das aktuelle Projekt auf Stufe 0. |
| Abmelden | **Einstellungen → Abmelden** wählen. |

Während **Aktualisieren** sind die belegten Projektaktionen abgedunkelt. Warte, bis die Schaltfläche wieder verfügbar ist, und löse die gewünschte Aktion dann einmal aus. JARVIS merkt keine Klicks vor. Projektstopp und Notstopp bleiben erreichbar.

Unter **Einstellungen → Notizen und Erinnerungen** gilt **Löschen** nur für den gewählten Eintrag. Der Entwurf im Eingabefeld und sein Termin bleiben dabei erhalten. Erst wenn du diesen Entwurf speicherst oder dich abmeldest, werden die Felder geleert.

Mit **In 15 Minuten** kannst du eine fällige Erinnerung verschieben. Prüfe vor dem Bestätigen den neuen Termin. Beim Zurückkehren in einen anderen Tab mit Erinnerungen wird die Liste aktualisiert.

Bei einer fälligen Erinnerung wähle **Quittieren** und bestätige den angezeigten Text und Termin. JARVIS entfernt nur den Termin. Der Text und bereits freigegebene Projektverweise bleiben erhalten. Nach dem Neuladen erscheint die Erinnerung nicht erneut. Die Aktion erfordert Schreibrechte für das Gedächtnis im aktuellen Projekt. Nach einem Projektwechsel oder Wechsel in ein privates Gespräch musst du die Vorschau neu anfordern.

Beim Wechsel bleibt das Mikrofon an derselben Stelle. Der Lichtring verkleinert sich und begleitet die Arbeit. Das Umschalten öffnet kein Mikrofon. Im gewöhnlichen Sprachchat erscheint die erkannte Frage nach Abschluss der Aufnahme. Während der Aufnahme zeigt JARVIS den Pegel. Bei geprüften Stimmprofilen zeigt die Konsole die vom Sprachdienst freigegebene Antwort. Die Animation pausiert bei verborgenem Tab. Die Systemeinstellung für reduzierte Bewegung schaltet die Animation und die Übergänge ab.

## Arbeitsbereiche und Dialoge

Über **Projekte** wählst du einen der 24 Arbeitsbereiche. Die verfügbaren Einträge hängen vom Projekt und den eingerichteten Diensten ab. Neben **Mein Tag**, **Räume**, **Werkstatt** und **Maßvergleich** haben die weiteren 20 Ansichten jeweils eine Übersicht mit direkten Sprüngen zu den Bedienelementen. Auf schmalen Anzeigen steht die Übersicht oben. Die Sprungziele lassen sich seitlich verschieben oder mit der Tabulatortaste erreichen.

| Gruppe | Weitere Ansichten | Beispiele für die Übersicht |
| --- | --- | --- |
| Mein Alltag | Persönliche Autonomie, Standort | Erreichte Meilensteine, ausgewählter Standort |
| Zuhause | Sehen, Geräte, Arbeitsplatz, Inventar | Bildauswahl, Geräte je Bereich, Phasen und Terminals, Fehlmengen in der Auswahl |
| Projektarbeit | Projektassistenz, Wissen, Recherche | Arbeitsschritte, erfasste Quellen, aktive Beobachtungen |
| Automatik | Abläufe, Aufträge, Eigeninitiative, Automatik, Werkzeuge, Python-Skills, Anwendungen | Schritte im Entwurf, Auftragsstatus, aktive Regeln und Dateitypen |
| System | Kontrollzentrum, Autonomie, Protokoll, System | Offene Aufträge, Projektstufe, Rücknahmeoptionen, CPU- und GPU-Auslastung |

Ein Sprung öffnet den passenden Abschnitt und verschiebt den Fokus. Die Sprachdiagnose erreichst du über **Stimmen → Diagnose**. Eine Aufnahme, Buchung oder Geräteaktion benötigt weiterhin die vorgesehene Bedienung und Freigabe. Unter **Autonomie** zeigt die Skala den Entwurf. Die aktive Stufe steht im Text. Der Filter blendet Werkzeuge aus, behält ihre Werte und zeigt an, wie viele Änderungen gerade ausgeblendet sind. Der Filter im **Protokoll** durchsucht die bereits geladenen Einträge.

**Einstellungen → Gedächtnis & Skills** führt zur Projektwahl, zu den Erfahrungen und zur Suche. Die Rückfragen für Stimmprofile und den Lernmodus zeigen die Folgen vor der Bestätigung. Escape bricht ab. Für **System → Lernmodus** bleiben Code und Projektfreigabe erforderlich. Die Balken in der Auswertung beziehen sich auf die gespeicherten Vorgänge. Ein Strich bei der Systemauslastung steht für einen fehlenden Messwert.

### Werkstatt im Arbeitsmodus

| Ansicht | Was du ablesen und öffnen kannst |
| --- | --- |
| Projektzwilling | Anzahl der Einträge und Bezüge. Wähle ein Ausgangsmaß, um den gespeicherten Wert und seine direkten Abhängigkeiten zu sehen. **Erster Bezug** führt zum ersten betroffenen Eintrag. |
| Lernstudio | Die Anzeige folgt den Schritten Vorführen, Testen und Freigeben. Änderungen am Beispiel machen die Testfreigabe ungültig. Der Dialog-Lernmodus bleibt davon unabhängig. |
| Mein Profil | Die Übersicht wechselt mit dem ausgewählten Profil und zeigt die Anzahl der gespeicherten und überfälligen Angaben. |
| Diagnose | Die Anzeige zeigt CPU-Last, freien RAM und die Zahl der bereiten Dienste beim letzten Laden. **Laufzeiten** führt zu den gemessenen Werten. |

Ein kleiner pulsierender Punkt begleitet Ladevorgänge. Bei reduzierter Bewegung steht er still. Ein offener Kreis kennzeichnet eine leere Auswahl. Fehlermeldungen zeigen die betroffene Stelle und den nächsten Schritt. **Aktualisieren** ruft den aktuellen Projektstand erneut ab.

## Farben des Lichtrings

Im Sprach- und Arbeitsmodus gilt die erste zutreffende Zeile. Zuhören, Nachdenken und Sprechen verändern die Bewegung des Rings. Die Farbe zeigt weiterhin den Betriebsmodus.

| Farbe | Betriebsmodus | Wann er gilt |
| --- | --- | --- |
| Grau, Ring steht | Notstopp | Der projektübergreifende Notstopp ist aktiv. |
| Rot | Alarmmodus | Im aktuellen Projekt liegt ein ungelesener Raumhinweis zu einer ungewöhnlichen Beobachtung vor. Unter **Projekte → Automatik** kannst du die Hinweise prüfen und als gelesen markieren. |
| Orange | Lernmodus | Der [Lernmodus für Dialoge](LERNMODUS.md) läuft im aktuellen Projekt und dieser Browser ist dafür freigegeben. |
| Grün | Ruhemodus | Die eingestellte Ruhezeit oder **1 Stunde Ruhe** unter **Projekte → Eigeninitiative** ist aktiv. |
| Blau | Normalmodus | Keiner der obigen Zustände ist aktiv. |

Tippe unter dem Ring auf **Lernmodus aktiv**, um die Freigabe und die Laufzeit zu prüfen oder den Projektlauf zu stoppen. Bei einem Alarm bleibt der kurze Hinweis erreichbar. **Lernmodus pausiert** bedeutet, dass der Projektlauf in diesem Browser keine Dialoge erfasst.

Nach einem Stopp, dem Ablauf der Laufzeit oder dem Entzug der Freigabe gilt automatisch wieder die passende Farbe. Änderungen in anderen Browsern erkennt die Konsole bei der nächsten lokalen Statusabfrage, normalerweise nach spätestens sechs Sekunden.

## Projektmodelle ansehen

**Projekte → Projektarbeit → Werkstatt** öffnet das erste passende Modell im Überblick. Verknüpfte Baugruppen stehen vorn. Über den Dateinamen wechselst du das Modell. Die automatische Auswahl berücksichtigt die ersten 500 Projektdateien und die Verknüpfungen des Projektzwillings. Weitere Dateien kannst du unter **Automatik → Anwendungen → Dateiablage** suchen und über **3D-Ansicht in der Werkstatt** öffnen.

Nach dem erfolgreichen Speichern aus **Anwendungen** oder **Abläufe** öffnet JARVIS das neu erzeugte Modell automatisch, sofern du noch in derselben Ansicht bist. Bei mehreren CAD-Schritten öffnet sich die erste geeignete Ausgabe. Für die Vorschau benötigen Projekt, Werkstatt, Gedächtnis, Dateien und CAD jeweils mindestens Stufe 2. Das Öffnen ändert weder die Datei noch den Projektzwilling. Die farbige Kontur markiert das gewählte Teil. Die Oberflächenfarbe ist eine Darstellungshilfe und gibt kein Material vor.

| Bedienung | Wirkung |
| --- | --- |
| Modell ziehen oder Pfeiltasten | Dreht die Ansicht. Zum Verschieben beim Ziehen Umschalt gedrückt halten. |
| Mausrad, zwei Finger oder Plus und Minus | Vergrößert oder verkleinert das Modell. Doppelklick, Taste 0 oder die Rücksetztaste passen es wieder ein. |
| Bauteil antippen oder in der Liste auswählen | Zeigt seine Abmessungen an. |
| **Zerlegt** | Trennt mehrere Teile entlang der Achse mit der größten Verteilung. Achse und Abstand sind einstellbar. Die Reihenfolge ist eine Ansichtshilfe und legt keine Montagefolge fest. |
| **Schnitt** | Blendet Geometrie vor der Schnittebene aus. Den Regler für die Tiefe verschieben. **Montiert** setzt die Darstellung zurück. |
| **Ansicht als PNG** | Speichert das aktuelle Bild lokal. |
| **Ansicht anheften** | Übernimmt Bauteil, Blickwinkel, Zoom, Schnitt oder Explosion aus der Modellvorschau in ein interaktives Fenster im Sprachmodus. |

Im angehefteten Fenster kannst du die Baugruppe unabhängig weiter untersuchen. **Oben** wechselt zur Draufsicht. Die Kopie behält den beim Anheften geladenen Stand. Für einen geänderten Dateistand die Werkstatt neu laden und die Ansicht erneut anheften. Text und Prüfberichte bleiben Textkopien. Ziehe die Titelleiste oder nutze dort die Pfeiltasten zum Verschieben und Umschalt mit Pfeiltasten für die Größe. Bei mehr als fünf Fenstern schließt die älteste Kopie. Schließen, Abmelden, Projektwechsel, geänderte Projektfreigaben und Stopp räumen die betroffenen Kopien ab.

Unter **Automatik → Abläufe → CAD-Baugruppe und technische Unterlagen** passen sich die neun Ausgabeformate der verfügbaren Breite an.

| Quelle | Dargestellte Geometrie |
| --- | --- |
| B1-JSON, von B1 erzeugtes SCAD und FCStd mit B1Spec | Bis zu 24 benannte Teile mit Bohrungen, Ergänzungen und Ausschnitten. Die Maßliste bezieht sich auf die Grundkörper. Bei FCStd liest JARVIS ausschließlich die gespeicherte B1-Beschreibung. Für extern bearbeitete Modelle den aktuellen Stand als STEP exportieren. |
| STEP und STP | Der lokale Anwendungsdienst liest bis zu 64 Volumenkörper ein. Die Anzeige nennt ihre achsenparallelen Hüllmaße in Millimetern. |
| STL | Die Vorschau nimmt Millimeter an. Getrennte, geschlossene Netze können einzeln angezeigt werden. Das Dateiformat liefert keine zuverlässige Bauteilstruktur. Bei offenen oder mehr als 64 Teilnetzen bleibt das Modell zusammen. |

Ein einzelner Körper lässt sich drehen, vergrößern und schneiden. **Zerlegt** bleibt in diesem Fall deaktiviert. Die Eingabegrenze beträgt 8 MiB je Datei. Für STEP und STL gilt zusätzlich eine Obergrenze von 150.000 Dreiecken. Bei B1-Montageberichten zeigen DOCX und PDF die Grundkörper und Bohrungen als statische Draufsichten in der blauen Normalfarbe. Für Interaktion das Modell in der Werkstatt öffnen.

## Maßvergleich ausprobieren

1. **JARVIS → Maßvergleich** wählen. Ohne verknüpfte Baugruppe öffnet **Beispiel ansehen** ein lokales Anschauungsmodell. Dessen Werte bleiben vom Projekt getrennt.
2. Für eigene Daten unter **Projekte → Werkstatt → Projektzwilling** eine B1-Baugruppe aus dem Projektordner über **Maße einlesen** verknüpfen und die Vorschau bestätigen. Den gewünschten Sollwert im Zwilling setzen. Projekt, Werkstatt, Gedächtnis, Dateien und CAD brauchen mindestens Stufe 2.
3. **Maßvergleich** öffnen, gegebenenfalls die Datei wählen und zwischen Bauteilen und Maßen wechseln. Die erste Abweichung ist vorausgewählt. Das Modell mit Maus, Touch oder Pfeiltasten drehen. Die orange Linie markiert das gewählte Maß.
4. **Quelle** erklärt den Bezugsstand. **Bericht** lädt alle verglichenen Maße als UTF-8-Text lokal herunter.

**Soll** stammt aus dem Projektzwilling. **Ist** ist das Nennmaß des Grundkörpers in der verknüpften CAD-Datei vor Bohrungen, Ergänzungen und Ausschnitten. Die Differenz ist Ist minus Soll. Eine reale Werkstückmessung erfordert separate Messdaten. Die Vorschau dient zur Orientierung. Beim Laden prüft B1 Projekt, Rechte, Modellversion und Dateiprüfsumme. Ändert sich die Datei, die Maße neu einlesen und die Sollwerte prüfen. Der Vergleich selbst verändert weder Datei noch Zwilling.

## Navigation per Stimme

Für die geprüfte [Sprechererkennung](JARVIS-4.1.md) am lokalen Browser unter **Stimmen** dem Profil für diesen Eingang „Persönliche Werkstatt und Navigation“ erlauben. Das Profil und die Grenzen für Projekt, Sprachbefehle, Werkstatt und Gedächtnis müssen Stufe 3 zulassen. Der Maßvergleich erfordert zusätzlich das Stimmrecht „Projektwissen“ und die oben genannten Werkzeugrechte.

- „Öffne den Arbeitsmodus.“
- „Zeig mir den Maßvergleich.“
- „Zeig mir den Maßvergleich für TeSeek Mini.“ funktioniert nur im bereits ausgewählten Projekt TeSeek Mini.
- „Zurück zum Sprachmodus.“

Diese Befehle öffnen ausschließlich Ansichten im autorisierten Browser. Sie wechseln weder das Projekt noch die Berechtigungen. Die manuelle Navigation bleibt unabhängig von der Sprechererkennung verfügbar.

## 3D am Raumterminal

Für interaktive 3D-Ansichten das Profil **Vollterminal** wählen. Das [Kompaktprofil für ESP32-S3](TERMINALS.md) überträgt für die Modellanzeige nur den Namen und die Maße des ersten Bauteils.

1. Im **Projektzwilling** die Maße einer B1-Baugruppe einlesen. Das Terminal unterstützt hier die verknüpfte B1-Geometrie aus JSON, SCAD oder FCStd mit B1Spec. STEP- und STL-Netze bleiben in der Werkstatt und in angehefteten Fenstern der Hauptkonsole.
2. Unter **Arbeitsplatz** das [Sprachterminal](JARVIS-7.5.md#verteilte-intelligente-raumterminals) koppeln, den Spracheingang freigeben und **Stand übergeben**. Für ein einzeln genutztes Terminal folgt der Ring dem Alarm-, Lern-, Ruhe- oder Normalmodus des aktiven Projekts. Orange gilt nur bei aktivem Dialog-Lernmodus mit Zustimmung der übergebenden Sitzung. Das Terminal bekommt einen Moduswert. Lernprotokolle und die Steuerung des Lernmodus bleiben auf B1.
3. Unter **Projektassistenz → Raumausgabe** das Ziel und die verknüpfte Baugruppe wählen. **3D-Modell freigeben** prüfen und am B1 bestätigen. Die Freigabe gilt fünf Minuten und überträgt für sich allein noch keine Geometrie.
4. Am Terminal „Zeig mir das Modell“ oder „Zeig mir die Zeichnung“ sagen. B1 prüft die Stimme sowie die [persönlichen Rechte](JARVIS-10.0.md), den Arbeitsstand und die Datei. Die Anzeige erhält die Bauteilnamen und die Geometrie. Drehen, Zoomen, Draufsicht, Bauteilauswahl, Zerlegen und Schnitt funktionieren direkt am Display. **Schließen** löscht die Ansicht vorzeitig.
5. Die Anzeige endet nach spätestens 30 Sekunden oder früher mit Ablauf der Freigabe. Die regelmäßige Abfrage auf B1 erkennt einen geänderten Dateistand, Widerruf oder eine neue Übergabe. Sie verlängert die Anzeigezeit nicht. Bei einer neuen Übergabe die Baugruppe erneut freigeben. Beim Ausblenden der Seite oder Verbindungsverlust wird die Anzeige geleert.

Gemeinsam genutzte Terminals und reine Raumdatenanzeigen bleiben blau und erhalten keine CAD-Geometrie. Der vorhandene LAN-Zugang liefert den lokalen 3D-Betrachter mit aus. Die Anzeige benötigt weder weitere Container noch einen externen Dienst.

## Update auf B1

Für die Konsole **web und studio** gemeinsam aktualisieren. Bei bereits eingerichteten Raumterminals zusätzlich das **Terminal-Gateway** neu bauen. Für ältere Stände zuerst die [Aktualisierung auf 6.0](JARVIS-6.md#update-auf-b1) beachten. Vor dem Update laufende Arbeiten beenden, den Arbeitsbaum prüfen und die bestehende Sicherung aktuell halten.

```sh
git pull --ff-only
./b1 test
docker compose -p b1-home -f compose.yaml -f stack.yaml --profile cognitive build studio
./b1 browser-test
./b1 offline
./b1 smoke
```

Bei **eingerichteten Raumterminals** ersetzt `./b1 terminals-install` den separaten Studio-Bau und aktualisiert auch das Gateway mit dem gemeinsamen Ring und dem lokalen 3D-Betrachter. Für den Start anstelle von `./b1 offline` den bisherigen [Startbefehl für Raumterminals](JARVIS-7.5.md) verwenden, zum Beispiel `./b1 offline-terminals` oder `./b1 offline-devices-terminals` mit Sensoren. Die gekoppelten Anzeigen anschließend neu laden. Die Terminalansicht übernimmt keine Verwaltungsrechte oder Lernfreigaben des Hauptbrowsers.

Für bereits freigegebene Kameras im LAN ohne Raumterminals beim Start `./b1 offline-cameras` wählen. Anschließend [JARVIS auf B1](http://127.0.0.1:8787/) neu laden.

**Offline-Betrieb**. Der Webcontainer liefert die Bedienelemente, Symbole, Animation und 3D-Vorschau selbst aus. Der Ring nutzt Canvas, die 3D-Vorschau einen lokalen Web Worker. Es gibt keine zusätzlichen Pakete oder externen Schrift-, Grafik- und KI-Dienste für diese Oberfläche. Der Browser-Test läuft mit simulierten Diensten im Docker-Netzwerkmodus `none`.

**Update ohne Netz auf B1**. Git-Abruf und erstmaliger Image-Bau können Netzwerkzugriff benötigen. Für ein bereits eingerichtetes, getrenntes B1 den Quellstand und die daraus gebauten und geprüften Images vorab übertragen. Auf dem Build-Rechner mit `docker image save -o b1-werkstatt.tar b1-home-web:3 b1-home-studio:3` exportieren, auf B1 mit `docker image load -i b1-werkstatt.tar` laden. Danach mit dem passenden Quellstand `./b1 offline` und `./b1 smoke` ausführen. Bei einem System mit Raumterminals auch `b1-home-terminals:2` in den Export aufnehmen und beim Start das passende Terminalprofil wählen. Die übrigen Images und Modelle müssen auf B1 bereits vorliegen.

## Funktionsprüfung nach dem Update

- Nach dem Start im bisherigen Offlineprofil das Hauptfenster und das Terminal neu laden. Den lokalen Verbindungsstatus sowie die Kopplung prüfen.
- An einem Testprojekt mit mindestens zwei Teilen den Schnitt einstellen, anheften und das Fenster im Sprachmodus drehen. **Zerlegt** aufrufen und den Abstand ändern. Bei Projektwechsel muss die Kopie verschwinden.
- Auf dem Smartphone die CAD-Ausgaben in beiden Ausrichtungen öffnen. Alle Formatnamen und Kontrollkästchen müssen ohne seitliches Verschieben erreichbar sein.
- An einem einzeln genutzten Sprachterminal mit übergebenem Arbeitsstand den Lernmodus in der B1-Sitzung aktivieren und beenden. Ohne Alarm wechselt der Ring nach Orange und anschließend zur aktuell gültigen Farbe. Vorhandene Ruhezeiten dabei berücksichtigen.
- Das Modell freigeben und per Stimme abrufen. Touch-Zoom und Schnitt prüfen. **Gemeinsam genutzt** am B1 bestätigen. Nach der nächsten Statusabfrage müssen Modell und privater Farbhinweis verschwunden sein. Ein weiterer Abruf bleibt gesperrt.

Der lokale Browser-Test deckt die Ansichten mit synthetischen Daten ab. Für das gebaute Gateway-Image prüft `docker run --rm --network none b1-home-terminals:2 unittest checks.terminals_docker` zusätzlich die TLS-Grenze und die freigegebenen Dateien.

## Termine und Bestätigungen

Unter **Mein Tag** vor dem Speichern der Serie den ersten tatsächlichen Termin prüfen. Er kann wegen Wochentag, Ausnahme oder Zeitumstellung vom Serienbeginn abweichen. Bleibt bis Ende 2099 kein gültiges Vorkommen, Serienende, Wochentage oder Ausnahmen anpassen. Auch bei überlappenden Terminen richtet sich der Vorlauf nach jedem einzelnen Beginn. Bei unveränderter Serie bleibt der zuletzt gemeldete Beginn über einen Neustart erhalten.

Beim erneuten Öffnen eines Bestätigungsdialogs stehen der Titel und der Anfang der Vorschau wieder oben. Vor dem Löschen das Projekt, die betroffenen Einträge und den gesamten Hinweis lesen.
