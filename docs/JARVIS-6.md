# JARVIS 6.0 · Lokale Werkstatt auf B1

Unter **Projekte → Werkstatt** kannst du ein Projekt modellieren, Varianten prüfen und einen vorgeführten Ablauf als persönliche Fähigkeit speichern. Das **JARVIS**-Logo oben links öffnet den Schnellzugriff der [Konsole](KONSOLE.md). Für eine erste Probe genügen ein leeres Projekt, Stufe 2 und der lokale Studio-Dienst.

## Update auf B1

Für ein neues Gerät zuerst [B1 einrichten](../README.md) und die benötigten Modelle lokal bereitstellen. Auf einer bestehenden 5.5-Installation eigene Änderungen prüfen, Sprachstationen sperren, laufende Aufträge pausieren und den Listener gegebenenfalls mit `./b1 listener-off` beenden. Wenn eine externe KI eingerichtet ist, zuerst `./b1 remote-off` ausführen. `.local/workspace` und die Konfiguration separat sichern. Den bestehenden Schlüssel `.local/vault/master` getrennt und geschützt verwahren. Ohne ihn sind verschlüsselte Sicherungen unbrauchbar.

Im vorhandenen Checkout auf `main` die Dienste vor der Sicherung stoppen. Die Befehle setzen einen sauberen Arbeitsbaum und den bestehenden Docker-Bestand voraus.

```sh
git status --short
./b1 stop
./b1 backup
git pull --ff-only
./b1 configure
./b1 test
docker compose -p b1-home -f compose.yaml -f stack.yaml --profile cognitive build studio
./b1 browser-test
```

Der Test baut das Web-Image. Für die neuen Montageberichte braucht B1 auch das passende Studio-Image. Bei verwendeten Sprachstationen `./b1 speakers-install`, bei vorhandenen Kameras `./b1 cameras-install` für beide Erweiterungen ausführen. Danach den gewünschten lokalen Start wählen.

```sh
./b1 offline
./b1 smoke
./b1 work-check
```

Für zugelassene Kameras im LAN den ersten Befehl durch `./b1 offline-cameras` ersetzen. Kamera und B1 müssen sich im LAN erreichen. In beiden Offline-Modi bleiben öffentliche Suche und externe Adapter aus. Alle neuen Funktionen laufen in den vorhandenen lokalen Diensten. Die Rollen zur Problemlösung teilen sich das vorhandene Sprachmodell. Es gibt keinen zusätzlichen KI-Server und keinen neuen Dienst mit Zugriff auf den Docker-Socket.

### Update ohne Internet auf B1

Ein erstmaliger Imagebau und die Beschaffung der Modelle können Internet benötigen. Auf einem vorbereiteten Linux-amd64-Rechner denselben Stand prüfen und den Quellstand zusammen mit den Images übertragen. Für ein bereits eingerichtetes 5.5-Gerät mit vollständigen Modellen sind `b1-home-web:3` und `b1-home-studio:3` zu aktualisieren.

```sh
docker image save -o b1-60.tar b1-home-web:3 b1-home-studio:3
```

