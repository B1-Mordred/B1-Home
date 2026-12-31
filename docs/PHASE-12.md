# Phase 12 · Persönlicher Assistent auf B1

Der persönliche Assistent befindet sich unter **Arbeit → Mein Tag**. Alle Einträge, Suchtreffer, Benachrichtigungen und Freigaben gehören zum ausgewählten Projekt. Die lokale Arbeit braucht weder den P40-Server noch ein Online-Konto.

## Installation und Abnahme

Bei einem bestehenden System zuerst den [Aktualisierungsablauf](JARVIS-3.md) beachten und den Tresorschlüssel getrennt sichern. Die neuen Tabellen und Volltextindizes werden beim Start im vorhandenen SQLCipher-Speicher angelegt. Bestehende Posteingangskarten werden aus ihrem vorhandenen Text indexiert. Für neue Kalenderregeln muss das aktuelle Web-Image gebaut werden. Die Einrichtung für Codex steht in [CODEX.md](../CODEX.md).

```sh
./b1 test
./b1 browser-test
./b1 install
./b1 work-check
./b1 offline
./b1 smoke
```

`./b1 offline` verwendet die bereits installierten Docker-Images und Modelle, stoppt die externen Adapter und deaktiviert auch Websuche, Mailserver, CalDAV und Home Assistant. Die lokalen Suchindizes, Dokumente, EML- und ICS-Dateien und die lokalen Sprachmodelle bleiben nutzbar. Für eine Erstinstallation ohne Downloads ist der [Offline-Import](BETRIEB.md) vorgesehen. Im normalen lokalen Profil darf der separate Recherchedienst öffentliche Suchaufträge bearbeiten. `./b1 start` stellt die konfigurierte Betriebsart wieder her.

## Erster Durchlauf ohne externe Konten

1. In einem Testprojekt einen wöchentlichen Termin anlegen, z. B. montags um 10 Uhr mit 45 Minuten Dauer. Drei Vorkommen und eine Ausnahme für den zweiten Montag festlegen. Unter **Kalender, freie Zeiten und Terminvorbereitung** den Zeitraum wählen und die beiden verbleibenden Termine prüfen.
2. Eine Aufgabe mit 60 Minuten Aufwand und einer Frist anlegen. Unter **Tagesplanung und Fristen** die Arbeitszeit und den Puffer speichern. **Heute planen** und **Mit lokaler KI planen** vergleichen. Einen vorgeschlagenen Fokusblock auswählen, bestätigen und über **Protokoll** zurücknehmen.
3. Unter **Aufgaben und Zusagen erkennen** als Quelle **Eigenen Text nutzen** wählen und beispielsweise `Ich liefere den Prüfbericht bis morgen. Bitte den Termin um 15:00 bestätigen.` eingeben. Alternativ ein indexiertes Dokument wählen. Dann durchsucht JARVIS ausschließlich das Dokument. Das Textfeld ist gesperrt und erhält deinen Entwurf für den Rückwechsel. Bei einem Quellenwechsel verschwinden die Vorschläge der bisherigen Quelle. **Aufgaben suchen** erneut wählen und den Entwurf kontrollieren. Für eine bekannte Frist Datum und Uhrzeit ausdrücklich angeben.
4. Eine synthetische EML-Datei einlesen. Über **Lokales Mailarchiv und semantische Suche** einen Begriff aus der Nachricht suchen. Den Nachrichtentext öffnen und eine Aufgabe vorschlagen lassen. Die Suche im Projekt nebenan darf keinen Treffer liefern.
5. Unter **Wissen** ein passendes Dokument freigeben. Bei einem Termin **Mit Projektwissen** wählen und die Fundstellen prüfen. Den Versuch mit deaktiviertem Netz wiederholen.

### Lokale Chatbefehle

Die Befehle gelten für die angemeldete Texteingabe im lokalen Projekt. Sie lesen Daten oder erstellen Entwürfe. Der Benutzer entscheidet in der Oberfläche über die Übernahme.

