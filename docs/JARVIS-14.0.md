# JARVIS 14.0 · Automatische Spracherkennung auf B1

Sprich nach dem Update wie gewohnt mit JARVIS. Sobald eine Stimme vollständig geprüft ist, kann JARVIS die lokale Erkennung während des Gesprächs vergleichen. **Ein Vorlesetest ist dafür nicht erforderlich.** Unter **Stimmen → Stimmprofil → Sprachoptimierung** siehst du die wirksame Stufe, den Fortschritt pro Eingang, mögliche Abweichungen und die automatische Wahl.

## Voraussetzungen

Die [Modellversorgung](MODELLVERSORGUNG.md) prüft beim Start Nano und 2B für die Automatik. **Einstellungen → System** nennt fehlende Dateien. Unter **Projekte → System** zeigt das KI-Kontrollzentrum außerdem, welche Erkenner der Sprachdienst tatsächlich erreicht. Das Bereitstellen der Dateien allein schaltet keinen Erkenner als bevorzugtes Modell frei.

- Für ein Profil ohne eigene Einstellung gilt jetzt **Stufe 3**. Jede zuvor bewusst gespeicherte Stufe bleibt erhalten. Projekt, globale Obergrenze und Stimmprofil müssen Stufe 3 zulassen. Erforderlich sind außerdem **Gespräch und Rückfragen** und mindestens Gedächtnisstufe 2. JARVIS schaltet keine Mikrofone oder zusätzlichen Benutzerrechte frei.
- Die Voreinstellung für neue Installationen ist `B1_ASR=auto`. Mit lokal vorhandenem Cohere-Dienst und geprüften Gewichten stehen Nano und bei Bedarf 2B zur Verfügung. 2B wird zum Beispiel bei kurzen, potenziell handlungsrelevanten oder schlecht verständlichen Aussagen herangezogen. Speicher- und Akkugrenzen gelten weiter.
- Wenn im bestehenden System ausdrücklich `B1_ASR=whisper` steht, bleibt Whisper allein aktiv. Bei `B1_ASR=nano` ist 2B ausgeschlossen. Fehlen Zusatzmodelle, erhältst du weiterhin Antworten mit Whisper. Der Vergleich lädt keine Dateien herunter.
- Die automatische Reihe pausiert bei `B1_AUTO_BENCH=false`, `B1_MODEL_MANAGEMENT=false` oder `B1_AUTOMATION_ENABLED=false`. Bei abgeschalteter Modellverwaltung oder Automatisierung ist höchstens Stufe 2 wirksam. Die Modellwahl für den Textdialog hat eigene Ergebnisse und eigene Freigaben.

## So entscheidet JARVIS

1. **Stimme prüfen.** Nur freigegebene, lokal vollständig verifizierte Eingaben zählen. Verkürzte Nachweise, Wiederholungen derselben Aufnahme, Gegensprechen und geteilte Eingänge bleiben ausgeschlossen. Für Kameras gelten die bisherigen Anwesenheitsregeln. Private Antwortwünsche und erkannte geheime Angaben im Rückgabetext zählen nicht.
2. **Dieselbe Eingabe vergleichen.** Der Sprachdienst vergleicht Whisper, Nano und, wenn verfügbar und nötig, 2B. Leere oder als unsicher erkannte Ausgaben bestätigen niemanden. Bei zwei verschiedenen Wortlauten bleibt die Zuordnung offen. Bei klaren Fragen mit abweichenden Ergebnissen kann die Automatik den dritten Erkenner für dieselbe Aufnahme hinzunehmen. Es gibt keinen erneuten Sprachbefehl.
3. **Je Eingang qualifizieren.** Alle Erkenner brauchen zwölf Vergleiche, davon mindestens elf mit einem weiteren Erkenner mit gleichem normalisiertem Wortlaut. Kein eigener Einzelwert darf über vier Sekunden liegen. Kritische Konflikte etwa bei Zahlen, Verneinungen oder Bestätigungen sperren die betreffende Vergleichsrunde für alle. Auch eine Mehrheit darf bei einem Widerspruch keine Aktion freigeben. Ein mögliches Stoppwort bleibt wirksam.
4. **Bewerten.** Unter geeigneten Kandidaten zählt zuerst die Anzahl der Bestätigungen. Bei Gleichstand zählt die gewichtete Bewertung. Der Geschwindigkeitswert vergleicht die Zeiten auf derselben Aufnahme mit dem schnellsten verfügbaren Ergebnis. Unterschiede unter 40 ms oder unter zehn Prozent der längeren Zeit zählen als gleich schnell. Sonst zählt der Quotient aus schnellerer und eigener Zeit. Verwendet wird der Median dieser Werte.
5. **Auswählen.** Bei Gleichstand bleibt die bestehende Wahl oder die Basisroute bestehen. Ein Wechsel einer bestehenden Wahl benötigt zwei aufeinanderfolgende Vorschläge. Eine Änderung am Modellbestand oder Bewertungsverfahren startet eine neue Reihe. Bisherige Whisper-Vergleiche sind bis dahin als frühere Reihe gekennzeichnet und können keine Wahl auslösen. Gespeicherte Rechte und die persönliche Obergrenze bleiben erhalten.

