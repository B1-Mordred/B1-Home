# JARVIS 14.5 · Mediathek für Plex, NAS und Smart-TVs

Die Mediathek ist optional. Sie durchsucht mehrere Quellen im selben Projekt und spielt Filme, Serienfolgen, Musik und Fotos im Browser, auf privaten Vollterminals oder auf freigegebenen Fernsehern ab. Ein NAS reicht für den vollständig lokalen Betrieb. Für Plex werden nur die Bibliotheken eines von dir autorisierten Kontos verwendet.

## Zwischen Browser-Tabs wechseln

**Dieser Browser** spielt nur im startenden Tab. Weitere Tabs derselben Anmeldung können den Stand in der Mediathek sehen und stoppen. **Hier übernehmen** wechselt bei Originalqualität den Player und erhält die zuletzt gemeldete Position und Pause. Das funktioniert auch kurz nach dem Schließen des ersten Tabs. Nach dem Ablauf der Sitzung oder bei umgewandelten Streams den Titel neu öffnen. Eine separate Anmeldung startet keinen Player im Hintergrund. Browser und Raumterminal verarbeiten Sprünge, Pausen und Fortsetzungen in der bestätigten Reihenfolge. Die Fernanzeige nennt den noch ausstehenden Befehl. **Stopp**, Übernahme und Rechteentzug verwerfen offene Befehle.

Bei einem Titelwechsel im Browser oder am Raumterminal prüft B1 zuerst die neue Auswahl. Fehlt die Datei oder die passende Tonspur, bleibt die bisherige Wiedergabe erhalten. Das gilt auch, wenn die allgemeine Vorprüfung für das gewählte Kinolicht scheitert. Fehlt nur die Automatikfreigabe einer einzelnen Leuchte, kann der Titel wechseln. Diese Leuchte bleibt unverändert. Am Fernseher kann der Wechsel nach der Vorprüfung die Wiedergabe unterbrechen. Falls das Gerät den neuen Titel ablehnt, wähle den vorherigen erneut aus.

Ab Gedächtnisstufe 2 aktualisiert **Weiterschauen** nach dem Stoppen den gespeicherten Stand im Projekt. Bei bekannter Dauer wird ab 96 % die Fortsetzungsposition gelöscht. Eine gespeicherte Null hat Vorrang vor älteren Angaben der Quelle. Bei einer verkleinerten Trefferliste führt das Blättern zur letzten verfügbaren Seite.

Das Löschen des Projektgedächtnisses beendet die Wiedergaben im Projekt. Ein noch ausstehender Start wird verworfen. Auch verspätete Positionsmeldungen können den gelöschten Verlauf nicht erneut anlegen.

## Einrichtung auf B1

Die folgenden Schritte sind für eine **Betriebsinstallation** mit den aktualisierten Docker-Images vorgesehen. Im Entwicklungsklon bleiben alle Dienste aus. Voraussetzung sind Linux, Docker Compose, ein eingerichteter JARVIS-Arbeitsplatz und die üblichen lokalen Einstellungen für Speicher und Arbeitsplatz. Der Build benötigt Zugriff auf die Paketquellen oder vorab bereitgestellte Images.

1. Im Verzeichnis der Betriebsinstallation `./b1 cinema-install` ausführen. Der Befehl baut Weboberfläche, Terminal-Gateway und Mediendienst. Beim ersten Mal legt er `.local/cinema/connections/config.json` nach [dem Beispiel](../config/cinema.example.json) an. Bereits vorhandene Einstellungen bleiben erhalten.
2. Die gewünschten Quellen wie unten beschrieben einrichten. Die zwei leeren Beispielordner `filme` und `musik` können aus `sources` entfernt werden. Bei einem eigenen NAS-Stamm müssen alle dort eingetragenen Verzeichnisse vorhanden sein.
3. Für Browserwiedergabe ist kein TV erforderlich. Die Registrierung eines Fernsehers ist nach dem Start in der Oberfläche möglich.
4. `./b1 cinema-check` prüft die Konfiguration, Verzeichnisse und bei aktiviertem Plex die lokalen Token-Dateien. Die Prüfung startet keine Wiedergabe und bestätigt keine Erreichbarkeit. `./b1 cinema-on` wiederholt die Prüfung und aktiviert das Modul für den nächsten Start.
5. Das bisherige Startprofil erneut ausführen. `./b1 offline` und `./b1 offline-terminals` laden ausschließlich NAS-Quellen. `./b1 start` oder ein passendes `./b1 web`-Profil laden zusätzlich Plex, wenn in `.env` ausdrücklich `B1_PLEX_REMOTE=true` steht. Die allgemeine Websuche kann bei `./b1 start` mit `B1_WEB_ENABLED=false` ausgeschaltet bleiben.
6. In JARVIS **Mediathek** über das Logo-Menü oder den Gerätebereich aufrufen. Zuerst **Dieser Browser** testen, dann den Fernseher auswählen. Änderungen über die Oberfläche gelten sofort. Nach manuellen Dateiänderungen erneut prüfen und das Startprofil neu ausführen.

Alle Kennungen beginnen mit einem Kleinbuchstaben und enthalten maximal 31 Kleinbuchstaben, Ziffern, Bindestriche oder Unterstriche. `browser` ist reserviert. Pro Konfiguration sind bis zu 32 Quellen und 32 TV-Ziele möglich. Projektname und Gerätebezeichnung müssen zur eigenen Installation passen.

## Gerät oder Quelle hinzufügen