| Eingabe | Ergebnis |
|---|---|
| `/heute`, `/termine`, `/aufgaben`, `/entscheidungen`, `/post` | Zusammenfassung aus dem Projekt |
| `/vorbereiten 17` | Termin mit verknüpften Einträgen, Beschlüssen und offenen Aufträgen |
| `/besprechung 17` | Termin mit Projektquellen, Mailtreffern und einem lokalen Agendaentwurf |
| `/tagesplan` | Zeitvorschläge für offene Aufgaben und Entscheidungen |
| `/fristen` | Überfällige Aufgaben und Zeitrisiken der kommenden sieben Tage |
| `/mailsuche Angebot Montage` | Auszüge aus dem lokalen Mailarchiv |

## Kalender und Arbeitszeit

Bei der KI-Sortierung erhält das lokale Modell ein festes Antwortformat mit den zulässigen
Aufgabenkennungen. Jede muss genau einmal vorkommen. Ohne passende Antwort erscheint
„Regelbasiert“. Freie Zeitfenster und Fristen prüft in beiden Fällen die lokale Planung.

Die Anzeige verwendet Europe/Berlin. Bei ganztägigen Terminen ist das Ende der erste freie Tag. Ein einzelner Montag endet am Dienstag um 00:00 Uhr. Die Eingabe mehrdeutiger oder ausfallender Ortszeiten während einer Zeitumstellung wird abgewiesen. Solche Vorkommen werden bei einer Serie ausgelassen.

Mit **Ab Datum** und **Tage** wählst du ganze Berliner Kalendertage. Für einen Tag reicht die Anzeige von Mitternacht bis unmittelbar vor die nächste Mitternacht. Am 28. März 2027 sind das 23 Stunden, am 31. Oktober 2027 sind es 25. Ein über Mitternacht laufender Termin erscheint an beiden Tagen. Lässt du **Ab Datum** leer, beginnt die Suche jetzt und umfasst je gewähltem Tag 24 Stunden.

Mit den Pfeilen in **Mein Tag** blätterst du durch die Berliner Kalendertage. Die Zeitachse kennzeichnet ganztägige Termine mit **Ganztägig** und vom Vortag weiterlaufende Zeiträume mit **Fortsetzung**. Ein Ende genau um Mitternacht lässt den neuen Tag frei. Aufgaben und Entscheidungen erscheinen am Tag ihrer Fälligkeit.

Eine bereits gemeldete Fälligkeit bleibt nach der Bearbeitung von Titel, Notizen und Priorität sowie nach einer Wiederöffnung gemeldet. Eine geänderte Fälligkeit, ein anderer Vorlauf oder eine geänderte Wiederholungsregel beginnt eine neue Erinnerungsfolge.

Bei Serien verwendet die Zeitachse dieselben Vorkommen und Ausnahmen wie die Kalenderansicht. Sie zeigt den Ladestand, Fehler und eine mögliche Begrenzung auf 250 Vorkommen an. Bei einer Fehlermeldung unter **Aktualisieren** neu laden. Das Blättern lässt eine offene Speichervorschau gültig.

Vor dem Speichern einer Serie zeigt die Vorschau die Zahl der geplanten Termine in den ersten 366 Tagen und die ersten acht Startzeiten. Fällt Beginn oder Ende in eine ausfallende oder doppelte Berliner Stunde, steht der ausgelassene Zeitraum gesondert dabei. Ein ausgelassenes Vorkommen verbraucht eine Wiederholung. Wähle bei Bedarf **Abbrechen**, ändere die Uhrzeit und prüfe die Vorschau erneut. JARVIS verschiebt keinen Termin von selbst.

Wiederholungen sind täglich, wöchentlich, monatlich oder jährlich möglich. Das Intervall legt den Abstand fest. Die Anzahl schließt das erste Vorkommen ein. Für besondere Regeln stehen beispielsweise `FREQ=WEEKLY;BYDAY=MO,WE;COUNT=12` oder `FREQ=MONTHLY;BYDAY=1MO;COUNT=6` zur Verfügung. Ausnahmen werden zeilenweise als `JJJJ-MM-TT` eingegeben. Die Serie ist ein Eintrag. **Bearbeiten**, **Gesamte Serie abschließen** und **Löschen** gelten für die ganze Serie. Wähle auf der Zeitachse den Titel und dann **Nur diesen Termin erledigen** für das angezeigte Datum. Unter **Einzeln erledigte Termine** lässt sich ein Vorkommen wieder öffnen. Dieser lokale Status ist von Ausnahmen getrennt und wird bei ICS oder CalDAV nicht übertragen. Würde eine Serienänderung ein erledigtes Vorkommen entfernen, öffne zuerst den betroffenen Termin wieder. Um einen Einzeltermin zu verlegen, das bisherige Datum ausnehmen und den Ersatztermin gesondert anlegen. Die Kalenderansicht zeigt bis zu 250 Vorkommen für maximal 92 Tage.

