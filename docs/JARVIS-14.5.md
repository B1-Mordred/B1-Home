# JARVIS 14.5 · Mediathek für Plex, NAS und Smart-TVs

Die Mediathek ist optional. Sie durchsucht mehrere Quellen im selben Projekt und spielt Filme, Serienfolgen, Musik und Fotos im Browser, auf privaten Vollterminals oder auf freigegebenen Fernsehern ab. Ein NAS reicht für den vollständig lokalen Betrieb. Für Plex werden nur die Bibliotheken eines von dir autorisierten Kontos verwendet.

## Zwischen Browser-Tabs wechseln

**Dieser Browser** spielt nur im startenden Tab. Weitere Tabs derselben Anmeldung können den Stand in der Mediathek sehen und stoppen. **Hier übernehmen** wechselt bei Originalqualität den Player und erhält die zuletzt gemeldete Position und Pause. Das funktioniert auch kurz nach dem Schließen des ersten Tabs. Nach dem Ablauf der Sitzung oder bei umgewandelten Streams den Titel neu öffnen. Eine separate Anmeldung startet keinen Player im Hintergrund.

Ab Gedächtnisstufe 2 aktualisiert **Weiterschauen** nach dem Stoppen den gespeicherten Stand im Projekt. Bei bekannter Dauer wird ab 96 % die Fortsetzungsposition gelöscht. Eine gespeicherte Null hat Vorrang vor älteren Angaben der Quelle. Bei einer verkleinerten Trefferliste führt das Blättern zur letzten verfügbaren Seite.

Das Löschen des Projektgedächtnisses beendet die Wiedergaben im Projekt. Ein noch ausstehender Start wird verworfen. Auch verspätete Positionsmeldungen können den gelöschten Verlauf nicht erneut anlegen.

## Einrichtung auf B1

Die folgenden Schritte sind für eine **Betriebsinstallation** mit dem Stand dieses Feature-Branches vorgesehen. Im Entwicklungsklon bleiben alle Dienste aus. Voraussetzung sind Linux, Docker Compose, ein eingerichteter JARVIS-Arbeitsplatz und die üblichen lokalen Einstellungen für Speicher und Arbeitsplatz. Der Build benötigt Zugriff auf die Paketquellen oder vorab bereitgestellte Images.

1. Im Verzeichnis der Betriebsinstallation `./b1 cinema-install` ausführen. Der Befehl baut Weboberfläche, Terminal-Gateway und Mediendienst. Beim ersten Mal legt er `.local/cinema/connections/config.json` nach [dem Beispiel](../config/cinema.example.json) an. Bereits vorhandene Einstellungen bleiben erhalten.
2. Die gewünschten Quellen wie unten beschrieben einrichten. Die zwei leeren Beispielordner `filme` und `musik` können aus `sources` entfernt werden. Bei einem eigenen NAS-Stamm müssen alle dort eingetragenen Verzeichnisse vorhanden sein.
3. Für Browserwiedergabe ist kein TV erforderlich. Für einen Fernseher ergänzend `./b1 cinema-tv salon` ausführen.
4. `./b1 cinema-check` prüft die Konfiguration, Verzeichnisse und bei aktiviertem Plex die lokalen Token-Dateien. Die Prüfung startet keine Wiedergabe und bestätigt keine Erreichbarkeit. `./b1 cinema-on` wiederholt die Prüfung und aktiviert das Modul für den nächsten Start.
5. Das bisherige Startprofil erneut ausführen. `./b1 offline` und `./b1 offline-terminals` laden ausschließlich NAS-Quellen. `./b1 start` oder ein passendes `./b1 web`-Profil laden zusätzlich Plex, wenn in `.env` ausdrücklich `B1_PLEX_REMOTE=true` steht. Die allgemeine Websuche kann bei `./b1 start` mit `B1_WEB_ENABLED=false` ausgeschaltet bleiben.
6. In JARVIS **Mediathek** über das Logo-Menü oder den Gerätebereich aufrufen. Zuerst **Dieser Browser** testen, dann den Fernseher auswählen. Nach Änderungen an Quellen, Geräten oder Token erneut prüfen und das Startprofil neu ausführen.

