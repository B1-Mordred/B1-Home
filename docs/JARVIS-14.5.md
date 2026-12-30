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

Öffne **Mediathek → Gerät oder Quelle hinzufügen** oder wähle unter **Arbeit → Geräte** bei einem neuen Mediengerät **Einrichten**. Bestätige mit dem lokalen B1-Anmeldecode. Die Freigabe gilt fünf Minuten für die angemeldete Sitzung und das aktuelle Projekt. Bei wirksamer Projektstufe 4 kannst du auch bei niedrigen Werkzeugstufen Mediengeräte und lokale Quellen verwalten. Liegt die Werkzeugstufe der Mediathek unter 2 und fehlt eine persönliche Abspielfreigabe, öffnet der Menüpunkt direkt den Assistenten. Liegt die Projektstufe unter 4, brauchen Mediathek und Smart Home für die Einrichtung beide Stufe 3. Für die Auswahl aus dem Geräteverzeichnis ist dann auch für Geräte und Räume Stufe 3 nötig. Fehlt eine Stufe, zeigt JARVIS sie vor der Codeeingabe an.

Die Einrichtung erlaubt gezielt gestartete Kopplungen und Verbindungstests. Fernbedienung, Testbild und Testton benötigen eine eigene [Bedienfreigabe](WERKZEUGSTUFEN.md#bedienung-und-automatik). Nach dem Koppeln den Browser unter **Arbeit → Geräte** freigeben und die Verbindungsoptionen erneut öffnen. Die bestätigte Einrichtung auf Projektstufe 4 umfasst die Anmeldung bei Plex. Dafür muss Plex im Startprofil bereits freigegeben sein. Die Werkzeuggrenzen für Mediathek und Smart Home bleiben unverändert. Ausgeblendete Sprachprofile behalten ihre Freigaben auch bei einer Namensänderung. Zum vollständigen Widerruf am Eintrag die Option **Alle Sprachfreigaben dieses Eintrags entfernen** wählen, falls Profile ausgeblendet sind.

1. Wähle **Fernseher & Audio**. Schalte den Empfänger ein und warte gegebenenfalls die nächste [Suchrunde](JARVIS-12.0.md) ab. Die Auswahl zeigt die gemeldeten Modellinformationen, sofern verfügbar. Über **Manuell hinzufügen** kannst du eine feste private IPv4-Adresse verwenden.
2. Prüfe Verbindungstyp, Namen, Raum und Kurzbeschreibung. Der Assistent übernimmt vorhandene Angaben aus dem Geräteverzeichnis. Ohne verlässliche Modellangabe siehst du den Verbindungstyp. Für Wake-on-LAN kannst du die MAC-Adresse eintragen. Eine gespeicherte Adresse bleibt beim Bearbeiten verborgen. Lass das Feld leer, um sie zu behalten, oder wähle **Gespeicherte MAC-Adresse entfernen**. Bei Samsung für verschlüsseltes WSS den unabhängig geprüften Fingerabdruck eintragen. Ohne Fingerabdruck verwendet die Fernbedienung unverschlüsseltes WS im Heimnetz.
3. Wähle die erlaubten Sprecherprofile aus. Die Profile müssen die Mediathek bereits unter **Stimmen** nutzen dürfen. Ohne Auswahl bleibt der Eintrag für die Oberflächenbedienung verfügbar. Für die spätere Sprachwiedergabe müssen **Quelle und Ziel** das Profil zulassen.
4. Bestätige die Kopplungsanfrage von **JARVIS B1** direkt am Samsung. Wähle **Fähigkeiten prüfen** für einen Verbindungstest. Mit den nötigen Bedienrechten prüfst du danach die Wiedergabe mit einem sechssekündigen Testbild oder einem kurzen leisen Testton. Stelle die Lautstärke vor dem Test niedrig ein. Für Plex Companion wähle stattdessen einen freigegebenen Titel in der Plex-App.
5. Über **Meine Verbindungen** kannst du Freigaben ändern, die Verbindung prüfen oder über den Assistenten erstellte Einträge entfernen. Beende vorher die Wiedergabe. Die Mediendateien bleiben erhalten. Die Zugangserlaubnis am Fernseher oder bei Plex kannst du zusätzlich dort widerrufen.

**NAS-Freigabe** listet freie, direkt unter dem Medienverzeichnis eingebundene Ordner mit gültiger Kennung. **Plex-Bibliothek** öffnet bei aktiviertem Plex-Onlinezugriff den Anmeldelink. Nach der Freigabe in Plex zurückkehren, Verbindung prüfen und den gewünschten Server auswählen. Die folgenden Kommandozeilenwege bleiben als Alternative erhalten.

Der Mediendienst speichert Ergänzungen in `.local/cinema/pairs/media.json` und Plex-Zugangsschlüssel separat im selben privaten Verzeichnis. Diese Daten gehören weder ins Repository noch in Diagnoseberichte. Die Installation in `connections/config.json` bleibt erhalten. Bei solchen Einträgen lassen sich im Assistenten nur Sprachrechte überschreiben. Veränderte Verbindungsdaten in der Installationsdatei erfordern eine erneute Rechteprüfung.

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

Plex muss bei der Übertragung eines Videos über B1 die Originalwiedergabe erlauben. Der Dienst liest die erste unterstützte einteilige Fassung. Bei verweigerter Wiedergabe Konto, Freigabe, Remote-Berechtigung, Bandbreite und die ausgewählte HTTPS-Verbindung prüfen. Die lokale Konvertierung reduziert die erforderliche Datenrate zwischen Plex und B1 nicht.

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

- **Suchen und fortsetzen.** Nach Quelle, Art, Mindestbewertung und Titel filtern. Die Volltextsuche bezieht auch Jahr, Besetzung, Genre und Beschreibung ein, soweit die Quelle sie liefert. Jede Quelle wird für fünf Minuten zwischengespeichert, bis zu 50.000 Titel. **Neu einlesen** aktualisiert die Auswahl sofort. **Weiterschauen** nutzt den lokalen Verlauf mit Speicherrecht und vorhandene Plex-Positionen. Für Empfehlungen kann das lokale Modell mit Planungsrecht die bereits freigegebenen Treffer anhand der letzten Genres sortieren.
- **Format wählen.** Erst **Original** für unverändertes Bild, Ton und Spulen probieren. **Video kopieren · AAC** verpackt das Videobild neu und wandelt die gewählte Tonspur in Stereo um. **Kompatibel** erzeugt auf B1 H.264/AAC mit maximal 1080p bzw. MP3 bei Musik. Bei Musik gibt es **Original** und **Kompatibel · MP3** mit 192 kbit/s. Bei einzelnen Fotos entfallen die Formatwahl und die Zeitsteuerung. Andere Tabs derselben Anmeldung können das Foto mit **Hier übernehmen** anzeigen oder mit **Stopp** schließen. Eine alternative Tonspur benötigt eine Umwandlung. Die Oberfläche zeigt das vor dem Start an. Bei geeignetem Bildformat kannst du **Video kopieren · AAC** wählen, um das Bild unverändert zu lassen. Beim Wechsel zur ersten Tonspur steht wieder **Original** zur Wahl. Beim Ziel Plex-App wählst du die Tonspur direkt dort. Zwei Umwandlungen können gleichzeitig laufen. HDR, Atmos, DTS, Untertitel und 4K hängen im Original vom Abspielgerät ab. Im umgewandelten Stream sind freies Spulen und Untertitel nicht verfügbar. Der Player zeigt die bisherige Abspielzeit einschließlich Fortsetzungsposition und die Gesamtdauer aus dem Katalog. Fehlt diese, bleibt die Dauer als unbekannt gekennzeichnet. Bei Umwandlung stehen eigene Tasten für Pause, Wiedergabe und Ton bereit. Im Original bleiben die Bedienelemente des Browsers erhalten.
- **Rechte.** Für lokale Browserwiedergabe gilt Mediathek ab 2. Die persönliche Gerätefreigabe erlaubt unabhängig von den Werkzeugstufen Zugriff auf die Bibliothek für das freigegebene Ziel. Externe Wiedergabe benötigt eine eigene Freigabe und mindestens Projektstufe 2, Fernbedienung und automatisches Aufwecken mindestens 3. Privatmodus, externe Modellanbindung und geteilte Terminals sperren den jeweiligen Weg. Bei einem privaten Vollterminal kann eine Bestätigung am Gerät nötig sein.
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
