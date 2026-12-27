# Freiwilliger Lernmodus für Dialoge

## Einen Lauf starten

1. Im gewünschten Projekt unter **Arbeit → System → Lernmodus für Dialoge** die Laufzeit wählen. Möglich sind 30 Minuten, 2, 8 oder 24 Stunden, 7 Tage oder bis zum manuellen Abschalten.
2. Die beiden Optionen einzeln prüfen. **Kurze Textbeispiele** ergänzt bei Problemen gefilterte Ausschnitte. **Wiederholte Auffälligkeiten** erlaubt der lokalen Entwicklung eine Auswertung aus festen Kategorien und Zählwerten. Beide Optionen sind im Startdialog vorausgewählt und lassen sich vor der Freigabe abwählen.
3. Den lokalen Anmeldecode eingeben und **Lernmodus starten** wählen. Das Projekt muss lokal sein. Gedächtnis, Skills und die Projektrechte für Gedächtnis, Planung und Übung ab Stufe 2 sind erforderlich. Der Modus ist ab Werk aus.
4. Im normalen Dialog arbeiten. Bei einem Fehler möglichst konkret korrigieren. Wo **Hilfreich** oder **Verbessern** angeboten wird, hat die ausdrückliche Bewertung mehr Aussagekraft als eine vermutete Korrektur.
5. Mit **Neu auswerten** die Übersicht aktualisieren. **Letzte Vorgänge ansehen** zeigt Zeiten, Weg und Ergebnis je Vorgang. **Beispiel ergänzen** erlaubt für geeignete Textantworten ein selbst formuliertes, bewusst geprüftes Beispiel mit Anmeldecode. Einzelne Beispiele lassen sich entfernen.

Die Freigabe gilt pro Anmeldung. Nach einer Neuanmeldung oder einem Neustart braucht diese Sitzung **Hier freigeben** und erneut den Code. Die Laufzeit läuft dabei weiter. Im Dauerbetrieb erscheint nach jeweils 24 Stunden eine Erinnerung in der angemeldeten Oberfläche. Sie kann dort bestätigt werden. Es gibt keine Nachricht an externe Dienste.

## Was die Zahlen bedeuten

- JARVIS zählt getippte Anfragen und freigegebene, frisch stimmgeprüfte Browseranfragen. Für Sprache sind zusätzlich Sprachgedächtnis, das persönliche Gesprächsrecht und Sprachstufe 2 erforderlich. Ungültige Identitäten, kurze Anschlussproben, Überlagerungen, erkannte gemeinsame Räume und private Antworten werden ausgelassen. Vor der Prüfung verworfene oder gar nicht empfangene Anfragen fehlen deshalb in dieser Statistik.
- Ein Eintrag beschreibt die Eingabeart und Größenklasse, Route und gegebenenfalls Modellklasse, Werkzeugart, Vorschlag oder Bestätigung. Er erfasst verfügbare CPU-, Speicher- und GPU-Werte, Zeit bis zur ersten Textausgabe, Erkennungszeiten und Gesamtdauer. Angaben können je nach Weg fehlen. Die Modellklasse beschreibt die ausgewählte Route. Sie belegt keine bestimmte Gewichtsdatei.
- **Antwort** bedeutet, dass der Server eine Antwort geliefert hat. Ob sie hörbar, richtig oder eine Handlung erfolgreich war, ist damit offen. Leere, unvollständige, verweigerte, abgebrochene und unklare Antworten sowie Zeitüberschreitungen werden getrennt gezählt. Ein fehlender Klick oder eine Gesprächspause sind kein negatives Urteil.
- Median und p95 betreffen abgeschlossene Antworten in Millisekunden. p95 ist der aufgerundete 95-Prozent-Rang. Zeiten über vier Sekunden sind ein Prüfhinweis. Die Wartezeit am Server umfasst weder die Wiedergabe am Lautsprecher noch die Zeit vor Eingang der Anfrage.
- Eine mögliche Korrektur wie „Nein, ich meinte …“ wird nur mit der vorigen Antwort derselben Sitzung, desselben Laufs und derselben Eingabeart innerhalb von drei Minuten verknüpft. Sie löst keine automatische Abwertung aus.