Die lokale ICS-Funktion unterstützt DATE, UTC, Europe/Berlin und lokale Zeitangaben sowie RRULE und EXDATE innerhalb des unterstützten Regelumfangs. Je Datei sind bis zu 30 Termine und 512.000 Byte möglich. Subtägige Wiederholungen, andere Zeitzonen, abweichende Einzeltage mit RECURRENCE-ID, RDATE, Alarme, Anhänge und Einladungsvorgänge werden abgelehnt. Die Warnung bei Überschneidungen prüft für eine neue Serie das erste Jahr. Sie blockiert bewusst gewählte Paralleltermine nicht.

Mit **ICS** prüfst du vor dem Download den Umfang. Die Datei enthält Titel, Zeitraum, Ganztägigkeit, Ort, Notizen, Serienregel und Ausnahmen. Persönliche Angaben in den Notizen gehen mit. Beim Import unter **Briefing und Import** entstehen offene Termine ohne Verknüpfung und Kontaktfeldinhalt mit Priorität 2 und 15 Minuten Vorlauf. Prüfe die Vorschau und passe den Vorlauf bei Bedarf nach der Übernahme an.

Für eine Kopie im selben Projekt wähle am Termin **Als Vorlage**. Dadurch öffnet sich ein neuer Entwurf einschließlich Kontakt, Priorität und Vorlauf. Die Kopie beginnt offen und ohne Verknüpfung. Prüfe auch die Serienregel, die Ausnahmen und das Datum. Erst **Speichern prüfen** und deine Bestätigung legen den Termin an.

**Aktualisieren** lädt unveränderte Arbeitszeitfelder neu. Lokale Eingaben bleiben erhalten. Wurde ein Feld auch andernorts geändert, entscheide je Feld zwischen der gespeicherten und der eigenen Eingabe. Die Speichervorschau zeigt die Änderungen gegenüber dem Projektstand.

**Freie Zeiten** schlägt in den kommenden 15 Tagen zusammenhängende Zeitfenster vor. Standard sind Montag bis Freitag, 8 bis 18 Uhr und zehn Minuten Puffer. Ein Klick öffnet den Entwurf eines Termins. Der Bereich **Tagesplanung** berücksichtigt offene Aufgaben und Entscheidungen, Priorität, Fälligkeit, geschätzte Dauer und vorhandene Termine. Der Zeitbedarf beträgt standardmäßig 30 Minuten und kann zwischen fünf Minuten und acht Stunden liegen. Die KI kann innerhalb derselben Dringlichkeitsgruppe umsortieren. Sie liefert ausschließlich eine Reihenfolge bekannter Kennungen. Zeitberechnung, Kalenderkonflikte und Freigaben prüft B1. B1 vergleicht die Reihenfolgen anhand der Fristverletzungen, fehlenden Zeitfenster und bekannten Verspätungsminuten in den nächsten sieben Tagen. Bei schlechterem Ergebnis, unbrauchbarer Antwort oder ausgefallenem Modell wird regelbasiert geplant. Verspätete Blöcke erfordern auch ab Stufe 3 eine ausdrückliche Bestätigung.

