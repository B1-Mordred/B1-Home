# JARVIS 14.0 · Automatische Spracherkennung auf B1

Sprich nach dem Update wie gewohnt mit JARVIS. Sobald eine Stimme vollständig geprüft ist, kann JARVIS die lokale Erkennung während des Gesprächs vergleichen. **Ein Vorlesetest ist dafür nicht erforderlich.** Unter **Stimmen → Stimmprofil → Sprachoptimierung** siehst du die wirksame Stufe, den Fortschritt pro Eingang, mögliche Abweichungen und die automatische Wahl.

## Voraussetzungen

Die [Modellversorgung](MODELLVERSORGUNG.md) prüft beim Start Nano und 2B für die Automatik. **Einstellungen → System** nennt fehlende Dateien. Unter **Projekte → System** zeigt das KI-Kontrollzentrum außerdem, welche Erkenner der Sprachdienst tatsächlich erreicht. Das Bereitstellen der Dateien allein schaltet keinen Erkenner als bevorzugtes Modell frei.

- Für ein Profil ohne eigene Einstellung gilt jetzt **Stufe 3**. Jede zuvor bewusst gespeicherte Stufe bleibt erhalten. Projekt, globale Obergrenze und Stimmprofil müssen Stufe 3 zulassen. Erforderlich sind außerdem **Gespräch und Rückfragen** und mindestens Gedächtnisstufe 2. JARVIS schaltet keine Mikrofone oder zusätzlichen Benutzerrechte frei.
- Die Voreinstellung für neue Installationen ist `B1_ASR=auto`. Mit lokal vorhandenem Cohere-Dienst und geprüften Gewichten stehen Nano und bei Bedarf 2B zur Verfügung. 2B wird zum Beispiel bei kurzen, potenziell handlungsrelevanten oder schlecht verständlichen Aussagen herangezogen. Speicher- und Akkugrenzen gelten weiter.
- Wenn im bestehenden System ausdrücklich `B1_ASR=whisper` steht, bleibt Whisper allein aktiv. Bei `B1_ASR=nano` ist 2B ausgeschlossen. Fehlen Zusatzmodelle, erhältst du weiterhin Antworten mit Whisper. Der Vergleich lädt keine Dateien herunter.
- Die automatische Reihe pausiert bei `B1_AUTO_BENCH=false`, `B1_MODEL_MANAGEMENT=false` oder `B1_AUTOMATION_ENABLED=false`. Bei abgeschalteter Modellverwaltung oder Automatisierung ist höchstens Stufe 2 wirksam. Die Modellwahl für den Textdialog hat eigene Ergebnisse und eigene Freigaben.

## So entscheidet JARVIS

1. **Stimme prüfen.** Nur freigegebene, lokal verifizierte Eingaben zählen. Unbekannte Stimmen, wiederverwendete Aufnahmen, verkürzte Stimmnachweise, Gegensprechen und geteilte Raumterminals sind ausgeschlossen. Kameras erfordern eine freigegebene Einzelanwesenheit ohne zusätzliche Gesichtspflicht. Private Antwortwünsche und erkannte geheime Angaben im Rückgabetext werden von der Vergleichswertung ausgenommen.
2. **Dieselbe Eingabe vergleichen.** Der Sprachdienst nutzt die Ergebnisse der ohnehin beteiligten Erkenner. Es gibt keinen zweiten Auftrag, keine Hintergrundaufnahme und keine Wiederholung einer Aktion. Bei einer unsicheren oder leeren Whisper-Referenz wird keine positive Wertung vergeben.
3. **Pro Eingang auswerten.** Für jeden Kandidaten zählen die letzten zwölf geeigneten Vergleichspaare. Mindestens elf müssen in den normalisierten Wörtern übereinstimmen. Bei kritischen Aussagen etwa mit „Nein“, „Stopp“, Zahlen oder Bestätigungen darf es keine Abweichung geben. Kein Erkenner des Paars darf für eine dieser Proben länger als vier Sekunden benötigt haben.
4. **Geschwindigkeit vergleichen.** Gegenüber Whisper muss der Median des Kandidaten auf denselben Aussagen mindestens zehn Prozent und mindestens 40 Millisekunden günstiger sein. Unter geeigneten Kandidaten zählen zuerst die Übereinstimmungen und anschließend der Median. Ist ein hinreichend zuverlässiger Kandidat zu langsam, wird Whisper bevorzugt. Andernfalls bleibt die konfigurierte Basisroute in Betrieb.
5. **Ab der nächsten geeigneten Anfrage umschalten.** Bei einer späteren regulären Änderung einer bestehenden Wahl muss derselbe Vorschlag zweimal hintereinander bestehen. Whisper behält sein Vetorecht. Widersprüche dürfen keine Aktion autorisieren. Sobald sich der aktive Modellstand ändert, verwirft der Sprachdienst die alte Wahl vor ihrer Anwendung und sammelt neue Werte.