Alle Kennungen beginnen mit einem Kleinbuchstaben und enthalten maximal 31 Kleinbuchstaben, Ziffern, Bindestriche oder Unterstriche. `browser` ist reserviert. Pro Konfiguration sind bis zu 32 Quellen und 32 TV-Ziele möglich. Projektname und Gerätebezeichnung müssen zur eigenen Installation passen.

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

Plex muss bei der Übertragung eines Videos über B1 die Originalwiedergabe erlauben. Der Dienst liest die erste unterstützte einteilige Fassung. Bei verweigerter Wiedergabe Konto, Freigabe, Remote-Berechtigung, Bandbreite und die ausgewählte HTTPS-Verbindung prüfen. Die lokale Konvertierung reduziert die erforderliche Datenrate zwischen Plex und B1 nicht.

## Samsung und weitere Smart-TVs

Das lokale Geräteverzeichnis kann angekündigte DLNA- und Cast-Geräte erkennen. Nach Start mit dem aktualisierten Verzeichnis zeigt `./b1 cinema-discover` die aktuellen Hinweise. Mit `./b1 cinema-tv salon` eine Kennung aus der Liste oder die feste private IPv4-Adresse des Geräts übernehmen. Die Erkennung allein erlaubt keine Steuerung. Eine DHCP-Reservierung verhindert, dass die Adresse später einem anderen Gerät zugeteilt wird.

Für Streams die vom Fernseher erreichbare private IPv4-Adresse **von B1** als `bind` angeben. Der Mediendienst läuft im Hostnetz und öffnet nur bei konfiguriertem `bind` den LAN-Port TCP 8896. Der Port liefert HTTP-Medien an die jeweilige Empfänger-IP mit einer befristeten Sitzungsadresse. Nur im vertrauenswürdigen Heimnetz verwenden, in der Firewall auf die Empfänger beschränken und keine Portweiterleitung einrichten. Die Verwaltungsbefehle laufen lokal über einen Unix-Socket.

| Typ | Geeignet für | Einrichtung und Grenzen |
|---|---|---|
| `samsung` | Samsung mit lokaler Fernbedienung und DLNA-Renderer | Für WSS auf Port 8002 den unabhängig geprüften SHA-256-Zertifikatsfingerabdruck angeben. Bei leerem Feld verwendet JARVIS unverschlüsseltes WS auf 8001. **TV koppeln** drücken und die Meldung direkt am Gerät bestätigen. |
| `dlna` | Philips, Samsung, LG und andere Geräte mit UPnP AVTransport | **Fähigkeiten prüfen** ruft den Renderer ab. Bei fehlender SSDP-Antwort kann `description` auf die lokale HTTP-Beschreibung derselben Geräte-IP zeigen. Ein reiner DLNA-Browser reicht nicht aus. |
| `cast` | Google Cast, z. B. kompatible Android- und Google-TVs | Die Cast-UUID aus der Erkennung übernehmen oder eingeben. Der Empfänger muss die Stream-Adresse von B1 erreichen können. |
| `plex` | Bereits angemeldete Plex-App mit erreichbarem Companion-Dienst | Client-ID angeben, Standardport 32500. Nur für Plex-Titel. Die App benötigt eigene Zugriffsrechte auf denselben Server und übernimmt Ton, Qualität und Fortschritt. Nicht jede TV-App bietet diese Schnittstelle an. |

**Samsung im Wohnzimmer einrichten**

1. Den Samsung einschalten, lokale Steuerung und Medienwiedergabe am TV zulassen. Über `./b1 cinema-tv salon` den Typ `samsung` und den Raum `Wohnzimmer` wählen. Konfiguration prüfen und neu starten.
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