Bei aktiver Modellverwaltung darf das lokale Analysemodell bis zu 24 Aufgaben ordnen, wenn es bereit ist und alle 36 Logikaufgaben der aktuellen vollständigen Messreihe bestanden hat. Die Sortierung ist ein Vorschlag ohne Werkzeugzugriff. Vor dem Versand an den lokalen Router prüft B1 den Auftrag erneut. Beim manuellen Tagesplan muss dieselbe lokale Browsersitzung vor dem Versand und vor der Rückgabe noch gültig sein. Bei Widerruf entfällt auch die Vorschau. B1 akzeptiert nur einen eindeutigen Vorschlag. Bei mehreren Antworten, einer Ablehnung oder einem Abbruch greift der Regelplan. Der Router bildet das feste Ausgabeformat aus den Kennungen der übergebenen Aufgaben und prüft die Logikbewertung auch nach der Modellsuche. Eine gesperrte KI-Zielauswahl bleibt gesperrt. Globale Modellsperren gelten auch für die Sortierung. Fehlt eine Voraussetzung, entscheidet der Regelplan. Das gilt auch bei fehlenden, doppelten oder zusätzlichen Kennungen und wenn der Vorschlag die Fristen verschlechtert.

Zu wenig zusammenhängende Zeit, weniger als eine Stunde Reserve und bereits überschrittene Fristen erscheinen in **Fristen prüfen**. Mit **Vor knappen Fristen warnen** meldet B1 neue und geänderte Risiken unter **Automatik**. Die Ermittlung ist eine Schätzung, abhängig von den eingetragenen Aufgaben, Zeitbudgets und Kalenderständen. Sie setzt einen laufenden lokalen Dienst voraus. Bereits eingeplante Fokuszeiten zählen bei der nächsten Berechnung für ihre Aufgabe. Bis zur Frist überlappende Teile der Reservierungen zählen nur einmal. Die Übersicht zeigt angerechnete Fokuszeit, Überschneidungen und verbleibende Minuten. Aufgaben, die bereits auf einen anderen Eintrag verweisen, zeigt der Plan nur als Vorschlag. Bei diesen Aufgaben bleibt die Buchung eines direkt verknüpften Fokusblocks gesperrt.

Während einer unveränderten Reservierung aus der Tagesplanung bleibt der Restaufwand offen. Nach dem Ende zeigt **Heute planen** einen gemeinsamen Eintrag je Aufgabe. Melde den noch benötigten Gesamtaufwand in Minuten, wähle **Block ausgefallen** für die bisherige Schätzung oder **Aufgabe erledigt**. Ohne Bestätigung erfolgt weder eine Zeitgutschrift noch ein neuer Buchungsvorschlag für die Aufgabe. Die Rückmeldung gilt bis zum Ende der letzten abgeschlossenen Einheit und bleibt nach dem Neustart erhalten.

Beim Abschluss einer Aufgabe lassen sich künftige, unveränderte Reservierungen aus der Tagesplanung einzeln **freigeben**. Ohne Auswahl bleiben sie im Kalender. Die Vorschau zeigt Datum, Dauer und Entscheidung je Block. Bestätigte Freigaben schließen den Termin samt Erinnerung ab. Die Rücknahme über **Protokoll** öffnet Aufgabe und freigegebene Termine gemeinsam. Ältere Reservierungen ohne Herkunftsnachweis, manuelle und geänderte Termine separat prüfen.

**KI-Plan bei Änderungen aktualisieren** erstellt auf Stufe 4 in der Arbeitszeit bei Tageswechsel oder Änderungen an Terminen und Aufgaben einen neuen Hinweis im Leerlauf. Zwischen Meldungen liegen mindestens 30 Minuten. Eine automatische Kalenderbuchung ist damit nicht verbunden. Die tägliche Übersicht und die optionale Tagesdatei mit Terminvorbereitung bleiben getrennt konfigurierbar. Bei Serien nennt die Vorbereitung das gewählte Vorkommen mit Beginn und Ende. Die Serienregel steht gesondert dabei.

## Mailarchiv und Verpflichtungen

