# JARVIS 7.0 · Lokaler Arbeitsplatz

Unter **Projekte → Arbeitsplatz** verbindet JARVIS Projektaufträge, Werkstatt, räumliche Angaben und aktuelle Gerätemeldungen. Eine Vorschau lässt sich ohne aktive Geräte ausprobieren. Aus einer vermuteten Tätigkeit entsteht keine Schaltfreigabe.

## Update auf B1

Bei einer Erstinstallation zuerst die [Grundinstallation](../README.md) mit lokalem Gedächtnis und Arbeitsbereich abschließen. Für einen vorhandenen Checkout lokale Änderungen erhalten, den Tresorschlüssel separat sichern und alle verwendeten Images aus demselben Stand vorbereiten.

```sh
git pull --ff-only
./b1 backup
./b1 world-install
./b1 test
./b1 browser-test
./b1 offline
```

`world-install` baut `web` und `studio`. Das Studio führt Bildaufbereitung und Lernproben ohne Netzwerk aus. Die Vorbereitungs- und Testbefehle können Images und Pakete laden. Die Offline-Startbefehle verwenden bereits vorbereitete Images mit `--no-build --pull never`. Im Betrieb werden weder Internet noch ein zweiter KI-Rechner benötigt. Sprach-, Bild- und Projektfunktionen verwenden die vorhandenen lokalen Dienste. Die regelbasierte Planung läuft auch bei ausgefallenem Sprachmodell.

| Gewünschter Betrieb | Einmalig zusätzlich vorbereiten | Start ohne Downloads |
| --- | --- | --- |
| B1 allein | Keine weiteren Dienste | `./b1 offline` |
| B1 mit LAN-Terminals | `./b1 terminals-install` | `./b1 offline-terminals` |
| Geräte | [Geräte einrichten](JARVIS-6.5.md), `./b1 nodes-install` auch bei einem Update für Terminal-USB | `./b1 offline-devices` |
| Geräte und Terminals | Beide Erweiterungen | `./b1 offline-devices-terminals` |
| Kameras mit Terminals | [Kameras einrichten](PHASE-14.md) und Terminals vorbereiten | `./b1 offline-cameras-terminals` |
| Geräte, Kameras und Terminals | Alle drei Erweiterungen vorbereiten und einzeln freigeben | `./b1 offline-devices-cameras-terminals` |

Bei einem vollständig vom Internet getrennten B1 die Basisinstallation wie bisher offline importieren. Für das Update können auf einem vorbereiteten Linux-amd64-Rechner mit gleicher UID und GID die passenden Images gebaut und mit `docker image save` und `docker image load` übertragen werden. Der Kern braucht `b1-home-web:3` und `b1-home-studio:3`, das optionale Terminal `b1-home-terminals:2`, das Gerätenetz `b1-home-nodes:1` und `b1-home-esp:1`. Nur Images und den passenden Code übertragen. Schlüssel, Zugangsdaten und Modelle bleiben auf B1. Die separate [Anleitung für Geräte](JARVIS-6.5.md) beschreibt WLAN, MQTT und Sicherung der Geräteschlüssel.