Öffne die **Mediathek** und wähle **Gerät oder Quelle hinzufügen**. Bei einem neuen Mediengerät kannst du auch unter **Verwaltung → Geräteerkennung** auf **Einrichten** klicken. Bestätige mit dem lokalen B1-Anmeldecode oder bei persönlichem Adminzugang mit deiner eigenen PIN. Die Freigabe gilt fünf Minuten für die angemeldete Sitzung und das aktuelle Projekt. Beide Adminzugänge können Geräte und Quellen unabhängig von den KI-Stufen verwalten. Ohne Systemzugang bleibt die lokale Einrichtung auf Projektstufe 4 möglich. Andernfalls benötigen Mediathek und Smart Home mindestens Stufe 3, für die Auswahl aus dem Geräteverzeichnis auch Geräte und Räume. JARVIS zeigt fehlende Stufen vor der Codeeingabe an.

Eine Wiedergabe, die den Adminzugang benötigt, ist an den bestätigten Tab und das verbleibende Zeitfenster gebunden. Für die direkte B1-Anmeldung gilt die Anmeldefrist von höchstens zwölf Stunden, für den persönlichen Code gelten 15 Minuten. Beim Beenden oder beim Ablauf prüft JARVIS den laufenden Auftrag erneut und beendet ihn. Beim Schließen der Seite meldet der Browser das Ende nach Möglichkeit sofort. Für längere Filme nutze eine eigene Bedienfreigabe. Bereits ausreichende reguläre Rechte haben beim Start Vorrang und bleiben beim Sperren des Adminzugangs gültig.