### Was die Bewertung aussagt

Die Gewichtung beträgt 35 Teile für vorgegebene Solltexte, 25 für abgeschlossene Antworten als Hinweis auf Verständlichkeit, 15 für Korrekturen und Wiederholungen, 15 für Geschwindigkeit und 10 für Stabilität. Fehlende Kriterien bleiben außerhalb des Nenners. Stabilität misst im laufenden Vergleich den Anteil verwertbarer Proben im Zeitlimit. Im freiwilligen Test zählt das Verhältnis von Median zu p95. Die Gewichte ersetzen keine Sicherheitsgrenze.

**Übereinstimmung ist keine gemessene Trefferquote.** Zwei Erkenner können denselben Fehler machen. Im [freiwilligen Sprachtest](JARVIS-13.5.md#eine-stimme-messen) erhält jeder Erkenner denselben bekannten Solltext. Bei gleich vielen Treffern entscheiden Bewertung und p95. Eine gültige manuelle Wahl am selben Eingang hat bis zu 24 Stunden Vorrang. Ein Modellwechsel macht sie ungültig.

Hinweise aus dem Gespräch werden nur bei freigegebener Detaildiagnose, persönlicher Stufe 4 und den nötigen Gedächtnis- und Vorliebenrechten für höchstens zwölf Vorgänge im Arbeitsspeicher berücksichtigt. Eine abgeschlossene Antwort beweist keine richtige Absicht. Eine Korrektur oder Wiederholung kann die Bewertung mindern. Ausbleibende Rückmeldung gilt nicht als Lob.

Bei aktivierter lokaler Schattenbewertung und den erforderlichen Rechten der Stufe 4 kann JARVIS zwei verschiedene, vorab gefilterte öffentliche Wissensfragen im Leerlauf sprachlich vergleichen. Nur bei vollständig verifizierter Browsersprache mit Sprachgedächtnis und Detaildiagnose. Es gibt höchstens einen offenen Vergleich für maximal zwei Minuten. Die Anfrage geht werkzeugfrei an das qualifizierte lokale Schnellmodell. Der Lernmodus zeigt nur einen Hinweis. Daraus folgt weder eine Modellfreigabe noch eine Antwort oder Handlung. Private und kritische Aussagen sind ausgeschlossen.

## Stufen und Rückfall

| Stufe | Wirkung |
|---|---|
| 0 | Optimierung beenden und Messwerte dieses Profils löschen. |
| 1 | Lokale Vergleichswerte sammeln. |
| 2 | Empfehlungen anzeigen und die Basisroute verwenden. |
| 3 | Geeigneten Erkenner automatisch wählen und bei Qualitätsproblemen zurückfallen. |
| 4 | Zusätzlich kurzzeitig aus wiederholten Korrekturen und Antwortzeiten lernen, sofern Antwortvorlieben und Gedächtnisstufe 4 freigegeben sind. |

Bei einem Widerspruch, Ausfall, drei langsamen Erkennungen über jeweils vier Sekunden, zwei unklaren Erkennungen unter drei oder Unterschreiten der Qualitätsgrenze fällt die Wahl auf die konfigurierte Basis zurück. Auf Stufe 4 können auch wiederholte Korrekturen den Rückfall auslösen. JARVIS beginnt mit frischen Vergleichspaaren. Sobald die Anforderungen erneut erfüllt sind, kann die Wahl wieder automatisch aktiv werden. Eine gescheiterte Anfrage wird nicht erneut als Befehl ausgeführt.

Mit **Messwerte löschen** und dem lokalen Anmeldecode setzt du die Daten eines Profils zurück. Auf Stufen 1 bis 4 beginnt die Messung anschließend wieder. Zum dauerhaften Abschalten wähle **Stufe 0** und **Stufe speichern**.

## Datenschutz und Neustart

Unter **Einstellungen → Audio** gewählte Ein- und Ausgaben, Vorlesen und die Auswahl zusätzlicher Mikrofone bleiben lokal im Browser erhalten. Das gilt bei derselben Adresse im selben Browserprofil, solange der Browserspeicher verfügbar bleibt. Gerätenamen werden dafür nicht gespeichert. Fehlt ein gewähltes Gerät, prüfe die angezeigte Zuordnung oder wähle bewusst ein anderes. Zusätzliche Mikrofone starten nur durch eigenes Einschalten des Aktivierungsworts. Ein gespeicherter Haken ersetzt keine Gerätefreigabe. Frühere, ausschließlich in einer geöffneten Seite vorhandene Auswahlen müssen einmal im neuen Stand gespeichert werden.

Die Qualitätsdaten liegen in der verschlüsselten Stimmprofildatenbank auf B1. Pro Eingangszuordnung bleiben begrenzte Fenster mit Laufzeiten, Übereinstimmungs- und Kritikalitätsmerkmalen sowie der Prüfstand, der Auswahlstatus und gegebenenfalls ein fester Rückfallgrund erhalten. Diese Statistik enthält keine Audiodateien, Transkripte oder Stimmabdrücke. Der separat freizugebende [Lernmodus für Dialoge](LERNMODUS.md) bleibt unabhängig.

- Pro Profil werden höchstens 16 Zuordnungen aufbewahrt. Nach 30 Tagen ohne weitere Vergleichsmessung wird eine Reihe verworfen. Ein gewöhnlicher Neustart bewahrt gültige Reihen. Profil- und Projektwiderruf, Löschen und Wiederherstellung verwerfen die zugehörigen Freigaben für die Auswahl. Nach einer Wiederherstellung gilt für vorhandene Profile höchstens Stufe 2, bis du wieder eine höhere Stufe speicherst.
- Der Browser leitet aus seiner lokalen Gerätekennung und einem lokalen Zufallswert eine projektspezifische Kennung ab. Der Server erhält weder Klartext-Gerätekennung noch Mikrofonbezeichnung. Eine zweite, profilorientierte Zuordnung schützt die Trennung im Tresor. Der kurzlebige Marker für Gesprächsfortsetzung und Sprachrechte bleibt davon unabhängig.
- Bei gesperrtem Browserspeicher, fehlender stabiler Gerätekennung oder fehlender Web-Crypto-Unterstützung bleibt die Browserreihe auf die Sitzung beschränkt. Ein anderes Mikrofon oder ein neuer Browser kann eine eigene Reihe beginnen. Raumterminals, Kameras und der lokale Audioeingang werden getrennt geführt.

## Aktualisieren und prüfen

Folge dem [gesicherten Updateablauf](JARVIS-10.0.md#aktualisierung). Bereite Web, Sprachdienst und bei Verwendung auch den optionalen Cohere-Dienst aus demselben Stand vor. Für Cohere gelten die [lokalen Installationsschritte](JARVIS-11.5.md#cohere-optional-offline-bereitstellen). Behalte das bestehende Docker-Startprofil bei, zum Beispiel `./b1 offline` oder `./b1 offline-terminals`. Lade die Oberflächen neu.

Prüfe in **Arbeit → System**, welche Erkenner tatsächlich bereitstehen. Unter **Stimmen** kannst du den Fortschritt beim normalen Sprechen kontrollieren. Ohne zwei beteiligte Erkenner beginnt keine neue Vergleichsreihe. Für die Abnahme mit echten Mikrofonen eignen sich ruhige und laute Situationen, unterschiedliche Abstände, Verneinungen und Sprecherwechsel. Die automatisierten Tests verwenden synthetische Signale. Sie liefern keine Leistungswerte für deine Wohnung.