- **Posteingang** eignet sich für einzelne Nachrichten und Antwortentwürfe. Die Importfunktion mit ICS oder EML übernimmt eine Nachricht bis 1 MiB. Der direkte IMAP-Abruf liest höchstens die letzten fünf Nachrichten. Aufgaben, Termine, Entscheidungen und Posteingangskarten teilen sich das Limit von 500 Einträgen je Projekt.
- **Archiv** hat eine separate Datenbankstruktur. Für größere lokale Bestände bis zu 100 EML-Dateien und zusammen bis zu 8 MiB je Durchgang wählen. Derselbe lokal importierte Text mit identischem Absender, Datum und Betreff wird nur einmal abgelegt. Das Archiv erfasst Betreff, Absender, Datum und den lesbaren Nachrichtentext. Es öffnet keine Anhänge, lädt keine Bilder und bereinigt HTML. Es ist kein vollständiges Rohdaten-Backup.
- **IMAP-Archivierung** liest einen explizit erlaubten Ordner in Paketen. Pro Freigabe sind bis zu 5.000 Nachrichten und 250 Pakete möglich. Der nächste Abruf setzt am gesicherten Stand fort. Große Bestände so lange weiter einlesen, bis der Abschluss gemeldet wird. Bei Abbruch bleiben abgeschlossene Pakete abrufbar und einzeln rücknehmbar. Der Client braucht UIDVALIDITY und UIDNEXT. Eine geänderte UIDVALIDITY stoppt das Fortschreiben. Das Postfach und die Sicherung prüfen. Dann für den betroffenen Ordner **Abrufstand zurücksetzen** wählen und die Vorschau mit Anmeldecode bestätigen. Der nächste Abruf beginnt von vorn. Alte Nachrichten bleiben erhalten. Bei geänderten Kennungen können Dubletten entstehen. Ein Löschen des getrennten Archivs setzt die Abrufstände aller Ordner zurück.
- **Grenzen** sind 8 MiB je Archivnachricht einschließlich MIME-Struktur und 262.144 Zeichen je Nachrichtentext. Zu große oder unlesbare IMAP-Nachrichten werden gezählt und übersprungen. Eine ungültige lokale Datei bricht die Vorschau des betreffenden Pakets ab. Archivieren entfernt keine Nachrichten vom Server. Serverlöschungen entfernen keine lokalen Kopien.
- **Suche** kombiniert FTS5 mit dem lokalen mehrsprachigen E5-Modell. Die Textsuche ist sofort verfügbar. Der Vektorindex wächst im Leerlauf in Achtergruppen. Der Zähler zeigt den Fortschritt. Die Archivsuche liefert bis zu 15 Treffer, die Kurzabfrage im Chat bis zu fünf. Bei Ausfall des Encoders bleibt die Volltextsuche verfügbar.
- **Aufgaben und Zusagen** werden beim Import anhand von Formulierungen und Fristen erkannt. Ein weiterer Durchlauf kann einzelne Nachrichten, ein indexiertes Dokument oder selbst eingegebenen Text prüfen. KI-Zitate dienen als Suchhilfe in den ersten 8.000 Zeichen. Für die Prüfung und den Entwurf zählt der vollständige gefundene Satz oder die Zeile mit höchstens 400 Zeichen. Das Ergebnis wird als Zitat mit Quelle angezeigt. Eindeutige Erledigungen, Rücknahmen sowie mögliche Zitate und Bedingungen erscheinen bei der Suche als gesonderte Hinweise. Bei wörtlichem Titel kann man eine vorhandene Aufgabe prüfen. Es gibt keinen automatischen Abgleich des Erledigt-Status. Datum und Zuständigkeit prüfen. Eine Uhrzeit wie „9 Uhr“, „9.30 Uhr“ oder „09:30“ gilt in Berlin. Bei mehreren Angaben wird eine eindeutige Frist wie „bis morgen um 15:00“ bevorzugt. Für mehrere Abgaben im selben Satz die Frist im Entwurf selbst setzen. Nur bei fehlender Uhrzeit wird 17 Uhr als Voreinstellung vorgeschlagen. Bei Zeitgrenzen wie „vor 12 Uhr“, ungültigen Uhrzeiten und relativen Angaben in undatierten Mails bleibt die Frist zur Prüfung offen. Aus einem Zitat entsteht erst durch Vorschau und Bestätigung eine neue Aufgabe. Die Schaltfläche für E-Mails zählt offene Mailvorschläge im Archiv. Über den Treffern stehen die aktuelle Quelle und die Zahl der angezeigten offenen Vorschläge. Bei einer E-Mail ist die Fundstelle nach dem bestätigten Speichern mit der Aufgabenkarte verknüpft. Unter **Erkannte Zusagen aus E-Mails** lässt sich der Eintrag öffnen oder bewusst eine weitere Kopie entwerfen. Wird die letzte zugeordnete Karte zurückgenommen, ist der Vorschlag wieder offen. Ein Vorschlag lässt sich auch ausblenden. Ältere Karten ohne Herkunftsverknüpfung bleiben unverändert.
- **Terminvorbereitung** kombiniert verknüpfte Einträge, offene Entscheidungen und Aufträge mit Treffern aus dem Projektindex, Beziehungen im Wissensgraphen und dem Mailarchiv. Quellen stehen mit Namen, Fundstellen oder Mailnummern im Ergebnis. Die lokale KI kann einen Entwurf mit Fragen und Belegen ergänzen. Inhalte aus E-Mails und Dokumenten gelten als ungeprüft. Ein Text kann täuschen. Zitate und Schlussfolgerungen vor der Verwendung kontrollieren.

