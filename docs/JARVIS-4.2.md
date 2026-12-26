# JARVIS 4.2 · Sprachstationen und persönliche Gespräche auf B1

Für reine Sprachstationen gelten die folgenden Regeln weiterhin. [JARVIS 4.5](JARVIS-4.5.md) ergänzt eine ausdrücklich und getrennt freizugebende Bildauswertung für höchstens 60 Minuten. Eine bestehende Audiofreigabe bleibt auf Ton begrenzt.

B1 kann über das Notebook, USB-Mikrofone und freigegebene ONVIF-Kameras auf „Hey Jarvis“ reagieren. Hören mehrere Mikrofone denselben Satz, verarbeitet B1 eine Aufnahme und antwortet am zugeordneten Lautsprecher. Für Räume ohne geöffneten Browser gibt es einen eigenen Dauerbetrieb.

**Nach dem Update sind alle neuen Rechte aus.** Bestehende Stimmprofile behalten ihre bisherigen Grenzen. Jedes neue Leserecht, der Gesprächskontext, der Dauerbetrieb und der automatische Wiederanlauf benötigen eine eigene Entscheidung. Informiere alle Personen im Raum über aktive Mikrofone und die mögliche Wiedergabe persönlicher Inhalte.

## Aktualisieren und offline starten

Vorausgesetzt sind der [lokale Docker-Stack](../README.md), Sprache, Projektgedächtnis und Arbeitsbereich. Auf einer bestehenden Installation lokale Änderungen prüfen, den Tresorschlüssel getrennt sichern und einen laufenden ALSA-Listener mit `./b1 listener-off` anhalten. Im Checkout ausführen.

```sh
git status --short
git pull --ff-only
./b1 configure
./b1 test
./b1 backup
./b1 speakers-install
```

Wähle anschließend **einen** Startbefehl.

| Ziel auf B1 | Befehl |
| --- | --- |
| Lokale Dienste ohne Kamerazugriff und ohne externe Adapter | `./b1 offline` |
| Zusätzlich die zuvor genehmigten Kameras im LAN | `./b1 offline-cameras` |

