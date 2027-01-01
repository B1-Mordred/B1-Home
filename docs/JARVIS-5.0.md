# JARVIS 5.0 · Eigeninitiative auf B1

**Nach dem Update ist die Eigeninitiative pausiert.** Du kannst JARVIS in jedem Projekt getrennt einrichten. Die erste Auswahl ist eine Simulation auf Stufe 2. Die Auswertung läuft regelbasiert im vorhandenen Webcontainer auf B1. Sie benötigt weder ein weiteres Modell noch einen externen Dienst. Du kannst alle Funktionen für Ziele, Termine und Aufgaben ohne Mikrofon und Kamera nutzen.

## Update auf B1

Für eine Erstinstallation zuerst [B1 einrichten](../README.md). Für ein Update von 4.5 die lokale Konfiguration sichern und den Schlüssel `.local/vault/master` getrennt aufbewahren. Beende aktive Stationen über **Stimmen → Sofort sperren** und einen laufenden ALSA-Listener mit `./b1 listener-off`. Prüfe vor dem Update die lokalen Änderungen. Im bestehenden Checkout mit lokalem KI-Profil und sauberem Arbeitsbaum auf `main` ausführen.

```sh
git status --short
./b1 stop
git pull --ff-only
./b1 configure
./b1 test
./b1 backup
./b1 browser-test
```

Der einmalige Bau und die Tests können Internet für Images und Pakete brauchen. Bei Sprachstationen die Images mit `./b1 speakers-install` aktualisieren, bei eingerichteten Kameras stattdessen `./b1 cameras-install`. Der Kameraaufbau umfasst auch die Sprachdienste. Für einen reinen Offline-Start nach der Einrichtung ausführen.

```sh
./b1 offline
./b1 smoke
```

Mit bereits zugelassenen LAN-Kameras verwende `./b1 offline-cameras` anstelle von `./b1 offline`. Die Kamera-Verbindungen benötigen das lokale Netz. Beide Offline-Starts schalten die externen Adapter und die Websuche ab. Die Eigeninitiative benötigt keinen Zugriff auf GitHub, Mailserver, Cloud-KI, Docker-Socket oder Host-Shell.

