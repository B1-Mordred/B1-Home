# JARVIS 13.5 · Sprachoptimierung auf B1

> Die folgenden Voreinstellungen und Speicherfristen beschreiben Version 13.5. Seit [JARVIS 14.0](JARVIS-14.0.md) läuft zusätzlich ein automatischer Vergleich im Gespräch mit eigener, verschlüsselter Statistik. Die persönliche Voreinstellung für die Auswahl ist jetzt Stufe 3.

Unter **Stimmen → Stimmprofil → Sprachoptimierung** kannst du prüfen, wie gut JARVIS deine Stimme an einem bestimmten Eingang versteht. Standardmäßig gibt es Empfehlungen auf **Stufe 2**, sofern Profil und Projekt dafür freigegeben sind. Der Vergleich startet erst mit deiner Zustimmung. Eine automatische Erkennerwahl braucht mindestens Stufe 3 und eine bestandene Messreihe.

## Auf B1 aktualisieren

Verwende den [gesicherten Updateablauf](JARVIS-10.0.md#aktualisierung) und bereite die Docker-Images für **Web und Sprache** aus demselben Commit vor. Behalte das bisherige Startprofil bei, für den vollständig lokalen Betrieb etwa `./b1 offline` oder `./b1 offline-terminals`. Lade die geöffneten Oberflächen anschließend neu. Die Sprachoptimierung braucht weder einen Internetzugang noch einen zweiten Rechner. Sie installiert keine Modelle.

Whisper bleibt mit `B1_ASR=whisper` die Voreinstellung. Damit kannst du eine Referenz messen. Für einen Vergleich mit Cohere Nano oder zusätzlich 2B benötigst du die [lokal vorbereiteten Gewichte und das passende Profil](JARVIS-11.5.md#cohere-optional-offline-bereitstellen). Die Wahl des Textmodells im KI-Kontrollzentrum bleibt unabhängig davon.

## Eine Stimme messen

1. Wähle dein Hauptmikrofon im Browser. Öffne in **Stimmen** das gewünschte Profil mit der Berechtigung **Gespräch und Rückfragen**.
2. Gib den lokalen Anmeldecode ein. Wähle unter **Sprachoptimierung** den Eingang und **Erkenner vergleichen**. Der Test benötigt die Zustimmung der sprechenden Person. Bei weiteren Anwesenden hole auch deren Zustimmung ein.
3. **Browser oder USB am Browser** · Beende zunächst einen laufenden Stationsdauerbetrieb. Lies zwölf Proben mit **Probe starten** und **Probe beenden** vor. Auf einen vollständigen Satz folgt jeweils eine kurze Antwort. Sprich die Antwort innerhalb von 30 Sekunden am selben Mikrofon. Bei abgelaufener Stimmprobe wiederholst du das Paar. Der Test pausiert die reguläre Stimmprüfung. Aktiviere sie nach Abschluss oder Abbruch erneut.
4. **ALSA auf B1, Kamera oder Raumterminal** · Aktiviere den betreffenden Eingang zuerst mit der Stimmprüfung für diese Anmeldung. Starte jede der zwölf vollständigen Proben wie eine neue Anfrage am Gerät. Warte jeweils auf den nächsten Satz im Browser. Beende danach den Testmodus. Der gewählte Eingang verarbeitet bis dahin ausschließlich Proben. Andere Eingänge bleiben aktiv. Freigegebene Gemeinschaftsterminals und Kameras mit zusätzlicher Gesichtspflicht sind ausgeschlossen. Für Kameras braucht das Profil Raumauskünfte und die Kamera muss die Anwesenheit genau einer Person bestätigen können.
5. Öffne die Auswertung im Profil. Prüfe Treffer, kritische Fehler, Zeiten und Kurzantworten. Mit erneutem Anmeldecode kannst du die persönliche Obergrenze ändern und **Stufe speichern**. Ein gültiger Vergleich bleibt beim Wechsel von Stufe 2 auf 3 erhalten.

Beide Testarten sind auf zehn Minuten begrenzt. Testwörter wie „Ja“, „Stopp“ und „Nicht fünfzig“ gelangen während der Messung weder in den Befehlsweg noch in den Dialogverlauf. Bei Mikrofonwechsel, Abbruch oder abgelaufener Freigabe wird aus einer unvollständigen Reihe kein Modell ausgewählt.

## Stufen und Rechte

| Stufe | Wirkung im Profil |
|---|---|
| 0 | Persönliche Optimierung aus. Vorhandene Messreihen und Lernwerte des Profils werden gelöscht. |
| 1 | Messwerte und Vergleichsergebnisse anzeigen. |
| 2 | Einen geeigneten Erkenner empfehlen. Die konfigurierte Spracherkennung bleibt aktiv. |
| 3 | Den geprüften Erkenner für dieses Profil an diesem Eingang automatisch verwenden. |
| 4 | Zusätzlich wiederholte Korrekturen und Antwortzeiten für vorübergehende Anpassungen nutzen. |

Es gilt die niedrigste Grenze aus persönlicher Einstellung, Profil, Projekt und globaler Sprachfreigabe. Die Messung erfordert Gesprächskontext und mindestens Gedächtnisstufe 2. Die Schaltfläche für den Raumtest erfordert mindestens Sprachstufe 3. Bei abgeschalteter Automatisierung ist höchstens Stufe 2 wirksam. Für das Lernen gelten zusätzlich **Persönliche Antwortvorlieben speichern**, Gedächtnisstufe 4 und ein voller Stimmnachweis. Ausdrückliche Vorlieben haben Vorrang. Ein Mikrofon erteilt keine Rechte.

## Funktionen und Grenzen

| Phase | Umsetzung |
|---|---|
| 32.1 | Pro Eingang werden Rauschpegel, Signalabstand und Übersteuerung gemessen. Ab drei Proben passen sich die Schwellen für Rückfragen und Unterbrechungen innerhalb fester Grenzen an. Die letzten zwölf Messungen verfallen nach jeweils 15 Minuten. |
| 32.2 | Dieselbe freiwillige Aufnahme durchläuft lokal alle verfügbaren, konfigurierten Erkenner nacheinander. Aus dem Sprachdienst kommen pro Modell nur Treffer und Laufzeit zurück. |
| 32.3 | Unter den geeigneten Modellen entscheidet zuerst die Anzahl richtiger Antworten, dann die mittlere Laufzeit (Median), dann das 95. Perzentil. Die Auswahl gilt pro Projekt, Person und Eingang. Der Browser bindet sie an das Hauptmikrofon im aktuellen Tab. |
| 32.4 | Ein Filter dämpft ausgeprägtes Netzbrummen bei kurzen Antworten. Stimmprüfung und Schutz gegen künstliche Stimmen bleiben verpflichtend. Eine kurze Antwort braucht eine offene Rückfrage und dieselbe Stimme. Höchstens zwei Kurzantworten dürfen auf einen vollen Nachweis folgen. |
| 32.5 | „Noch einfacher“, „In einem Satz“ und „Ein konkretes Beispiel“ beziehen sich im Gespräch auf die letzte Erklärung. Ohne Verlauf fragt JARVIS bei einer vollständigen Anfrage nach dem Bezug. |
| 32.6 | Das Gegensprechen prüft nach Abzug der Wiedergabe drei aufeinanderfolgende Audioblöcke. Einzelne gleichmäßige Töne sollen die Ausgabe nicht abbrechen. Ein Abbruch allein autorisiert keinen Befehl. |
| 32.7 | Bei einem einzigen direkt angeschlossenen Eingang kann die Wartezeit für konkurrierende Mikrofone entfallen. Bei der automatischen Auswahl können Whisper und ein weiterer lokaler Erkenner parallel prüfen. Die Browserdiagnose trennt erste Rückmeldung und tatsächlichen Wiedergabestart. |
| 32.8 | Zwei gleichartige Hinweise unter den letzten vier Korrekturhinweisen können kürzere, einfachere oder beispielgestützte Antworten bewirken. Ein Hinweis zählt nur innerhalb von 90 Sekunden nach einer Dialogantwort. Bei wiederholt langsamen Antworten kann JARVIS das Ergebnis zuerst nennen. |
| 32.9 | Bei einem Widerspruch, einem Ausfall, zwei unklaren Erkennungen unter drei, drei Erkennungen über jeweils vier Sekunden oder zwei aufeinanderfolgenden Korrekturhinweisen „Ich meinte …“ pausiert die automatische Auswahl. Die nächste Anfrage nutzt wieder die konfigurierte Basis. |
| 32.10 | **Stimmen → Dialogqualität** zeigt Signalpegel, Zeitverteilung und Ablehnungsgründe. Das Profil enthält Vergleich, aktive Wahl, mögliche Lernhinweise und den Grund eines Rückfalls. |

## Auswahl und Rückfall prüfen

Ein Erkenner muss an allen zwölf Proben teilgenommen haben. Mindestens zehn müssen stimmen, darunter alle sieben kritischen Fälle zu Zustimmung, Verneinung, Stopp und Zahlen. Das 95. Perzentil darf vier Sekunden nicht überschreiten. Bei zwölf Proben zählt dafür der langsamste Wert. Eine Einzelmessung umfasst nur die Erkennung. Die Gesamtdauer kann durch Gegenprüfung, Antwortmodell und Sprachausgabe höher liegen.

Whisper behält bei automatischer Auswahl ein Vetorecht. Bei einem Konflikt gibt es eine Rückfrage oder einen sicheren Stopp. Eine blockierte Aufnahme wird nicht als neuer Auftrag wiederholt. Zum erneuten Freigeben nach einem Rückfall starte einen neuen Vergleich. **Messwerte löschen** entfernt die Auswahl sofort. Ein Wechsel zu **Stufe 0** beendet zusätzlich die persönliche Messung. Die allgemeine Signalverarbeitung und die Schutzprüfungen bleiben aktiv.

## Datenschutz und Abnahme

Die Optimierung speichert nur die gewählte Stufe im Stimmtresor. Im Arbeitsspeicher bleiben höchstens 64 Messreihen für maximal 24 Stunden ab Anlage. Sie enthalten zusammengefasste Ergebnisse, Zeitwerte und feste Kategorien, keine Aufnahmen, Transkripte oder Hardwarekennungen. Ein Webdienst-Neustart verwirft die Reihen. Bei geänderten Profilrechten und nach einer Wiederherstellung werden automatische Stufen auf höchstens 2 begrenzt. Vorhandene Stimmreferenzen und der zeitlich begrenzte Wiederholungsschutz arbeiten weiter.

Für die Abnahme auf B1 zuerst mit Stufe 2 und ohne freigegebene Aktionen im ruhigen Raum und mit üblichen Hintergrundgeräuschen testen. Vergleiche danach am gleichen Platz die Zeiten bis zur hörbaren Antwort, probiere „Stopp“ während einer Ausgabe und prüfe mit einer zweiten Stimme, dass sie keine kurze Bestätigung übernehmen kann. Die automatisierten Tests verwenden synthetische Signale. Aussagen über Trefferquoten und Beschleunigung im eigenen Raum erfordern reale Messungen.
