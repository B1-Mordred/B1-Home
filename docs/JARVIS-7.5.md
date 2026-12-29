# JARVIS 7.5 · Persönliche Autonomie und Raumterminals

Öffne am B1 **Projekte → Persönliche Autonomie**. Die Ansicht zeigt die nächste Empfehlung, die Belege zum Projekt, die aktuell freigegebenen Geräte und die letzten Eingriffe. Die Berechnung nutzt lokale Regeln und die vorhandene verschlüsselte Projektdatenbank. Sie braucht weder einen Internetzugang noch einen zweiten KI-Rechner. Für die Spracherkennung und Sprachausgabe werden die bereits eingerichteten lokalen Dienste verwendet.

## Update auf B1

Bei einer Erstinstallation zuerst die [Grundinstallation](../README.md) mit lokalem Gedächtnis und Arbeitsbereich abschließen. Für einen vorhandenen Checkout alle lokalen Änderungen erhalten, aktive Geräteaufträge beenden und den Tresorschlüssel getrennt sichern. Standardmäßig gibt es keine freigegebenen Geräte, Tagesprüfungen, Terminalansichten oder Lernaufträge für 7.5.

```sh
./b1 backup
git pull --ff-only
./b1 world-install
./b1 test
./b1 browser-test
./b1 offline
```