Die Einrichtung erlaubt gezielt gestartete Kopplungen und Verbindungstests. Mit **[Adminzugang](VERWALTUNG.md#adminzugang)** kannst du im bestätigten Tab die gekoppelten Projektgeräte auch bei Projektstufe 0 auswählen. Ohne Adminzugang benötigen Fernbedienung, Testbild und Testton eine eigene [Bedienfreigabe](WERKZEUGSTUFEN.md#bedienung-und-automatik). Nach dem Koppeln **Bedienfreigabe für diesen Browser prüfen** oder **Verwaltung → Nutzer und Rechte → Gerät bedienen** wählen. Über **Fernseher fehlt? Gerätefreigaben prüfen** gelangst du von der Zielliste dorthin. Gerät, Browser, Projekt und Dauer in der Vorschau prüfen und mit Anmeldecode bestätigen. **Zurück zur Mediathek** liest die erlaubten Ziele neu ein. Die Wiedergabe startest du separat. Die bestätigte Einrichtung mit Systemzugang oder auf Projektstufe 4 umfasst die Anmeldung bei Plex. Der automatische Katalog behält seine eigenen Voraussetzungen. Dafür muss Plex im Startprofil bereits freigegeben sein. Die Werkzeuggrenzen für Mediathek und Smart Home bleiben unverändert. Ausgeblendete Sprachprofile behalten ihre Freigaben auch bei einer Namensänderung. Zum vollständigen Widerruf am Eintrag die Option **Alle Sprachfreigaben dieses Eintrags entfernen** wählen, falls Profile ausgeblendet sind.

1. Wähle **Fernseher & Audio**. Schalte den Empfänger ein und warte gegebenenfalls die nächste [Suchrunde](JARVIS-12.0.md) ab. Die Auswahl zeigt die gemeldeten Modellinformationen, sofern verfügbar. Über **Manuell hinzufügen** kannst du eine feste private IPv4-Adresse verwenden.
2. Prüfe Verbindungstyp, Namen, Raum und Kurzbeschreibung. Der Assistent übernimmt vorhandene Angaben aus dem Geräteverzeichnis. Ohne verlässliche Modellangabe siehst du den Verbindungstyp. Für Wake-on-LAN kannst du die MAC-Adresse eintragen. Eine gespeicherte Adresse bleibt beim Bearbeiten verborgen. Lass das Feld leer, um sie zu behalten, oder wähle **Gespeicherte MAC-Adresse entfernen**. Bei Samsung für verschlüsseltes WSS den unabhängig geprüften Fingerabdruck eintragen. Ohne Fingerabdruck verwendet die Fernbedienung unverschlüsseltes WS im Heimnetz.
3. Wähle die erlaubten Sprecherprofile aus. Die Profile müssen die Mediathek bereits unter **Stimmen** nutzen dürfen. Ohne Auswahl bleibt der Eintrag für die Oberflächenbedienung verfügbar. Für die spätere Sprachwiedergabe müssen **Quelle und Ziel** das Profil zulassen.
4. Bestätige die Kopplungsanfrage von **JARVIS B1** direkt am Samsung. Wähle **Fähigkeiten prüfen** für einen Verbindungstest. Mit den nötigen Bedienrechten prüfst du danach die Wiedergabe mit einem sechssekündigen Testbild oder einem kurzen leisen Testton. Stelle die Lautstärke vor dem Test niedrig ein. Für Plex Companion wähle stattdessen einen freigegebenen Titel in der Plex-App.
5. Über **Meine Verbindungen** kannst du Freigaben ändern, die Verbindung prüfen oder über den Assistenten erstellte Einträge entfernen. Beende vorher die Wiedergabe. Die Mediendateien bleiben erhalten. Die Zugangserlaubnis am Fernseher oder bei Plex kannst du zusätzlich dort widerrufen.

**NAS-Freigabe** listet freie, direkt unter dem Medienverzeichnis eingebundene Ordner mit gültiger Kennung. Die folgenden Kommandozeilenwege bleiben als Alternative erhalten.

Der Mediendienst speichert Ergänzungen in `.local/cinema/pairs/media.json` und Plex-Zugangsschlüssel separat im selben privaten Verzeichnis. Diese Daten gehören weder ins Repository noch in Diagnoseberichte. Die Installation in `connections/config.json` bleibt erhalten. Bei solchen Einträgen lassen sich im Assistenten die Sprachrechte und bei Plex zusätzlich die [Katalogfreigabe](#lokalen-plex-katalog-freigeben) ändern. Veränderte Verbindungsdaten in der Installationsdatei erfordern eine erneute Rechteprüfung.

### Plex über die Oberfläche einrichten

1. Wähle **Plex-Bibliothek → Anmeldung vorbereiten → Bei Plex anmelden**. Bestätige den Zugriff bei Plex und klicke nach der Rückkehr auf **Server laden**.
2. Prüfe den Server und die angebotene HTTPS-Adresse. **LAN** ist für einen von B1 aus erreichbaren privaten Anschluss gedacht. Bei einem Server in einem anderen Netz wähle **Remote**, sofern angeboten und erreichbar. **Relay** bezeichnet die Vermittlung über Plex und wird nur nach eigener Auswahl verwendet. Ob ein Server geteilt ist, sagt nichts über den passenden Verbindungsweg aus.
3. Gib der Quelle einen eindeutigen Namen und wähle **Registrieren**. Zum Test einer anderen Verbindung kannst du eine zweite Quelle mit einem anderen Namen anlegen. Lass die bisherige Quelle und ihre Sprachfreigaben zunächst unverändert.
4. Wähle in der Mediathek im Feld **Quelle** gezielt die neue Verbindung aus und klicke auf **Neu einlesen**. Bei **Alle Quellen** können Meldungen einer älteren Verbindung weiter erscheinen.

Die Anmeldung bei plex.tv liefert die Serverauswahl. Beim Einlesen fragt der Mediendienst die Bibliotheken direkt über die gespeicherte HTTPS-Adresse ab. JARVIS wechselt den Verbindungsweg nicht selbstständig. Eine erfolgreiche Anmeldung belegt daher noch keine Verbindung zum Server.

| Meldung | Nächster Schritt |
| --- | --- |
| 15 Sekunden | Eine einzelne Anfrage hat das Zeitlimit erreicht. Prüfe den gewählten Verbindungsweg und die Erreichbarkeit von B1 aus. |
| Servername, Zertifikat oder HTTPS-Verbindung | Prüfe die angebotene Serveradresse und die genannte Verbindungsphase. Lass die Zertifikatsprüfung aktiv. |
| Plex verweigert den Zugriff | Prüfe das verwendete Konto und die Freigabe der gewünschten Bibliothek. |
| Unerwartetes Antwortformat | Prüfe, ob die gewählte Verbindung die Plex-Schnittstelle bereitstellt. |
| 90 Sekunden | Der aktuelle Abruf hat sein Zeitlimit erreicht. Setze einen vorhandenen Zwischenstand fort. |

### Große Plex-Bibliotheken einlesen

Öffne **Mediathek** und wähle unter **Quelle** die gewünschte Verbindung. Mit **Neu einlesen** beginnst du für die Auswahl von vorn. Sobald der erste Abschnitt vorliegt, siehst du die verfügbaren Titel und den Hinweis **Einlesen läuft**. Die Zahl im Hinweis zählt alle eingelesenen Titel der ausgewählten Quellen. Die Trefferliste berücksichtigt zusätzlich deine Suchfilter.

- **Einlesen pausieren** hält die Fortsetzung an. Ein bereits angeforderter Abschnitt kann noch fertig werden. Auch die Auswahl eines Titels oder ein Wechsel in einen anderen Browsertab pausiert die Fortsetzung.
- **Weiter einlesen** setzt an der nächsten offenen Seite an. Bei einer unterbrochenen Übertragung bleiben vollständige Seiten nutzbar. Erscheint eine Meldung zu einem fehlenden Zwischenstand, wähle **Neu einlesen**.
- **Schließen** beendet weitere Abrufe dieses Fensters. Beim erneuten Öffnen verwendet JARVIS den noch gültigen Stand. Der Mediendienst hält ihn für fünf Minuten ab dem letzten erfolgreichen Abschnitt im Arbeitsspeicher. Ein Neustart verwirft den Zwischenstand. Die eingerichtete Quelle bleibt erhalten.
- Während des Einlesens sind Treffer vorläufig. Für Sprachbefehle wartet JARVIS mit der Titelauswahl auf eine vollständige Suche. Bei einer nicht erreichbaren zweiten Quelle oder der Obergrenze von 50.000 Einträgen kannst du einen Titel selbst in der Mediathek auswählen.

JARVIS fragt pro Abschnitt bis zu 32 Plex-Seiten mit jeweils bis zu 150 Einträgen an. Nach jeder Seite prüft es, ob fünf Sekunden vergangen sind. Eine laufende Anfrage darf bis zu 15 Sekunden dauern. Die Grenze von 90 Sekunden schützt den einzelnen Lesevorgang im Mediendienst. Eine große Bibliothek kann sich über mehrere dieser Abrufe verteilen. Ein Nachtabgleich erfordert eine gesonderte Freigabe.

### Lokalen Plex-Katalog freigeben

Eine Speicherung über Neustarts und Updates hinweg ist für jede Plex-Quelle zunächst ausgeschaltet. Du kannst einen Server für die lokale Suche auswählen, auch wenn du weitere Verbindungen im selben Projekt hast.

1. Öffne im lokalen Browser **Mediathek → Gerät oder Quelle hinzufügen** und bestätige mit dem B1-Anmeldecode oder deiner aktiven Admin-PIN. Als Systemadministrator kannst du die Freigabe bei jeder Projektstufe verwalten. Der automatische Nachtlauf bleibt bei fehlenden Automatik- oder Mediathekrechten pausiert.
2. Öffne unter **Meine Verbindungen** genau den gewünschten Server und dann **Lokaler Katalog**. Für einen geteilten Server in einem anderen Netz wähle den zuvor als **Remote** eingerichteten Eintrag. Gleiche Anzeigenamen übertragen keine Freigabe.
3. Aktiviere **Katalog dauerhaft auf B1 speichern**. Für regelmäßige Abrufe aktiviere zusätzlich **Diese Quelle nachts automatisch aktualisieren** und wähle **Katalog speichern**.
4. Schließe die Einrichtung. Wähle im Feld **Quelle** denselben Server und **Neu einlesen** oder warte auf den Nachtlauf. Nach dem ersten vollständigen Einlesen zeigt die Suche Datum und Uhrzeit des lokalen Stands an. Bei **Alle Quellen** können andere Verbindungen weiterhin online abgefragt werden.

**Suche und Wiedergabe.** Nach dem Aufbau beantwortet JARVIS Suchanfragen, Filter und Seitenwechsel für diese Verbindung lokal. Die Trefferliste lädt dafür keine Vorschaubilder. Beim Öffnen der Details und für die Wiedergabe braucht JARVIS weiterhin den Server und die aktuellen Berechtigungen. Die Plex-Freigabe ersetzt keine persönliche Sprach- oder Gerätefreigabe.

**Nachtlauf.** Der Webdienst prüft zwischen 03 und 05 Uhr in der Zeitzone Europe/Berlin einmal pro Minute, ob ein Abruf ansteht. Pro freigegebener Quelle gibt es höchstens einen geplanten Start am selben Tag, auch bei Neustarts. JARVIS benötigt den Onlinebetrieb mit Plex, die aktivierte Automatik und eine wirksame Mediathekstufe ab 3. Privatmodus, Notstopp und Projektgrenzen gelten weiterhin. JARVIS prüft die Voraussetzungen vor jeder Seite und vor der Veröffentlichung. Bei einem verpassten Termin folgt der nächste Versuch in der nächsten Nacht. **Neu einlesen** ist unabhängig davon möglich.

**Störung und Widerruf.** Bei einer Unterbrechung zeigt JARVIS den letzten vollständigen Stand mit Datum und Warnung an. Eine unvollständige Fassung ersetzt ihn nicht. Bei einer Zugriffsverweigerung durch Plex oder dem Wegfall einer zuvor verfügbaren Bibliothek sperrt JARVIS den Stand, sobald es den Entzug bei einem Serverabruf erkennt. Lokale Suchen allein können Änderungen auf dem Server nicht erkennen. Prüfe das Konto, schalte den Katalog aus und gib ihn bei Bedarf erneut frei. Zum Beenden des Nachtabrufs genügt es, das zweite Häkchen zu entfernen und zu speichern. **Katalog löschen** widerruft die Speicherung und entfernt den lokalen Stand. Auch das Entfernen der Quelle und das Löschen der Projektdaten widerrufen diese Freigabe.

**Speicher und Updates.** Der Mediendienst legt pro Freigabe eine SQLCipher-Datei im bestehenden privaten Verzeichnis `.local/cinema/pairs` an. Sie enthält Katalogdaten und interne Medienkennungen. Medien, Bilddateien, Zugangsdaten und Wiedergabepositionen werden daraus ausgeschlossen. Den individuellen Schlüssel verwahrt die verschlüsselte Projektdatenbank des Webdienstes. Bei Updates beide Datenbereiche gemeinsam erhalten. Eine [Wiederherstellung](SICHERUNGSINVENTAR.md) verwendet nur die aktuellen Freigaben und Nachtoptionen. Fehlen diese, musst du den Katalog erneut freigeben und einlesen. Bei einem Ausfall des Mediendienstes kann nach Widerruf eine verschlüsselte Restdatei verbleiben. Bereits angelegte Sicherungen unterliegen weiterhin ihrer eigenen Aufbewahrung.

### Einrichtung per Sprache

Ein verifiziertes Adminprofil auf Stufe 4 benötigt die persönlichen Rechte für Einstellungen und Partner, Geräte und Mediathek. Verwende einen privaten Spracheingang mit den passenden Projektfreigaben. Das lokale Modell kann bei erteilter KI-Freigabe die Absicht einordnen. Die Auswahl, die Rechte und das Speichern bleiben an geprüfte Dialogschritte gebunden.

- „Hey Jarvis, verbinde meinen Fernseher.“ Bei mehreren Geräten den Auswahlhinweis beachten. Gleichartige Geräte wählst du in der Oberfläche aus.
- Auf die Raumfrage „Im Wohnzimmer“ antworten und die von JARVIS genannte einmalige Wortfolge wiederholen. „Abbrechen“ verwirft den Vorgang. Jeder Schritt gilt 90 Sekunden für dieselbe verifizierte Person und denselben Eingang. Je nach Sprachmodus das Aktivierungswort vor jeder Antwort wiederholen.
- Bei Samsung die Anfrage am TV annehmen. Die Sprachkopplung verwendet WS. Für WSS den Assistenten mit geprüftem Fingerabdruck verwenden. Das neue Gerät erhält die Sprachfreigabe nur für dein Profil. Für „Test starten“ muss die gekoppelte Geräteidentität zusätzlich für das Profil freigegeben sein.
- „Verbinde mein NAS“ oder „Verbinde meinen Plex-Server“ führt zur Einrichtung im Browser. Zugangsdaten ausschließlich dort eingeben.

## NAS-Freigaben über SMB oder NFS

B1 verwendet die vorhandenen Linux-Mounts. Lege für die Medien einen eigenen Stamm an, zum Beispiel `/srv/jarvis-medien`. Jeder direkte Unterordner entspricht genau einer Quellenkennung. Das NAS-Konto oder der NFS-Export erhält ausschließlich Leserechte. Der Dienst bindet den Stamm mit Docker schreibgeschützt als `/nas` ein. Verwende dafür ein Verzeichnis, das ausschließlich die freigegebenen Medien enthält.

Für die beiden Beispielquellen könnte der Host so eingerichtet sein. Hostnamen, Freigaben, UID und GID anpassen. Die Mountpunkte vorher anlegen, die passenden Linux-Clients installieren und die SMB-Zugangsdaten in einer ausschließlich für root lesbaren Datei auf dem Host hinterlegen. Die Datei enthält die üblichen Zeilen `username=…` und `password=…`. Beispiel für zwei Einträge in `/etc/fstab`

```fstab
//nas.lan/Filme /srv/jarvis-medien/filme cifs ro,credentials=/etc/jarvis-nas.credentials,vers=3.1.1,uid=1000,gid=1000,file_mode=0440,dir_mode=0550,nosuid,nodev,noexec,_netdev 0 0
nas.lan:/export/Musik /srv/jarvis-medien/musik nfs4 ro,nosuid,nodev,noexec,_netdev 0 0
```

Vor dem Start die Mounts mit `findmnt -M /srv/jarvis-medien/filme` und entsprechend für `musik` überprüfen. Der Dienstbenutzer gemäß `B1_UID` und `B1_GID` benötigt Lese- und Verzeichniszugriff. Ein vorhandener leerer Mountpunkt allein bestätigt keine NAS-Verbindung. Nach einem erneuten Mount den Mediendienst neu starten.

In `.env` die Zeile `B1_NAS_ROOT=/srv/jarvis-medien` setzen. Ohne diese Einstellung gilt `.local/cinema/nas`. Eine weitere Freigabe unter `/srv/jarvis-medien/serien` mit `./b1 cinema-nas serien` registrieren. Die Registrierung legt den Quelleneintrag an. Mount und Zugangsdaten verbleiben auf dem Host.

Der lokale Katalog berücksichtigt unter anderem MKV, MP4, M2TS, WebM, MP3, FLAC, WAV, JPEG, PNG und WebP. `S01E02` im Dateinamen kennzeichnet eine Serienfolge. Neben `Film.mkv` können `Film.jpg` und `Film.nfo` liegen. Auch `poster.jpg`, `folder.jpg`, `cover.jpg` und `movie.nfo` werden berücksichtigt. Lokale NFO-Daten ergänzen etwa Titel, Jahr, Handlung, Genre, Besetzung und Bewertung. Versteckte Ordner und symbolische Links werden übersprungen.

## Eigenen oder geteilten Plex-Server verbinden

1. `./b1 cinema-plex fern` im lokalen Terminal von B1 ausführen. Das Projekt wählen und den einmaligen Anmeldelink ausschließlich im eigenen Browser öffnen. Dieser ausdrücklich aufgerufene Einrichtungsschritt kontaktiert Plex auch vor der Aktivierung des Dienstes.
2. Die Anmeldung bei Plex bestätigen. In der Liste die vertraute HTTPS-Verbindung zum gewünschten eigenen oder geteilten Server auswählen. Für einen entfernten Server die erreichbare Remote-Adresse wählen. Die Freigabe muss das verwendete Konto einschließen.
3. Optional den Eintrag in `config.json` mit `"sections": ["1","3"]` auf die gewünschten Plex-Bibliothekskennungen beschränken. Ohne Einschränkung werden alle unterstützten Bibliotheken dieses Zugangs erfasst. Für einen weiteren Server eine neue Quellenkennung verwenden.
4. In `.env` die eigene Zeile `B1_PLEX_REMOTE=true` setzen, prüfen und wie oben aktivieren. Bei einer erneuten Anmeldung mit anderer Serveradresse die bisherige Quelle zuerst aus der lokalen Konfiguration entfernen. Für den reinen Austausch eines Server-Tokens gibt es `./b1 cinema-token fern` mit verdeckter Eingabe.

Der Server-Token liegt in `.local/cinema/connections/fern.token`. Bei der Wiedergabe gehen Medienanforderungen und Fortschrittsmeldungen an den gewählten Plex-Server. Verschiedene JARVIS-Profile mit demselben Plex-Zugang teilen sich dessen serverseitigen Verlauf. Für getrennte Plex-Verläufe getrennte Konten und Quellen einrichten. Zugänge, Kopplungsdaten und Anmeldelinks privat halten.

Für die Übertragung eines Videos über B1 prüft der Plex-Server anhand des von B1 gemeldeten Profils, ob er das Original freigibt. Das gilt auch für **Video kopieren · AAC** und **Kompatibel**, weil B1 das Original lokal umwandelt. Eine von Plex angebotene Serverumwandlung reicht dafür nicht aus. Der Dienst liest die erste unterstützte einteilige Fassung. Bei verweigerter Wiedergabe Konto, Freigabe, Remote-Berechtigung, Bandbreite und die ausgewählte HTTPS-Verbindung prüfen. Die lokale Konvertierung reduziert die erforderliche Datenrate zwischen Plex und B1 nicht.

Bei einem Samsung-TV mit DLNA ist keine Plex-App auf dem Fernseher erforderlich. **Plex öffnen** startet nur eine bereits installierte App. Wähle für DLNA den TV und dann einen Titel in JARVIS. Meldet JARVIS eine fehlende Originalfreigabe, ist der Start noch vor der Übergabe an den TV angehalten. Probiere einen zweiten Titel derselben Quelle. Scheitert nur ein Titel, prüfe die angebotene Fassung und ihre Datenrate. Scheitern alle Videos, prüfe die Remote-Wiedergabe mit demselben Konto in einem Plex-Client. Die Meldung beweist keinen fehlenden Pass. Die Zahlen hinter **Gesamt** und **Original** geben die Plex-Entscheidung ohne Servertexte wieder. Fehlt eine eindeutige Antwort, startet keine Wiedergabe. Eine von Plex angebotene Serverumwandlung ist etwas anderes als **Kompatibel** auf B1, das weiterhin das Original benötigt.

## Samsung und weitere Smart-TVs

Das lokale Geräteverzeichnis erkennt angekündigte DLNA- und Cast-Geräte. Zusätzlich bietet es ein Samsung-TV mit eindeutiger UUID und einer passenden Meldung für RemoteControlReceiver oder MainTVAgent2 zur Einrichtung an. Ein gleichzeitig gemeldeter Medienrenderer hat Vorrang. Ein Hinweis beweist weder DLNA-Wiedergabe noch Steuerbarkeit. Die Suche übernimmt keine Adresse aus einer Dienstbeschreibung, koppelt nichts und vergibt keine Rechte. Unter **Fernseher & Audio** unterscheidet der Assistent eine fehlende Freigabe, deaktivierte oder unvollständige Suche und eine vollständige Suche ohne neue Empfänger. Nach Start mit dem aktualisierten Verzeichnis zeigt `./b1 cinema-discover` die aktuellen Hinweise. Mit `./b1 cinema-tv salon` eine Kennung aus der Liste oder die feste private IPv4-Adresse des Geräts übernehmen. Die Erkennung allein erlaubt keine Steuerung. Eine DHCP-Reservierung verhindert, dass die Adresse später einem anderen Gerät zugeteilt wird.

Der Mediendienst ermittelt beim ersten Test oder Stream die private IPv4-Adresse **von B1** für den gewählten Empfänger. Ein fest konfiguriertes `bind` hat Vorrang. Er öffnet TCP 8896 im Hostnetz nur an der jeweiligen Adresse. Der Port liefert HTTP-Medien an die jeweilige Empfänger-IP mit einer befristeten Sitzungsadresse. Nur im vertrauenswürdigen Heimnetz verwenden, in der Firewall auf die Empfänger beschränken und keine Portweiterleitung einrichten. Die Verwaltungsbefehle laufen lokal über einen Unix-Socket.

| Typ | Geeignet für | Einrichtung und Grenzen |
|---|---|---|
| `samsung` | Samsung mit lokaler Fernbedienung und DLNA-Renderer | Für WSS auf Port 8002 den unabhängig geprüften SHA-256-Zertifikatsfingerabdruck angeben. Bei leerem Feld verwendet JARVIS unverschlüsseltes WS auf 8001. **TV koppeln** drücken und die Meldung direkt am Gerät bestätigen. |
| `dlna` | Philips, Samsung, LG und andere Geräte mit UPnP AVTransport | **Fähigkeiten prüfen** ruft den Renderer ab. Bei fehlender SSDP-Antwort kann `description` auf die lokale HTTP-Beschreibung derselben Geräte-IP zeigen. Ein reiner DLNA-Browser reicht nicht aus. |
| `cast` | Google Cast, z. B. kompatible Android- und Google-TVs | Die Cast-UUID aus der Erkennung übernehmen oder eingeben. Der Empfänger muss die Stream-Adresse von B1 erreichen können. |
| `plex` | Bereits angemeldete Plex-App mit erreichbarem Companion-Dienst | Client-ID angeben, Standardport 32500. Nur für Plex-Titel. Die App benötigt eigene Zugriffsrechte auf denselben Server und übernimmt Ton, Qualität und Fortschritt. Nicht jede TV-App bietet diese Schnittstelle an. |

**Samsung im Wohnzimmer einrichten**

1. Den Samsung einschalten, lokale Steuerung und Medienwiedergabe am TV zulassen. Im Assistenten **Samsung TV** und den Raum **Wohnzimmer** wählen. Alternativ über `./b1 cinema-tv salon` konfigurieren, prüfen und neu starten.
2. In der Mediathek den TV auswählen. **TV koppeln** und anschließend **Fähigkeiten prüfen** testen die Fernbedienung und den DLNA-Empfänger separat. **Plex öffnen** startet die installierte App. Ein Titel aus der Mediathek wird beim Typ `samsung` per DLNA gestartet. Alternativ einen eigenen Companion- oder Cast-Eintrag anlegen, sofern vom Gerät unterstützt.
3. Lautstärke, Stummschaltung, HDMI und die Ein/Aus-Taste sind modellabhängig. `Ausschalten` sendet die Power-Taste. Die hinterlegte App-ID `3201512006963` lässt sich über `plexApp` anpassen. Für das Aufwecken per Wake-on-LAN die MAC-Adresse des Fernsehers am Eintrag ergänzen und Netzwerk-Standby am Gerät aktivieren. Mit `"autoWake": true` wird vor der Wiedergabe geweckt. `wakeSeconds` legt die Wartezeit bis maximal 15 Sekunden fest.

Beispiel für einen vollständigen lokalen Aufbau mit einer Freigabe und Samsung im vertrauenswürdigen LAN. IP- und MAC-Adressen sind Platzhalter. Für WSS am Ziel zusätzlich `sha256` mit den 64 Hexadezimalstellen des geprüften Fingerabdrucks eintragen. Bereits angelegte Plex-Einträge beim Bearbeiten erhalten.

```json
{
  "bind": "192.168.10.15",
  "sources": [
    {"id":"filme","type":"nas","name":"NAS · Filme","project":"Allgemein","voices":[]}
  ],
  "targets": [
    {"id":"salon","type":"samsung","ip":"192.168.10.77","room":"Wohnzimmer",
     "name":"Samsung","project":"Allgemein","mac":"02:00:00:00:00:77",
     "autoWake":false,"wakeSeconds":6,"voices":[]}
  ]
}
```

## Benutzung und Berechtigungen

- **Suchen und fortsetzen.** Nach Quelle, Art, Mindestbewertung und Titel filtern. Die Volltextsuche bezieht auch Jahr, Besetzung, Genre und Beschreibung ein, soweit die Quelle sie liefert. Pro Quelle werden bis zu 50.000 Titel für fünf Minuten zwischengespeichert. Für Plex kannst du zusätzlich den [dauerhaften lokalen Katalog](#lokalen-plex-katalog-freigeben) wählen. **Neu einlesen** startet [das Einlesen](#große-plex-bibliotheken-einlesen) der Auswahl erneut. **Weiterschauen** nutzt den lokalen Verlauf mit Speicherrecht und vorhandene Plex-Positionen. Für Empfehlungen kann das lokale Modell mit Planungsrecht die bereits freigegebenen Treffer anhand der letzten Genres sortieren.
- **Format wählen.** Erst **Original** für unverändertes Bild, Ton und Spulen probieren. **Video kopieren · AAC** verpackt das Videobild neu und wandelt die gewählte Tonspur in Stereo um. **Kompatibel** erzeugt auf B1 H.264/AAC mit maximal 1080p bzw. MP3 bei Musik. Bei Musik gibt es **Original** und **Kompatibel · MP3** mit 192 kbit/s. Bei einzelnen Fotos entfallen die Formatwahl und die Zeitsteuerung. Bei regulärer Wiedergabe ohne Adminzugang können andere Tabs derselben Anmeldung das Foto mit **Hier übernehmen** anzeigen oder mit **Stopp** schließen. Eine alternative Tonspur benötigt eine Umwandlung. Die Oberfläche zeigt das vor dem Start an. Bei geeignetem Bildformat kannst du **Video kopieren · AAC** wählen, um das Bild unverändert zu lassen. Beim Wechsel zur ersten Tonspur steht wieder **Original** zur Wahl. Beim Ziel Plex-App wählst du die Tonspur direkt dort. Zwei Umwandlungen können gleichzeitig laufen. HDR, Atmos, DTS, Untertitel und 4K hängen im Original vom Abspielgerät ab. Im umgewandelten Stream sind freies Spulen und Untertitel nicht verfügbar. Der Player zeigt die bisherige Abspielzeit einschließlich Fortsetzungsposition und die Gesamtdauer aus dem Katalog. Fehlt diese, bleibt die Dauer als unbekannt gekennzeichnet. Bei Umwandlung stehen eigene Tasten für Pause, Wiedergabe und Ton bereit. Im Original bleiben die Bedienelemente des Browsers erhalten.
- **Rechte.** Mit persönlichem Adminzugang sind Browser und gekoppelte Projektziele direkt verfügbar. Kinolicht bleibt an seine Automatikfreigaben gebunden. Ohne Adminzugang gilt für lokale Browserwiedergabe Mediathek ab 2. Die persönliche Gerätefreigabe erlaubt unabhängig von den Werkzeugstufen Zugriff auf die Bibliothek für das freigegebene Ziel. Externe Wiedergabe benötigt eine eigene Freigabe und mindestens Projektstufe 2, Fernbedienung und automatisches Aufwecken mindestens 3. Privatmodus, externe Modellanbindung und geteilte Terminals sperren den jeweiligen Weg. Bei einem privaten Vollterminal kann eine Bestätigung am Gerät nötig sein.
- **Sprache.** In **Stimmen** der berechtigten Person die Mediathek erlauben. Sprecherprofil und `speakers` benötigen mindestens 3. Für direkt angesprochene Geräte gilt die eigene Gerätefreigabe für dieses Stimmprofil. Für sonstige Mediatheksanfragen gilt zusätzlich `cinema` ab 3. Unter **Meine Verbindungen** für Quelle und Fernseher die jeweiligen Profile auswählen. Alternativ die Profilkennungen unter **Einrichtung und Sprachrechte** ablesen und in `voices` eintragen. `[]` sperrt Sprache, `["*"]` erlaubt alle entsprechend berechtigten Profile des Projekts. Nach Änderung neu starten. Geteilte Räume und unsichere Sprecherzuordnungen sind gesperrt.
- **Kinolicht.** Für Kinolicht braucht die Mediathek (`cinema`) auch bei persönlichem Abspielrecht mindestens Stufe 2 im Browser und Stufe 3 per Stimme. Automatisierung einschalten. `wled`, `nodes`, `home`, `rules` und die Leuchte benötigen mindestens Stufe 3, für Sprache gilt zusätzlich das persönliche WLED-Recht. Beim Browser den Raum eingeben. Ein automatischer Bibliotheksabgleich lässt den Hinweis auf fehlende Freigaben stehen. Für einen Start ohne Kinolicht das Häkchen entfernen und erneut **Abspielen** wählen. JARVIS dimmt eingeschaltete Leuchten beim bestätigten Start auf höchstens 6 Prozent und hebt die Helligkeit bei Pause auf bis zu 30 Prozent an. Beim Ende stellt es den vorherigen Wert wieder her, sofern sich der Zustand nicht zwischenzeitlich geändert hat und die Freigabe noch gilt. JARVIS prüft die Automatikfreigabe jeder Leuchte beim Lichtwechsel. Ohne diese Freigabe lässt JARVIS die jeweilige Leuchte unverändert.

Beispiele nach der Sprecherfreigabe

- „Spiele Interstellar auf dem TV im Wohnzimmer ab.“ Auch „Smart-TV“, „Fernseher“, „Fernsehgerät“, „Glotze“ und „Wohnzimmer-TV“ sind möglich.
- „Suche in Plex nach Interstellar.“ oder „Suche auf dem NAS nach Polarlicht.“
- „Zeig mir neue Filme.“ oder „Empfiehl mir einen Film.“
- „Spiele den zweiten Film im Wohnzimmer auf Deutsch und aktiviere den Kinomodus.“ Die ersten fünf Suchtreffer bleiben dafür 90 Sekunden lang auswählbar.
- „Pausiere den Film.“ · „Spule 30 Sekunden zurück.“ · „Setze die Wiedergabe fort.“ · „Stoppe den Film.“
- „Schalte den Samsung im Wohnzimmer ein.“ · „Öffne Plex im Wohnzimmer.“

### Freie Medienbefehle mit dem lokalen Sprachmodell

Unter **Stimmen** für das gewünschte Profil zusätzlich **Lokale KI für Zielvorschläge, Medienbefehle und bestätigte persönliche Auskünfte** erlauben. Die persönliche Mediathekfreigabe und die Freigaben der Quellen und Geräte bleiben erforderlich. Planung und Modellwahl müssen mindestens Stufe 3 erreichen. Unter **Arbeit → System → KI-Kontrollzentrum** die [lokale Modellwahl](MODELLMANAGEMENT.md) prüfen. Die Analyse muss für die strukturierte Auswahl qualifiziert und verfügbar sein.

| Gesprochener Wunsch | Erwartete Reaktion |
| --- | --- |
| „Ich würde im Wohnzimmer auf dem Smart-TV gern Polarlicht vom NAS anschauen.“ | Nach einem eindeutigen Titel auf den erlaubten NAS-Freigaben suchen und den Fernseher im Wohnzimmer ansprechen. |
| „Lass doch mal Interstellar aus Plex auf der Glotze im Wohnzimmer laufen.“ | Die Suche auf Plex beschränken und die Wiedergabe dort auf dem TV anfordern. |
| „Haben wir Interstellar in Plex?“ | Treffer vorlesen. Die Wiedergabe bleibt unverändert. |
| „Könntest du mir einen Film empfehlen?“ | Vorschläge aus der freigegebenen Mediathek vorlesen. |
| „Halte den Film im Wohnzimmer auf der Glotze bitte kurz an.“ | Die eigene Wiedergabe auf diesem Gerät pausieren. |
| „Spule bitte zwei Minuten vor.“ | In der eigenen Wiedergabe in Originalqualität vorspulen. |
| „Könntest du am TV im Wohnzimmer etwas leiser machen?“ | Den Fernsehton senken, sofern die Gerätesteuerung erlaubt ist und das Gerät die Funktion unterstützt. |

Der lokale Klassifikator erhält den aktuellen Sprachtext und eine begrenzte Liste möglicher Aktionen. Er darf genau eine Kategorie zurückgeben. JARVIS prüft den vollständigen gesprochenen Titel in den freigegebenen Katalogen. Bei freien Startwünschen muss der Titel mindestens drei Zeichen haben und eindeutig sein. Für kürzere Titel die direkte Form „Spiele Es ab“ oder eine Suche mit anschließender Trefferauswahl verwenden. Bei mehreren passenden Ausgaben die Quelle angeben. Bei unbekanntem oder mehrdeutigem TV bitte Raum oder Gerätenamen präzisieren. Ein ausdrücklich gewünschter TV wird nie durch den Browser oder ein Raumterminal ersetzt.

Die freien Wünsche funktionieren auch an einem privaten, fest zugeordneten Raumterminal. Bei unklarer Zuordnung, ungültiger Modellantwort oder fehlender Qualifikation startet keine Wiedergabe. Die direkten Beispiele oben funktionieren weiterhin ohne Modell. Die Sprachsteuerung schaltet weder Websuche noch einen externen Modellanbieter zur Auswertung hinzu.

## Abnahme und Abschalten

Pro Quelle einen bekannten Titel suchen, im Browser abspielen, pausieren und erneut öffnen. Dann am echten TV eine kurze MP4-Datei mit H.264/AAC testen und den vom Gerät gemeldeten Fortschritt prüfen. Bei Bild ohne Ton zuerst **Video kopieren · AAC** versuchen. Wenn sich die App öffnen lässt, aber der Film nicht startet, den verfügbaren Renderer und die Erreichbarkeit von B1 auf TCP 8896 prüfen. Bei mehreren Geräten im selben Raum einen eindeutigen Gerätenamen verwenden.

**Stopp** beendet die Sitzung und macht die Stream-Adresse ungültig. Bei ausbleibender Verbindung läuft die Freigabe für laufende Übertragungen nach etwa 15 Sekunden ab. Bereits gepufferte Daten oder eine unabhängig abspielende Plex-App können bei einem Verbindungsabbruch noch weiterlaufen. Gegebenenfalls direkt am TV stoppen.

`./b1 cinema-off` beendet den Mediendienst und deaktiviert den automatischen Start. Nach erneutem Start des bisherigen Profils ist auch die Anzeige aktualisiert. Quellen, Anmeldedaten und Kopplungen bleiben lokal erhalten. Für einen dauerhaften Entzug zusätzlich den Zugang beim Anbieter oder am TV widerrufen und den jeweiligen Eintrag sowie die zugehörige lokale Token- oder Kopplungsdatei entfernen.

Die gewählte Sortierung nach Titel, Bewertung oder Aufnahmezeit gilt auch
bei einer Suche und über Seitengrenzen hinweg. Die gezielte Sprachsuche
prüft weiterhin vollständige Titel, bevor sie eine Auswahl vorschlägt.

Beim erneuten Öffnen im selben Projekt bleibt die ausgewählte Quelle im
aktuellen Tab erhalten, solange sie freigegeben ist. Ein Projektwechsel
oder die Abmeldung setzt die Filter zurück.
