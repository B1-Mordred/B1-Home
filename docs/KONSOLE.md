# JARVIS auf B1 · Sprachmodus und Arbeitsmodus

Nach der [lokalen Anmeldung ohne Code](SPRACHDIALOG.md) startet JARVIS im Sprachmodus. Erst ein freigegebener Browsereingang mit aktiver Stimmprüfung startet das Mikrofon automatisch. **JARVIS** oben links öffnet den Schnellzugriff mit **Vollbild**. **Projekte** ersetzt den Einstieg „Arbeit“ aus älteren Anleitungen.

## Bedienung

| Ziel | So geht es |
| --- | --- |
| Sprechen | Auf das Mikrofon tippen, sprechen und erneut tippen. „Ich höre zu“ und die Welle zeigen die Aufnahme. Der Pegel stammt aus der laufenden Aufnahme. |
| Zuhören per Aktivierungswort | In **Einstellungen → Audio** das gewünschte Mikrofon auswählen. Bei aktiver Stimmprüfung sind Aktivierungswort und Vorlesen voreingestellt und getrennt abschaltbar. |
| Sprachstil und Stimme | **Einstellungen → Stimme & Persönlichkeit** öffnen. Profil wählen oder kopieren, Soul und Sprechweise anpassen, mit **Hörprobe** prüfen und **Übernehmen** wählen. [Aktivierungstext und weitere Stimmen](SPRACHDIALOG.md#stimme-und-persönlichkeit) |
| Tippen | **Tastatur** wählen oder im Sprachmodus direkt losschreiben. Auf schmalen Bildschirmen im Verlauf scrollen, unten die Nachricht eingeben und **Senden** antippen. Eingabe sendet, Umschalt + Eingabe erzeugt eine neue Zeile. |
| Antwort lesen | Den Antwortauszug oder **Gespräche** wählen. Dort steht die vollständige Antwort. |
| Arbeiten | **Projekte**, **Mein Tag** oder **Räume** wählen. In der Projektleiste mit Tab oder Umschalt+Tab vor- und zurückgehen. Der fokussierte Reiter rollt ins Bild. Mit Eingabe oder Leertaste öffnen. Räume erfordern den eingerichteten Kameradienst. |
| Zurück | Der kleine Lichtring und **JARVIS → Sprachmodus** führen direkt zurück. Escape schließt zuerst das offene Menü, den Dialog oder den Arbeitsbereich. Im reinen Sprachmodus verwirft Escape eine laufende manuelle Aufnahme. |
| Freigaben prüfen | Die gelbe Anzeige öffnet die anstehende Prüfung im Kontrollzentrum. Jede Ablage erfordert weiterhin ihre eigene Bestätigung. Die angezeigte Stufe führt zu den Autonomiegrenzen. |
| Stoppen | **Notstopp** oben rechts stoppt projektübergreifend. Beim Öffnen von **Projekte** liegt der Fokus auf der Überschrift. Mit Tab erreichst du **Projekt stoppen**. Diese Taste setzt das aktuelle Projekt auf Stufe 0. |
| Abmelden | **Einstellungen → Abmelden** wählen. |

Während **Aktualisieren** sind die belegten Projektaktionen abgedunkelt. Warte, bis die Schaltfläche wieder verfügbar ist, und löse die gewünschte Aktion dann einmal aus. JARVIS merkt keine Klicks vor. Projektstopp und Notstopp bleiben erreichbar.

Unter **Einstellungen → Notizen und Erinnerungen** gilt **Löschen** nur für den gewählten Eintrag. Der Entwurf im Eingabefeld und sein Termin bleiben dabei erhalten. Erst wenn du diesen Entwurf speicherst oder dich abmeldest, werden die Felder geleert.

Beim Wechsel bleibt das Mikrofon an derselben Stelle. Der Lichtring verkleinert sich und begleitet die Arbeit. Das Umschalten öffnet kein Mikrofon. Im gewöhnlichen Sprachchat erscheint die erkannte Frage nach Abschluss der Aufnahme. Während der Aufnahme zeigt JARVIS den Pegel. Bei geprüften Stimmprofilen zeigt die Konsole die vom Sprachdienst freigegebene Antwort. Die Animation pausiert bei verborgenem Tab. Die Systemeinstellung für reduzierte Bewegung schaltet die Animation und die Übergänge ab.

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

## Update auf B1

Bei einer eingerichteten **6.0-Installation** genügt das neue Web-Image. Für ältere Stände zuerst die [Aktualisierung auf 6.0](JARVIS-6.md#update-auf-b1) einschließlich Studio beachten. Vor dem Update laufende Arbeiten beenden, den Arbeitsbaum prüfen und die bestehende Sicherung aktuell halten.

```sh
git pull --ff-only
./b1 test
./b1 browser-test
./b1 offline
./b1 smoke
```

Für bereits freigegebene Kameras im LAN beim Start `./b1 offline-cameras` wählen. Anschließend [JARVIS auf B1](http://127.0.0.1:8787/) neu laden.

**Offline-Betrieb**. Der Webcontainer liefert die Bedienelemente, Symbole, Animation und 3D-Vorschau selbst aus. Der Ring nutzt Canvas, die 3D-Vorschau einen lokalen Web Worker. Es gibt keine zusätzlichen Pakete oder externen Schrift-, Grafik- und KI-Dienste für diese Oberfläche. Der Browser-Test läuft mit simulierten Diensten im Docker-Netzwerkmodus `none`.

**Ohne Netz beim Update**. Git-Abruf und erstmaliger Image-Bau können Netzwerkzugriff benötigen. Für ein bereits eingerichtetes, getrenntes B1 den Quellstand und das daraus gebaute und geprüfte Image `b1-home-web:3` vorab übertragen. Auf dem Build-Rechner mit `docker image save -o b1-web.tar b1-home-web:3` exportieren, auf B1 mit `docker image load -i b1-web.tar` laden. Danach mit dem passenden Quellstand `./b1 offline` und `./b1 smoke` ausführen. Die übrigen 6.0-Images und Modelle müssen auf B1 bereits vorliegen.
