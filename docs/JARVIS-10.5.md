# JARVIS 10.5 auf B1

Die [Daueraufträge von JARVIS 11.0](JARVIS-11.0.md) ergänzen das Kontrollzentrum.

## In Betrieb nehmen

Nutze den [gesicherten Versionswechsel](JARVIS-10.0.md#aktualisierung) mit derselben Docker-Startvariante. Web und der optionale Recherchedienst gehören zum selben Stand. Lade danach den Browser neu. JARVIS nutzt die bisherigen Modelle und Rechte. Der Betrieb ohne P40 und ohne Internet bleibt möglich. Für neue öffentliche Daten muss der entsprechende Onlinedienst erreichbar sein.

Unter **Arbeit → Standort** den gespeicherten Hauptstandort und gegebenenfalls die einzelnen Raumterminals prüfen. Für Stundenprognosen muss **Wetter** nach dem Update einmal erfolgreich aktualisiert worden sein. Das passiert im automatischen Modus beim nächsten fälligen Abruf. Im manuellen Modus **Jetzt aktualisieren** wählen. Einzelheiten zu Empfängern, Koordinaten und Intervallen stehen unter [Standort](STANDORT.md).

## Was du ausprobieren kannst

| Phase | Frage oder Prüfung | Verhalten |
|---|---|---|
| 26.1 | „Werde ich morgen nass?“ | Bei passenden Wörtern kann das lokale Dialogmodell zwischen freigegebenen Lesezielen und normalem Chat wählen. Eindeutige Fragen wie „Brauche ich morgen einen Schirm?“ kommen direkt zur Wetterauswertung. |
| 26.2 | „Wie voll ist mein Tag morgen?“ | JARVIS filtert die Auswahl nach verfügbaren Werkzeugen und Rechten. Er prüft die Freigabe vor dem Lesen erneut. |
| 26.3 | „Gibt es etwas Neues zu FreeCAD?“ oder „Wie funktioniert ein Teleskop?“ | Die [Recherche](WEBBELEGE.md) prüft Textbelege und kann die dritte Suchanfrage gezielt anpassen. Fehlende, alte und widersprüchliche Belege werden kenntlich gemacht. |
| 26.4 | „Wann muss ich morgen losfahren?“ | Der lokale Abgleich verbindet den nächsten Termin mit passendem Ziel, Fahrzeit und Puffer. Bei verfügbaren Daten kommen regionale Verkehrsmeldungen und Regenrisiko hinzu. |
| 26.5 | „Brauche ich morgen früh einen Schirm?“ → „Und am Nachmittag?“ → „Und am Sonntag?“ | Datum und Frageart bleiben für kurze Rückfragen erhalten. Ein Wechsel von Standortversion, Projekt oder Stimmprofil unterbricht den Bezug. |
| 26.6 | „Welche Termine habe ich morgen und wie wird das Wetter morgen?“ | Bis zu sieben ausdrücklich verknüpfte lokale Leseabfragen. JARVIS prüft die benötigten Freigaben vor der ersten Ausgabe. „Mein Tagesüberblick“ nutzt verfügbare Angaben zu Uhrzeit, Terminen, offenen Aufgaben, Wetter und Hinweisen. |
| 26.7 | „Wann kann ich die Wäsche draußen trocknen?“ oder „Wann sollte ich lüften?“ | JARVIS prüft Wertebereiche, Datenalter und Stundenfolgen. Fürs Lüften braucht er genau ein frisches, freigegebenes Paar aus Raumtemperatur und relativer Luftfeuchte. |
| 26.8 | „Merke dir Alltagshinweise“ | Im freigegebenen privaten Browserdialog kann ein kurzer Hinweis folgen. Mit „Vergiss Alltagshinweise“ schaltest du ihn ab. |
| 26.9 | Bei laufender Statusanzeige einen Dienst in einer Testinstallation vorübergehend anhalten | Nach zwei Fehlprüfungen wird die lokale Adresse neu aufgelöst. Die Oberfläche zeigt Ausfall, Nachprüfung und Rückkehr. |
| 26.10 | **Stimmen → Dialogqualität → Messwerte aktualisieren** | Der Browser zeigt Median und 95. Perzentil vom Aufnahmeende bis zum Wiedergabestart sowie bis zum tatsächlichen Ende. |

## Auswahl und Freigaben

- Die lokale Klassifizierung setzt Planung ab Stufe 3 voraus. Per Sprache braucht das Profil zusätzlich die semantische Zuordnung sowie die Rechte für das jeweilige Werkzeug. Das Modell liefert ausschließlich einen Kategorienamen. Suchwörter und Argumente stammen aus der aktuellen Eingabe und festen Regeln. Bei unbekannter Kategorie, Werkzeugaufruf im Modelltext oder fehlerhaftem JSON entfällt die Modellwahl.
- Für gesprochene Standortauskünfte gelten Stimmprüfung und Standort ab Stufe 3. Für abgerufene Standortdaten muss auch die Recherche erlaubt sein. Raumterminals verwenden ihren eigenen Standort oder kennzeichnen den Hauptstandort. Private Arbeitsinhalte benötigen dort eine Arbeitsfreigabe. Gemeinsame Ausgaben erhalten keine privaten Antworten.
- Für Rückfragen über mehrere Eingaben brauchen Sprachprofile Kontext. Gedächtnis ab Stufe 2 und die vorhandene Kanalbindung bleiben erforderlich. Standortbezüge verfallen nach 120 Sekunden. Sie enthalten Frageart, Standortkennung, Version und Datum. Eine Freigabe wird dadurch nie verlängert. Der reguläre kurzzeitige Sprachdialog kann früher enden.
- Alle neuen Kombinationen lesen Daten. Buchungen, Gerätesteuerung, Privilegien und die Notstoppfunktion folgen weiterhin den bestehenden Regeln. Standortfragen starten keinen neuen Datenabruf. Kalenderorte, Sensordaten, Antworttexte und frühere Dialoge werden nicht in öffentliche Suchanfragen eingesetzt.

## Wie JARVIS die Angaben auswertet

**Abfahrt.** Aktiviere die Fahrzeitauskunft mit Zielort und aktualisiere die Strecke. Der Ortsname muss im nächsten zeitlich passenden Termin als eigenes Feld oder eigener Abschnitt zwischen Kommas oder Semikolons stehen. Ist der Ort unklar oder beginnen mehrere Termine gleichzeitig, nennt JARVIS keine Abfahrt. Die Rechnung verwendet die Fahrzeit zwischen Ortsmitten ohne Live-Verkehr. Der Standardpuffer beträgt zehn Minuten. Mit Kontext und Vorlieben kannst du „Merke dir einen Puffer von 15 Minuten“ sagen. Möglich sind 5, 10, 15, 20, 30, 45 oder 60 Minuten. „Vergiss einen Puffer von 15 Minuten“ stellt nach dieser Wahl wieder den Standard her. Die Vorliebe gilt am aktuellen Eingang. Ein Wetterhinweis verändert die berechnete Uhrzeit nicht.

**Wetter.** Die Vorhersage umfasst bis zu acht Kalendertage in Ortszeit. „Früh“ meint 6 bis 10 Uhr, „Nachmittag“ 14 bis 18 Uhr und „Abend“ 18 bis 22 Uhr. Der Schirmhinweis verwendet das höchste verfügbare Niederschlagsrisiko im angefragten Zeitraum. Ab 25 Prozent ist er vorsichtig, ab 50 Prozent deutlicher. Eine Lücke im angefragten Stundenbereich führt zu einem Hinweis auf fehlende Daten.

**Wäsche und Lüften.** Als Orientierung für Wäsche dienen drei zusammenhängende Stunden zwischen 7 und 20 Uhr mit höchstens 20 Prozent Regenrisiko, mindestens 12 °C, höchstens 75 Prozent Luftfeuchte und höchstens 35 km/h Wind. Fürs Lüften vergleicht JARVIS die geschätzte absolute Luftfeuchte innen und außen. Ohne angegebene Uhrzeit sucht er zwischen 7 und 22 Uhr nach mindestens einem Gramm je Kubikmeter Unterschied zugunsten der Außenluft, wenig Regen und Wind unter 40 km/h. Die Innenwerte sind eine Momentaufnahme. Beide Hinweise sind Schätzungen.

**Persönliche Hinweise.** Voraussetzungen sind automatische Standortdaten, aktivierte Eigeninitiative, persönliche Hinweise, Kontext und Vorlieben. Projekt, Stimme und persönliche Eigeninitiative müssen Stufe 4 zulassen. Simulation, Ruhezeit, Pause, Tageslimit und Mindestabstand bleiben wirksam. Die Ausgabe ist auf eine Ergänzung pro Person und Halbtag zwischen 7 und 21 Uhr beschränkt. Aktivierte amtliche Warnungen haben Vorrang vor Frost und Regen. „Merke dir Regenhinweise“ wählt Regen zusätzlich für die persönliche Auswertung aus. „Merke dir Ruhe beim Arbeiten“ unterdrückt Ergänzungen. Das lokale Initiativprotokoll speichert den Anlass ohne Ortsnamen, Messwerte oder Wortlaut der Anfrage. Es erfolgt keine selbständige Lautsprecherdurchsage.

## Betrieb und Abnahme

Die zusätzliche Nachprüfung verwendet nur lokale Statusabfragen bei aktiver Statusprüfung. Der Abstand zwischen Wiederholungen steigt von 30 Sekunden bis auf fünf Minuten. Bei Notstopp und im Fernbetrieb unterbleibt die zusätzliche Prüfung. Die bestehenden Docker-Neustartregeln bleiben zuständig, wenn ein Prozess endet. JARVIS erhält keinen Zugriff auf den Docker-Socket. Eine hängende Anwendung kann weiterhin einen manuellen Eingriff erfordern.

Die letzten 32 Start- und Endmessungen bleiben im Arbeitsspeicher der Browserseite. Sie beginnen mit der Übergabe des fertigen Audioblocks und umfassen Übertragung, Stimmprüfung, Transkription, Werkzeugauswahl, Antwort und Sprachsynthese. Eine abgebrochene Wiedergabe liefert keinen Endwert. Der Browser sieht Wiedergabeereignisse. Ob der Lautsprecher hörbar war, muss am Gerät geprüft werden.

Die synthetischen Fälle laufen mit `./b1 test` und `./b1 browser-test`. Für die Abnahme auf B1 die obigen Beispiele mit einem berechtigten und einem eingeschränkten Profil prüfen, Standortabrufe deaktivieren und eine Rückfrage nach einem Profilwechsel versuchen. Die Modellzuordnung und die wahrnehmbare Verzögerung mit echten Mikrofonen sind installationsabhängig.