Beim Löschen einer Archivnachricht werden Text, Suchabschnitte, Vektoren und zugehörige Vorschläge entfernt. Posteingangskarten werden im Posteingang selbst gelöscht. Bereits übernommene Aufgaben, Benachrichtigungen, ältere Sicherungen, exportierte Dateien und Originale auf einem Server gesondert prüfen.

## Optionale Verbindungen

Für den rein lokalen Betrieb diesen Abschnitt überspringen. Ein Konto wird ausschließlich in `.local/connections.json` auf B1 eingerichtet. Die Datei enthält vertrauliche Zugangsdaten im Klartext. Mit `umask 077` anlegen, mit `chmod 600 .local/connections.json` schützen und separat sichern. Keine Zugangsdaten in Chat, Git, Bildschirmfotos oder Testprotokolle übernehmen. Das [Beispielprofil](JARVIS-3.md#mail-caldav-und-home-assistant) enthält Platzhalter. Nur die benötigten Abschnitte eintragen. Separate, auf das Nötige beschränkte Konten verwenden.

1. Vor dem Anlegen oder Ändern eines Profils `./b1 links-off` ausführen. Den exakten lokalen Projektnamen und die gewünschten Ziele eintragen.
2. `./b1 links-on` ausführen und nach Prüfung im Terminal `FREIGEBEN` eingeben. Die Freigabe ist an den Dateiinhalt gebunden. Der separate Docker-Dienst `connect` erhält das Profil als schreibgeschützte Datei. Nur er benötigt Zugang zu den konfigurierten Diensten.
3. In der Oberfläche jedes Lesen und Schreiben auf dem Ziel einzeln prüfen und mit Anmeldecode bestätigen. Die Anzeige der konfigurierten Ziele fragt nur den lokalen Adapter ab. Ohne Freigabe wird kein Kalender, Postfach oder Gerät abgefragt.
4. Zum dauerhaften Widerruf `./b1 links-off` ausführen. `./b1 offline` schaltet Verbindungen für den Offline-Betrieb aus. Eine vorhandene Freigabe kann bei `./b1 start` wieder wirksam sein. Bei Verlust von Zugangsdaten diese auch am Ziel widerrufen.

### CalDAV in beide Richtungen

Eine konkrete Kalender-URL mit abschließendem Schrägstrich, gültigem HTTPS-Zertifikat und separatem Benutzer samt App-Passwort angeben. Zulässig sind Ports 443, 8443 und 5232. Der Server muss Basic-Authentifizierung über TLS, `calendar-query` per REPORT, direkte ICS-Ressourcen, starke ETags und bedingte Schreibzugriffe unterstützen. Keine Kontensuche, Weiterleitung oder Zielwahl durch das Modell. Die Antwort ist auf 1.000 Ressourcen und 6 MiB begrenzt. Bei umfangreichen Kalendern eine eigene Sammlung für B1 verwenden.

- In **Mein Tag** den Kalender vergleichen. Die Vorschau zeigt beide Versionen und die möglichen Richtungen. Übertragen werden die gemeinsamen Terminfelder einschließlich Notizen. Vor der Übertragung auf vertrauliche Inhalte achten.
- Neue oder geänderte konfliktfreie Servertermine lassen sich in Gruppen von bis zu 50 lokal übernehmen. Der Dienst vergleicht den Serverstand vor der Übernahme erneut. Bei einem Konflikt beide Fassungen prüfen und die gewünschte Richtung einzeln auswählen. Für einzelne lokale Übernahmen erfolgt ein zusätzlicher Abruf.
- Serveränderungen erfolgen einzeln mit Versionsbedingung. Für Neuanlagen gilt `If-None-Match: *`, für Änderungen und Löschungen `If-Match`. Nach dem Schreiben liest B1 den Termin zurück. Fehlende, nicht unterstützte oder geschützte Einträge können die Auswahl einschränken.
- Eine lokale Löschung erzeugt keinen automatischen Löschbefehl. Erst beim nächsten Vergleich ist bei unverändertem Serverstand eine gesonderte Löschfreigabe möglich. Fehlt der Termin auf dem Server, kann die lokale Kopie nach erneuter Prüfung gelöscht oder die Zuordnung gelöst werden.
- Nach einer Änderung, Zeitüberschreitung oder unklarem Ausgang erneut vergleichen. Einen Schreibvorgang erst nach Prüfung des Zielzustands wiederholen. Die lokale Rücknahme einer Übernahme verändert den Server nicht.

### Mail und Home Assistant

Für das Archiv bis zu 30 Ordner explizit in `mail.folders` angeben. Ohne diese Angabe ist nur `INBOX` für die Archivierung auswählbar. IMAP verwendet TLS auf Port 993, schreibgeschützte Ordner und Abrufe ohne Lesemarkierung. Der separate Kurzabruf verwendet den Posteingang. Mit `"recipients": []` bleibt der Versand gesperrt. SMTP auf Port 465 erfordert pro Nachricht einen bestätigten einzelnen Empfänger aus der Liste und den Anmeldecode.

Unter **Anwendungen** können bis zu 30 einzeln freigegebene Home-Assistant-Entitäten über HTTPS auf Port 443 oder 8123 abgefragt werden. Die Übersicht liest die Zustände gemeinsam. `sensor` und `binary_sensor` sind ausschließlich lesbar. Für `light`, `switch`, `input_boolean` und `fan` stehen Ein und Aus zur Verfügung. Bei geeigneten Lampen und Lüftern sind 1 bis 100 Prozent möglich. Nach dem Schalten fragt der Adapter den Zustand erneut ab. Änderungen können verzögert eintreffen. Bei unklarem Ergebnis erst nachsehen. Keine automatische Wiederholung.

Nur unkritische Verbraucher freigeben. Auch ein virtueller Schalter kann eine andere Automation auslösen. Keine sicherheitsrelevanten Geräte oder indirekten Auslöser dafür in die Liste aufnehmen. Weder beliebige Dienste noch Skripte oder frei gewählte URLs sind für das Modell freigegeben.

## Autonomie und Datenschutz

Die Vorschau der Projektgrenzen nennt die Folgen vor der Bestätigung. Beim erneuten
Speichern gleicher Stufen bleiben Arbeitszeiten, Warnungen, Planaktualisierung und
Freigaben erhalten. Bei gleicher Projektstufe ab 2 bleiben gültige Arbeitszeiten
und Morgenroutinen auch dann erhalten, wenn du etwa **Aufträge** von 2 auf 3 erhöhst.
Die automatische Planaktualisierung bleibt an ihre eigene Auswahl und Stufe 4 gebunden.
Ältere Arbeitszeiten ohne diese Option behalten ihre Zeiten und Warnungen.
Die automatische Aktualisierung bleibt für sie ausgeschaltet.
Gesperrte oder veraltete Aufträge werden durch eine höhere Grenze nicht reaktiviert.
Beachte die [Regeln für Projektgrenzen](JARVIS-2.md). „Projekt
anhalten“ widerruft auch auf Stufe 0 weiterhin die laufenden Freigaben.

Für den persönlichen Bereich `B1_MEMORY_ENABLED=true` und `B1_WORKBENCH_ENABLED=true` verwenden. Hintergrundaufgaben benötigen `B1_AUTOMATION_ENABLED=true`. Im privaten Modus und bei externer KI ist der persönliche Arbeitsbereich gesperrt. Es gilt der kleinste Wert aus globalem Maximum, Projekt, allen beteiligten Werkzeugen und dem einzelnen Auftrag. Standard für neue Aufträge ist Stufe 2.

| Stufe | Beispiele aus Phase 12 |
|---|---|
| 0 · Beobachten | Lokalen Kalender, Fristrisiken, gespeicherte Vorschläge und Archiv lesen |
| 1 · Entwerfen | Freie Zeit suchen, Zusagen extrahieren, Tagesplan oder Terminvorbereitung entwerfen |
| 2 · Kontrolliert | Nach Vorschau lokal speichern, Arbeitszeiten einrichten und Fristwarnungen aktivieren. Zugriff auf konfigurierte Dienste erfordert zusätzlich den Anmeldecode. |
| 3 · Rücknehmbar | Einen ausdrücklich ausgewählten Fokusblock bei gewählter Automatik direkt eintragen |
| 4 · Erweitert | Mehrere ausgewählte Fokusblöcke in einem Vorgang eintragen oder automatische lokale Planungshinweise aktivieren |

Abgleich und Planvorschläge sind fünf Minuten gültig und verfallen bei einer Projektänderung. Die anschließende einmalige Bestätigung gilt 90 Sekunden und ist an Sitzung, Projekt und Berechtigungen gebunden. Auch Stufe 4 ersetzt keine Freigabe für CalDAV, IMAP, Versand, Geräte oder endgültige Archivlöschungen. **Projekt stoppen** entzieht offene Freigaben. Bereits übermittelte Aktionen können wirksam bleiben.

Bei geänderten Rechten die Arbeitszeiten und Hintergrundfunktionen erneut prüfen. Eine Wiederherstellung entfernt zukünftige Automatikaufträge und Verbindungsfreigaben. Lokale Datenbank, Projektdateien und ältere Backups getrennt betrachten. Die [Betriebsanleitung](BETRIEB.md) beschreibt Speicherorte und Sicherung.

## Prüfgrenzen

Die automatisierten Tests verwenden synthetische Nachrichten und Kalender, simulierte Gegenstellen für externe Verbindungen und einen isolierten Ersatz für die GPU. Der Docker-Test prüft die lokale Vektorsuche mit dem echten Encoder. Auf B1 sind GPU, reale Antwortzeiten, Ressourcenverbrauch und ein vollständiger Offline-Durchlauf separat zu prüfen. Für freiwillig eingerichtete Verbindungen zunächst einen Testkalender, einen Testordner und unkritische Entitäten einsetzen.

Die Besprechungsvorbereitung und die Mailsuche prüfen die Projektfreigabe nach der lokalen Vorverarbeitung erneut. Ein Widerruf verhindert die anschließende Quellensuche und die Erstellung einer Agenda. Bei einer zwischenzeitlich geänderten Planung eine neue Vorschau aufrufen. Das gilt auch, wenn der erste Fokusblock inzwischen begonnen hat.

Wird ein einzeln erledigter Termin wieder geöffnet, kann seine ausstehende erste Erinnerung noch eintreffen, solange er nicht beendet ist. Eine bereits gemeldete Folge wird dabei nicht erneut gemeldet.

Die Tagesplanung berücksichtigt die gleichen bereits reservierten Fokuszeiten
wie die Wochenplanung. Zeiten nach der Frist der Aufgabe zählen dabei nicht.

Bei alternativen Daten und Tagesabschnitten wie „bis morgen Mittag“ bleibt
die Frist im Entwurf offen. Bei einem eindeutigen Datum ohne Zeitangabe
zeigt JARVIS die Voreinstellung 17 Uhr an.

Für Ganztagstermine gilt eine Höchstdauer von 31 Berliner Kalendertagen.
Das Ende ist der erste freie Tag. Die zusätzliche Stunde im Oktober zählt
dabei zum selben Tag.

Beim Umbenennen bleiben die genauen importierten Zeitpunkte erhalten, auch
wenn das Formular nur Minuten und für Ausnahmen nur das Berliner Datum zeigt.
Wer den Serienbeginn oder die Ausnahmen ändert, sollte die neuen Zeitpunkte
prüfen. Bei uneindeutiger Ortszeit verlangt JARVIS eine eindeutige Eingabe.