Ein Beispiel mit 12 passenden Aussagen und 500 ms Whisper-Median ergibt bei 150 ms für Nano einen ausreichend großen Zeitvorteil. Bei 470 ms bleibt Whisper vorn. Die Laufzeiten der einzelnen Erkenner enthalten keine Antworterzeugung oder Sprachausgabe.

**Übereinstimmung ist keine gemessene Trefferquote.** Zwei Erkenner können denselben Fehler machen. Die [freiwillige Messung mit vorgegebenen Sätzen](JARVIS-13.5.md#eine-stimme-messen) bleibt für einen Vergleich mit bekanntem Wortlaut verfügbar. Eine gültige manuelle Wahl erhält am getesteten Eingang vorübergehend Vorrang. Diese Testreihe bleibt wie bisher maximal 24 Stunden im Arbeitsspeicher. Ein Modellwechsel macht auch sie ungültig.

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

Die Qualitätsdaten liegen in der verschlüsselten Stimmprofildatenbank auf B1. Pro Eingangszuordnung bleiben begrenzte Fenster mit Laufzeiten, Übereinstimmungs- und Kritikalitätsmerkmalen sowie der Prüfstand, der Auswahlstatus und gegebenenfalls ein fester Rückfallgrund erhalten. Diese Statistik enthält keine Audiodateien, Transkripte oder Stimmabdrücke. Der separat freizugebende [Lernmodus für Dialoge](LERNMODUS.md) bleibt unabhängig.

- Pro Profil werden höchstens 16 Zuordnungen aufbewahrt. Nach 30 Tagen ohne weitere Vergleichsmessung wird eine Reihe verworfen. Ein gewöhnlicher Neustart bewahrt gültige Reihen. Profil- und Projektwiderruf, Löschen und Wiederherstellung verwerfen die zugehörigen Freigaben für die Auswahl. Nach einer Wiederherstellung gilt für vorhandene Profile höchstens Stufe 2, bis du wieder eine höhere Stufe speicherst.
- Der Browser leitet aus seiner lokalen Gerätekennung und einem lokalen Zufallswert eine projektspezifische Kennung ab. Der Server erhält weder Klartext-Gerätekennung noch Mikrofonbezeichnung. Eine zweite, profilorientierte Zuordnung schützt die Trennung im Tresor. Der kurzlebige Marker für Gesprächsfortsetzung und Sprachrechte bleibt davon unabhängig.
- Bei gesperrtem Browserspeicher, fehlender stabiler Gerätekennung oder fehlender Web-Crypto-Unterstützung bleibt die Browserreihe auf die Sitzung beschränkt. Ein anderes Mikrofon oder ein neuer Browser kann eine eigene Reihe beginnen. Raumterminals, Kameras und der lokale Audioeingang werden getrennt geführt.

## Aktualisieren und prüfen

Folge dem [gesicherten Updateablauf](JARVIS-10.0.md#aktualisierung). Bereite Web, Sprachdienst und bei Verwendung auch den optionalen Cohere-Dienst aus demselben Stand vor. Für Cohere gelten die [lokalen Installationsschritte](JARVIS-11.5.md#cohere-optional-offline-bereitstellen). Behalte das bestehende Docker-Startprofil bei, zum Beispiel `./b1 offline` oder `./b1 offline-terminals`. Lade die Oberflächen neu.

Prüfe in **Arbeit → System**, welche Erkenner tatsächlich bereitstehen. Unter **Stimmen** kannst du den Fortschritt beim normalen Sprechen kontrollieren. Die Anzeige „Bisher nur Whisper“ bedeutet, dass es noch keine gemeinsame Messung mit einem zweiten Modell gibt. Für die Abnahme mit echten Mikrofonen eignen sich ruhige und laute Situationen, unterschiedliche Abstände, Verneinungen und Sprecherwechsel. Die automatisierten Tests verwenden synthetische Signale. Sie liefern keine Leistungswerte für deine Wohnung.
