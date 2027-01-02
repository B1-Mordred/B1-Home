# B1-Home · JARVIS

**[Verwaltung](docs/VERWALTUNG.md)** führt direkt zu System, Lernmodus, Geräten, Inventar und persönlichen Rechten. Du kannst Einstellungen suchen und für jede Freigabe den Geltungsbereich prüfen. Der [Geräteassistent](docs/VERWALTUNG.md#einrichtungswege-und-prüfnachweise) zeigt je Gerät den passenden Weg bis zur Prüfung.

**Wer sich lokal mit dem B1-Anmeldecode anmeldet, ist im bestätigten Tab Systemadministrator.** Dieselben manuellen Rechte erhält ein bestätigtes persönliches Adminprofil der Stufe 4 unter **[Verwaltung → Adminzugang](docs/VERWALTUNG.md#adminzugang)** mit seiner achtstelligen PIN. Das gilt auch für bereits eingerichtete Adminprofile. Beide können im gewählten Projekt alle Bereiche öffnen, Nutzerrechte verwalten, Geräte einrichten und bedienen sowie den Lernmodus für ganz B1 steuern. Die Projektstufe kann dabei auf 0 bleiben.

Prüfe, wem du diese Rolle anvertraust. Für folgenreiche Änderungen bestätigst du erneut mit dem B1-Anmeldecode oder bei persönlichem Adminzugang mit deiner eigenen PIN. Über **Verwaltung → Systemadministrator · Sperren** beendest du die Freigabe. Die KI, Sprachbefehle und automatische Aufträge behalten ihre eigenen Grenzen.

Die **[bisherige lokale Einrichtung](docs/WERKZEUGSTUFEN.md#lokale-einrichtung-auf-stufe-4)** auf Projektstufe 4 bleibt verfügbar. Notstopp, Privatmodus, Gerätegrenzen und einzelne Bestätigungen bleiben wirksam. Die Anmeldung erhöht keine KI-Stufe und startet keine Automatik.

**[Tasmota](docs/TASMOTA.md)** liefert freigegebene Luft-, Strom- und Wassermessungen über MQTT. Im [Geräteverzeichnis](docs/JARVIS-12.0.md) kannst du außerdem den Druckerstatus prüfen und kompatible AV-Receiver bedienen.

**[JARVIS-Gateway](docs/JARVIS-GATEWAY.md)** kombiniert einen ESP32-WROOM, CC2652P7 und einen lernfähigen IR-Sender mit WLAN oder W5500-Ethernet. Zigbee2MQTT läuft optional in Docker auf B1. [Stückliste und Anschlussplan](docs/JARVIS-GATEWAY.md#stückliste-und-anschlussplan) · [Fernbedienungen anlernen](docs/IR-HUB.md)

**[Tuya und Smart Life](docs/TUYA.md)** ergänzt das Geräteverzeichnis um WLAN, Zigbee2MQTT, Bluetooth LE und kompatible Hub-Untergeräte. Der optionale Dienst unterstützt kanalweise Freigaben, Messwerte, Sprachvorschläge und Regeln. Die Cloud bleibt standardmäßig aus.

**[Zigbee2MQTT](docs/ZIGBEE.md)** kann freigegebene Messungen von Kontakten, Bewegungsmeldern, Tastern und Klimasensoren an den lokalen Gerätebroker weitergeben. Heizungs- und Rollladenwerte sind nur lesbar.

**[ONVIF-Kameras](docs/PHASE-14.md)** erscheinen bei passenden WS-Discovery-Meldungen automatisch im Geräteverzeichnis. Die Profilprüfung unterscheidet Bildquellen, Mikrofon, Audioausgang und PTZ.

**[Shelly Gen2 bis Gen4](docs/SHELLY.md)** verbindet lokale Steckdosen, Relais, Lichtausgänge und Energiezähler über WLAN. Unter **Projekte → Geräte** lassen sich Kanäle einzeln freigeben, Messwerte lesen und Regeln einrichten. Ein Gerätepasswort kann auf Wunsch verschlüsselt auf B1 gespeichert werden.

**[Geräte einzeln freigeben](docs/WERKZEUGSTUFEN.md#bedienung-und-automatik)** unter **Projekte → Geräte**. Nach dem Update bleiben Geräte und Profile erhalten. Für die Bedienung außerhalb des persönlichen Adminzugangs gibst du Browser, Terminal oder Stimme einzeln je Gerät frei. Automatische Regeln erhalten ein eigenes Recht.

**[JARVIS 14.5 · Mediathek](docs/JARVIS-14.5.md)** verbindet eigene und geteilte Plex-Bibliotheken mit schreibgeschützten SMB- und NFS-Freigaben. Wiedergabe im Browser, auf privaten Raumterminals und auf kompatiblen Smart-TVs. Die optionale Einrichtung beginnt auf dem Betriebsrechner mit `./b1 cinema-install`. Danach lassen sich Geräte und Quellen unter **Mediathek → Gerät oder Quelle hinzufügen** verwalten. Für ein erkanntes TV-Gerät kann ein berechtigter Administrator auch „Hey Jarvis, verbinde meinen Fernseher“ sagen. Im Offline-Profil bleibt Plex abgeschaltet.

**[JARVIS als Vollbildterminal](docs/TERMINALS.md)** findet B1 im lokalen Netz. Bei aktiviertem Arbeitsplatz starten Terminaldienst und DNS-SD standardmäßig mit. Bestehende Installationen brauchen einmalig `./b1 terminals-install` und einen Neustart im bisherigen Profil. Unter **Terminal herunterladen** gibt es vor der Anmeldung die Installationspakete und den stabilen Browsernamen. Am geprüften HTTPS-Namen kann ein Terminal mit dem B1-Anmeldecode direkt als Festgerät eingebunden werden. Die Geräte- und Sprachrechte bleiben separat. `./b1 terminals-off` schaltet den LAN-Zugang dauerhaft aus.

**[Modellversorgung und Warnungen](docs/MODELLVERSORGUNG.md)** prüft beim Start die benötigten Dateien und ergänzt fehlende Modelle zuerst lokal. Für eine Installation ohne lokale Kopien am B1-Terminal einmalig `./b1 model-sources allow` vor `./b1 install` ausführen. `./b1 model-sources off` widerruft den Bezug. Offline-Starts greifen immer nur auf lokale Dateien zu.

**[Selbstauskunft und Sprachsteuerung der Einstellungen](docs/SELBSTAUSKUNFT.md)** · Frag „Ist dein Lernmodus aktiv?“ und anschließend „Zeig mir das“. Ab Stufe 3 kann JARVIS mit Navigationsrecht die passende Einstellung öffnen. Änderungen für ganz B1 erfordern Stufe 4, ein eigenes Recht und eine Bestätigung.

**[JARVIS 14.0 · Automatische Spracherkennung](docs/JARVIS-14.0.md)** vergleicht lokal Whisper, Cohere Nano und 2B ohne festen Referenzerkenner. Unter **Stimmen → Stimmprofil → Sprachoptimierung** siehst du die letzten zwölf geeigneten Vergleichspaare je Kandidat. Ab Stufe 3 erfolgt die Auswahl automatisch. Die persönliche Voreinstellung ist 3. Bestehende Grenzen bleiben wirksam.

Der [freiwillige Sprachtest aus JARVIS 13.5](docs/JARVIS-13.5.md) ergänzt die laufende Auswertung um eine Messung mit bekanntem Wortlaut.

**[Interaktiver Wohnungsplan](docs/RAUMPLAN.md)** zeigt unter **Räume** den lokalen Grundriss in 2D und 3D mit Sweet-Home-3D-Möbeln, Gerätepositionen, WLED-Licht, Raumklima, Belegung und Valetudo-Fahrweg.

**[JARVIS 13.0 · Hausautomation](docs/JARVIS-13.0.md)** verbindet lokale Sensoren und WLED-Leuchten. Unter **Projekte → Geräte → Hausautomation** findest du den Raumplan, Gruppenszenen, Regelvorschau und Diagnose. „Hey Jarvis, aktiviere die Gruppenszene Kino“ startet die hinterlegte Szene. Dauerbetrieb und automatische Dimmregeln haben eigene Freigaben.

**[JARVIS 12.5 · Lokale Sensoradapter](docs/JARVIS-12.5.md)** entwickelt und simuliert standardmäßig Leseadapter für passende, per mDNS gemeldete HTTP-Sensoren. Unter **Projekte → Geräte → Sensoradapter** kannst du eine lokale Beschreibung ergänzen, geprüfte Versionen vergleichen und echte Messungen einzeln freigeben. Mit persönlichem Sprachrecht beantwortet JARVIS „Welche Sensorwerte gibt es?“.

**[JARVIS 12.0 · Lokales Geräteverzeichnis](docs/JARVIS-12.0.md)** zeigt unter **Projekte → Geräte** neue Funde, Verbindungen und verfügbare Funktionen. Das **3D**-Symbol öffnet eine schematische Ansicht zum Drehen, Zoomen und Zerlegen. Zugeordnete Geräte kannst du auch im Grundriss auswählen. Alle 30 Sekunden prüft JARVIS die im LAN angekündigten Diensttypen. Das erfasst auch variable Dienstnamen etwa beim Creality K2 sowie VNC, Dateidienste, Drucker, Scanner und Smart-Home-Geräte. Als Administrator kannst du fragen „Hey Jarvis, welche VNC-Server sind online?“ **Ansehen** öffnet die Auswahl. Bestätigte Hinweise bleiben pro Projekt gespeichert. Die Suche startet automatisch im lokalen Docker-Betrieb. Mit „Hey Jarvis, welche Geräte sind online?“ erhältst du eine Übersicht für dein Stimmprofil. Kameras, Mikrofone und Roboter behalten ihre eigenen Freigaben.

**[WLED · Lokale Lichtsteuerung](docs/WLED.md)** findet Controller standardmäßig per mDNS ohne manuelle IP-Einträge. Bei eindeutiger Projektwahl werden sie automatisch auf Stufe 2 eingebunden. Für die Benennung als Administrator „Suche WLED-Leuchten“ sagen. Unter **Projekte → Geräte** lassen sich RGB, Warmweiß, Abschnitte, Lauflicht und Lichtbilder steuern. Ab Stufe 2 schalten berechtigte Stimmprofile direkt. Der lokale Docker-Start mit `./b1 offline` genügt.

Der **[Lernmodus für Dialoge](docs/LERNMODUS.md)** liegt unter **Verwaltung → Lernmodus für Dialoge**. Als Systemadministrator kannst du ihn auf jeder Projektstufe nach erneuter Bestätigung starten oder ausschalten. Die Freigabe für ganz B1 erfasst gefilterte Dialoge und Verarbeitungsdaten an zugelassenen Eingängen in allen Projekten, auch auf Stufe 0. Bei einem älteren systemweiten Lauf wähle dafür **Auf alle Projektstufen erweitern**. Die Auswertung bleibt je Projekt getrennt. Privatmodus, Notstopp und Eingangsrechte gelten weiter. Persönliche Läufe je Browser und Projekt bleiben separat verfügbar. Neue Installationen und Updates erteilen keine automatische Freigabe.

**[JARVIS 11.5 · Modellqualität und KI-Kontrollzentrum](docs/JARVIS-11.5.md)** bevorzugt Qwen4 für den lokalen Automatikdialog. Unter **Arbeit → System** kannst du Modelle vergleichen, die Autonomiestufe begrenzen und geprüfte Kandidaten wählen. LFM3 bleibt CPU-Reserve. Cohere Nano und 2B lassen sich optional offline ergänzen. Die [Daueraufträge aus 11.0](docs/JARVIS-11.0.md) behalten ihre eigenen Freigaben.

Der Browsertab heißt **JARVIS · B1 Home**. Im [Handbuch zu JARVIS 10.0](docs/JARVIS-10.0.md)
findest du die Anleitung für das Update, die Projektassistenz und private Antworten.
Für ältere Installationen gibt es die [Anleitung zu JARVIS 9.5](docs/JARVIS-9.5.md)
und die [Aktualisierung für das Inventar vor 9.0](docs/JARVIS-9.0.md).

**Suche und Antworten prüfen.** Die [Suchbefehle](docs/SUCHBEFEHLE.md) erklären,
wie du im Projekt bleibst oder ausdrücklich im Web suchst. Für den
[Kurzchat](docs/KURZCHAT.md) und die [geprüfte Stimme](docs/AKTUELLE-FRAGEN.md)
gelten eigene Freigaben. Die Anleitung zu [Webbelegen](docs/WEBBELEGE.md)
zeigt, wie du bei einer offenen Frage eine gezielte Nachsuche anforderst.

**[JARVIS 8.5 · Persönliche Sprachrechte](docs/JARVIS-8.5.md#persönliche-sprachrechte)** gelten an allen aktiven Eingängen des Projekts. Unter **Stimmen → Bearbeiten** legst du einmal pro Person fest, welche Werkzeuge und Quellen JARVIS nutzen darf. Die Websuche braucht Stufe 3, die automatische Recherche eine zusätzliche Freigabe und Stufe 4. **Nach dem Update** markierte Profile prüfen und den gewünschten Stationsbetrieb erneut bestätigen. Mit `./b1 offline` bleibt B1 vollständig lokal.

**[JARVIS 8.0 · Gespräch und Recherche](docs/JARVIS-8.0.md)** ergänzt Rückfragen zu Suchergebnissen, lokale Quellenauswahl, längere Gespräche und die erneute Stimmprüfung beim Raumwechsel. Unter **Stimmen → Bearbeiten → Erweiterter Dialog und Recherche** werden die zusätzlichen Rechte pro Person vergeben. Die automatische Websuche ist separat gesperrt, bis sie ausdrücklich auf Stufe 4 freigegeben wird. Mit `./b1 offline` bleibt die Recherche abgeschaltet.

**[Lokale Modellwahl](docs/MODELLMANAGEMENT.md)** vergleicht Textmodelle in Ruhephasen anhand von 38 synthetischen Fällen in je drei Runden. Unter **Arbeit → System** stehen Laufzeiten, Treffer und die bevorzugten Modelle je Aufgabe. Die Analyse unterstützt 32K und 64K. Weitere Gewichte und direkte Dienste von B1 brauchen eine lokale Freigabe.

Ein deutschsprachiger Assistent für ein einzelnes Linux-Notebook mit RTX 3060 Laptop und 32 GB RAM. Alle KI- und Sprachdienste laufen per Docker auf dem Notebook. Ein separater Recherchedienst darf bei einem Suchauftrag öffentliche Webseiten lesen. Der Betrieb benötigt weder den P40-Server noch einen anderen KI-Dienst.

**[Stimme und Persönlichkeit](docs/SPRACHDIALOG.md#stimme-und-persönlichkeit)** liegen unter **Einstellungen**. Profile verbinden eine eigene Soul-Beschreibung mit Ton, Antwortlänge, gelegentlichem Sarkasmus und lokaler Piper-Ausgabe. Ein eigener Aktivierungstext kann „Hey Jarvis“ ersetzen. Nach einer kurzen Pause wählt JARVIS zufällig eine der [Bestätigungen des Profils](docs/SPRACHDIALOG.md#gesprochene-bestätigungen) aus.

**[Sprachdialog und Anmeldung ohne Code](docs/SPRACHDIALOG.md)** erklärt kurze Rückfragen, die öffentliche Websuche mit geprüfter Stimme und die einmalige Browserfreigabe. Mit `./b1 web-terminals` bleiben Modelle und Sprache lokal, während der Recherchedienst öffentliche Quellen abrufen kann. `./b1 offline-terminals` sperrt die Internetsuche.

**[JARVIS 7.5 · Persönliche Autonomie und Raumterminals](docs/JARVIS-7.5.md)** verbindet Ziele, Erlebnisse, Wochenbudgets, Quellen und Geräte. Starte unter **Projekte → Persönliche Autonomie** oder frage „Wo waren wir stehen geblieben?“. Mehrere Raumterminals zeigen gleichzeitig separat freigegebene Messwerte. Private Arbeitsstände bleiben an eine Anzeige gebunden. [Update und Offline-Start](docs/JARVIS-7.5.md#update-auf-b1).

**[JARVIS-Konsole · Sprachmodus und Arbeitsmodus](docs/KONSOLE.md)** startet mit einem animierten Lichtring. Über **Projekte**, **Mein Tag** oder **Räume** öffnest du die Arbeitsansicht. Ein Klick auf den Ring führt zurück. Über das JARVIS-Logo erreichst du Vollbild und den 3D-Maßvergleich. In älteren Anleitungen entspricht „Arbeit“ dem heutigen **Projekte**.

**[3D-Werkstatt](docs/KONSOLE.md#projektmodelle-ansehen)** zeigt passende CAD-Dateien des aktiven Projekts automatisch an. Bauteile direkt anwählen, Baugruppen auseinanderziehen, drehen, schneiden, zoomen und eine Ansicht als PNG sichern. B1 verarbeitet die Dateien lokal in den vorhandenen Containern **web** und **studio**. Angeheftete Modelle bleiben im Sprachmodus interaktiv. Für [3D am Raumterminal](docs/KONSOLE.md#3d-am-raumterminal) die verknüpfte Baugruppe separat freigeben.

**[Valetudo · Lokale Saugroboter](docs/VALETUDO.md)** bietet unter **Projekte → Geräte** Live-Karte, Raum- und Zonenreinigung, Wartung, deutsche Sprachbefehle und zeitlich begrenzte Abwesenheitsregeln. Unter **Lautsprecher und Nachtruhe** kannst du die Ansagen des Saugers leiser stellen, stummschalten oder wiederherstellen und optional Ruhezeiten und Störungshinweise einrichten. Mit **Einrichten** am Fund kannst du einen vorhandenen MQTT-Zugang verwenden oder einen neuen anlegen. Übertrage die Einstellungen in Valetudo am Roboter und bestätige anschließend die Projektbindung. Die optionale Erweiterung startet mit `./b1 offline-valetudo` zusammen mit JARVIS und einem separaten TLS-Broker ohne Cloud.

**[Wohnungsvermessung und Sweet Home 3D](docs/VERMESSUNG.md)** vergleicht wiederholte Valetudo-Fahrten mit dem B1-Grundriss. Zwei bis drei Referenzmaße kalibrieren bei Bedarf die Karte. Nur bestätigte Raumänderungen werden übernommen. Den Plan kannst du lokal als `.sh3d` herunterladen.

**[JARVIS 7.0 · Arbeitsplatz](docs/JARVIS-7.md)** bündelt unter **Projekte → Arbeitsplatz** den letzten Projektstand, Material, Zeichnungen, nächste Schritte und Sensormessungen. Starte mit „Lass uns an der Montierung weiterarbeiten“. Das [Update auf B1](docs/JARVIS-7.md#update-auf-b1) benötigt Web und Studio aus demselben Stand. `./b1 offline` genügt für die erste Probe. Geräte, LAN-Terminals, USB und automatische Regelung erfordern eigene Freigaben.

**[IR-Fernbedienungen mit JARVIS](docs/IR-HUB.md)** erklärt den eigenen ESP32-Sender und den XIAO Smart IR Mate. JARVIS lernt Tasten lokal an und sendet sie nach persönlicher Freigabe per Browser oder Sprachbefehl. Home Assistant wird dafür nicht benötigt.

**[JARVIS 6.5 · Wohnung und Geräte](docs/JARVIS-6.5.md)** ergänzt unter **Projekte → Geräte** den Wohnungsgrundriss, lokale ESP32- und ESP8266-Firmware, Sensordiagnose, Zeit- und Energielimits sowie freigegebene Licht- und Lüfterregeln. [Einrichtung und erster Test mit der LED-Eckleuchte](docs/JARVIS-6.5.md#auf-b1-einrichten). Nach der Vorbereitung startet `./b1 offline-devices` die Erweiterung ohne Downloads. USB, Kameras und Automatik brauchen eigene Freigaben.

**[JARVIS 6.0 · Werkstatt](docs/JARVIS-6.md)** verbindet unter **Projekte → Werkstatt** den versionierten Projektzwilling mit Variantenprüfung, illustrierten Montageberichten, Lernstudio, persönlichen Profilen und Diagnose. Die [ersten beiden Proben](docs/JARVIS-6.md#zwei-erste-proben) funktionieren auf Stufe 2 ohne Kamera. Für das [Update auf B1](docs/JARVIS-6.md#update-auf-b1) die Images für **web und studio** aktualisieren. Die Werkstatt läuft lokal. Gegensprechen, automatische Tests und Projektbegleitung erfordern eine eigene Freigabe.

**[JARVIS 5.5 · Projektaufträge](docs/JARVIS-5.5.md)** bündelt unter **Arbeit → Kontrollzentrum** Ziele, Quellen, Entscheidungen, gelernte Excel-Auswertungen und den Morgenbericht. Du kannst einen Auftrag simulieren, die Ergebnisse prüfen und unveränderte Ausgaben gemeinsam zurücknehmen. Anfangs ist kein Auftrag freigegeben. Die erste Auswahl ist Stufe 2 mit getrennter Bestätigung für die Ablage. Beim [Update auf B1](docs/JARVIS-5.5.md#update-auf-b1) die Images für **web und studio** aktualisieren. Die Projektarbeit funktioniert vollständig lokal per Docker.

**[JARVIS 5.0 · Eigeninitiative](docs/JARVIS-5.0.md)** hilft bei Terminen, Fristen, Zielen und wiederkehrenden Aufgaben. Unter **Arbeit → Eigeninitiative** kannst du JARVIS zuerst in der Simulation beobachten und jede Entscheidung mit „Warum hast du das gemacht?“ nachvollziehen. Die Assistenz ist anfangs pausiert. Aufgaben, Fokuszeiten und Raumsignale brauchen eigene Freigaben. Der globale **Notstopp** bleibt auch nach einem Neustart wirksam. Die [Anleitung für das Update und den Offline-Betrieb](docs/JARVIS-5.0.md#update-auf-b1) beschreibt die fünf Stufen und die Abnahme auf B1.

**[JARVIS 4.5 · Situationsbewusstsein](docs/JARVIS-4.5.md)** zeigt unter **Arbeit → Räume** Anwesenheit, mögliche Raumwechsel, Gegenstände und ungewöhnliche Ereignisse. Du kannst einen Hinweis in einen anderen Raum verschieben. Optional prüft B1 nach der Stimme zusätzlich das Gesicht. Bestehende Kameras und Sprachstationen erhalten keine neuen Rechte. Bei eingerichteten Kameras nach dem Update `./b1 cameras-install` verwenden. Die Anleitung erklärt die Gerätefreigabe und den Offline-Start.

**[JARVIS 4.2 · Sprachstationen und Gespräche](docs/JARVIS-4.2.md)** wählt bei mehreren Mikrofonen einen Eingang für die Antwort, filtert Wiedergabeechos und lässt sich unterbrechen. Unter **Stimmen** kannst du Rückfragen, Kalender, Aufgaben und Projektwissen pro Stimmprofil erlauben. Dauerbetrieb und Wiederanlauf benötigen getrennte Freigaben. Ohne Kameras nach `./b1 speakers-install` mit `./b1 offline` starten.

**[JARVIS 4.1 · Sprechererkennung](docs/JARVIS-4.1.md)** erklärt die Einrichtung verschlüsselter Stimmprofile, freie lokale Fragen und begrenzte Befehle über Browser, USB, ALSA und ONVIF-Kameras.

**[JARVIS 4.0 · Räume und lokale Kameras](docs/PHASE-14.md)** ergänzt ONVIF-PTZ, Livebild, Gegensprechen, Aktivierungswort, lokale Objekterkennung und begrenzte Nachführung. Die Kameradienste sind standardmäßig aus. Für die optionale Erweiterung einmal `./b1 cameras-install` ausführen und die [Gerätefreigabe](docs/PHASE-14.md#erste-einrichtung-auf-b1) einrichten. Danach startet `./b1 offline-cameras` B1 mit lokalen Kameras ohne externe Adapter. `./b1 offline` stoppt auch die Kameradienste.

**[JARVIS 3.5 · Sehen auf B1](docs/PHASE-13.md)** ergänzt die lokale Bildanalyse mit Qwen3-VL. Unter „Arbeit → Sehen“ prüfst du Screenshots, Fotos, Zeichnungen, Tabellen und PDF-Seiten. Du kannst Projektquellen oder ein Vorher-Bild zum Vergleich auswählen. Die Kamera ist standardmäßig gesperrt. Die Galerie speichert erst nach Bestätigung.

**[JARVIS 3.0 auf B1](docs/JARVIS-3.md)** ergänzt die Anwendungssteuerung und den persönlichen Assistenten. Unter „Mein Tag“ organisierst du Termine, Aufgaben, Mail und offene Entscheidungen. Unter „Anwendungen“ erstellst du Dokumente und CAD-Modelle, arbeitest mit Git und prüfst Formulare. Für einen Start ganz ohne Netz nach der Installation `./b1 offline` verwenden. GitHub, Mailserver, CalDAV, Home Assistant, Codex CLI und externe KI sind ab Werk aus.

**[Phase 11 im Einsatz](docs/PHASE-11.md)** verbindet unter „Arbeit → Abläufe“ mehrere Werkzeuge. Beispielsweise kannst du die Bohrungen einer Baugruppe ändern, STEP, Stückliste und Dokumentation erzeugen und alle Ausgaben gemeinsam zurücknehmen. Für eine erste Probe genügt das enthaltene CAD-Beispiel. Der Chatbefehl `/ablauf Sortiere die Dateien nach Typ und Monat` erzeugt einen prüfbaren Entwurf.

**[Anleitung für JARVIS 2.0](docs/JARVIS-2.md)** · Die fünf Autonomiestufen beginnen standardmäßig bei 2. Unter „Arbeit“ findest du die Freigaben, nachvollziehbare Aufträge, Quellenvergleiche mit XLSX-Ausgabe, Recherche, Python-Skills und die Auslastung auf B1.

**Wichtig bei der Umstellung** · `./b1 configure` erzeugt `.local/vault/master`. Sichere diesen Schlüssel getrennt und geschützt. Die Datenbanken und neuen Sicherungen benötigen ihn dauerhaft. Ursprüngliche Projektdateien und ältere Sicherungen separat schützen.

**[Phase 12 einrichten und testen](docs/PHASE-12.md)** erklärt Serientermine, freie Zeiten, die Suche im lokalen Mailarchiv, Zusagen, Terminvorbereitung mit Projektquellen, Tagesplanung und Fristwarnungen. Optional können einzelne Kalender, Postfächer und Geräte freigegeben werden.

## Optional im Entwicklungsklon arbeiten

[AGENTS.md](AGENTS.md) beschreibt die lokale Aufgabenverteilung, isolierte
Tests und das unabhängige Review mit `python3 -B -m devteam`. Mit
`python3 -B -m devteam status` lässt sich ein Auftrag wiederaufnehmen.
[Lokale Modellhilfe](docs/ENTWICKLUNGSMODELLE.md) ist optional. Der
Docker-Betrieb von JARVIS benötigt diese Entwicklungswerkzeuge nicht.

## Mit Codex auf B1 starten

Bei einer bestehenden Installation vor dem Versionswechsel den [geprüften Updateablauf mit Rückweg](docs/UPDATESICHERUNG.md) und das [Sicherungsinventar](docs/SICHERUNGSINVENTAR.md) beachten. Bei einer Erstinstallation im gewünschten Elternverzeichnis ausführen.

```sh
git clone https://github.com/B1-Mordred/B1-Home.git
cd B1-Home
codex "$(cat CODEX.md)"
```

Der [Auftrag für Codex](CODEX.md) umfasst Installation, lokale Konfiguration, Messungen und Abnahme. Für den regulären Betrieb genügt Docker. Die Geräteleistung und die Audioqualität müssen auf B1 gemessen werden.

## Direkt installieren

Vorausgesetzt sind Linux x86_64, eine POSIX-Shell, eine lokale Docker Engine mit Compose v2 und BuildKit sowie für Qwen4 der NVIDIA-Treiber, `nvidia-smi` und das NVIDIA Container Toolkit. Das Startskript wählt für Treiber ab 575 das CUDA-12-Image und ab 580 das CUDA-13-Image. Auf dem Host werden keine Python- oder Node-Pakete benötigt. Prüfe vorab die [Nutzungsbedingungen der Modelle](#quellen-und-lizenzen).

Für Qwen4 fallen rund 37,3 GB Downloads plus Aufbereitung an. Für eine Erstinstallation prüft der Installer im Projekt ungefähr 58,3 GB freien Speicher allein für Qwen4 einschließlich Reserve. Zusätzlich Platz für Sprachdateien, 1,1 GB für LFM3, rund 1,94 GB für das Bildmodell samt Projektor, etwa 140 MB für die semantische Suche, Images und Build-Cache im Docker-Datenverzeichnis einplanen. Bei gemeinsamer SSD würde ich mit mindestens 80 GB freiem Platz beginnen. Der tatsächliche Bedarf hängt von den bereits vorhandenen Images ab.

```sh
./b1 configure
./b1 install
./b1 status
```

Öffne [127.0.0.1:8787](http://127.0.0.1:8787) und wähle **Ohne Code verbinden**. Bestätige die angezeigte Anfrage einmalig auf B1 mit `./b1 trust`. Alternativ zeigt `./b1 login` das lokale Kennwort an. Behandle ihn vertraulich. Port und Modellparameter stehen in [der Konfigurationsvorlage](.env.example). `./b1 configure` erstellt eine fehlende `.env`. Änderungen an dieser Datei werden beim nächsten `./b1 start` berücksichtigt.

**Zuerst steht der CPU-Chat bereit.** In einem zweiten Terminal kannst du bereits während der großen Downloads `./b1 chat` starten oder `./b1 ask 'Was prüft ./b1 doctor?'` ausführen. `/status` zeigt den Installationsstand, `/neu` verwirft den Dialog und `/ende` schließt die Konsole. Für den reinen CPU-Betrieb genügt `./b1 setup`. Die Browseroberfläche und Webrecherche gehören zum vollständigen Stack.

## Bedienung

| Beispiel in der Weboberfläche | Verarbeitung |
| --- | --- |
| „Was fehlt beim Setup?“ oder `/schnell …` | Lokale CPU-Reserve mit LFM3 oder [Granite 4.1 8B](docs/MODELLMANAGEMENT.md#gpu-vorrang-und-cpu-reserve). 8.192 Token, ein Slot, vier CPU-Threads als Ausgangspunkt |
| „Analysiere gründlich …“ oder `/analyse …` | Qwen4 über Strata. Standard 65.536 Token mit Hermes und zwei lesenden B1-Werkzeugen. Optional reine Textanalyse mit 32.768 Token ohne Agent. Ein Slot, 1.024 MiB VRAM-Reserve, `int8`-KV. |
| „Arbeit → Sehen“ | Separates Qwen3-VL-2B mit Q4_K_M und F16-Bildprojektor auf Abruf. CPU-Fallback und lokale OCR. `/bildsuche Grundplatte` durchsucht das Projekt. |
| „Suche im Web nach Polarlichtern“, „Recherchiere …“ oder `/web …` | Getrennter Dienst sucht und liest bis zu drei öffentliche Treffer ohne Rückfrage. Er zeigt Textauszüge und verlinkte Quellen |
| `/recherche Polarlicht` | Erweiterter Quellenvergleich mit getrenntem PDF-Leser. Über „Arbeit → Recherche“ sind auch Beobachtungen möglich. |
| „Sprechen“ | Ein Klick startet die Aufnahme. „Fertig“ beendet sie sofort. Bei aktiver Stimmprüfung genügen nach dem Sprechen auch zwei Sekunden Pause. |
| „Im Verlauf lesen“ | Öffnet lange Antworten am Textanfang. Im Sprachmodus kannst du direkt im Antworttext scrollen. |
| Aktivierungstext | Bei geprüfter Stimme ist „Hey Jarvis“ voreingestellt. Der Text ist unter **Stimme & Persönlichkeit** änderbar. Bei einem eigenen Satz erst das Aufnahmesignal abwarten. |
| [„Arbeit“](docs/ARBEITSBEREICH.md) | Projektquellen, Aufträge, Werkzeuge, ausführbare Python-Skills und Automatik |
| [„Gedächtnis & Skills“](docs/GEDAECHTNIS.md) | Projekt wählen, privat sprechen, frühere Gespräche und Fakten suchen, gelernte Abläufe anzeigen, pausieren oder zurücksetzen |
| „Notizen und Erinnerungen“ | Schreiben, Quittieren und Löschen erfordern eine Bestätigung. Eine fällige Erinnerung im geöffneten Tab kannst du mit „Quittieren“ beenden. Die Notiz bleibt erhalten. Beim Abmelden werden der ungespeicherte Notiztext und sein Termin verworfen. |

Im Modus **Automatisch** lösen ausdrückliche Suchaufträge die Webrecherche aus. Eine normale Unterhaltungsfrage bleibt lokal. Im Modus **Web** wird jede Eingabe als Suchanfrage behandelt. Der Kurzchat läuft auch bei ausgefallener Analyse. Die Oberfläche zeigt nicht verfügbare Routen an. Ein automatischer Wechsel zu einem fremden Modell findet nicht statt.

Audio verwendet openWakeWord, faster-whisper Small mit deutscher Erkennung und Piper mit der Stimme Thorsten. Ohne Stimmprüfung bleibt das Mikrofon anfangs aus. Bei aktiver Stimmprüfung für Browser und USB sind Aktivierungswort und Vorlesen standardmäßig eingeschaltet. Browser können Hintergrundtabs pausieren. Während der Wiedergabe pausiert die Erkennung. `./b1 listener-on` startet bei Bedarf den separaten Linux-ALSA-Container mit Zugriff auf die gewählten ALSA-Steuer- und PCM-Geräte, `./b1 listener-off` beendet ihn. Prüfe zuvor die Geräte in `.env`. Im klassischen Modus teilen sich Browser und Hintergrunddienst einen exklusiven Eingang. Mit aktiver Stimmprüfung sind mehrere freigegebene Eingänge parallel möglich. Aufgezeichnete Sprache wird nicht als Datei gespeichert.

## Lokaler Arbeitsbereich

Öffne nach der Anmeldung **Arbeit**. Das [Handbuch mit Beispielauftrag](docs/ARBEITSBEREICH.md) zeigt den vollständigen Ablauf vom ersten Dokument bis zum geprüften Ergebnis.

| Bereich | Beispiel |
| --- | --- |
| [Räume](docs/PHASE-14.md) | Kameras projektweise freigeben, hören, sprechen, schwenken und lokal auswerten. „Privatsphäre“ stoppt alle Raumverbindungen. |
| Mein Tag | `/heute`, `/tagesplan`, `/fristen`, `/besprechung 1` und `/mailsuche Angebot` im Chat. Kalender, Aufgaben, Entscheidungen, E-Mails und Planung unter „Arbeit“. |
| Abläufe | Arbeitsaufträge planen, Quelldateien prüfen, Bearbeitungen kombinieren, Python-Tests ausführen und Ergebnisse gemeinsam zurücknehmen. |
| Anwendungen | Office, CAD, Dateisuche, Verschieben, Git, Browser, Linux-Diagnose und einmalige Terminalaufträge. |
| Protokoll | Freigaben nachvollziehen und unveränderte Ergebnisse innerhalb von sieben Tagen zurücknehmen. |
| Wissen | Projektordner freigeben, PDF, DOCX oder XLSX importieren und mit `/wissen Was enthält Orion?` nach Belegen fragen. Die Suche kombiniert Text, Vektoren und einen Beziehungsgraphen. |
| Aufträge | `/auftrag Vergleiche die Varianten und erstelle dann eine Prüfliste`. In der Auftragsmaske sind zusätzlich Datenquelle, Verarbeitungsschritte und Pflichtbegriffe wählbar. |
| Werkzeuge | Text bearbeiten, Dateien nach Vorschau speichern, Anwendungen und einen isolierten HTML-Leser nutzen oder einen lokalen Git-Patch erstellen. |
| Python-Skills | `/werkzeug Entferne Duplikate und sortiere die Zeilen`. Den getesteten Entwurf prüfen und ausdrücklich zur Verwendung freigeben. |
| Automatik | Eine Projektanalyse bei Dateiänderungen starten, wiederkehrende Aufgaben einrichten oder den Text eines einmalig freigegebenen Bildschirmbildes auswerten. |

Der Arbeitsordner liegt unter `.local/workspace/<Projekt>/`. Nur freigegebene Ordner werden indexiert. Notizen lassen sich einzeln einbeziehen. Die Werkzeuge arbeiten innerhalb von Docker. Es gibt keinen universellen Shell-Zugang oder Zugriff auf persönliche Browserprofile. Der optionale GitHub-Adapter bleibt bis zur gesonderten Freigabe ausgeschaltet. Der Arbeitsbereich funktioniert vollständig lokal.

Vor einem Update den alten Stand sichern. Nach dem Wechsel auf 3.0 zuerst `./b1 configure`, `./b1 test` und `./b1 backup` ausführen. Nach Aktualisierung des Checkouts sind `./b1 install` und `./b1 work-check` erforderlich. Das zusätzliche Image `b1-home-studio:3` enthält Chromium, Poppler, Pandoc, Tesseract, LibreOffice, FreeCAD, OpenSCAD und Git.

## Gedächtnis und Lernen

**Das lokale Gedächtnis ist beim ersten Start aktiv.** Die angemeldete Oberfläche speichert geeignete getippte Fragen und Antwortauszüge standardmäßig 90 Tage. Fakten, Präferenzen, Entscheidungen und Skills bleiben bis zur Änderung oder Löschung. Notizen, Gedächtnis und neue Sicherungen werden mit SQLCipher verschlüsselt. Wähle vor einer vertraulichen Frage „Privates Gespräch“ oder schalte den Langzeitspeicher in `.env` mit `B1_MEMORY_ENABLED=false` ab. Für Spracheingaben im Browser ist eine gesonderte Freigabe nötig.

Kurzchat und Analyse teilen sich den Projektkontext. Die Suche kombiniert SQLite-Volltextsuche und mehrsprachige Vektoren auf der CPU. Bei geeigneten Aufgaben lernt JARVIS im Leerlauf neue Abläufe. Über „Hilfreich“ und „Verbessern“ gibst du Rückmeldung. Beratende Abläufe können nach Prüfung automatisch aktiv werden. Ausführbare Python-Skills brauchen zusätzlich eine Bestätigung. Sie erhalten ausschließlich Text als Eingabe und liefern Text zurück. Die [Anleitung mit Beispiel, Grenzen und Datenschutz](docs/GEDAECHTNIS.md) beschreibt Rücknahmen, Aufbewahrung und Löschung.

Index, Aufgaben, Regeln und Programme bleiben bis zur Löschung bestehen. Die 90-Tage-Frist gilt für das Gesprächsarchiv. Originaldateien im Arbeitsordner bitte separat sichern.

## Websuche und Sicherheit

Die Standardeinstellung ist `B1_WEB_ENABLED=true`. Diese Freigabe gilt für lesende Recherchen. Der Suchdienst empfängt nur die aktuelle Suchanfrage. Suchanbieter sehen den Suchtext und die öffentliche IP-Adresse. Abgerufene Seiten sehen die IP und den angeforderten Pfad. Gib keine privaten Informationen als Suchbegriffe ein. Der Filter erkennt einige sensible Muster, aber keine beliebigen personenbezogenen Daten.

- Ohne Schlüssel wird die HTML-Suche von DuckDuckGo verwendet. Ist sie blockiert oder liefert sie keine Treffer, folgt die deutsche Wikipedia. Beide können Zugriffe begrenzen. Mit einem eigenen Schlüssel in `.local/keys/search-token` wird ausschließlich die Brave Search API für die Suche verwendet. Nach einer Änderung des Schlüssels den Recherchedienst neu erstellen, siehe [Betrieb](docs/BETRIEB.md).
- Der Lesedienst prüft HTTPS, Port 443 und jede DNS-Antwort einschließlich der Weiterleitungen. Er erlaubt öffentliche IPv4-Ziele und begrenzt Abrufzeit, Größe, Anzahl und Datentyp. Er führt keine Seitenprogramme aus. Webseiten mit Anmeldung, JavaScript-Pflicht oder Zugriffssperren können ausfallen.
- Quellen bleiben **ungeprüfte Daten**. Die Auswahl der Textstellen erfolgt lokal anhand des Suchbegriffs. Kein Webtext gelangt automatisch in Modellverlauf, Hermes, Werkzeugaufrufe, Notizen, Gedächtnis, Skills oder die Sprachausgabe. Die Webantwort bleibt stumm. Die Oberfläche rendert Auszüge als Text. Ein vom Benutzer geöffneter Quellenlink verlässt den geschützten Leser.
- Suchaufträge stammen aus der angemeldeten Oberfläche oder dem aktivierten Sprachkanal. Das Aktivierungswort identifiziert keine Person. Schalte es bei fremden Schallquellen aus. Irreführende Inhalte und absichtlich manipulierte Seiten bleiben möglich. Öffne Links und übernimm Empfehlungen mit Bedacht.

Für einen Start ohne Recherchedienst `B1_WEB_ENABLED=false ./b1 start` verwenden. Dauerhaft lässt sich dies in `.env` setzen. Ohne Internet funktionieren die lokalen Funktionen mit bereits installierten Dateien weiter.

## Prüfen und betreiben

| Befehl | Wirkung |
| --- | --- |
| `./b1 stop`, `./b1 start` | Projektdienste stoppen und ohne Pull, Download oder Build starten |
| `./b1 status`, `./b1 doctor` | Container, Platz und Konfiguration prüfen, den Kurzchat tatsächlich aufrufen |
| `./b1 test` | Automatisierte Tests im Container mit lokalen Testdaten |
| `./b1 speakers-install` | Web- und Sprach-Images aktualisieren, bei aktiver Kamerafreigabe auch das Medien-Image |
| `./b1 listener-station` | Optionaler ALSA-Dauerbetrieb auf B1. Der Container wartet auf eine gültige Stationsfreigabe. Mit `./b1 listener-off` anhalten. |
| `./b1 browser-test` | Chromium mit simulierten Diensten und Mikrofon ohne Netz im Testcontainer |
| `./b1 smoke` | Echte Dienste prüfen, Sprachtest und Werkzeugaufruf durchführen, Latenzen messen |
| `./b1 memory-check` | Lokale Suche, Skill-Prüfung, Korrektur, Rücknahme, Neustart der Testdatenbank und CPU-Referenz mit synthetischen Beispielen prüfen |
| `./b1 vision-check` | Zwei synthetische Testbilder mit dem lokalen Bildmodell auswerten, Laufzeit und tatsächlich verwendeten Dienst anzeigen |
| `./b1 work-check` | Dokumente, Belege, Graph, Anwendungen, Browser, Python und Automatik mit synthetischen Daten prüfen |
| `./b1 web-check` | Eine öffentliche Suche nach „Polarlicht“ ausführen und die Zahl lesbarer Ergebnisse prüfen |
| `./b1 cpu-check` | Nur das projektinterne Strata vorübergehend stoppen, CPU-Chat prüfen und Strata wieder starten |
| `./b1 backup`, `./b1 restore ID` | Regulär sichern und Daten mit den aktuellen Einstellungen und Zugangsdaten wiederherstellen |
| `./b1 backup-recover ID` | Frühere Einstellungen und Dienstschlüssel separat bergen |
| `./b1 update-backup ZIEL`, `./b1 update-list`, `./b1 update-check ID` | [Verschlüsselte Updatesicherung](docs/UPDATESICHERUNG.md) erstellen, Platz prüfen und Lesetest ausführen |

Weitere Hinweise zu [Modellrouting, externen Endpunkten, Offline-Import, Updates und Fehlersuche](docs/BETRIEB.md) sowie die [automatisierten Docker-Tests](https://github.com/B1-Mordred/B1-Home/actions). Die GPU-Inferenz wird in der CI simuliert. Die echte GPU-Abnahme erfolgt auf B1.

## Quellen und Lizenzen

Die [Modellliste](config/models.json), die [Dateien der semantischen Suche](config/embeddings.json) und die [Sprachdateien](config/voice.json) verweisen auf externe Quellen. Modellgewichte sind nicht Teil dieses Repositorys. Für Verwendung und Weitergabe gelten jeweils die Bedingungen der Projekte und Gewichte.

- [LiquidAI LFM3 und Lizenz](https://huggingface.co/LiquidAI/LFM3-1.7B-GGUF/blob/main/LICENSE) und [llama.cpp](https://github.com/ggml-org/llama.cpp)
- [Qwen3-VL-2B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF) mit [festen Prüfsummen](config/vision.json)
- [Multilingual E5-small](https://huggingface.co/intfloat/multilingual-e5-small) und [quantisierte ONNX-Fassung](https://huggingface.co/Xenova/multilingual-e5-small/tree/47e7f554d04b0779fbadcc680936cb21826ba3ec)
- [SQLCipher](https://www.zetetic.net/sqlcipher/sqlcipher-api/) über [sqlcipher3](https://pypi.org/project/sqlcipher3/0.7.0/) und [XlsxWriter](https://xlsxwriter.readthedocs.io/).
- [Hermes Agent v1.1.0](https://github.com/NousResearch/hermes-agent/tree/v1.1.0) und [Strata v0.2.41](https://github.com/Niko1221/Strata/blob/v0.2.41/docs/DOCKER.md)
- [Qwen4 ISTA-DASLab](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF) mit [Unsloth-PLE](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) laut [Strata-Katalog](https://github.com/Niko1221/Strata/blob/v0.2.41/terminal/strata_control/qwen4_family.py)
- [openWakeWord](https://github.com/dscripka/openWakeWord#license). Die mitgelieferten vortrainierten Aktivierungsmodelle stehen unter CC BY-NC-SA 4.0. Für eine kommerzielle Nutzung vorher die Lizenz des Aktivierungsmodells klären.
- [faster-whisper Small](https://huggingface.co/Systran/faster-whisper-small), [Piper](https://github.com/OHF-Voice/piper1-gpl) und [Thorsten Medium](https://huggingface.co/rhasspy/piper-voices/tree/main/de/de_DE/thorsten/medium)

Für den Sicherheitsentwurf siehe auch die OWASP-Empfehlungen zu [indirekter Prompt Injection](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html) und [serverseitigen Netzwerkzugriffen](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html).