Bei der ersten Kameraeinrichtung zuerst `./b1 cameras-install` und die [Gerätefreigabe](PHASE-14.md#erste-einrichtung-auf-b1) einschließlich `./b1 cameras-on` durchführen. Eine Sprachstation benötigt am konkreten Gerät einen funktionierenden RTSP-Audioeingang und Rückkanal. Für eine reine Sprachstation genügt diese Liste in `allow`.

```json
["listen", "wake", "identify", "talk", "answer"]
```

Der einmalige Imagebau kann Internet benötigen. Für einen isolierten B1 lassen sich die [Images aus demselben Checkout vorbereiten und übertragen](JARVIS-4.1.md#auf-b1-aktualisieren). 4.2 nutzt die vorhandenen lokalen Sprachmodelle und fügt keinen externen Dienst hinzu. Die Kamera-Freigabe benötigt ausschließlich die genehmigten LAN-Ziele. Die Sprachabfragen lösen weder eine Websuche noch eine Synchronisation aus.

## Personen und Lautsprecher einrichten

1. Im neu geladenen [B1-Chat](http://127.0.0.1:8787) anmelden. Der lokale Code ist über `./b1 login` verfügbar. Im gewünschten Projekt unter **Arbeit → Autonomie** nur die benötigten Grenzen setzen.
2. Unter **Stimmen** ein [Stimmprofil einrichten](JARVIS-4.1.md#erste-stimme-einrichten) oder **Bearbeiten** wählen. Im Profil die Stufe und einzeln **Gespräch und Rückfragen**, **Kalender**, **Aufgaben** und **Projektwissen** wählen. Mit Code übernehmen. Änderungen beenden laufende Freigaben.
3. Für eine Sitzung die Spracheingänge des Projekts auswählen und **Für diese Anmeldung aktivieren** wählen. Das freigegebene Hauptmikrofon im Browser startet nach Schließen des Fensters gemäß den Audioeinstellungen. Für einen unbeaufsichtigten Raum die Stationsfreigabe unten verwenden.
4. Eine Frage mit „Hey Jarvis“ beginnen, kurz pausieren und einen vollständigen Satz sprechen. Die Sprecherprüfung benötigt knapp eine Sekunde aktive Sprache. Für [kurze Rückfragen am selben Eingang](SPRACHDIALOG.md) ist eine verkürzte Prüfung möglich. Bei Ablehnung hilft die Einleitung „Meine Anfrage lautet …“. Für [Status und Uhrzeit im Browser](JARVIS-4.1.md#kurze-eingaben-im-browser) gibt es eine gesonderte Prüfung.

| Eingang | Auswahl und Ausgabe |
| --- | --- |
| Browser | Unter **Audio** Eingabe, Ausgabe und **Antworten vorlesen** wählen. **Sprechen** ist für eine einzelne Frage gedacht. Aktivierungswort und Vorlesen sind voreingestellt und einzeln abschaltbar. |
| Weitere USB-Mikrofone im Browser | Unter **Audio → Weitere Mikrofone** bis zu drei zusätzliche Eingänge wählen. Bei Unterstützung der Lautsprecherauswahl lässt sich jedem ein eigener Ausgang zuordnen. Sonst gilt die Hauptausgabe. Nach Änderungen die Aktivierung aus- und einschalten. Die Browsergeräte teilen ein Profilrecht. Für getrennte Leserechte je Raum eigene Kameras oder den ALSA-Eingang nutzen. |
| Linux auf B1 | In `.env` die Werte `B1_AUDIO_INPUT` und `B1_AUDIO_OUTPUT` für das passende ALSA-Paar setzen, z. B. `plughw:0,0`. Nach Änderungen den lokalen Stack neu starten. Für eine Sitzung `./b1 listener-on` verwenden. Bei exklusiven Treibern dasselbe Mikrofon nur einmal öffnen. |
| ONVIF | Die Antwort geht über den Rückkanal derselben Kamera. Im sitzungsgebundenen Modus unter **Arbeit → Räume** Mikrofon, Aktivierungswort, Stimmprüfung und Antwort aktivieren. Bei einer reinen Eingabekamera ist die Antwort nur in der Raumkarte verfügbar. |

## Dauerbetrieb ohne Browser

1. Die Automatik sowie für das Projekt **Sprachbefehle** und **Regeln** mindestens auf Stufe 3 aktivieren. Bei Kameranutzung muss auch **Kameras und Räume** diese Stufe erlauben. Mindestens ein Profil braucht am jeweiligen Eingang eine Freigabe.
2. In **Stimmen → Sprachstationen im Dauerbetrieb** die gewünschten Geräte und deren maximale Stufe auswählen. Möglich sind ein ALSA-Paar und bis zu vier Kameras. Ein Projekt steuert die Stationen. Eine neue Stationsauswahl ersetzt die bisherige und schließt offene Kameraansichten.
3. Die Zustimmung zum Betrieb ohne offene Anmeldung setzen. Nur für automatischen Wiederanlauf **Auch nach Neustart fortsetzen** zusätzlich wählen. Das erfordert für die beteiligten Projektwerkzeuge Stufe 4. Die einzelne Station und das Stimmprofil können niedriger begrenzt bleiben. Den Anmeldecode eingeben, **Mit Code starten** wählen und die Liste der Räume prüfen.
4. Für ALSA zusätzlich `./b1 listener-station` starten. Dieser Container hat die Docker-Neustartregel `unless-stopped`. Er wartet mit geschlossenem Aufnahmegerät auf die Freigabe. Unter **Aktualisieren** zeigt B1 den Stand der Verbindungen. „ALSA wartet“ bedeutet, dass gerade kein aktuelles Lebenszeichen vorliegt. „Verbunden“ bestätigt die Verbindung, die Lautsprecherfunktion prüfst du am Gerät.

Ein Tabwechsel oder Schließen des Browsers beendet die Aufnahme der Browsermikrofone. Die separat genehmigten Stationen laufen weiter. Beim Ablauf der Anmeldung wird der Browser getrennt. In einer neuen Anmeldung im selben Projekt **Mit Code verbinden** wählen. **Für diese Anmeldung aktivieren** ersetzt den Dauerbetrieb nach Bestätigung.

Die Kameraverbindung hat eine Laufzeit von höchstens 15 Minuten. B1 prüft vor jeder Erneuerung die aktuelle Geräteliste, das Modell und die Rechte. Nach einem Ausfall versucht B1 den Aufbau mit wachsender Pause von einer bis 30 Sekunden erneut. Der Stationsdienst verwendet ausschließlich Ton. Livebild, Mithören am Browser, PTZ, Erkennung von Objekten und Nachführung bleiben in dieser Verbindung aus.

**Sofort sperren** in **Stimmen** beendet die Sprachfreigaben, laufende Sprachtimer, die Raumverbindungen und den gespeicherten Wiederanlauf. Auch die globale Privatsperre in **Räume** widerruft die Stationen. Eine ausdrückliche Abmeldung, der Wechsel des Projekts oder in ein privates Gespräch in der steuernden Sitzung sowie ein Projektstopp oder eine Änderung der maßgeblichen Rechte beenden die Freigabe. Das Schließen einer einzelnen Raumansicht beendet keine unabhängige Station.

Mit `./b1 listener-off` den ALSA-Container anhalten, mit `./b1 cameras-off` die Kameradienste abschalten und die Kamera-Dateifreigabe entfernen. Nach `./b1 stop` bei Bedarf den ALSA-Container erneut ausdrücklich starten. Zum dauerhaften Widerruf vor dem Anhalten **Sofort sperren** verwenden.

## Autonomiestufen

Es zählt die niedrigste zutreffende Grenze aus globaler Höchststufe, Projekt, Werkzeug, Sprachbefehlen, Rolle, persönlicher Stufe und nötiger Gerätefreigabe. Gast reicht bis 2, Familie bis 3 und Administrator bis 4. Die Stationsfreigabe regelt den Betrieb des Mikrofons. Sie erhöht keine Benutzerrechte.

| Stufe | Sprachfunktionen und Grenzen |
| --- | --- |
| 0 | Profil oder Werkzeug gesperrt. |
| 1 | Einzelne lokale Fragen und begrenzte Statusauskünfte. Unbekannte Stimmen erhalten höchstens Uhrzeit oder Status. |
| 2 | Bei zusätzlicher Freigabe **Gespräch und Rückfragen** und Gedächtnis ab 2 ist persönlicher Kontext möglich. Für Timer gelten weiterhin die Regeln ab 2. |
| 3 | Leserechte für Kalender, Aufgaben, Projektwissen und [öffentliche Websuche](SPRACHDIALOG.md) jeweils mit eigenem Häkchen und Werkzeug ab 3. Dauerbetrieb bis zum Neustart mit separater Zustimmung. Neue Aufgaben bleiben Vorschläge mit Bestätigung am B1. |
| 4 | Optionaler Wiederanlauf nach erneuter Prüfung. Die [bestehenden Grenzen für PTZ und Licht](JARVIS-4.1.md#rollen-und-befehle) gelten weiter. Nur eine interaktiv genehmigte PTZ-Verbindung kann die Kamera bewegen. Der optionale Lichtadapter ist in beiden Offline-Modi aus. |

Die Stimme allein bestätigt keine Aufgabe und keine Lichtänderung. Auf B1 bleibt die Freigabe mit lokalem Code innerhalb von 60 Sekunden erforderlich. In den Rückfragen ohne Aktivierungswort sind Aktionen einschließlich Timer, PTZ und Vorschlägen gesperrt. Für einen neuen Befehl das Gespräch beenden oder das Rückfragefenster abwarten und neu mit „Hey Jarvis“ beginnen.

## Gespräche und Projektwissen

| Beispiel | Lokale Antwort |
| --- | --- |
| „Erkläre mir eine parallaktische Montierung.“ Danach „Warum braucht sie eine Polachse?“ | Mit Gesprächsrecht nutzt das lokale Modell bis zu drei vorherige freie Frage-Antwort-Paare desselben Profils im selben Projekt. |
| „Welche Termine habe ich heute?“ Danach „Und morgen?“ | Bis zu drei Termine je Tag, einschließlich lokaler Serientermine. Unterstützt werden heute, morgen und übermorgen in der Zeitzone Europe/Berlin. |
| „Wann ist mein nächster Termin?“ | Der nächste Beginn im Suchzeitraum von bis zu 366 Tagen. |
| „Welche Aufgaben habe ich noch offen?“ | Die ersten drei offenen Aufgaben der lokalen Projektliste. |
| „Suche im Projekt nach Orion.“ | Dateiname und ein kurzer Auszug der ersten passenden freigegebenen Indexquelle. Der Dateiindex muss aktiviert sein. |
| „Gespräch beenden.“ oder „Neues Gespräch.“ | Löscht die Gesprächspaare des erkannten Profils in diesem Projekt und schließt das Rückfragefenster. |

Das Rückfragefenster gilt bis zwölf Sekunden nach der Ausgabe am selben Eingang. Jede Rückfrage benötigt erneut eine ausreichende Stimmprobe. B1 akzeptiert sie nur einmal und nur für das erneut erkannte Profil im selben Projekt. Bei einem Raumwechsel erneut „Hey Jarvis“ sagen. Nur wenn beide Eingänge das Gesprächsrecht besitzen und die gleiche Person erkannt wird, kann der persönliche Verlauf dort weiterhelfen. Er verfällt nach drei Minuten ohne weiteren freien Dialog und beim Sperren. Er wird im Arbeitsspeicher gehalten. Der sichtbare Chat im Browser bleibt bis zum Leeren oder Wechsel der Ansicht sichtbar.

Kalender und Aufgaben stammen aus dem ausgewählten Projekt. Das Leserecht umfasst dessen Einträge und trennt sie nicht nach individuellen Eigentümern innerhalb eines Projekts. Für private Daten eigene Projekte verwenden. Vorgelesen werden kurze Titel und ggf. Zeiten. Nachrichtentexte, Kontakte und private Notizquellen werden ausgelassen. Projektwissen nutzt höchstens 190 Zeichen eines Auszugs. Die Filter für auffällige Befehle und Geheimnisse sind begrenzt. Gib nur Inhalte frei, die Anwesende hören dürfen. Die Abfragen und Treffer für diese drei Bereiche gehen weder in den Modellverlauf noch in die Befehlsausführung.

## Mikrofonwahl, Echo und Grenzen

- Innerhalb von 320 Millisekunden nach Eingang der ersten vollständigen Aufnahme vergleicht B1 die Kandidaten nach Abstand zum Hintergrundrauschen, Pegel, aktiver Sprache und Übersteuerung. Nur der ausgewählte Eingang geht in die Stimmprüfung und Spracherkennung. Eine Ablehnung führt zu keinem zweiten Versuch über ein anderes Profil oder Mikrofon. Bei großen Laufzeitunterschieden helfen zusätzlich die Wiederholungsfilter aus 4.1. Gleichzeitig gesprochene unabhängige Fragen können entfallen.
- Während einer gesprochenen Antwort vergleicht B1 am gewählten Eingang die Mikrofonblöcke mit der zeitlich ausgerichteten Wiedergabe und zieht das geschätzte Echo einschließlich früher Reflexionen ab. Drei aufeinanderfolgende Blöcke von je 80 Millisekunden mit ausreichend starkem Restsignal stoppen die passende Ausgabe. Diese Blöcke dienen nur zum Unterbrechen. Für die nächste Frage mindestens 650 Millisekunden Nachlauf abwarten und dann sprechen.
- Der Abbruch erfordert gleichzeitige Aufnahme und Wiedergabe. Hintergrundgeräusche können ebenfalls unterbrechen. Ein Halbduplexgerät, Hall, Kompression oder lange Netzpuffer können die Erkennung beeinträchtigen. Während einer Ausgabe bleiben Sprachbefehle an allen Eingängen gesperrt. Bei manuellem Gegensprechen und Mithören bleibt die Schutzpause bestehen.
- Stimmvergleich und Wiederholungsschutz haben Fehlerraten. Ein erstmals abgespielter Mitschnitt oder eine Imitation kann die Prüfung täuschen. Biometrische Referenzen, Rechte und die optionale Wiederanlauffreigabe liegen im verschlüsselten Stimmtresor auf B1. Der Wiederanlauf prüft Projektstand, Modell und die gewählten Geräte anhand der ALSA-Konfiguration mit verfügbaren Systemkennungen bzw. der lokalen Kamerafreigabe. Eine Wiederherstellung über `./b1 restore` entfernt die gespeicherte Stationsfreigabe. Das reguläre Backup enthält keine Stimmprofile.
- Es entstehen keine neuen Mitschnittdateien. Prüfe eigene Aufnahmefunktionen der Kameras getrennt. Ein lokales Kameranetz kann Audio unverschlüsselt transportieren. Schränke den Kamerazugriff im LAN ein.

## Abnahme auf B1

1. `./b1 test`, `./b1 browser-test`, bei Kameras `./b1 cameras-test` und nach dem Offline-Start `./b1 smoke` durchführen. Die automatisierten Stationstests verwenden simulierte Stimmen, numerische Testdaten und stumme Wiedergabe.
2. In einem Testprojekt je Eingang eine harmlose Frage stellen. Bei zwei gleichzeitig hörenden Eingängen einen Timer starten. Nur eine Antwort und eine Meldung dürfen entstehen. Den Rückkanal in jedem Raum einzeln prüfen.
3. Eine längere Antwort zunächst ungestört abspielen und dann bei einem zweiten Versuch durch Sprechen unterbrechen. Die Antwort darf sich nicht selbst zu einer Aktion veranlassen. Bei ausbleibendem Abbruch die gleichzeitige Aufnahme und Wiedergabe, die Lautstärke und die Position der Geräte prüfen.
4. Eine Rückfrage mit derselben und dann mit einer zweiten Stimme versuchen. Das Kalenderrecht nur einem Stimmprofil erteilen. Dieselbe Person soll über einen anderen aktiven Eingang denselben Testtermin abrufen können. Für die zweite Person müssen Titel und Projektdaten verborgen bleiben.
5. Tab schließen, Stationsstatus erneut prüfen, eine Kamera kurz trennen und die Wiederverbindung abwarten. Bei Stufe 3 muss ein Neustart die Freigabe beenden. Den Wiederanlauf nur mit ausdrücklicher Auswahl auf Stufe 4 testen. Abschließend **Sofort sperren** wählen und nach erneutem Start die Sperre prüfen.