- **Suchen und fortsetzen.** Nach Quelle, Art, Mindestbewertung und Titel filtern. Die Volltextsuche bezieht auch Jahr, Besetzung, Genre und Beschreibung ein, soweit die Quelle sie liefert. Jede Quelle wird für fünf Minuten zwischengespeichert, bis zu 50.000 Titel. **Neu einlesen** aktualisiert die Auswahl sofort. **Weiterschauen** nutzt den lokalen Verlauf mit Speicherrecht und vorhandene Plex-Positionen. Für Empfehlungen kann das lokale Modell mit Planungsrecht die bereits freigegebenen Treffer anhand der letzten Genres sortieren.
- **Format wählen.** Erst **Original** für unverändertes Bild, Ton und Spulen probieren. **Video kopieren · AAC** verpackt das Videobild neu und wandelt die gewählte Tonspur in Stereo um. **Kompatibel** erzeugt auf B1 H.264/AAC mit maximal 1080p bzw. MP3 bei Musik. Bei Musik gibt es **Original** und **Kompatibel · MP3** mit 192 kbit/s. Bei Fotos entfällt die Formatwahl. Eine alternative Tonspur benötigt eine Umwandlung. Die Oberfläche zeigt das vor dem Start an. Bei geeignetem Bildformat kannst du **Video kopieren · AAC** wählen, um das Bild unverändert zu lassen. Beim Wechsel zur ersten Tonspur steht wieder **Original** zur Wahl. Beim Ziel Plex-App wählst du die Tonspur direkt dort. Zwei Umwandlungen können gleichzeitig laufen. HDR, Atmos, DTS, Untertitel und 4K hängen im Original vom Abspielgerät ab. Im umgewandelten Stream sind freies Spulen und Untertitel nicht verfügbar. Der Player zeigt die bisherige Abspielzeit einschließlich Fortsetzungsposition und die Gesamtdauer aus dem Katalog. Fehlt diese, bleibt die Dauer als unbekannt gekennzeichnet. Bei Umwandlung stehen eigene Tasten für Pause, Wiedergabe und Ton bereit. Im Original bleiben die Bedienelemente des Browsers erhalten.
- **Rechte.** Das Werkzeug `cinema` benötigt im Projekt mindestens Stufe 2. Die Browserfreigabe gilt für die Projektsitzung. Externe Geräte benötigen zusätzlich `home` ab Stufe 2. Fernbedienung, Kopplung und automatisches Aufwecken benötigen `cinema` und `home` ab Stufe 3. Im Privatmodus und bei aktiver externer Modellanbindung ist die Mediathek gesperrt. Online verbundene, fest gekoppelte private [Vollterminals](TERMINALS.md) im selben Projekt können ebenfalls wiedergeben. Je nach Browser muss der erste Start vor Ort bestätigt werden.
- **Sprache.** In **Stimmen** der berechtigten Person die Mediathek erlauben. Sprecherprofil, `speakers` und `cinema` benötigen mindestens Stufe 3. Unter **Mediathek → Einrichtung und Sprachrechte** die jeweilige Profilkennung ablesen und in `voices` der gewünschten Quelle und des Fernsehers eintragen. `[]` sperrt Sprache, `["*"]` erlaubt alle entsprechend berechtigten Profile des Projekts. Nach Änderung neu starten. Geteilte Räume und unsichere Sprecherzuordnungen sind gesperrt.
- **Kinolicht.** Zugeordnete WLED-Leuchten und Automatik freigeben. `wled`, `nodes`, `home`, `rules` und die Leuchte benötigen Stufe 3, für Sprache auch das persönliche WLED-Recht. Beim Browser den Raum eingeben. JARVIS dimmt eingeschaltete Leuchten beim bestätigten Start auf höchstens 6 Prozent und hebt die Helligkeit bei Pause auf bis zu 30 Prozent an. Beim Ende stellt es den vorherigen Wert wieder her, sofern sich der Zustand nicht zwischenzeitlich geändert hat und die Freigabe noch gilt.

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