Bei Bedarf `b1-home-voice:1` und `b1-home-cameras:4` in denselben Export aufnehmen. Auf B1 stoppen, sichern, den geprüften Quellstand übernehmen, `docker image load -i b1-60.tar` und `./b1 configure` ausführen. Dann wie oben offline starten und prüfen. Für den vollständigen Grundbestand gilt der [Offline-Import](BETRIEB.md#offline-import). Persönliche Daten und lokale Zugangsdaten bleiben auf B1.

## Zwei erste Proben

### Einen Durchmesser ändern

1. Im **Projektzwilling** unter **Projekteintrag anlegen oder ändern** den Eintrag **Rohr** mit 80 mm, Bereich Mechanik und Grund „Messung“ anlegen. Vorschau prüfen und am B1 mit dem Anmeldecode bestätigen.
2. **Leeren** wählen. **Einsatz** mit 70 mm, Maximum 75 mm und Grund „Einbauraum“ anlegen. Bei **Abhängig von** das Rohr wählen und den Änderungsfaktor 1 eintragen.
3. Das Ausgangsmaß Rohr auf 90 mm simulieren. Der Einsatz würde 80 mm erreichen. Die Werkstatt schlägt 85 mm für das Rohr und damit 75 mm für den Einsatz vor. Nur die zulässige Variante bekommt eine Schaltfläche zur Übernahme.
4. Übernehmen und den **Versionsverlauf** öffnen. Vergleichen oder einen früheren Stand als neue Revision wiederherstellen. Die Quelldateien bleiben unverändert.

### Einen Montagebericht lernen

1. Im **Lernstudio** das **Beispiel laden**. Unter „Ausgewählte Schritte“ steht ein DOCX-Bericht mit dem Text „Variante A“. Das zweite Beispiel enthält „Variante B“. Beide Sollwerte lassen sich vor der Prüfung ansehen.
2. **Beide Beispiele testen** führt den Ablauf zweimal im isolierten Studio aus. Prüfen, ob die Sollwerte in der erzeugten Ausgabe stehen. Im Projektordner wird dabei nichts abgelegt. Eine Änderung der Eingaben oder ein neuer Test entfernt den alten Prüfbericht. Nach einem Fehler beide Beispiele korrigieren und erneut testen.
3. **Getestete Version freigeben** speichert das geprüfte Verfahren, die Beispiele und die Rechteobergrenze. Die Prüffassung ist fünf Minuten gültig. Eine weitere Freigabe mit demselben Namen erzeugt eine neue Version.
4. Als Parameter „Variante C“ wählen und über **Auftrag prüfen** einen einmaligen Auftrag der Stufe 2 anlegen. Der Sollwert wird aus den beiden Beispielen abgeleitet. Das Verfahren kann eigene Sollwerte nur übernehmen, wenn sie gleich bleiben oder aus der eindeutigen Ersetzung des Parameters folgen.
5. Im **Kontrollzentrum** die getrennte **Ablage prüfen**. Nach der Bestätigung erscheinen Bericht und Dokument unter `Ergebnisse/`. Über den Verlauf können die unveränderten Ausgaben innerhalb von sieben Tagen als Gruppe zurückgenommen werden.

Für eigene Vorführungen **Vorführung starten** wählen. Im Bereich **Abläufe** die Schritte zusammenstellen, umordnen und gezielt abschließen. Alternativ einen vorhandenen Ablauf übernehmen. Das Lernstudio wertet nur die ausgewählten Schritte aus. Tastatureingaben außerhalb der Vorführung, Passwörter, Kamerabilder und der allgemeine Desktop werden nicht aufgezeichnet.

Bei einer manuellen JSON-Änderung zuerst **Schritte aktualisieren** wählen. Bei fehlerhafter Eingabe öffnet B1 den Editor mit deinem Entwurf. Die fünf Minuten für die Vorführung beginnen erst nach erfolgreichem Start. Korrigiere den Text, aktualisiere die Schritte und wähle erneut **Vorführung starten** oder **Ablauf übernehmen**. Auch vor **Vorführung abschließen** müssen alle Änderungen übernommen sein. Mit **Verwerfen** beendest du die Vorführung.

## Arbeitskopien im Blick behalten

Unter **Projekte → Werkzeuge** einen Text eintragen und **Text anheften** wählen. In der **Werkstatt** übernimmt **Ansicht anheften** die aktuelle Ansicht. JARVIS wechselt in den Sprachmodus und zeigt die Kopie zwischen Kopfzeile und unterer Navigation. Lange Inhalte kannst du im Fenster scrollen.

Ziehe die Titelleiste oder wähle sie mit der Tabulatortaste. Die Pfeiltasten bewegen das Fenster in Schritten von 15 Pixeln bis zum Rand. Mit Umschalt- und Pfeiltaste änderst du die Größe. Beim Öffnen weiterer Kopien und nach einer Drehung ordnet JARVIS die Titel gestaffelt an. Mit **×** schließt du ein Fenster, über **JARVIS → Fenster schließen** alle Kopien. Beim sechsten Fenster entfällt die älteste Kopie. Sichere wichtige Texte vorher im Projekt.

## Phasen 17.1 bis 17.10

| Phase | Bedienung und Grenzen |
| --- | --- |
| 17.1 · Oberfläche | Die Anzeige unterscheidet Bereitschaft, Weckwort, Zuhören, Denken und Sprechen. **JARVIS** bietet Vollbild, Werkstatt und Fensterverwaltung. Texte, Prüfberichte und per Doppelklick ausgewählte Chatbeiträge lassen sich anheften. Bis zu fünf Arbeitskopien im Tab. Am Titel ziehen oder Pfeiltasten verwenden, mit Umschalt- und Pfeiltaste die Größe ändern. Bei Projektwechsel, Privatmodus und Abmeldung verschwinden die Fenster. |
| 17.2 · Gespräch | Unter **Stimmen** je Profil „Gespräch und Rückfragen“ sowie bei Bedarf „Gegensprechen im Dialog“ und „Persönliche Werkstatt und Navigation“ aktivieren. „Öffne die Werkstatt“ wechselt im autorisierten Browser die Ansicht. Kontext folgt derselben geprüften Stimme über freigegebene Eingänge. Kurze Rückfragen können auf das vorherige Thema Bezug nehmen. |
| 17.3 · Sehen | Unter **Sehen** einen gültigen Projektauftrag wählen. Bildschirm oder Fenster gezielt freigeben, Ausschnitt und Masken prüfen. „Zeigeziel finden“ schätzt ein eindeutiges Zeigeziel. „Arbeitsschritt prüfen“ gleicht sichtbare Hinweise mit der offenen Checkliste ab. Die Fensterbeobachtung verwendet höchstens zwölf Stichproben in drei Minuten. |
| 17.4 · Projektzwilling | Mechanik, Elektronik, Software, Konstruktion, Entscheidungen und Fortschritt mit Quelle, Grenzen, Bestand und Bedarf verbinden. Bis zu 120 Einträge und 25 Stände je Projekt. Quantifizierte Abhängigkeiten rechnen Änderungen mit einem festen Faktor in derselben Einheit weiter. Andere Bezüge werden als manuelle Prüfpunkte ausgewiesen. |
| 17.5 · Problemlösung | Unter „Varianten prüfen“ die Modellprüfung bei Bedarf einschalten. Planer und Spezialist formulieren Teilfragen, Alternativen und Tests. Ein separater Prüfdurchlauf bewertet den Vorschlag. Höchstens eine Überarbeitung mit erneuter Prüfung. Alle Durchläufe verwenden dasselbe lokale Modell nacheinander. Grenzen, Dateistand und Berechtigungen prüft der Programmcode. Die Modellantwort löst keine Aktion aus. |
| 17.6 · Anwendungen | B1-Baugruppen aus JSON, SCAD oder FCStd einlesen. Nach Umbenennen, Entfernen oder Umsortieren erneut **Maße einlesen** und die Vorschau auf entfallende Achsen prüfen. Erst die Bestätigung ersetzt die importierten Maße dieser Datei. Ältere Modellstände bleiben im Verlauf. Manuelle Zuordnungen, Projektverknüpfungen und Inventarbezüge betroffener Maße vorher prüfen und bei Bedarf ausdrücklich trennen. Varianten und Entwürfe mit veralteten Achsen sind gesperrt. Über „CAD, Stückliste und Montagebericht vorbereiten“ entsteht ein editierbarer Entwurf für FCStd, STEP, XLSX, DOCX, PDF und ein Prüfblatt. Das Studio verbindet vorhandene Office-, Browser- und Desktop-Schritte. Python-Tests und Git-Änderungen bleiben getrennte Aufträge. Docker-Diagnose ist lesend und zeigt die Sicht des Containers. |
| 17.7 · Lernstudio | Bis zu sechs ausgewählte Schritte und ein veränderlicher Wert. Zulässig sind Dokumente, Office-Kopien, B1-CAD, lokale HTML-Formulare und der isolierte Desktop. Programmcode, Dateiverschiebungen, Hostbefehle und Gerätesteuerung sind keine Lernvorlagen. Pro Projekt bis zu 60 Versionen. Eine frühere Version kann nach erneuter Prüfung aktiviert werden. |
| 17.8 · Profil | Unter **Mein Profil** Angaben, Gründe, Gültigkeit und Kontextfreigabe bearbeiten oder vergessen. Beim Speichern, Vergessen und Aktualisieren bleibt die gewählte Person innerhalb der geöffneten Werkstatt ausgewählt. Entfällt ihre Freigabe, werden beim Aktualisieren die Eingaben gelöscht und die Besitzerauswahl angezeigt. Bis zu 80 Einträge je Projekt und Profil. Fakten, Annahmen, Arbeitsweisen, Kenntnisse, Präferenzen und Entscheidungen bleiben unterscheidbar. Annahmen und abgelaufene Angaben werden im Antwortkontext ausgeschlossen. **Stand festhalten** speichert eine bestätigte Projektzusammenfassung. |
| 17.9 · Projektbegleitung | Unter **Überblick** auf geänderte Dateien, Fehlmengen und fällige Angaben prüfen. Hinweise nur nach Freigabe und bei aktiver Eigeninitiative außerhalb des Simulationsmodus. Anwesenheit, Ruhezeiten, Last und vorhandene Grenzen gelten weiter. Maximal ein neuer Hinweis pro Stunde. „Ungenau“ pausiert aktive Werkstatthinweise für sieben Tage. |
| 17.10 · Diagnose | Lokale Dienste, CPU, Speicher, GPU, Laufzeiten, Erfolgszahlen, Rückmeldungen und Modelltests einsehen. Die Laufzeitanzeige verwendet den Median der letzten 80 Messungen je Aufgabentyp seit dem Dienststart. Eine aktive Fähigkeit lässt sich erneut prüfen. Optional sind tägliche Tests im Leerlauf ab Stufe 4 möglich. |

### Eine erzeugte Baugruppe als Eingabe verwenden

1. In **Werkstatt → Projektzwilling → CAD übernehmen oder ein Projekt verknüpfen** auf **B1-Dateien im Projekt suchen** klicken. Die Liste zeigt mögliche Modelle des aktuellen Projekts. Das B1-Format wird bei der Übernahme geprüft. Alternativ den Projektpfad eingeben.
2. Für eine Datei unter `Ergebnisse/` zuerst **Als JSON-Eingabe kopieren** wählen. Quelle, neuen Namen und Prüfsummen kontrollieren und mit dem lokalen Anmeldecode bestätigen. Die Kopie enthält ausschließlich die geprüfte B1-Geometrie aus JSON, SCAD oder FCStd. Das Original bleibt erhalten. Bei einem belegten Namen schlägt die Vorschau einen freien Namen vor. Ändert sich nach der Vorschau die Quelle oder ist der Name inzwischen vergeben, erneut prüfen.
3. Die neue Projektdatei bleibt ausgewählt. **Maße einlesen** separat bestätigen und anschließend **CAD, Stückliste und Montagebericht vorbereiten** wählen. Den Entwurf in **Abläufe** prüfen.

Voraussetzung sind Werkstatt, Gedächtnis, Dateien und CAD jeweils ab Stufe 2 sowie für die Kopie die freigegebene Dateiablage. Unter `Ergebnisse/` und `Notiz/` liegende Dateien bleiben als direkte Eingaben gesperrt.

### Kameras und Sprache

- Autorisierte Browser-, Geräte- und Kameramikrofone benutzen dieselbe Stimmprüfung. Die Freigabe ist an Projekt, Profil und Rolle gebunden. Der Kurzkontext umfasst maximal drei Dialogpaare für drei Minuten. Kalender- und Dateiergebnisse werden nicht in den Modelldialog übernommen.
- Die Wiedergabe kann bei drei aufeinanderfolgenden Sprachblöcken unterbrochen werden. Mit Einwilligung behält B1 bis zu 240 ms echobereinigten Ton kurz im Arbeitsspeicher. Er wird nur bei passender Rückfrage innerhalb von zwölf Sekunden und erneuter Prüfung von Sprecher und Kombination verwendet. Überlappender Ton darf ausschließlich Gespräch und einfache Auskunft bedienen. Gerätebefehle nach Ende der Wiedergabe neu sprechen. Es gibt keine dauerhafte parallele Befehlserkennung.
- Eine Kamera muss unter **Räume** bereits freigegeben sein. „Livefenster“ löst das Bild innerhalb der Raumansicht. Verlassen der Ansicht, Sperre oder Ausblenden des Tabs beendet die Verbindung. Optional hebt der Browser ab Stufe 4 ein bereits geöffnetes, ausdrücklich ausgewähltes Bild bei stabiler Objekterkennung hervor. Diese Umschaltung öffnet keinen Stream und fährt keine PTZ-Position an.
- Die Arbeitsplatzfreigabe gilt drei Minuten für eine Kamera und einen Auftrag. „Schritt alle 18 s prüfen“ nimmt höchstens neun Proben. Der Sprachbefehl „Worauf zeige ich?“ erfordert zusätzlich die Auftrags- und Raumrechte der Stimme. Einen gespeicherten PTZ-Punkt kann nur die ausdrücklich vereinbarte Aufbausicht anfahren. Eine Markierung, ein fehlender Bildbefund oder ein Modellurteil bestätigt keine Montage. Grundkörperskizzen zeigen lokale Bohrungen. Zusätze, Ausschnitte, Einbaulage, Toleranzen, Tragfähigkeit und Kollisionen am vollständigen Modell prüfen.

## Autonomie und Widerruf

Die kleinste gültige Grenze entscheidet. Es gelten die globale Obergrenze `B1_AUTONOMY_MAX`, Projekt, Werkzeuge, Auftrag, Fähigkeit und bei Sprache zusätzlich Rolle, Quelle und Profil. Neue Werkzeuge starten mit **Stufe 2**. Ein Update erteilt keine neuen Stimmrechte, aktiviert keine Kameras und startet keine Lernaufträge.

| Stufe | Wirkung in der Werkstatt |
| --- | --- |
| 0 · Beobachten | Keine Werkstattaktion. Der globale Notstopp bleibt verfügbar. |
| 1 · Entwerfen | Lesen, analysieren und Varianten simulieren. Keine Speicherung von Projektdaten oder Lernvorlagen. |
| 2 · Kontrolliert | Änderungen und Lernversionen nur mit Vorschau und lokalem Anmeldecode. Einmalige Aufträge mit gesonderter Ablagefreigabe. |
| 3 · Rücknehmbar | Einmalig genehmigte einfache Abläufe dürfen neue Ausgaben schreiben. Freigegebene Sprachfunktionen und Projektbegleitung sind möglich. |
| 4 · Erweitert | Ausdrücklich genehmigte mehrstufige Automatik, tägliche oder änderungsabhängige Aufträge, optionale Regressionstests und Kamerafokus. Frist, Aktionsbudget und Ressourcengrenzen gelten weiterhin. |

- Eine Änderungsvorschau gilt 90 Sekunden und ist nur einmal in derselben Sitzung verwendbar. Bei geänderten Daten oder Rechten erneut prüfen. Die Werkstatt-Auftragsvorlage ist auf sieben Tage und 175 Sekunden je Lauf begrenzt. Einmalige Vorlagen erlauben höchstens zwölf Aktionen, wiederkehrende insgesamt 84. Ergebnisse werden unter neuen Namen abgelegt.
- Eine Abweichung im Auftrag verhindert die Ablage. Verfehlt ein Regressionstest die freigegebene Erwartung, sperrt JARVIS die Version. Eine automatische Rückkehr ist nur bei zwei für unbeaufsichtigte Tests freigegebenen Versionen, passenden Rechten und bestandenem Test des Vorgängers möglich. Betroffene Aufträge bleiben pausiert. Bei ausbleibendem Dienst oder veränderter Ausgangsdatei die Ursache prüfen. Es gibt keine selbstständige Änderung von Code, Modellen oder Berechtigungen.
- Ein projektübergreifendes Angebot nennt Quelle, Ziel und Eintragsnamen. Erst nach Annahme im Ziel wird eine Änderung signalisiert. Es werden weder Werte noch Dokumente noch Stimmprofile übertragen. Rechteänderungen und der Notstopp entfernen diese Verknüpfungen.
- **Projekt stoppen** setzt die Projektgrenze auf 0. **Notstopp** sperrt projektübergreifend und widerruft laufende Freigaben. `B1_PARTNER_ENABLED=false` schaltet die Werkstatt nach Neuerstellung des Webcontainers ab. `B1_AUTOMATION_ENABLED=false` verhindert automatische Abläufe. `B1_FILE_WRITES=false` sperrt die Projektablage. `B1_SKILLS_ENABLED=false` deaktiviert das Lernen. Bei abgeschaltetem Arbeitsbereich, privatem Gespräch oder externer KI ist die Werkstatt gesperrt.
- Der Werkstattverlauf hält bis zu 100 Einträge. Vergessen entfernt die gewählte Profilangabe aus dem aktiven Speicher. Bestehende Berichte, Ausgaben, Gesprächsprotokolle und ältere Sicherungen sind separate Kopien. **Diagnose → Werkstatt für dieses Projekt löschen** entfernt Werkstattdaten und pausiert betroffene Aufträge. Bereits erzeugte Dateien bleiben bestehen. Die Wiederherstellung setzt Lernversionen auf „Geprüft“, entfernt Verknüpfungen und Hinweise und pausiert Aufträge. Erneut prüfen und am Gerät freigeben.

## Prüfungen

`./b1 test` enthält die Tests für Rechte, Unterbrechungen, Varianten, Modellrollen, Lernproben, Wiederherstellung, Hinweise und Rücknahme. `./b1 browser-test` prüft mit synthetischen Diensten den Browser einschließlich 390-Pixel-Ansicht und Livefenster. `./b1 work-check` erzeugt über das echte Studio zwei DOCX-Lernproben und prüft einen illustrierten CAD-Bericht. Vor der ersten produktiven Nutzung am B1 die realen Mikrofone, die Lautsprecher, die gewünschten Kamerapositionen und den Notstopp mit unkritischen Testdaten prüfen.