`world-install` aktualisiert Web und Studio. Am B1 steht die Konsole unter [127.0.0.1:8787](http://127.0.0.1:8787) bereit. `./b1 login` zeigt den lokalen Code. Das neue Schema wird beim Start ergänzt. `B1_LIFE_ENABLED=false` in `.env` schaltet die persönliche Assistenz beim nächsten Start aus. Der Arbeitsplatz, das lokale Gedächtnis und der Arbeitsbereich müssen für diese Erweiterung eingeschaltet sein. Im externen Betriebsmodus bleiben die persönlichen Projektfunktionen gesperrt.

Die Vorbereitung der Images, Modelle und Testwerkzeuge kann Paketquellen benötigen. Für ein abgeschottetes B1 lassen sich die [Images offline übertragen](JARVIS-7.md#update-auf-b1). Alle verwendeten Images und der Code müssen zusammenpassen. Die Offline-Startprofile verwenden die lokalen Images ohne Build oder Pull. Ein Wechsel des Startprofils beendet laufende Zusatzdienste und Websitzungen.

| Gewünschte Ausstattung | Zusätzlich einmalig vorbereiten bzw. aktualisieren | Offline starten |
| --- | --- | --- |
| Browser-Terminals, auch ohne Sensoren für private Übergaben | `./b1 terminals-install` | `./b1 offline-terminals` |
| Sensoren und Raumterminals | `./b1 nodes-install` und `./b1 terminals-install` | `./b1 offline-devices-terminals` |
| Zusätzlich lokale Kameras | `./b1 cameras-install` und Kamerafreigaben | `./b1 offline-devices-cameras-terminals` |
| Zusätzlich ein bereits mit Valetudo betriebener Sauger | `./b1 valetudo-install` und [lokale Kopplung](VALETUDO.md) | `./b1 offline-devices-cameras-terminals --valetudo` oder `./b1 offline-devices-terminals --valetudo` |

Für das Gerätenetz vorab die [private Adresse und WLAN-Konfiguration](JARVIS-6.5.md) setzen. Für Stimme die [lokalen Sprecherdienste](JARVIS-4.1.md) vorbereiten. `./b1 offline` allein genügt für Ziele, Erinnerungen, Profile und Zeitplanung. Die Wiederverbindung eines Festgeräts erteilt keine früheren Inhalts- oder USB-Freigaben.

## In zehn Minuten ausprobieren

1. **Ziele und Wochenplanung → Neues Ziel** öffnen. „TeSeek Mini montieren“ anlegen. „Distanzring prüfen“ und „DEC-Achse montieren“ auf getrennte Zeilen setzen. Für sieben Tage 30 Minuten pro Woche und 45 Minuten je Schritt eintragen. Die Vorschau prüfen und mit Anmeldecode bestätigen. JARVIS erkennt die fehlenden 60 Minuten im Zeitbudget. Nach Fristablauf oder bei unerreichbarer Frist zeigt die Zielkarte den Fehlbetrag, eine Prognose und den frühesten Termin beim höchsten Wochenbudget von 2.400 Minuten. Über **Zeitbudget ändern → Neu planen** kannst du eine neue Frist prüfen und bestätigen.
2. Unter **Erlebnisse und Zusammenhänge** das Ziel auswählen und einen Befund speichern. Mit „Wo waren wir stehen geblieben?“ im Textchat den letzten Eintrag samt offenem Schritt abfragen. „Was steht in meinem Wochenplan?“ liefert den Projektstand. „Was sollte ich als Nächstes tun?“ bezieht auch Materialbedarf, Gerätewarnungen und anstehende Aufträge ein.
3. **Schritt abschließen** erfordert einen Nachweis. Über **Verwalten** lässt sich ein älterer Stand mit Vorschau als neue Version übernehmen. **Alle Versionen löschen** entfernt das betreffende Objekt. Eine Wiederherstellung schaltet keine Automatik ein. **Status prüfen** und Rückmeldungen behalten ungespeicherte Nachweise und Zeitbudgets im geöffneten Bereich. Ändert sich die Zielversion, kannst du den Entwurf prüfen, übernehmen oder verwerfen. Übernehmen speichert noch nichts. Beim Verlassen des Bereichs, bei Projekt- oder Rechtewechsel und Abmeldung werden die Entwürfe verworfen.
4. Unter **Profil und Begleitung** die gewünschte Häufigkeit und den Stil einstellen. Lernen ist optional. Bei freigegebenem Lernen ändern zwei gleichgerichtete Bewertungen den Gesprächsstil. Das Tageslimit bleibt eine Obergrenze. Jede bestätigte Rückmeldung beendet die laufende Begleitung samt automatischer Erfassung und Plananpassung. Die täglichen Prüfungen bleiben dabei bestehen. Prüfe bei Bedarf Dauer und Optionen und wähle anschließend **Begleitung freigeben**. **Profil erneuern** setzt auch bei gleichen Einstellungen die Lernwerte zurück und beendet die bisherige Begleitung und die täglichen Prüfungen. Die Vorschau nennt die betroffenen Ziele und weist auf das Ende der Begleitung hin. Nach dem Speichern kannst du offene Ziele einzeln mit **Täglich prüfen** wieder freigeben.
5. Für ein Ziel **Täglich prüfen** einzeln bestätigen. Das benötigt mindestens Stufe 3 einschließlich Regeln. Frist und Wochenbudget werden an ruhigen Betriebszeitpunkten höchstens einmal am Tag geprüft. Die Prüfung bleibt nach normalem Neustart erhalten. Sie endet spätestens sieben Tage nach der Frist oder bei Ablauf des Profils. Umplanung, Rücknahme, Abschluss, Rechtewechsel, Wiederherstellung aus Backup und Stopp widerrufen sie. Nach Änderungen die Ansicht aktualisieren.
6. **Begleitung freigeben** erlaubt für 5 bis 240 Minuten Empfehlungen aus dem Projekt. Optional speichert JARVIS Arbeitsbeginn und Abschluss als eigene Erlebnisse. Nur ein eindeutiger Treffer unter den offenen Zielen verknüpft den Arbeitsbeginn mit einem Ziel. Der Abschluss kann nur dasselbe Ziel übernehmen. Mehrdeutige Einträge bleiben ohne Zuordnung. Für manuelle Erlebnisse zeigt die Auswahl zu jedem Ziel Nummer, Raum, nächsten Schritt oder Abschluss und Frist. Die Bestätigung zeigt dieselbe Zuordnung. Die Einstellung zur Aufbewahrung im Profil gilt für diese Kopien. **Fortschritt sichern und beenden** beendet auch die laufende Begleitung. Auf Stufe 4 darf JARVIS maximal vier Planänderungen pro Freigabe innerhalb des Wochenbudgets vornehmen. Ein freigegebenes Stimmprofil kann für diesen Zeitraum den Gesprächsstil übernehmen. Dazu müssen die persönlichen Rechte, eine aktive Eigeninitiative und das persönliche Sprachprofil vorliegen.

## Was die Phasen leisten

| Phase | Funktion und Grenze |
| --- | --- |
| 20.1 | Erlebnisse mit Zeitpunkt, Raum, Herkunft, Zielbezug und Verlauf. Volltextfilter im aktiven Projekt. Keine dauerhafte Ton- oder Bildaufnahme. |
| 20.2 | Priorisiert Fristrisiko, fehlendes Material, bald fällige Aufträge und Sensorwarnungen. Prognose aus Restaufwand und Wochenbudget, nach mindestens zwei Schritten und einer Woche zusätzlich aus dem bisherigen Tempo. |
| 20.3 | Bis zu 32 Ziele mit je 24 Meilensteinen und bis zu 365 Tagen Planung. Die Tagesprüfung liest ausschließlich das freigegebene Ziel und das Hinweislimit. Der Mensch bestätigt die Erledigung. |
| 20.4 | Gleiche Tätigkeit im selben Raum und Dreistundenfenster an mindestens drei verschiedenen Tagen ergibt ein Muster. Korrektur oder Löschung der Belege ändert die nächste Auswertung. |
| 20.5 | **Quellen gemeinsam prüfen** verbindet ein aktuelles Foto, eine bestätigte Bildreferenz, einen überprüften Dokumentauszug, Messwerte und vorhandene Anwesenheitssignale. Der Sprachhinweis „Ich bin im Wohnzimmer“ gilt höchstens 45 Sekunden. Der Abgleich markiert widersprüchliche Quellen oder abweichende Maßangaben gleicher Einheit. Keine physische Maßbestimmung aus einem Foto. |
| 20.6 | **Geräte → ESP per USB einrichten** prüft Chip und MAC am ausgewählten Anschluss. Auf Gerätestufe 2 **Gerät zuordnen** wählen. **Zuordnen und automatisch bauen** setzt Gerätestufe 3 oder höher, die passenden Projekt- und Werkzeugfreigaben sowie die bestätigte Verdrahtungsprüfung voraus. USB-Schreiben bleibt an die gesonderte Freigabe des konkreten Images gebunden. Nach dem Schreiben sind zwei frische, fehlerfreie Meldungen mit ausgeschalteten Ausgängen nötig. [USB am Raumterminal](JARVIS-7.md) nutzt das getrennte Einmalpaket. |
| 20.7 | Licht oder Kleinlüfter per zeitlich begrenztem Regelkreis, Energieabschätzung, Belegungsprüfung und Koordination mit Valetudo. Reinigungsziele und -zeiten werden weiterhin separat am lokalen Sauger freigegeben. |
| 20.8 | Diagnose für fehlendes MQTT, veraltete Daten, Firmwareabweichungen, Messfehler und Sensortrends. Eine ausdrücklich freigegebene Reparatur kann einen reinen Sensor nach Verbindungsverlust einmal wieder testen. |
| 20.9 | Projektbezogener Stil für den lokalen Besitzer und optional ein bestätigtes Sprachprofil. Vier Rückmeldungen stehen zur Wahl. Lernwerte ändern keine Werkzeug- oder Personenrechte. |
| 20.10 | Entscheidungen, Profilwerte, Versionen, Hinweise, aktive Prüfungen und Gerätefreigaben unter **Persönliche Autonomie**. **Rechte und Notstopp** öffnet den Reiter **Autonomie** und setzt den Fokus auf die Projektstufe. Der Wechsel ändert keine Rechte und löst keinen Stopp aus. |

Unter **Autonomie** kannst du Projektstufe und Werkzeuggrenzen prüfen. **Projekt stoppen** gilt für das aktuelle Projekt. **Notstopp** oben rechts stoppt projektübergreifend. Zum Aufheben der globalen Sperre **Eigeninitiative → Notstopp aufheben** wählen. Bisherige Projekte bleiben danach auf Stufe 0.

## Verteilte intelligente Raumterminals

B1 ist die zentrale Instanz. Pro Raum genügt ein lokaler Browser auf Tablet, Smartphone oder Kleinrechner. Der Browser wertet Messreihen und Sprechpausen selbst aus. Er besitzt keine Anmeldedaten für die B1-Verwaltung. Die Kopplung ist standardmäßig befristet. [Festgeräte und Vollbild-Apps](TERMINALS.md) können sich mit Stufe 4 nach einem Neustart wieder verbinden. Eine gültige Sitzung am B1 bleibt erforderlich.

Der Lichtring zeigt die lokale Sprachphase an. Er reagiert während einer Aufnahme auf den vorhandenen Mikrofonpegel und pausiert bei verborgenem Tab. Das Vollbildsymbol neben der Uhr erscheint, wenn der Browser Vollbild unterstützt. Die [Aktualisierung der Konsole](KONSOLE.md#update-auf-b1) umfasst auch das Terminal-Gateway.

1. Bei mehreren LAN-Anschlüssen `B1_TERMINAL_INTERFACE` wählen. Im vorgesehenen LAN TCP 8843 für die Terminals erlauben. Die Bedienoberfläche auf Port 8787 bleibt an Loopback gebunden. Beim ersten Start nach der [Terminalanleitung](TERMINALS.md) nur die angezeigte öffentliche CA auf vertrauenswürdigem Weg installieren. Private Schlüssel auf B1 lassen.
2. Im Grundriss die Räume mit eindeutigen Namen anlegen. Für den ersten Versuch je einen freigegebenen Sensor in zwei Räumen verwenden. Unter **Arbeitsplatz → Terminals** jeweils eine eigene Kennung und den exakten Raumnamen wählen. „Mikrofon“ und „Bildvergleich“ nur nach Bedarf zulassen. Je Terminal den angezeigten HTTPS-Namen öffnen und **Ohne Code verbinden** wählen. Die angezeigte Anfrage innerhalb von 120 Sekunden auf B1 auswählen und bestätigen. Alternativ ist weiterhin die Kopplung per Einmalcode möglich. Bis zu 16 gleichzeitige Kopplungen einschließlich ausstehender Codes sind möglich. Bei einer normalen Kopplung dauert die Sitzung 2 bis 60 Minuten. Bei einem Festgerät begrenzt diese Zeit stattdessen jede private Übergabe.
3. **Persönliche Autonomie → Verteilte Raumterminals** öffnen, ggf. aktualisieren. Pro Anzeige bis zu acht Geräte desselben Raums wählen. Die Vorschau nennt die freigegebenen Messgrößen. Für die optionale Begrüßung zusätzlich einen Bewegungsmelder wählen. Die Auswahl ist an die Kopplung, den Grundriss und die Geräteversionen gebunden.
4. Beide Terminals zeigen gleichzeitig ihre Messwerte samt Alter. Die kleine Kurve zeigt ab der zweiten Meldung die letzten bis zu acht verschiedenen Messungen eines Kanals in zeitlicher Reihenfolge. Die Werte werden nur während der aktuellen Freigabe im Browser gehalten. Trendpfeile werden lokal aus mindestens vier unterschiedlichen Meldungen berechnet. Bei Belegung und genehmigten Hinweisen prüft das Terminal drei aufeinanderfolgende Messungen auf hohe Feuchte, Wärme und schwaches Licht. Eine Begrüßung erscheint nur bei eindeutigem Belegungssignal außerhalb der Ruhezeit, frühestens nach 15 Minuten erneut. Der lokale Fünf-Minuten-Wecker zeigt den Ablauf optisch an. Er endet mit der Ansicht, auch bei einer unterbrochenen Verbindung oder beim Neuladen. Nach einem Abbruch steht ein Hinweis am Terminal. In einer erneut freigegebenen Ansicht kannst du ihn neu starten. Der Tab merkt sich nur, ob der Wecker lief. Beim Ablauf hellt sich die Anzeige bis zur Quittierung auf. **Zeit abgelaufen · Schließen** beendet den Hinweis und die normale Dimmung greift wieder. Es gibt keinen Weckton.
5. Für Sprachabfragen `term/werkbank` oder die passende Kennung als Spracheingang des Projekts aktivieren. Dem Stimmprofil ab Stufe 3 das Recht **Arbeitsplatz** geben. Mit dem [voreingestellten Aktivierungswort](SPRACHDIALOG.md) oder nach Antippen von **Sprechen** sind „Raumstatus“, „Messwerte“ und „Wie ist das Raumklima?“ möglich. B1 prüft die Stimme und Freigabe vor der Antwort. Wiedergabe, parallele Aufnahmen und Wiederholungen werden geprüft. Die Aufzeichnung endet bei Sprechpause oder beim manuellen Start nach höchstens 9,6 Sekunden und freihändig nach höchstens zehn Sekunden. Das zusätzliche Recht **Websuche** erlaubt explizite öffentliche Suchaufträge mit lokaler Auswertung. Ein Raumterminal kann weder Rechte erweitern noch Geräte einschalten oder USB-Images anfordern.
6. **Stand übergeben** am Arbeitsplatz bleibt eine separate, exklusive Freigabe. Andere Räume bekommen keine privaten Schritte, Dialoge, Dokumente, Aufgaben oder Namen aus dem Projekt. Die bisherigen drei Arbeitsfragen und der Bildvergleich gelten nur für diese Übergabe. **Fortschritt sichern und beenden** entfernt den privaten Arbeitsstand, während separat freigegebene Raumdaten bis zum Ablauf nutzbar bleiben. **Arbeitsplatz stoppen** trennt alle Terminals.
7. Bei fehlender Verbindung leert der Client die Ansicht. Eine Polling-Lücke über zwölf Sekunden verwirft die Raumfreigabe. Ausbleibende, fehlerhafte oder geänderte Sensorstände sperren sie ebenfalls. Die Schaltfläche am Terminal beendet die Haushaltsregelung dieses Raums und trennt das Terminal. Andere Raumterminals und separat angelegte Geräteaufträge bleiben davon unberührt.

Bei einer privaten Übergabe übernimmt das Terminal die Betriebsfarbe der übergebenden Sitzung. Eine einzeln freigegebene [3D-Baugruppe](KONSOLE.md#3d-am-raumterminal) lässt sich nach Stimmprüfung am Terminal drehen, zoomen, zerlegen und schneiden. Reine Raumdatenanzeigen und gemeinsam genutzte Terminals bleiben blau. Sie zeigen keine Projektmodelle.

## Autonomiestufen und Betrieb

Es gilt die niedrigste zutreffende Grenze aus Installation, Projekt, Arbeitsplatz, Gedächtnis, persönlicher Autonomie, Werkzeug, Gerät und gegebenenfalls Sprecher und Quelle. Bestehende Projekte erhalten für neue Werkzeuge höchstens Stufe 2 als Voreinstellung. Für Änderungen sind Vorschau, Anmeldecode und eine einmalig gültige Bestätigung innerhalb von 90 Sekunden nötig. Veränderte Eingaben, Projektstände oder Freigaben machen die Vorschau ungültig.

| Stufe | Bedeutung in 7.5 |
| --- | --- |
| 0 | Grundstatus im bestehenden System. Persönliche Auswertung und neue Freigaben sind gesperrt. |
| 1 | Empfehlungen, Prognosen und Diagnose lesen. Für Dokumentauszüge gilt weiterhin die Dateifreigabe ab 2. |
| 2 | Ziele, Profil, Einträge und Korrekturen nach Bestätigung verwalten. Keine selbstständige Schaltung. |
| 3 | Befristete Begleitung, separate Tagesprüfung, einzelne Raumfreigaben, automatischer Firmwarebau, begrenzte Regelung oder ein Sensortest nach konkreter Freigabe. |
| 4 | Wochenplan innerhalb des genehmigten Zeitbudgets optimieren. Adaptive Regelung, Ersatzsensor und Valetudo-Automatik erfordern weiterhin gesonderte Freigaben. |

Unter **Autonomie** die benötigten Grenzen gezielt auswählen. **Profil und Gewohnheiten** betrifft Lernwerte. Für Begleitung zusätzlich Eigeninitiative und Aufträge freigeben. **Raumdaten am Terminal** benötigt Übergabe, Smart Home sowie Geräte und Räume. Für **Haushalt** sind zusätzlich Zielregelung und Regeln, für **Sensor-Selbsttest** Regeln und die jeweilige Gerätestufe erforderlich. Als Ruhezeit gelten die Einstellungen der Eigeninitiative in Europe/Berlin. Die tägliche Prüfung und die laufende Begleitung teilen sich höchstens vier Hinweise je Tag mit mindestens 30 Minuten Abstand. Mit null Hinweisen bleibt die Anzeige auf Abruf verfügbar.

### Haushalt und Reparatur

Unter **Arbeitsplatz → Zielregelung** einen Raum, Messquelle, Bewegungsmelder, Ausgänge und Zeit-, Leistungs- und Energielimits wählen. Erst simulieren. **Bei Bedarf einmal starten** erlaubt innerhalb von 30 Minuten einen einzigen Regelvorgang. Die Laufzeit muss in das verbleibende Zeitfenster passen. B1 prüft Belegung, Bedarf und Sensoren erneut. Bei gestartetem Valetudo-Profil müssen alle gebundenen Roboter des Projekts aktuell ruhend gemeldet sein. Ein gleichzeitiger Reinigungsstart wird blockiert. Eine laufende Reinigung, fehlende Rückmeldung oder Ruhezeit verhindert den Start oder beendet die Regelung. Leistungsgrenzen beziehen sich auf die konfigurierte Gesamtleistung der Ausgänge. Die Energiebilanz eines Roboters ist darin nicht enthalten.

Für einen Sensortest unter **Haushalt, Energie und Selbsttests** die Überwachung für 60 Minuten bestätigen. Nur ein bereits getesteter Sensor ohne Aktorausgänge ist zulässig. Nach Verbindungsverlust muss binnen drei Minuten eine frische, fehlerfreie Meldung zur gleichen Gerätebindung mit der freigegebenen Firmware eintreffen. Danach folgt der normale Zwei-Meldungen-Test. Vor jeder der beiden Meldungen prüft B1 die aktuelle Freigabe. Manueller Stopp, Firmwareabweichung und Hardwarefehler erlauben keine automatische Wiederinbetriebnahme. Der Test führt keinen Flashvorgang aus.

### Grenzen und Abnahme

**Assistenz stoppen** widerruft Begleitung, Tagesprüfungen, Raumdaten, Reparaturen und die hier erteilte Haushaltsregelung. **Notstopp** sperrt projektübergreifend und bleibt über einen Neustart erhalten. Bereits gestartete USB-Schreibvorgänge können noch zu Ende laufen. Die lokale Abschaltung und die [elektrischen Grenzen der Geräteprofile](JARVIS-6.5.md) gelten weiterhin. Die reale Geräteabnahme bleibt erforderlich.

Der Projektspeicher hält bis zu zehn Versionen pro Objekt, 240 Erlebnisse und 200 Entscheidungsereignisse je Projekt. Ereignisse verfallen nach 90 Tagen, Ziele 30 Tage nach dem Fälligkeitstermin. Die persönliche Ansicht zeigt die letzten 60 Ereignisse. Eine Korrektur lässt frühere Versionen bis zur Löschung bzw. zum Ablauf verfügbar. Ein separat gespeicherter Arbeitsplatz-Eintrag hat seine eigene Frist. Die Projektlöschung umfasst die neuen Tabellen. Backup und getrennte Schlüssel wie in der [Geräteanleitung](JARVIS-6.5.md) schützen.

Die Tests verwenden synthetische Projekte, USB- und MQTT-Daten sowie getrennte Chromium-Kontexte. Auf B1 zusätzlich das Abschalten der Internetverbindung, CA-Vertrauen, Verständlichkeit und Echo an jedem Mikrofon, echten Verbindungsverlust, Wiederanlauf, AUS-Rückmeldung und lokalen Notstopp zuerst ohne angeschlossene Last prüfen. Die simulierten Tests ersetzen keine Abnahme von Platine, Kamera, Lautsprecher, Sensor, Roboter oder Last.

Bei aktiver automatischer Dimmung läuft die Ruhezeit auch in belegten Räumen. Eine neue Komfortmeldung weckt die Anzeige. Eine bloß weiterhin bestehende Freigabe für Hinweise hält sie nicht wach. Im Alarmmodus bleibt die Anzeige hell.
