# Kurzchat, Analyse und öffentliche Nachsuche

Im Modus **Automatisch** beantwortet der Kurzchat einfache Definitions- und Versionsfragen wie „Was ist Python?“. Ein Programmierauftrag oder Vergleich geht weiter an die Analyse. Mit `/schnell` und `/analyse` kannst du die Route ausdrücklich wählen.

## Ein öffentliches Thema getrennt prüfen

Bei einer unbelegten aktuellen Angabe erscheint **Aktualität ungeprüft**. Auch bei einer Wissenslücke in der Analyse kann B1 **Öffentliches Thema suchen** anbieten. Der Knopf öffnet das Eingabefeld mit `/web `. Ein angefangener Entwurf bleibt erhalten. Ergänze selbst ausschließlich ein öffentliches Thema, etwa `/web Python aktuelle Version`, und prüfe es vor dem Absenden. Die Vorschau übernimmt keine Frage, Antwort, Projektdatei oder frühere Nachricht. Erst **Senden** startet die separate Suche. Bei ausgeschalteter Websuche bleibt die Auskunft lokal.

## Automatische Nachsuche bei einer Wissenslücke

Bei aktiver Websuche und Recherche ab Stufe 2 ist die [öffentliche Recherche](FREIGABEN.md) unter **Projektwissen** voreingestellt. Sie gilt ausschließlich für selbst getippte Fragen im automatisch gewählten Kurzchat. Wer sie ausschaltet, behält diese Wahl während der Anmeldung auch bei einem Gesprächswechsel. Privatmodus, eingefügter Text, Sprachaufträge, Analyse und ausdrücklich gewählter Kurzmodus erhalten dadurch keine Suchfreigabe.

Bei einer erkannten Wissenslücke, leerer Antwort, erreichtem Längenlimit oder vorübergehender Modellüberlastung prüft B1 die aktuelle Freigabe und das eigenständige öffentliche Thema erneut. Höchstens ein Suchauftrag wird ausgelöst. Der Suchdienst erhält ausschließlich das aus der aktuellen Eingabe abgeleitete Thema. Suchanbieter sehen den Suchtext und die öffentliche IP-Adresse. Gib keine persönlichen Informationen ein. Bei klar erkannten aktuellen Fragen, etwa nach der neuesten Softwareversion, prüft JARVIS zuerst öffentliche Belege. Für andere Themen kann auch eine bestimmt klingende Antwort veraltet sein.

Ein abgeschnittener Kurzchattext erscheint nicht als fertige Antwort und wird nicht in den Verlauf übernommen. Ein abgebrochener Datenstrom, ein Inhaltsfilter oder ein abgewiesener Werkzeugaufruf löst keine Nachsuche aus. Der lokale Modellaufruf wird nicht wiederholt.

### Suchoptionen ändern und widerrufen

Unter **Projekte → Wissen** stellst du die automatische Nutzung von Projektquellen und die öffentliche Nachsuche getrennt ein. Beide Schalter funktionieren auch während **Fundstellen und Wissensgraph**. Ein Widerruf beendet die zugehörige automatische Anfrage, soweit sie noch läuft. Die ausdrücklich gestartete lokale Suche läuft weiter. Einen bereits übermittelten öffentlichen Suchbegriff kann B1 nicht zurückholen.

* **Bestätigt · Ein** oder **Bestätigt · Aus** zeigt den vom Server gemeldeten Stand. Beim schnellen Umschalten wartet B1 auf die Bestätigung der letzten Auswahl.
* Fehlt eine Antwort, fragt der Browser den Stand erneut ab. Bei einer Abweichung steht der bestätigte Wert direkt am Schalter. Bei weiterem Verbindungsfehler bleibt der Zustand als ungeklärt markiert.
* Bis zur Klärung pausieren beide automatischen Suchwege für neue Fragen in diesem Tab. **Erneut speichern** sendet die gewünschte Änderung noch einmal. Prüfe vor dem Wechsel in einen anderen Tab, dass ein Widerruf tatsächlich bestätigt ist. Eine lokale Pause allein ändert die Freigabe auf dem Server nicht.

Die Schalter ändern keine ausdrücklich ausgelöste Suche und keine Rechte der geprüften Stimme.