## Von der Beobachtung zur Verbesserung

Die Übersicht priorisiert Ausfälle, Erkennungsprobleme, ausdrückliche negative Bewertungen, unklare Antworten, mögliche Korrekturen, Belegung und langsame Antworten. Zur Anzeige zählen die noch vorhandenen Daten im Projekt, auch aus früheren Läufen.

Bei erteilter Auswertungsfreigabe kann ein lokaler Wartungsprüfer während des laufenden Zeitfensters die Funktion `app.dialog_insights.local_review()` im Webdienst abfragen. Ab drei gleichartigen Fällen je Projekt, Eingabeart, Weg und Werkzeugklasse liefert sie ausschließlich feste Problemklassen, Eingabeart, Weg und Anzahl aus dem aktuellen Lauf. Es gibt keine Projekt-, Sprecher- oder Werkzeugnamen, Texte oder Gerätekennungen in dieser Übergabe. Läufe, die komplett zwischen zwei Prüfungen liegen, können nur in der Oberfläche ausgewertet werden.

Die Entwicklung bildet einen Befund mit synthetischen Daten nach, prüft einen Gegenfall und ergänzt einen Regressionstest. Nur belegte Korrekturen durchlaufen die regulären lokalen Prüfungen und die Abnahme. Ein Rückgang der Auffälligkeiten lässt sich in einem Folgelauf mit vergleichbaren Aufgaben prüfen. Die Diagnose selbst ändert keine Modelle, Prompts, Geräte, Autonomiestufen oder Freigaben. Sie ist vom bestehenden Skill-Lernen, den Modellvergleichen und der Sprachoptimierung getrennt. Es werden keine Modelle trainiert oder automatisch kontaktiert. Der optionale P40-Weg für die Entwicklung bleibt auf die bereits freigegebenen synthetischen Fälle beschränkt.

## Datenschutz und Löschen

Automatische Beispiele kommen bei Korrekturen, Ausfällen, unklaren oder langsamen Antworten infrage. Nur kurze, einzeln geprüfte Eingaben aus werkzeugfreien Textdialogen werden berücksichtigt, mit höchstens 200 Zeichen pro Textteil. Eine Antwort kommt nur ohne Verlauf, Zusammenfassung oder abgerufenen Kontext hinzu. Bekannte Geheimnismuster, Links, persönliche Kennungen und Steueranweisungen führen zum Verwerfen eines Beispiels. Filter können frei formulierte persönliche Angaben übersehen. Für sensible Themen zuerst stoppen oder ein privates Gespräch wählen. Der Lernmodus übernimmt keine als eingefügt erkannten Texte, Aufnahmen, Transkripte, Bilder, Werkzeugparameter oder Inhalte privater Quellen.

**Jetzt stoppen** beendet die Erfassung einschließlich noch nicht verbuchter Antworten und die Freigabe für die Entwicklung. Private Gespräche, Projektwechsel, geänderte Rechte und Notstopp beenden die Erfassung ebenfalls. Gespeicherte Einträge bleiben nach dem Stoppen zur lokalen Einsicht erhalten. **Alle Lerndaten löschen** erfordert den Anmeldecode und entfernt die Diagnosedaten dieses Projekts. Das Löschen des Projektgedächtnisses umfasst sie ebenfalls.

Im verschlüsselten lokalen Produktivgedächtnis bleiben je Projekt maximal 500 Vorgänge und 100 Beispiele. Die Altersbereinigung nach 30 Tagen läuft beim Start, beim Öffnen der Auswertung und im Betrieb stündlich. Frühere verschlüsselte Sicherungen und das separat geregelte normale Projektgedächtnis bleiben von der Löschung der Diagnose unberührt.