Die lokale Oberfläche bleibt auf [B1](http://127.0.0.1:8787). Den Anmeldecode zeigt `./b1 login` dort an. `B1_WORLD_ENABLED=false` in `.env` schaltet den Arbeitsplatz beim nächsten Start aus. Der externe Betriebsmodus sperrt ihn ebenfalls. `./b1 offline` startet ohne LAN-Terminal, Gerätenetz, Kameras oder externe Adapter. Es beendet laufende Zusatzdienste. Vor einem Moduswechsel Arbeit sichern und aktive Regelungen beenden.

## Erste Probe mit der Montierung

1. Im Projekt die Zeichnung unter **Wissen** indizieren. Unter **Werkstatt** beispielsweise einen Halter mit Bedarf 2 und Bestand 1 eintragen. Im **Kontrollzentrum** einen Auftrag mit zwei Prüfschritten anlegen.
2. Im Textchat „Jarvis, ich möchte heute Abend an meiner Teleskopmontierung weiterarbeiten“ eingeben. Über **Arbeitsplatz öffnen** den Entwurf prüfen oder das Ziel unmittelbar am Arbeitsplatz eintragen. Bei einer mehrdeutigen Tätigkeit die passende Ansicht wählen.

   Ist **Aus Kontext** mehrdeutig, führt **Arbeitsplatz aktivieren** zur Auswahl **Tätigkeit**. Wähle beispielsweise **Montage** oder präzisiere dein Ziel und nutze erneut **Vorschau**. Erst die bestätigte Aktivierung übernimmt den Arbeitsplatz.
3. **Vorschau** zeigt den letzten Stand, Materiallücken, verfügbare Maße, Quellen und den nächsten offenen Schritt. Ein Klick auf eine Quelle prüft den Dateistand und öffnet einen Textauszug. Für das Bauteil die Ansicht **Maßvergleich** verwenden. Bei einer geänderten Datei erst den Index aktualisieren.
4. Über **Arbeitsplatz aktivieren** eine befristete Ansicht für 2 bis 180 Minuten bestätigen. Ein Auftragsschritt wird erst über die gesonderte Bestätigung des Kontrollzentrums erledigt. Eine Übergabe mit überholtem Schritt verfällt.
5. Unter **Objekte, Entscheidungen und Fortschritt** eine Entscheidung oder den nächsten Arbeitsschritt festhalten. **Fortschritt sichern und beenden** schreibt den bestätigten Eintrag und beendet die Anzeige, Übergaben und Zielregelung im Projekt. Beim nächsten Einstieg steht der Eintrag wieder zur Verfügung.

Der Arbeitsplatz zeigt neben dem Regelungsstatus die Uhrzeit der letzten Rückmeldung. Läuft gerade eine Abfrage, genügt ein Klick auf **Vorschau**. Die Vorschau folgt anschließend, weitere Statusabfragen pausieren während der Bedienung. Bei einem Ausfall bleibt der letzte Stand mit einem Warnhinweis sichtbar, bis wieder eine Rückmeldung vorliegt. Eine unbestätigte Änderung erst nach Prüfung des aktuellen Zustands erneut anfordern. **Arbeitsplatz stoppen** und **Regelung beenden** warten nicht auf den Statusabruf.

## Phasen 19.1 bis 19.10

| Phase | Funktion und Prüfmöglichkeit |
| --- | --- |
| 19.1 · Weltmodell | **Weltmodell und Quellen** verbindet projektspezifische Beziehungen von Räumen, Gegenständen, Geräten, Tätigkeiten, freigegebenen Profilen, Projektschritten, Aufgaben und Quellen. Jeder Eintrag zeigt Herkunft, Zeit und Verlässlichkeit. Für Angaben ohne Erfassungszeit gilt der Abrufzeitpunkt. |
| 19.2 · Situation | Ziel, Projekt, laufende Aufträge, letzte Schritte und lokale Hinweise liefern eine begründete Vermutung. Bei Gleichstand verlangt die Aktivierung eine Auswahl. Bewegung belegt keine Identität. |
| 19.3 · Zielplanung | Die Vorschau ordnet Arbeitsschritte nach Tätigkeit und Relevanz. Materialmangel und offene Belege bleiben sichtbar. Freigegebene Fachfunktionen behalten ihre eigenen Prüfungen, Budgets und Rücknahmeregeln. |
| 19.4 · Raumwechsel | Ein gekoppeltes Gerät erhält erst nach der Übergabe den ausgewählten Arbeitsstand. Der letzte kurze Dialog ist separat wählbar. Ein Wechsel sperrt die alte Anzeige beim nächsten Abruf. |
| 19.5 · Zielregelung | Ein Messgerät, ein Bewegungssignal und bis zu vier PWM-Ausgänge desselben Raums bilden einen Regelkreis für Lux oder Temperatur. Ein optionaler Ersatzsensor und verkleinerte Schritte bei Überschwingen erfordern Stufe 4. |
| 19.6 · Sehen | Einen einzelnen Gegenstand im Foto markieren, vergleichen und nach Bestätigung als Referenz speichern. Bei zwei Prüfungen zeigt JARVIS abweichende Bildbereiche. Fehlteile werden aus dem hinterlegten Bestand ermittelt. Ein Bildtreffer bestätigt keine fachgerechte Montage. |
| 19.7 · Gedächtnis | Ablageorte, Entscheidungen, Erfahrungen, Beziehungen und Vorlieben sind 1 bis 730 Tage gültig. **Korrigieren** ersetzt einen Eintrag nach Vorschau. **Vergessen** entfernt ihn und widerruft den aktiven Kontext. |
| 19.8 · Lernen | Schritte in der gewünschten Reihenfolge zeigen oder „Lerne den Ablauf Zeichnung dann Material dann Protokoll“ eingeben. Das isolierte Studio prüft vollständige, lückenhafte und leere Daten. Die Reihenfolge muss stimmen. Jede Übernahme und Reaktivierung einer älteren Version benötigt eine neue Prüfung und Bestätigung. |
| 19.9 · Oberfläche | Montage, Konstruktion, Elektronik, Wohnung, Fehlersuche und Tagesplanung zeigen unterschiedliche Karten. Der bestehende Sprachmodus mit Lichtring bleibt erhalten. Der Terminalring zeigt Aktivität und Aufnahme. |
| 19.10 · Diagnose | **Betrieb und Diagnose** meldet ausgefallene Dienste, Speicherengpässe, Gerätewarnungen und ungültige Ortsbezüge. Die Reparatur entfernt abgelaufene Einträge und löst ungültige Verweise nach Vorschau. Ausgefallene Hardware bleibt gesperrt. |

## Freigaben und Autonomie

Unter **Projekte → Autonomie** gilt die niedrigste Grenze aus `B1_AUTONOMY_MAX`, Projekt, betroffenen Werkzeugen und gegebenenfalls Geräteprofil, Rolle, Stimmprofil und Kamerafreigabe. Die neuen Werkzeuge **Arbeitsplatz**, **Zielregelung** und **Übergabe und Terminal-USB** starten höchstens auf Stufe 2. Wer eine Stufe anhebt, erteilt damit noch keine Einzelgenehmigung.

| Stufe | Wirkung im Arbeitsplatz |
| --- | --- |
| 0 · Beobachten | Freigabestatus und Stopp bleiben erreichbar. Projektkontext und Steuerung sind gesperrt. |
| 1 · Beraten | Kontext prüfen, Plan entwerfen, lokal simulieren und Bildhinweise einsehen, soweit die jeweilige Quelle freigegeben ist. |
| 2 · Kontrolliert | Befristete Ansicht, Speichern, Korrektur, Lernversionen und Reparatur mit lokaler Bestätigung. |
| 3 · Selbstständig | Nach gesonderter Freigabe eine begrenzte Regelung ausführen oder den freigegebenen Stand an ein gekoppeltes Terminal geben. USB erfordert zusätzlich lokale Handlungen. |
| 4 · Zielorientiert | Innerhalb derselben Freigabe Schrittweite reduzieren oder einmalig den vorab ausgewählten Ersatzsensor übernehmen. Keine automatische Erhöhung der Grenzen. |

Vorschauen sind einmalig und 90 Sekunden gültig. Vor einer Änderung prüft B1 Sitzung, Zustand, Berechtigung und lokalen Anmeldecode nochmals. Projektwechsel, Privatmodus, Rechteänderung, Abmeldung und Notstopp widerrufen laufende Freigaben. Der globale **Notstopp** bleibt über Neustarts aktiv. **Arbeitsplatz stoppen** beendet den Projektkontext einschließlich Regelung und Terminals. **Regelung beenden** beschränkt sich auf die Schaltfreigabe. Bei einem Gerätestopp endet die ganze betroffene Gruppe. Bereits ausgelieferte Daten oder physische Änderungen lassen sich nicht durch Trennen zurückholen.

### Licht und Lüfter

Unter **Projekte → Arbeitsplatz** zuerst bei **Ort** einen Raum wählen und **Licht und Lüfter regeln** öffnen. **Ziel** bietet **Licht · Lux** (Vorgabe 450–550 lx) und **Lüfter · °C** (23–25 °C) an. Bei **Messung** den Lux- beziehungsweise Temperaturfühler und bei **Bewegung** den Bewegungsmelder wählen. Ein bis vier passende Ausgänge markieren. Nach einem Wechsel des Ziels oder Raums die Ausgänge erneut wählen. Beim Schließen von **Projekte** oder beim Projektwechsel wird die Auswahl verworfen.

Fehlt eine Auswahl, zeigt B1 unter den Schaltflächen, was noch benötigt wird. Über **Geräte prüfen** die Bereitschaft im gewählten Raum kontrollieren, anschließend den Arbeitsplatz erneut öffnen. **Simulieren** zeigt Messwert und ersten Sollwert ohne Gerätebefehl. **Regelung freigeben** und **Bei Bedarf einmal starten · 30 min** öffnen zunächst eine Vorschau. Wer sie verwirft, startet keine Regelung.

Für den Regelbetrieb benötigen Arbeitsplatz, Gedächtnis, Zielregelung, Regeln, Smart Home, Geräte und jedes beteiligte Gerät mindestens Stufe 3. Für die Zusatzoptionen gilt jeweils Stufe 4. Automatik muss aktiviert sein. Die Geräte müssen fehlerfrei, ausgeschaltet und ohne konkurrierende Regel bereitstehen. Alle Geber und Ausgänge gehören in denselben Raum. Wenn im Grundriss ein Kamerasignal verlangt wird, muss es frisch und widerspruchsfrei sein.

„Halte meinen Arbeitsplatz zwischen 450 und 550 Lux“ bereitet die Zielwerte vor. Bei einem einzelnen Sollwert wie „Regle das Licht auf 500 Lux“ schlägt B1 einen Bereich von 50 Lux unter bis 50 Lux über dem Sollwert vor. Den Raum, den Helligkeits- und Bewegungssensor sowie die Eckleuchte auswählen. Unter **Licht und Lüfter regeln** die maximale Gesamtleistung aller Lasten, das Zeitfenster und das Energiebudget festlegen. Erst **Simulieren**, danach den Umfang der Freigabe am B1 prüfen. Ein Lüfter kann bei fehlender Kühlwirkung die gewünschte Temperatur verfehlen.

- Eine Regelung pro Projekt, 15 bis 600 Sekunden, höchstens 30 Gruppenänderungen und Schritte bis 15 Prozentpunkte. Alle ausgewählten Ausgänge erhalten denselben prozentualen Sollwert. Weitere Kanäle bleiben aus.
- B1 wartet auf eine neue Messung und Gerätequittungen. Zwei Messungen im Bereich bestätigen das Ziel. Bei ausbleibender Wirkung, fehlendem Bewegungssignal, widersprüchlichen Messungen, abgelaufener Freigabe oder fehlender Quittung endet die Regelung.
- Die Budgetrechnung verwendet das Maximum aus angegebener Gesamtleistung und gemessener Leistung der Ausgänge. Sie berücksichtigt eine Reserve für den Befehlsablauf. Ohne geeigneten Leistungssensor ist der Verbrauch eine Schätzung.
- Bei Ausfall des primären Messgeräts kann ein vorher geprüfter, unabhängiger Geber übernehmen. Ein manueller Stopp oder eine Schutzabschaltung sperrt die Übernahme. Bei Kommunikationsverlust können bestätigte Ausgänge bis zum Ablauf der lokalen Firmware-Freigabe noch bis zu 15 Sekunden aktiv bleiben.

Nur die in der [Geräteanleitung](JARVIS-6.5.md) beschriebenen, separat abgesicherten Kleinspannungsversuche einsetzen. Abschaltung und Lastschutz müssen auch bei Ausfall von B1 funktionieren. Für den ersten Versuch Lasten trennen. Die Software ist keine Schutzeinrichtung.

### Objektgedächtnis und Lernen

Unter **Gegenstand oder Montagestand vergleichen** einen engen Ausschnitt wählen. Bei der ersten Referenz Namen und Beschreibung eingeben, **Bildreferenz** wählen und den Eintrag bestätigen. B1 vergleicht Kanten und Farben. Ab 86 von 100 Ähnlichkeitspunkten und wenigstens sieben Punkten Abstand zum nächsten Gegenstand wird ein Kandidat angeboten. Die Skala ist keine Wahrscheinlichkeit. Perspektive, Beleuchtung und gleich aussehende Bauteile können zu Fehlern führen. Bei **Ablageort** Raum und Position ausdrücklich bestätigen. „Wo habe ich den GPS-Empfänger hingelegt?“ gibt Zeitpunkt und letzten bestätigten Ort aus.

Im Arbeitsplatz werden weder Fotos noch Mikrofonaufnahmen archiviert. Ein ungeprüfter Vergleich verfällt nach drei Minuten. Bestätigte Referenzen enthalten Bildmerkmale. Eingaben mit erkannten sensiblen oder manipulativen Bildtexten werden abgewiesen. Keine Personen oder vertraulichen Unterlagen aufnehmen. Einträge, Referenzen, Lernversionen und die letzten 100 Betriebsereignisse liegen in der lokalen verschlüsselten Projektdatenbank. Sicherungen können frühere Stände enthalten. Der Projektordner hat einen eigenen Schutzbedarf.

Die Lernfunktion kombiniert maximal sieben bekannte Schritte. Sie erzeugt eine überprüfbare Arbeitsansicht. Die Testfreigabe gilt fünf Minuten. Freie Programme, neue Geräterechte oder automatisch installierte Werkzeuge gehören nicht zur Lernsprache. Für ausführbare Projektabläufe gelten weiterhin die [Werkstattprüfungen](JARVIS-6.md) und [Projektaufträge](JARVIS-5.5.md).

## Terminal im lokalen Netz

1. Die [automatische Serversuche](TERMINALS.md) verwendet einen eindeutigen LAN-Anschluss. Bei mehreren Karten `B1_TERMINAL_INTERFACE` setzen. Nur dem vorgesehenen lokalen Netz Zugriff auf TCP 8843 geben. Der Verwaltungszugang auf 8787 bleibt an Loopback gebunden. **Terminals** ist ein separater HTTPS-Dienst mit eingeschränktem Unix-Socket.
2. Mit `./b1 offline-terminals` starten. Ein erneuter Start mit Terminalzugang beendet die alten Websitzungen. Nur das beim Start angezeigte öffentliche Zertifikat über einen vertrauenswürdigen Weg auf den vorgesehenen Geräten einrichten. Zertifikat prüfen, private Schlüssel auf B1 belassen und Warnungen beachten.
3. Am B1 eine eindeutige ID, etwa `werkbank`, den Standort und 2 bis 60 Minuten wählen. Mikrofon- und Bildvergleich sind einzeln optional. Den einmalig verwendbaren Code innerhalb von zwei Minuten unter dem angezeigten HTTPS-Namen im Browser des Telefons, Tablets oder Terminals eingeben.
4. In derselben B1-Sitzung den Arbeitsplatz aktivieren. Vor der Übertragung Ziel, Tätigkeit, bis zu drei Schritte, Kartentitel und optionalen Hinweis prüfen. Die Werkzeuge der weitergegebenen Schritte und die Planung benötigen ebenfalls Stufe 3. Nur auf ausdrückliche Auswahl werden das letzte kurze Gespräch oder einzelne Referenznamen mitgegeben. Beim Gerätewechsel die Übergabe erneut bestätigen.
5. **Trennen** beendet die Kopplung bei bestehender Verbindung. Der Browser verwendet ein geschütztes HTTPS-Cookie. Bei fehlenden Rückmeldungen blendet er die Inhalte aus. Für [Vollbildterminals und Festgeräte](TERMINALS.md) kann die Gerätekopplung über einen Neustart hinweg erhalten bleiben. **Kopplung widerrufen** am B1 entfernt auch abwesende Geräte. `./b1 terminals-off` stoppt den Netzwerkdienst.

**Sprache am Terminal** benötigt Stufe 3 für Sprache, Arbeitsplatz, Gedächtnis und Übergabe. Nach der Kopplung unter **Stimmen** den Eingang `term/werkbank` für das Projekt auswählen, im passenden Profil **Arbeitsplatz** zulassen und die Sprecherprüfung aktivieren. Das Terminal akzeptiert nach Tastendruck „Arbeitsstand“, „Nächster Arbeitsschritt“ und „Was wolltest du mir sagen?“. Die Abfragen beziehen sich auf die übergebenen Angaben. Für weitere Lesezugriffe gelten die [persönlichen Rechte](JARVIS-8.5.md#persönliche-sprachrechte). Bei unsicherer Identität, Wiedergabe oder Wiederholung verwirft B1 die Anfrage. Es gibt keine Sprachfreigabe für Geräte, USB oder Rechteänderungen. Für die bestehenden B1-Mikrofone gelten zusätzlich die jeweiligen Fachrechte, bei Kameras auch der Raumbezug.

### USB an einem vertrauenswürdigen Linux-Terminal

Das Board zuerst über die [Geräteverwaltung](JARVIS-6.5.md) an B1 registrieren und das passende Image erstellen. Am zweiten Rechner sind lokales Linux, Docker, das gleichartige vorbereitete ESP-Image und derselbe Code erforderlich. Die Webanzeige hat keinen USB-Zugriff.

1. Lasten physisch trennen. Am B1 unter **Terminals → USB am Linux-Terminal** genau ein Gerät und eine Version wählen. Arbeitsplatz, Gedächtnis, Übergabe, Firmware, Smart Home und Geräte einschließlich Geräteprofil erfordern mindestens Stufe 3.
2. Nach Freigabe liegt ein verschlüsseltes Paket unter `.local/nodes/transfer/`. Paket und den separat angezeigten Code über getrennte, geschützte Wege transportieren. Die Anzeige beim Wechsel des Bereichs erlischt. Ein Empfänger mit Paket und Code kann die enthaltenen WLAN- und Geräteschlüssel auslesen. Ein exportiertes Paket ist offline nicht widerrufbar.
3. Am Terminal die Uhrzeit, die Geräte-ID und den richtigen seriellen Port prüfen. Innerhalb von zehn Minuten `./b1 terminal-flash /dev/ttyUSB0 /pfad/zum/paket.b1` ausführen. Der Container sieht nur diesen Port und das Paket, hat kein Netzwerk und verlangt die Geräte-ID. Paket, Signaturen, Chipfamilie und Basis-MAC werden geprüft. Die Firmware wird überschrieben und zurückgelesen.
4. Den Prüfcode am B1 eingeben und den Test lokal bestätigen. Das Gerät benötigt im 90-Sekunden-Test zwei frische fehlerfreie Meldungen der gewählten Version mit ausgeschalteten Ausgängen. Der Prüfcode ersetzt keine Hardwareattestierung. Bei einem Fehler Gerät gesperrt lassen und Verbindung sowie Versorgung prüfen.
5. Paketkopien nach Gebrauch entfernen. Eine abgelaufene Zeitprüfung schützt die Zugangsdaten bei Weitergabe des Codes nicht. Bei Verlust WLAN- und Gerätezugang erneuern. Der direkte USB-Weg an B1 bleibt verfügbar.

## Abnahme vor Ort

`./b1 test` prüft unter anderem die gekoppelten Regelkreise mit synthetischen Messungen. `./b1 browser-test` prüft die Oberfläche mit Chromium. Die CI prüft die HTTPS-Grenze, MQTT, die Firmwareprofile und USB mit simuliertem seriellen Gerät. Die Geräteabnahme bleibt separat. Auf B1 ohne Internet neu starten, einen reinen Textauftrag öffnen und das Anlegen, Korrigieren und Vergessen testen. Erst anschließend die optionalen Geräte einzeln prüfen. Für die Lichtprobe die Messung unabhängig kontrollieren und Bewegungsausfall, Schutzkontakt, Netzwerkverlust und Notstopp mit sicherem Prüfaufbau testen. Auf einem zweiten Gerät Ablauf und Widerruf prüfen, bevor vertrauliche Inhalte freigegeben werden.