**B1 ohne Internet aktualisieren.** Übertrage den geprüften Quellstand und die passenden Images von einem vorbereiteten Linux-amd64-Rechner. Für das vollständige Profil mit Sprache und Kameras ergänzen die folgenden Images den [Offline-Bestand](BETRIEB.md#offline-import). Bei kleinerem Profil nur die dort gebauten Dienste exportieren. Die Eigeninitiative selbst ist Teil von `b1-home-web:3`.

```sh
docker image save -o b1-50.tar b1-home-web:3 b1-home-voice:1 b1-home-cameras:4
```

Auf B1 die Dienste wie oben anhalten, den Quellstand übernehmen, `docker image load -i b1-50.tar`, `./b1 configure` und `./b1 backup` ausführen. Anschließend den passenden Offline-Start wählen. Bau und Browserprüfung können auf dem vorbereiteten Rechner mit Testdaten erfolgen. Schlüssel, Anmeldecodes, Stimmprofile und private Projektinhalte verbleiben auf B1.

## Erste Probe

Mit aktivem Adminzugang kannst du **Einmal testen** auch auf Projektstufe 0 wählen, wenn die lokale Eigeninitiative verfügbar ist. Die Probe speichert keine Entscheidung und startet keinen laufenden Dienst. Bereits gespeicherte Regeln, Gerätedaten und Zeitaufträge behalten ihre Grenzen. Für eine fortlaufende Simulation oder den Aktivbetrieb gelten die folgenden Schritte.

1. Melde dich auf B1 an. Wähle ein Testprojekt außerhalb eines privaten Gesprächs. Prüfe unter **Arbeit → Autonomie** die Grenzen für Projekt, Eigeninitiative, Regeln, Kalender sowie Aufgaben und Entscheidungen. Für diese Probe genügt Stufe 2.
2. Unter **Arbeit → Eigeninitiative → Freigaben und Verhalten** die **Simulation** beibehalten, **Termine und Fristen vorausschauen** auswählen und **Einmal testen** drücken. Dieser Test zeigt mögliche Vorschläge, ohne Einstellungen oder Entscheidungen zu speichern.
3. Über **Freigabe prüfen** die Vorschau lesen und am Gerät mit dem lokalen Anmeldecode bestätigen. Die laufende Simulation schreibt unter **Entscheidungen und Rückmeldungen** mit, welche Aktion anstünde. Sie sendet keine Hinweise, spielt keinen Ton und ändert weder Termine noch Aufgaben. Freigegebene Nutzungs- und Speicherstatistiken können bereits in der Simulation entstehen.
4. Unter **Langfristiges Ziel anlegen** beispielsweise „Montierung prüfen“ eingeben, als Schritte „Maße vergleichen“ und „Probelauf vorbereiten“ in getrennte Zeilen schreiben. Zieldatum in der Zukunft wählen und **Hinweis** bestätigen. Einmal testen oder nach dem nächsten Durchlauf **Aktualisieren** wählen. Laufende Termine, Ruhezeiten oder hohe Last können die Entscheidung zurückstellen.
5. Mit **Warum hast du das gemacht?** die letzte Entscheidung ansehen. Erst wenn die Vorschläge passen, **Aktivbetrieb** wählen und die Liste der dann wirksamen Regeln und Profile erneut bestätigen. Die erste echte Entscheidung kann unmittelbar nach der Freigabe erfolgen. Simulation und Aktivbetrieb führen getrennte Zähler und Entscheidungen.

## Autonomiestufen

Die kleinste zutreffende Grenze gilt. Dazu gehören `B1_AUTONOMY_MAX`, Projekt, Werkzeug, Eigeninitiative, Regel und gegebenenfalls Stimmprofil, Rolle und laufende Gerätefreigabe. Ein Ziel auf Stufe 4 bleibt bei einer niedrigeren Freigabe gesperrt. Weder Bewertungen noch Modellantworten können Rechte erhöhen.

| Stufe | Was JARVIS im Projekt tun darf |
| --- | --- |
| 0 · Beobachten | Eigeninitiative ruht. Laufende Regeln können gestoppt werden. |
| 1 · Entwerfen | Auf Anforderung mögliche Schritte einmalig anzeigen. Die passenden Leserechte müssen vorliegen. |
| 2 · Kontrolliert | Nach bestätigter Einrichtung Hinweise im Projekt hinterlegen und Routinen vorschlagen. Du bestätigst das Übernehmen einer Routine und startest vorbereitete Aufträge selbst. |
| 3 · Rücknehmbar | Für einzeln bestätigte Ziele und Routinen lokale Aufgaben erstellen. Unter **Arbeit → Protokoll** kannst du unveränderte Einträge innerhalb von sieben Tagen zurücknehmen. |
| 4 · Erweitert | Für ausdrücklich ausgewählte Ziele freie Fokuszeit reservieren oder eine Aufgabenfolge fortführen. Optional ein neutrales Raumsignal ausgeben oder bei einem Engpass eine ausgewählte Analyseregel pausieren. Jede dieser Möglichkeiten benötigt eine eigene Auswahl. |

Für den Hintergrundbetrieb müssen `B1_WORKBENCH_ENABLED`, `B1_MEMORY_ENABLED`, `B1_AUTOMATION_ENABLED` und `B1_INITIATIVE_ENABLED` in `.env` aktiv sein. Die Vorgabe ist jeweils `true`. `B1_INITIATIVE_ENABLED=false` deaktiviert die Funktion beim nächsten Start des lokalen Webdienstes. Bei externer KI ist der lokale Arbeitsbereich gesperrt. Die lokal gespeicherten Freigaben bleiben für den nächsten lokalen Start erhalten. Nach einer Änderung der Projekt- oder Werkzeugrechte die Freigabe neu prüfen.

## Phasen 15.1 bis 15.10

| Phase | Funktion und prüfbares Verhalten |
| --- | --- |
| 15.1 Eigeninitiative | JARVIS sortiert Vorschläge nach Dringlichkeit, prüft die Freigaben und wählt höchstens eine Aktion je Projekt und Durchlauf. Die Oberfläche zeigt auch Gründe für eine Pause. |
| 15.2 Gewohnheiten erkennen | Nach Einwilligung zählt JARVIS wiederkehrende manuelle Vorgänge. Ab drei verschiedenen Tagen zur gleichen Stunde in vier Wochen erscheint ein Vorschlag. Bei wiederholten XLSX-Quellenvergleichen kannst du einen neuen Auftrag entwerfen. |
| 15.3 Vorausschauende Planung | JARVIS prüft die Auslastung und Fristen. Für einen bevorstehenden Termin in den nächsten 24 Stunden zeigt er die Zahl offener verknüpfter Punkte. Ein Klick bereitet den Termin mit freigegebenen lokalen Quellen vor. |
| 15.4 Langfristige Ziele | Bis zu 16 geordnete Schritte mit Zeitbedarf und einem Zieltermin innerhalb der nächsten 366 Tage. Optional wartet JARVIS auf eine bestimmte Datei im freigegebenen Projektindex. Bei knapper Zeit warnt er vor der Frist. |
| 15.5 Situationsgerechte Kommunikation | Termine, Ruhezeiten, Gespräche, Akkubetrieb und Systemlast beeinflussen die Zustellung. Ein neutraler Hinweis im Raum setzt eine gesonderte Freigabe voraus. |
| 15.6 Persönliche Routinen | Morgenüberblick, Arbeitsbeginn, Tagesabschluss, Fristen, Terminvorbereitung, Ergebnisprüfung oder eigene Erinnerung. Täglich, montags bis freitags oder am Wochenende. |
| 15.7 Dynamische Automatisierung | Freie Kalenderzeiten und Abhängigkeiten werden vor der Aktion neu geprüft. Bei einer Aufgabenfolge gibt erst die unverändert abgehakte Aufgabe den nächsten Schritt frei. JARVIS liest den neu gespeicherten Eintrag zurück und prüft die Werte. |
| 15.8 Selbstüberwachung | Lokale Dienstzustände und freier Speicher im Arbeitsbereich. Eine Verbrauchsprognose warnt frühzeitig. Bei einem bestätigten Engpass kann eine vorher gewählte Analyseregel pausieren. |
| 15.9 Selbstreflexion | JARVIS kennzeichnet Aufträge mit fehlender Prüfung, abweichenden Quellenwerten oder offenen Fehlern. Für eine Entscheidung zeigt er Anlass, Priorität, Stufe, Werkzeugrechte und Ergebnis. Rückmeldungen verändern die Gewichtung von Hinweisen. |
| 15.10 Persönlichkeitsmodell | Pro Projekt und optional je zugelassener Stimme lassen sich Ansprache, Antwortlänge und dezenter Humor für den lokalen Chat einstellen. Die Auswahl besteht aus festen Optionen und beeinflusst keine Freigabe. |

## Grenzen der Automatik

- **Zeit und Aufmerksamkeit.** Voreingestellt sind 22 bis 7 Uhr Ruhezeit, vier Entscheidungen pro Tag und mindestens 30 Minuten Abstand je Projekt. Die Grenzen sind auf 1 bis 12 Entscheidungen und 5 bis 720 Minuten einstellbar. Gleiche Anfangs- und Endstunde schalten die tägliche Ruhezeit aus. Die Zeiten beziehen sich auf Berlin. Ein laufender Termin mit Uhrzeit, ein Sprachgespräch oder eine aktive Last- oder Akkusperre stellt die Ausgabe zurück. Ganztägige Kalenderblöcke lösen keine ganztägige Sprechpause aus.
- **Umfang.** Bis zu 32 Ziele und Routinen je Projekt. Ein Routinentermin ist ab seiner Uhrzeit für eine Stunde gültig. JARVIS prüft die Projekte reihum, höchstens vier pro Durchlauf mit mindestens 15 Sekunden Abstand. Dauert die Auswertung eines Projekts länger als 350 Millisekunden, wird die Entscheidung vor der Ausführung zurückgestellt. Die Funktion ist kein zeitkritischer Alarmdienst.
- **Planung.** Fokuszeiten berücksichtigen Arbeitszeiten, Puffer, bestehende Termine und das Zieldatum. Ohne freien Platz im Suchzeitraum von 15 Tagen schlägt JARVIS eine Prüfung vor. Veränderte Aufgaben lassen sich nur manuell als Zielschritt abschließen. Ein zurückgenommener Eintrag für einen Zielschritt wird auch nach Ablauf der Historie nicht automatisch erneut angelegt. Änderungen bleiben in der lokalen Aufgaben- und Kalenderablage. Es gibt keinen automatischen Versand oder Kalendersync.
- **Systemzustand.** Weniger als 2 GiB freier Platz im Arbeitsbereich oder ein bei zwei aufeinanderfolgenden Prüfungen ausgefallener Dienst können einen Hinweis auslösen. Die Prognose schätzt aus mindestens vier Messwerten über mindestens sechs Stunden, wann 1 GiB Reserve erreicht wäre. Sie warnt bei einem Horizont von höchstens sieben Tagen. Die Schätzung allein pausiert keinen Dienst. Für eine automatische Reaktion auf einen Engpass wählst du auf Stufe 4 genau eine wiederkehrende Regel vom Typ **Analyse** oder **Projektfrage**. Du kannst sie unter **Automatik** wieder aktivieren. JARVIS löscht keine Dateien und startet keine Container oder Hostprozesse neu.
- **Qualität.** Die Auftragsprüfung berücksichtigt die letzten zwölf beendeten, nicht abgebrochenen Aufträge der vergangenen sieben Tage. Sie wertet vorhandene Status- und Prüfergebnisse aus. Fachliche Richtigkeit muss bei wichtigen Ergebnissen separat geprüft werden. Der XLSX-Entwurf verwendet den vorhandenen [Quellenvergleich](JARVIS-2.md) auf Stufe 2 über alle indizierten Projektquellen. Vorhandene Auftragsentwürfe bleiben erhalten. Ausführung erst mit **Auftrag starten**.

Das einstündige Nachholfenster gilt auch über Mitternacht. Für eine Freitagsroutine um 23:45 Uhr bleibt am Samstag bis unmittelbar vor 00:45 Uhr Zeit. Der geplante Tag verhindert einen doppelten Lauf. Ruhezeit, Budget und Freigaben gelten zum Zeitpunkt der Ausführung. Doppelte und ausfallende Uhrzeiten bei der Zeitumstellung werden ausgelassen.

Die Auswahl prüft alle erkannten Fristrisiken. Bereits gemeldete Fälle verdecken keine späteren Fristen. Tagesgrenze und Mindestabstand gelten auch bei vielen offenen Aufgaben.

Morgenüberblick und Terminroutine nennen beim nächsten Termin den lokalen Tag und die Uhrzeit. Bei ganztägigen Terminen entfällt die Uhrzeit.

Für direkt anschließende oder überlappende Besprechungen gibt es einen gemeinsamen Vorbereitungshinweis vor dem ersten Termin. Die Vorbereitung mit lokalen Quellen öffnet den ersten Termin der Folge mit offenen Punkten. Freie Lücken trennen die Hinweise. Laufende Besprechungen bleiben ungestört.

Bei der Fristprüfung zählen freie Minuten und bereits für den aktuellen Schritt reservierte Fokuszeit getrennt. Nur der noch bevorstehende, konfliktfreie Anteil vor der Frist zählt, höchstens bis zum Bedarf des Schritts. Die Buchung bestätigt keinen Fortschritt.

Vor einer automatischen Fokusbuchung berechnet JARVIS die Aufgabenplanung probeweise mit dem zusätzlichen Termin. Frühere Fristen haben bei konkurrierenden Fokuszielen Vorrang. Würde eine Reservierung eine knappe Aufgabenfrist verschärfen oder die bisher ausreichende Reserve unter eine Stunde drücken, sucht JARVIS einen späteren Platz. Fehlt vor dem Zieltermin eine passende Lücke, bittet JARVIS um eine Entscheidung.

Fehlt die erwartete Datei im freigegebenen Index oder wird sie noch verarbeitet, bleibt der Schritt gesperrt. Wird die Frist knapp oder läuft sie ab, kann ein weiterer Hinweis die geänderte Zeitlage nennen.

Vor dem nächsten automatischen Schritt und vor der Erfolgsmeldung prüft die Aufgabenfolge frühere automatisch angelegte Aufgaben erneut. Bei einer wieder geöffneten oder gelöschten Aufgabe wartet sie auf eine manuelle Klärung. Die Zuordnung zu den Aufgaben bleibt auch nach Ablauf der Entscheidungshistorie bestehen. Manuell bestätigte Schritte ohne automatische Aufgabe bleiben gültig.

## Sprache, Räume und Erklärungen

Unter **Entscheidungen und Rückmeldungen** zeigt **Grundlage und Freigabe** die geprüften Rechte. Die Frage „Warum hast du das gemacht?“ oder `/warum` im lokalen Textchat bezieht sich auf die letzte Initiative im aktuellen Projekt und in der gewählten Betriebsart. JARVIS liest den gespeicherten Anlass direkt aus der Datenbank. Das Sprachmodell erhält diesen Eintrag für die Erklärung nicht.

1. Für gesprochene Erklärungen **Sprachbefehle**, **Eigeninitiative** und **Regeln** mindestens auf Stufe 3 freigeben. Unter [Stimmen](JARVIS-4.2.md) im gewünschten Profil **Eigeninitiative und Erklärungen** erlauben. Die bestehenden Prüfungen für Browser, ALSA und Kameras gelten weiter.
2. Unter **Eigeninitiative → Stimmprofile und persönliche Ansprache** die Person wählen, Stufe sowie Stil prüfen und am Gerät bestätigen. Änderungen an Stimmrechten löschen diese Zuordnung. Für eine Erklärung braucht die Stimme außerdem die passenden Quellenrechte, beispielsweise Kalender und Aufgaben. Die Ausgabe nennt Art, Grund und Stufe. Projekttitel, Dateinamen und Aufgabeninhalte bleiben auf dem Bildschirm. Eine Stimme kann keine Freigabe erteilen.
3. Eine Routine mit Kamera-ID darf auf Stufe 4 lediglich neutral auf einen Hinweis auf B1 aufmerksam machen. Nötig sind eine laufende, passende [Raumfreigabe](JARVIS-4.5.md), freigegebene Anwesenheitsprüfung und Signalausgabe, genau eine erkannte Person sowie ein freier Audiokanal. Die Einstellung öffnet keine Kamera und aktiviert kein Mikrofon. Die Anwesenheitsprüfung identifiziert keinen Benutzer.
4. Ein optionaler Zusatzhinweis bei direkter Ansprache gilt für aktuelle ungelesene Hinweise. Die geschützte Raumübergabe aus 4.5 versteht für einen angebotenen Bericht oder einen laufenden Dialog auch „Erinnere mich im Arbeitszimmer daran“. Die Rechte beider Räume und die erneute Ansprache im Zielraum bleiben erforderlich.

## Daten, Pausen und Notstopp

Die Projektfreigabe bleibt über Abmeldung und Neustart erhalten. Eine aktive private Sitzung für dasselbe Projekt blockiert die Auswertung. **1 Stunde Ruhe** verschiebt Entscheidungen. **Pausieren** beendet die Eigeninitiative im Projekt bis zur erneuten Freigabe. **Projekt stoppen** setzt die Autonomie des Projekts auf 0.

**Notstopp** wirkt sofort projektübergreifend für die lokale Arbeitsautomatik. Er entzieht offene Bestätigungen, stoppt laufende Arbeitsaufträge und Stationsfreigaben, pausiert Regeln und Beobachtungen und setzt die bisherigen Projekte auf Stufe 0. Wie beim Projektstopp werden Morgenabläufe und persönliche Arbeitszeitvorgaben zurückgesetzt. Der Stopp bleibt über einen Neustart erhalten. Bereits abgeschlossene Aktionen werden dadurch nicht zurückgenommen. Unter **Arbeit → Eigeninitiative → Notstopp aufheben** mit dem lokalen Anmeldecode entsperren. Danach die Projektgrenzen, Regeln und benötigten Geräte einzeln neu freigeben.

Die verschlüsselte Projektdatenbank enthält Ziele, Regeln, Erklärungen und gegebenenfalls Aufgabentitel oder erwartete Dateinamen. Die Ansicht zeigt die letzten 60 Entscheidungen. Bei laufender Automatik werden Entscheidungen nach 30 Tagen, Nutzungsstatistiken nach 28 Tagen und stündliche Speicherwerte nach rund 72 Stunden bereinigt. Für die Vermeidung doppelter Zielbuchungen bleibt die Zuordnung zum Schritt bis zur Löschung der Regel bestehen.

**Gewohnheiten und Bewertungen lernen** ist freiwillig und erfordert `B1_SKILLS_ENABLED=true`. Pro Tag und Funktion zählt nur der erste erfolgreiche manuelle Aufruf mit seiner Stunde. Diese Statistik enthält keine Dateiinhalte, Sprachaufnahmen oder Bilder. **Weniger davon** unterdrückt gewöhnliche Hinweise derselben Kategorie sieben Tage. Frist- und Systemwarnungen sind ausgenommen. Abschalten des Lernens entfernt die Nutzungsstatistik und Bewertungen. Bereits gespeicherte Entscheidungen unterliegen weiterhin ihrer Aufbewahrungsfrist.

**Gespeicherte Daten → Eigeninitiative im Projekt löschen** entfernt nach Vorschau und Bestätigung die Einstellungen, Ziele, Routinen, Bewertungen, Verlauf und Stimmzuordnungen der Eigeninitiative. Angelegte Aufgaben, Termine, Einträge im Arbeitsprotokoll und bestehende Sicherungen bleiben erhalten. Nach einer Wiederherstellung sind die Eigeninitiative pausiert und die Stimmzuordnungen entfernt. Die frühere Freigabe wird nicht automatisch wieder aktiviert.

## Abnahme auf B1

- `./b1 test` prüft unter anderem die fünf Stufen, Rechteentzug, abgelaufene Bestätigungen, Rücknahme, Neustart, Wiederherstellung, Überlappungen, Zeitumstellung, Stimmrechte und den Notstopp mit künstlichen Daten.
- `./b1 browser-test` prüft in Chromium die lokale Anmeldung, Simulation, Erklärung, den XLSX-Entwurf, die schmale Ansicht, Ruhepause und das Entsperren. Für echte Projekte den globalen Notstopp nur verwenden, wenn du alle Freigaben zurücksetzen willst.
- Nach dem Offline-Start `./b1 smoke` und die erste Probe oben ausführen. Bei Kameranutzung zusätzlich `./b1 cameras-test` und die [Geräteabnahme](JARVIS-4.5.md) durchführen. Reale Latenz, Erkennungsqualität, Stummschaltung, Echo und tatsächliche Gerätegrenzen müssen auf B1 geprüft werden.

Eine befristete Ruhe kann eine anschließende Pause der Eigeninitiative überdauern. **Ruhe beenden** ist nur bei aktiver Freigabe und laufender Ruhe verfügbar. Eine Pause oder einen Notstopp zuerst über die dafür vorgesehenen Freigaben klären.
