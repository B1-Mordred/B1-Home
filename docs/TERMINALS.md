# JARVIS als Vollbildterminal

## Geräte am privaten Terminal bedienen

Im betreffenden Projekt am B1 für jedes Gerät den [Zugang Terminal](WERKZEUGSTUFEN.md#bedienung-und-automatik) freigeben. Ein fest gekoppeltes privates Voll- oder Kompaktterminal bietet **Geräte bedienen → Freigegebene Geräte anzeigen**. Geteilte Anzeigen sind ausgeschlossen. Halte genau eine lokale Browseranmeldung im Projekt aktiv. Die Schaltflächen benennen Gerät und Aktion. Bei gleichnamigen Geräten zusätzlich Raum und Kennung prüfen.

Sauger, ESP-Ausgänge und Home Assistant erfordern die Bestätigung am B1. Dort **Projekte → Geräte** innerhalb einer Minute neu öffnen und die Bedienanfrage mit dem Anmeldecode bestätigen oder ablehnen. Der Code bleibt am B1. Ein Ersatzterminal braucht eine neue Freigabe. Die Wahl des Terminals als Abspielziel und die Stimmrechte sind davon getrennt.

Auf B1 laufen die Modelle, Sprecherprüfung, Freigaben und Datenhaltung im bestehenden Docker-System. Geräte im LAN verbinden sich über HTTPS mit dem Terminaldienst. Sie brauchen keinen Zugriff auf die Verwaltung und keinen Cloud-Dienst. Für die Ersteinrichtung müssen die jeweiligen Bauwerkzeuge, Pakete, Images und Modelle lokal vorhanden sein oder einmalig beschafft werden.

| Gerät | Empfohlener Start | Oberfläche |
| --- | --- | --- |
| Windows | [PowerShell](../terminals/desktop/windows.ps1), Python 3 und Qt WebEngine | Vollbild nach Benutzeranmeldung |
| Debian mit Desktop | [XDG-Autostart](../terminals/desktop/debian.sh), Python 3 und Qt WebEngine | Vollbild nach Benutzeranmeldung |
| Android ab 9 | [Lokale APK](../terminals/android/) mit aktuellem System-WebView | Vollbild, optional als Startbildschirm |
| ESP32-S3 mit Display | [LVGL-Firmware](../terminals/esp32/) für die unten beschriebene Hardware | Ring, Sprache, kurze Texte und Messwerte |

## JARVIS automatisch finden

Neu ausgestellte Terminal-CAs weisen die Berechtigung zum Signieren des Serverzertifikats ausdrücklich aus. Damit können auch Clients mit strikter X.509-Prüfung die Kette bestätigen. Ein Update behält vorhandene Zertifikate bei. Falls ein Client die bisherige CA wegen fehlender Schlüsselnutzung ablehnt, die Identität vor einer geplanten Neuausstellung geschützt sichern. Eine neue CA ändert den Terminalnamen. Die öffentliche CA dann erneut prüfen, die Geräte neu koppeln und Pakete mit eingebetteter CA neu erstellen. Die Zertifikatsprüfung eingeschaltet lassen.

1. B1 nach dem [Update](#b1-vorbereiten) im bisherigen Profil starten. Der Start zeigt den Namen `jarvis-<16 Hexzeichen>.local`, die aktuelle Adresse und den Pfad zur öffentlichen CA. Der Name hängt von der lokalen CA ab und bleibt bei DHCP-Wechseln gleich.
2. Das zum eigenen B1 gehörende Paket über einen vertrauenswürdigen Weg beziehen. Die Desktop-ZIPs mit dem Hinweis **inkl. Terminal-CA**, die lokale APK und die Firmware enthalten bereits die passende öffentliche CA. Nur der eigenständige Browser benötigt eine eigene Einrichtung.
3. Das Terminal starten. Die gebundenen Desktop-Pakete lösen den mitgelieferten B1-Namen über das Betriebssystem auf und prüfen die HTTPS-Identität vor dem Öffnen. Bei allgemeinen Browserstartern mit mehreren Treffern den Namen mit B1 vergleichen und auswählen. Android und ESP32-S3 suchen gezielt nach der eingebauten Identität. Der Browser verwendet unter **Terminal herunterladen → Im Browser öffnen** den stabilen Namen. Die Web-App bei Bedarf aus dieser Adresse installieren.
4. Bei der ersten Verbindung [mit Anmeldecode einbinden oder am B1 freigeben](#einmal-koppeln). Eine Dienstanzeige allein erteilt keine Berechtigung. Ein Festgerät behält seine Kopplung bei gleicher Browseradresse und unverändertem Profil. Beim Umstieg von der IP auf den Namen entsteht eine eigene Browseradresse, die einmal neu gekoppelt werden muss.

Der Dienst kündigt `_b1-jarvis._tcp.local.` per mDNS auf UDP 5353 an. Er verwendet nur den gewählten privaten LAN-Anschluss und TCP 8843. Der Vermittler hat keinen Zugriff auf Zertifikatsschlüssel oder den Arbeitsplatz. Das HTTPS-Gateway besitzt nur einen Unix-Socket zum Vermittler und einen separaten, auf Terminalaktionen begrenzten Zugang. Es prüft Host und Origin gemeinsam. Die Verwaltung bleibt lokal auf B1.

Bei langsamen Downloads darf der Client länger als 110 Sekunden schweigen. Die Weiterleitung beendet die Verbindung nach 110 Sekunden ohne Daten in beiden Richtungen. Für einen blockierten Schreibvorgang gelten weiterhin 15 Sekunden. Bis zu 48 Verbindungen können gleichzeitig offen sein.

**Falls die Suche leer bleibt** auf B1 mit `./b1 status` die Container `gateway` und `lan` prüfen. Im selben lokalen Netz arbeiten und die Multicast-Einstellungen am WLAN-Zugangspunkt prüfen. Bei mehreren Netzwerkkarten `B1_TERMINAL_INTERFACE` in `.env` auf die gewünschte LAN-Karte setzen. Eine fest gesetzte `B1_IOT_ADDRESS` bindet den Dienst andernfalls genau an diese IP. Für DHCP die Adresse leer lassen oder die Karte ausdrücklich wählen. Das Gateway folgt einer Änderung der IPv4 auf dieser Karte. Bei einem Wechsel auf eine andere Netzwerkkarte das Profil erneut starten.

**Manueller Zugang.** Die allgemeinen Browserstarter erlauben die Namens- und IP-Eingabe. Gebundene Pakete bleiben bei der geprüften Identität. Bei Android hilft [Adresse wählen](#android-einrichten). Die ESP32-Firmware kann die beim Bau hinterlegte Adresse mit dem festen TLS-Namen nutzen. Der direkte IP-Zugang im Browser ist nur gültig, solange die Adresse im Zertifikat stimmt. Nach einem IP-Wechsel den stabilen Namen verwenden. Für getrennte Netze ohne mDNS eine geeignete lokale Namensauflösung einrichten. Zertifikatswarnungen immer prüfen.

## Download vor der Anmeldung

Auf der ersten Anmeldeseite und auf der Kopplungsseite unter dem angezeigten HTTPS-Namen **Terminal herunterladen** aufklappen. Die Liste zeigt die zum Browser passende Plattform zuerst. Die Auswahl ist frei. Es werden nur lokale Dateien ausgeliefert. Zum Herunterladen ist kein Anmeldecode nötig. Für die spätere Nutzung muss das Gerät am B1 gekoppelt werden.

| Download | Verwendung |
| --- | --- |
| `JARVIS-Windows.zip` | Paket prüfen, entpacken und `Installieren.cmd` ausführen. |
| `JARVIS-Debian.zip` | Paket prüfen, entpacken und im entpackten Ordner `sh installieren.sh` ausführen. |
| `JARVIS.apk` | Auf diesem B1 für Android gebaut und signiert. Auf das Gerät laden und lokal installieren. |
| `JARVIS-Android.zip` | Enthält nur dieselbe signierte `JARVIS.apk`. In der Dateien-App zuerst entpacken. |
| `JARVIS-ESP32-S3.zip` | Auf diesem B1 gebaut. Enthält Bootloader, Partitionstabelle, signierte Anwendung, Prüfschlüssel, USB-Werkzeug und Anleitung für das Referenzboard. |
| `JARVIS-Android-Quellcode.zip` und `JARVIS-ESP32-S3-Quellcode.zip` | Quellcode für einen eigenen Build. Enthält die jeweilige Bauanleitung. |

**Vertrauen beim ersten Download.** Das ZIP über eine bereits geprüfte Verbindung oder direkt von B1 beziehen. Bei einer Übertragung über einen ungeprüften Weg vor dem Ausführen den SHA-256-Wert des **gesamten ZIPs** mit **SHA-256 prüfen** an der lokalen B1-Konsole vergleichen. Unter Debian hilft `sha256sum JARVIS-Debian.zip`, unter Windows `Get-FileHash .\JARVIS-Windows.zip`. Die Anzeige im selben ungeprüften Downloadfenster bietet keine unabhängige Bestätigung. Zertifikatswarnungen im Browser ernst nehmen.

Bei aktivem Terminaldienst enthalten beide Desktop-Pakete die öffentliche `terminals/desktop/ca.crt`. Das Gateway schreibt ausschließlich die geprüfte CA nach `.local/terminal-public/ca.crt`. Die Webanwendung liest diese Kopie schreibgeschützt und prüft sie gegen die beim Profilstart ermittelte SHA-256-Summe. Fehlt die passende Datei, sperrt die Seite die gebundenen Desktop-Downloads. In diesem Fall Web- und Gateway-Image mit `./b1 terminals-install` aktualisieren und das bisherige Profil neu starten. Ohne Terminaldienst bleiben allgemeine Pakete für Chrome bzw. Chromium verfügbar.

Auf Port 8843 lässt sich die Web-App bei unterstützten Browsern über **Web-App auf diesem Gerät installieren** einrichten. Das funktioniert auch ohne fertige APK.

### Fertige APK und Firmware bereitstellen

Auf B1 zunächst die Terminaldienste starten, damit die öffentliche CA existiert. Für die gewünschte Plattform einmalig die unten beschriebenen lokalen Werkzeuge und einen eigenen Signaturschlüssel vorbereiten. Im Betriebsklon ausführen, nur für die gewünschten Geräte.

```sh
python3 terminals/release.py android "$HOME/jarvis-keys/android.p12"
python3 terminals/release.py esp32 "$HOME/jarvis-keys/esp.key"
```

Der jeweilige Befehl baut, signiert und prüft das Paket. Danach liegt es im geschützten Ordner `.local/terminal-downloads/`. Die Webdienste haben darauf nur Lesezugriff. Den Downloadbereich schließen und erneut öffnen. Die fertigen Pakete erscheinen automatisch. Es gibt keinen Build-Auftrag aus dem Browser. Zum Rückzug die entsprechende Datei aus dem Downloadordner entfernen.

Beide Dienste berücksichtigen die CA und den Quellstand der Anwendung. Ein DHCP-Wechsel allein erfordert keinen neuen Build. Nach Änderungen die Docker-Images aktualisieren, mit dem passenden Terminalprofil neu starten und das betroffene Paket erneut bauen. Ein anderer Netzteilnehmer darf Pakete herunterladen, aber keine eigene Datei bereitstellen. Private Schlüssel, WLAN-Passwörter und Kopplungsdaten gehören nie in den Downloadordner.

Unter **SHA-256 prüfen** steht der Wert für jede angebotene Datei. Zur Kontrolle direkt am B1 mit der Ausgabe des Baubefehls vergleichen. Auf Windows zeigt `Get-FileHash .\JARVIS-Windows.zip` die lokale Prüfsumme an, auf Debian `sha256sum JARVIS-Debian.zip`. Den öffentlichen ESP-Prüfschlüssel unabhängig vom ZIP mit dem auf B1 erzeugten Schlüssel vergleichen.

## B1 vorbereiten

1. Im Betriebsklon aktive Geräteaufträge abschließen, lokale Änderungen sichern und bei mehreren LAN-Anschlüssen die Zielkarte wählen. Die folgenden Beispiele verwenden `192.168.65.2`. Den Zugriff auf TCP 8843 auf die vorgesehenen LAN-Geräte begrenzen. Die Verwaltung bleibt auf [B1](http://127.0.0.1:8787).
2. Basisinstallation mit Gedächtnis und Arbeitsplatz sowie bei Bedarf [lokale Sprache](JARVIS-4.1.md) vorbereiten. Im Betriebsklon auf `main` aktualisieren. Der Profilstart beendet bisherige Websitzungen.
3. Für die Grundausstattung die folgenden Befehle verwenden. Für Sensoren und Kameras stattdessen das entsprechende [kombinierte Startprofil](JARVIS-7.5.md#update-auf-b1) wählen. Auch `./b1 offline`, `./b1 web` und der lokale `./b1 start` starten das Terminal standardmäßig. Nur das bisher genutzte Profil wählen, um Websuche, Geräte oder Kameras beizubehalten.

```sh
./b1 backup
git pull --ff-only
./b1 terminals-install
./b1 offline
./b1 status
```

Zum Abschalten `./b1 terminals-off` verwenden. Der Stopp bleibt beim nächsten normalen Start erhalten. Mit `./b1 offline-terminals` oder dem entsprechenden kombinierten Profil wieder aktivieren. `B1_TERMINALS_ENABLED=false` in `.env` deaktiviert den automatischen Start. Ist das Image nicht vorhanden oder das LAN mehrdeutig, bleibt das lokale System verfügbar.

Nach dem ersten Start das **öffentliche** Zertifikat `.local/terminal-tls/ca.crt` auf B1 prüfen. Bei einer bestehenden IP-Installation bleiben die alten Schlüssel erhalten. Für den neuen DNS-Namen zeigt B1 dann `.local/terminal-tls/discovery/ca.crt` an. Bei manuellen Builds unten ebenfalls diesen Pfad verwenden. Die Freigabe von Terminal-Downloads erfolgt erst nach dem Start des aktualisierten Images. Für die eigenständige Web-App die CA separat im verwendeten Browser einrichten. Die Desktop-Installation verwaltet sie selbst. Für APK und ESP32 beim lokalen Bau einbinden. Für den eigenständigen Browser den X.509-Fingerabdruck am B1 und am Ziel vergleichen, beispielsweise mit `openssl x509 -in ca.crt -noout -fingerprint -sha256`. Bei einer Warnung Adresse, Uhrzeit und Zertifikat prüfen. Schlüssel bleiben auf B1. Für ein abgeschottetes Netz beschreibt [JARVIS 7](JARVIS-7.md#update-auf-b1) die Übertragung fertiger Images.

## Einmal koppeln

### Direkt mit dem B1-Anmeldecode

Am eigenen Terminal den geprüften lokalen HTTPS-Namen `jarvis-….local` auf Port 8843 öffnen. Nur bei vertrauenswürdigem, zur Installation gehörendem Zertifikat fortfahren. Niemals eine Zertifikatswarnung übergehen. Im Projekt muss genau eine gültige B1-Browsersitzung aktiv sein. Bei wirksamer Projektstufe 4 genügt für die Registrierung der lokale B1-Anmeldecode. Das Terminal erhält weder die Anmeldung noch eine Werkzeugfreigabe.

Unter **Mit Anmeldecode einbinden** den exakten Projektnamen, eine neue Terminal-ID wie `werkbank` und einen Raum eintragen. Den lokalen Anmeldecode eingeben und **Als Festgerät einbinden** wählen. Eine zweite Bestätigung am Server entfällt. Das Terminal erhält eine widerrufbare Registrierung im Projekt mit zehn Minuten Übergabezeit. Der Code wird weder als Kopplungsschlüssel gespeichert noch durch eine Benutzeranmeldung am Terminal ersetzt. Sprache, Kamera, Arbeitsinhalte, persönliche Bedienung und Automatik brauchen weiterhin eigene Freigaben.

Die Eingabe steht nur am festen HTTPS-Namen zur Verfügung. Am IP-Zugang und auf dem ESP32 die bisherigen Wege verwenden. Fehlversuche zählen auch für die lokale Anmeldesperre. Bei einer Sperre mindestens eine Minute warten. Bei einem Verbindungsabbruch zuerst im Projekt nachsehen, ob das Terminal bereits eingetragen ist.

### Anfrage oder Einmalcode

1. Am Terminal **Ohne Code verbinden** wählen oder auf dem ESP32 tippen. Am B1 im richtigen Projekt **Arbeitsplatz → Terminals und Übergabe** öffnen. Unter **Anfrage des Zielgeräts** die angezeigte Kennung vergleichen. Die Anfrage gilt 120 Sekunden. Im Browser ist alternativ ein Einmalcode möglich. Bei diesen beiden Verfahren den B1-Anmeldecode ausschließlich an der lokalen Konsole eingeben.
2. Als Terminal-ID beispielsweise `werkbank` und als Standort den exakten Raumnamen wählen. **Vollterminal** erlaubt optionale Stimmabfrage und Bildvergleich. **Kompakt · ESP32** erlaubt Sprache und begrenzt die Modellanzeige auf Name und Maße des ersten Bauteils. **Nur Anzeige** sperrt Mikrofon und Bildvergleich.
3. Unter **Minuten je Freigabe** 2 bis 60 Minuten wählen. Für die normale Kopplung gilt die Zeit ab Verbindung. Für ein eigenes Wandgerät bei Bedarf **Festgerät** aktivieren. Dann gilt die Zeit für jede private Übergabe. Nach der Vorschau am B1 bestätigen. Es gibt insgesamt bis zu 16 Plätze einschließlich ausstehender Kopplungscodes.
4. Bei Bedarf **Stimmabfrage** bereits bei der Kopplung zulassen. Unter **Stimmen** den Eingang `term/werkbank` für das Projekt freigeben, Sprecherprüfung einrichten und dem persönlichen Profil die benötigten Rechte geben. Am Gerät einmal Mikrofon und Ton erlauben. Das Aktivierungswort und Vorlesen sind im Browser zunächst eingeschaltet und lassen sich lokal abwählen. Die Spracherkennung läuft auf B1. Bei aktivem Aktivierungswort fließen Mikrofonabschnitte über das LAN zu B1.
5. Mit **Stand übergeben** gezielt eine Arbeitsansicht an genau ein Terminal senden. Für [Raumwerte](JARVIS-7.5.md#verteilte-intelligente-raumterminals) und [3D-Modelle](KONSOLE.md#3d-am-raumterminal) gelten eigene Freigaben. Der Betriebsmodus der Konsole wird ausschließlich mit einer privaten Übergabe auf einem einzeln genutzten Gerät angezeigt.

### Freigaben und Wiederverbindung

- Die zeitlich begrenzte Kopplung erfordert Stufe 3. Ein **Festgerät** kannst du über **[Geräte als Admin](VERWALTUNG.md#geräte-als-admin)** oder nach lokaler Bestätigung auf Projektstufe 4 koppeln und bearbeiten. Der Adminzugang bleibt im Browser. Zusätzliche Bedienrechte für private Voll- und Kompaktterminals vergibst du als Systemadministrator auch bei niedrigerer Projektstufe. Alternativ bestätigst du die lokale Einrichtung auf Projektstufe 4 mit dem B1-Anmeldecode. Eine persönliche Geräte-PIN allein erlaubt keine Zuteilung. Neue Automatikfreigaben benötigen Projektstufe 4. Wenn der Arbeitsplatz gesperrt ist, zeigt JARVIS nur die Terminalverwaltung. Die normale Festgerätverbindung benötigt weiter Stufe 4 für Arbeitsplatz, Gedächtnis und Terminals. Für persönliche Einzelbefehle auf einem privaten Festgerät mit aktivierter Stimmabfrage reichen bei diesen drei Werkzeugen jeweils mindestens 2 und bei Sprachbefehlen 4. Dazu den Eingang unter **Stimmen** einzeln auswählen. Dieser begrenzte Zugang schaltet weder Raumansicht, Kamera, Wiedergabe noch eine Arbeitsplatzübergabe frei. Für Werkzeuge gelten zusätzlich die persönlichen Sprachrechte, die Sprecherprüfung und die jeweiligen Grenzen.
- B1 speichert für Festgeräte den Prüfwert des Geräteschlüssels, Projekt, ID, Raum, Rechteversion, Profil, Freigaben und Zeitgrenze. Der Browser erhält ein geschütztes HTTPS-Cookie für bis zu ein Jahr, das bei aktiver Nutzung erneuert wird. Im lokalen Browserspeicher stehen nur Einstellungen und ein Kopplungshinweis. Das Terminal speichert keine Arbeitsansichten im Offline-Cache.
- Nach einem Neustart verbindet sich ein Festgerät erst wieder bei genau einer passenden, freigegebenen B1-Sitzung. Ein Wechsel der Rechteversion erfordert Widerruf und erneute Kopplung. Ohne aktive B1-Sitzung bleibt das Gerät gesperrt. Die Kopplung ersetzt keine Benutzeranmeldung am B1.
- Bei Verbindungsverlust verschwinden Inhalte und Audio stoppt. Das Gerät versucht die Verbindung erneut. Nach einem Neustart eines Festgeräts oder über zwölf Sekunden ohne Abfrage müssen Raumdaten und Arbeitsstand neu freigegeben werden. Ein Festgerät mit freigeschalteter Sprache kann auch ohne private Übergabe auf zulässige Anfragen reagieren.
- Unter **Terminals und Übergabe** stehen Verbindung, Clientversion und gemeldeter Mikrofonstatus. **Kopplung widerrufen** funktioniert auch für abwesende Geräte. Vor Gerätewechsel oder Verlust dort widerrufen. **Trennen** am erreichbaren Terminal beendet auch die Registrierung. Bei Netzproblemen den Widerruf am B1 prüfen. `./b1 terminals-off` stoppt den Netzwerkdienst.

### Sprechen und Anzeigen

Für persönliche Einzelbefehle an einem privaten Festgerät im Profil **Voll** oder **Kompakt** im Projekt Sprache zulassen und unter **Stimmen** den Eingang aktivieren. Dann die [direkten Freigaben des Profils](SPRACHDIALOG.md#direkte-sprachfreigaben-für-ein-stimmprofil) prüfen. Die Frage „Termine heute“ funktioniert mit zugelassenem Profil auch ohne **Stand übergeben**. Eine geteilte Anzeige oder ein Gastgerät erhält diesen Zugang nicht. Freigaben für die Anzeige eines Arbeitsstands und für Raumdaten bleiben separat.

Für Text **Persönliche Befehle** am gekoppelten Terminal öffnen. Den zuvor am B1 eingerichteten [persönlichen Code](SPRACHDIALOG.md#persönlicher-code-für-getippte-befehle) verdeckt eingeben, entsperren und den Befehl dort absenden. Bei Verlassen des Gerätes **Persönliche Befehle sperren** wählen. Die automatische Sperre greift nach 15 Minuten Inaktivität. Bei Trennung, Abmeldung oder Projektwechsel erneut authentifizieren. Die Sprache prüft weiterhin bei jedem Befehl das Stimmprofil.

Mit dem Recht für Navigation ab Stufe 3 kannst du beispielsweise „Zeig mir die Terminaleinstellungen“, „Schalte den Nachtmodus ein“, „Stelle die Helligkeit auf automatisch“ oder „Lies Antworten nicht mehr vor“ sagen. Am Vollterminal zeigen „Zeige den Arbeitsstand“ und „Zeige die Raumwerte“ bereits freigegebene Inhalte an. Für bestimmte [B1-Einstellungen](SELBSTAUSKUNFT.md) wie die Lautstärke braucht es ein eigenes Recht und eine zweite Bestätigung. Die Seiten für Modellwahl und Autonomie öffnet nur der angemeldete B1-Browser. Bei gleichzeitigen Anfragen mehrerer Mikrofone nutzt B1 die vorhandene Auswahl nach Signalqualität. Für eine bewusste Gesprächsübergabe „Gespräch mitnehmen“ und innerhalb einer Minute am Ziel „Gespräch hier fortsetzen“ verwenden. Die Stimme wird erneut geprüft.

Unter **Terminaleinstellungen** lässt sich das automatische Dimmen abschalten. Der Browser kann das Display wach halten, soweit das System dies erlaubt. Eine Berührung oder Sprachaktivität hellt die Anzeige auf. Der Alarmmodus verhindert das Dimmen. Das Terminal lädt die Weboberfläche von B1. Eine neue gemeldete Clientversion wird in einer Wartephase ohne Arbeitsstand oder Raumwerte nachgeladen. Bei einer geänderten B1-Adresse oder CA die APK und ESP-Firmware neu bauen.

## Ein Terminal zentral verwalten

Öffne am angemeldeten B1 **Projekte → Arbeitsplatz → Terminals und Übergabe**. Wähle **Konfigurieren** beim gewünschten Gerät. Die Übersicht enthält auch feste Terminals, die gerade nicht verbunden sind. Vergleiche die feste Terminal-ID, den Raum und das Projekt. Zwei Anzeigen dürfen denselben Anzeigenamen haben. Bei Verlust der Kopplung wechselt die Auswahl nicht auf ein namensgleiches Gerät.

- **Geräteeinstellungen** ändert Anzeigename, Raum, Anzeigeprofil, Dauer privater Übergaben, Stimmabfrage, Bildvergleich und gemeinsame Nutzung. Wähle **Änderungen prüfen**, lies die Vorschau und bestätige mit dem lokalen Anmeldecode. Es gelten die Voraussetzungen für Festgeräte. Laufende Anzeigen und Übergaben dieses Terminals enden. Bei verändertem Raum, Profil, Sprachzugriff oder gemeinsamer Nutzung den Spracheingang neu freigeben. Die Kopplung bleibt erhalten.
- **Persönliche Rechte** zeigt das gewählte Terminal und die Stimmprofile im aktuellen Projekt. Wähle dein Profil ausdrücklich aus. Änderungen am Stimmprofil gelten projektweit. Unter den Spracheingängen ist der Anschluss `term/ID` markiert, wenn er verfügbar ist. Die Aktivierung erfordert eine getrennte Freigabe. Mikrofon, Ton und unterstützte lokale Optionen wie Vorlesen oder Nachtansicht stellst du direkt am Terminal ein.
- **Geräterechte** öffnet die lokale Geräteeinrichtung für das gewählte private Festgerät. Bei Bedarf mit dem Anmeldecode fünf Minuten freigeben. Wähle das zu bedienende Gerät und die Dauer. Prüfe vor dem Speichern die Zuordnung. Vorhandene Freigaben lassen sich einzeln widerrufen. Gemeinsame Anzeigen und reine Anzeigeprofile sind gesperrt. Frühere Rechte können nach der Rückkehr zur Einzelnutzung wieder gelten.
- **Zurück zum Terminal** erhält die Auswahl. Bei einem Projektwechsel oder Widerruf erlischt die bisherige Auswahl. Das Öffnen eines Links erteilt keine Rechte.
- **Kopplung widerrufen** betrifft das einzelne Gerät. Für eine andere feste Terminal-ID oder einen Projektwechsel das Gerät neu einbinden. Auf Zeit verbundene Terminals lassen sich trennen und mit den gewünschten Vorgaben neu koppeln.

Bei wenig Platz stehen die Felder für **Gerät**, **Zugang** und **Gültigkeit** untereinander. Unter der Auswahl siehst du den vollständigen Gerätenamen und den gewählten Zugang. Prüfe beides, bevor du die Einzelfreigabe bestätigst. Beim Wechsel zu einem anderen Terminal wählst du das Gerät erneut aus.

## Windows und Debian

### Pakete mit Terminal-CA

Benötigt werden Python 3 mit PyQt6 und PyQt6-WebEngine sowie die Auflösung von `.local`-Namen. Die Einrichtung lädt keine Abhängigkeiten aus dem Netz. Unter Debian die Pakete `python3-pyqt6`, `python3-pyqt6.qtwebengine`, `avahi-daemon` und `libnss-mdns` bereitstellen. Unter Windows eine freigegebene Python-Installation mit `pythonw.exe`, PyQt6 und PyQt6-WebEngine verwenden. Die Module müssen für den vom Starter gewählten Interpreter im isolierten Modus verfügbar sein. Prüfen mit `python3 -I -c "from PyQt6.QtWebEngineWidgets import QWebEngineView"` bzw. unter Windows mit `py -I -c "from PyQt6.QtWebEngineWidgets import QWebEngineView"`.

1. Den bisherigen Client schließen, das geprüfte ZIP vollständig entpacken und den Starter im Hauptordner verwenden. Bei der Ersteinrichtung die Herkunft bestätigen. Der angezeigte Wert ist der **SHA-256 der CA-Datei** aus dem Profilstart oder `sha256sum .local/terminal-public/ca.crt` auf B1. Er unterscheidet sich vom X.509-Fingerabdruck und von der Prüfsumme des ZIPs.
2. **JARVIS Terminal** im Anwendungsmenü öffnen. Der Starter richtet auch den Autostart für dieses Benutzerkonto ein. Der Client verwendet nur die zum Namen passende CA für seine TLS-Prüfung. Das Betriebssystem und andere Browserprofile bleiben unverändert. Bei einem Verbindungsfehler versucht er es nach 15 Sekunden erneut. F11 wechselt den Vollbildmodus, Alt+F4 beendet das Fenster.
3. Das Gerät [am B1 freigeben](#einmal-koppeln). Der Wechsel vom Browserstarter oder einer früheren Einzelinstallation öffnet ein neues Profil und erfordert eine neue Kopplung. Eine neue CA benötigt ein neues Paket und eine erneute Bestätigung. Die Profile liegen getrennt unter `~/.local/share/jarvis-terminal/sites/` bzw. `%LOCALAPPDATA%\B1-Home\Terminal\sites\`. Ein Identitätswechsel durch eine fremde Dienstankündigung ist ausgeschlossen.

### Allgemeine Browserstarter ohne mitgelieferte CA

Diese Variante setzt das Vertrauen des Browsers in die CA voraus. Die lokale Suchseite bleibt zusammen mit dem jeweiligen Starter im selben Verzeichnis. Die Starter richten keine automatische Betriebssystemanmeldung ein. Zum Entfernen des Autostarts auch für gebundene Pakete den jeweils letzten, auskommentierten Befehl verwenden. Profil und Kopplung separat löschen.

**Windows** mit lokal zugelassenen PowerShell-Skripten und installiertem Chrome oder Chromium. Zum sofortigen Start die ausgegebene Verknüpfung öffnen.

```powershell
.\terminals\desktop\windows.ps1
# .\terminals\desktop\windows.ps1 -Remove
```

**Debian** mit Python 3, Chromium, Avahi (`avahi-daemon`, `avahi-utils`, `libnss-mdns`) und einem Desktop mit XDG-Autostart.

```sh
sh terminals/desktop/debian.sh
"${XDG_DATA_HOME:-$HOME/.local/share}/jarvis-terminal/start.sh" --run
# sh terminals/desktop/debian.sh --remove
```

## Android einrichten

1. Im eigenen WLAN über die vertraute JARVIS-Anmeldeseite **Terminal herunterladen → JARVIS.apk** wählen. Prüfsumme über einen zweiten vertrauenswürdigen Weg mit B1 vergleichen. Android ab 9 mit aktuellem Android System WebView verwenden. Falls nötig die Installation aus dieser Quelle vorübergehend erlauben und danach wieder ausschalten.
2. **JARVIS Terminal** öffnen. Beim ersten Start versucht Version 1.2 den eingebauten B1-Namen. Bei fehlender Auflösung, Zeitüberschreitung oder Verbindungsfehler versucht sie die per DNS-SD gefundene private IPv4-Adresse dieses B1 oder die Adresse vom Bau. Jede Verbindung benötigt HTTPS auf Port 8843 mit gültigem Zertifikat der eingebauten Terminal-CA. Bei einer Zertifikatswarnung B1-Identität und Uhrzeit prüfen.
3. Das Gerät [einmal koppeln](#einmal-koppeln). Für Sprache die Mikrofonabfrage in Android bestätigen und Sprache auch auf B1 freigeben. Die Bildauswahl übergibt jeweils eine selbst gewählte JPEG- oder PNG-Datei. Kopplung, Widerruf, Projektgrenzen und Sprachrechte verwaltet weiterhin B1.
4. Die App merkt sich die Adresse erst nach dem Laden der bedienbaren Terminalseite. Beim nächsten Start bleibt sie bei dieser Adresse. Eine andere Adresse kann eine erneute Kopplung erfordern. Während der Suche **Adresse wählen** antippen oder in der laufenden Ansicht die Android-Zurück-Taste bzw. Zurück-Geste verwenden. Dort lässt sich auch die aktuelle Verbindung neu aufbauen. Bei erfolgloser Suche versucht es die App nach acht Sekunden wieder.

Für Updates die neue APK mit demselben Signaturschlüssel über die installierte App installieren. Bei einem Signaturkonflikt zuerst die Herkunft prüfen. Eine Deinstallation löscht die lokale Kopplung. Der APK-Signaturschlüssel dient ausschließlich Android-Updates. Bei einem Wechsel der Terminal-CA muss eine neue an B1 gebundene APK erstellt werden.

**Nachtest am Gerät** – Erststart mit und ohne Auflösung des B1-Namens, Wechsel ins Funkloch, Wiederverbindung, Rückkehr aus dem Hintergrund, Mikrofon ablehnen und erneut erlauben, Bildauswahl abbrechen und Widerruf auf B1 prüfen. Dabei ein eigenes Testprojekt und synthetische Inhalte verwenden.

### Parsingfehler vor der Installation

Öffne den Downloadbereich im Browser, etwa in Chrome. Die eingebaute Dateiauswahl der Android-App ist auf Bilder beschränkt.

1. Über den vertrauten HTTPS-Zugang **Terminal herunterladen → Gespeicherte APK prüfen** öffnen und die heruntergeladene `JARVIS.apk` auswählen. Der Browser vergleicht Größe und SHA-256 mit dem beim Öffnen geladenen B1-Katalog. Datei und Dateiname bleiben auf dem Gerät. Eine Anmeldung, USB-Debugging oder eine zusätzliche Prüf-App sind dafür nicht erforderlich.
2. Bei abweichender Größe oder Prüfsumme die Datei nicht installieren. Den Downloadbereich schließen und erneut öffnen, die aktuelle APK laden und nochmals prüfen. Fehlt die Prüffunktion des Browsers, den HTTPS-Zugang prüfen. Keine Zertifikatswarnung umgehen.
3. Stimmen die Daten überein und Android meldet weiter einen Parsingfehler, **Android → APK im ZIP** wählen. `JARVIS-Android.zip` im lokalen Downloadordner entpacken. Die entpackte `JARVIS.apk` erneut prüfen und direkt aus dem entpackten Ordner öffnen. Das Quellcodepaket ist dafür ungeeignet.
4. Bei erneutem Fehler genügen Modell, Android-Version, Prüfergebnis und genauer Wortlaut der Meldung. Die Übereinstimmung belegt die Übertragung der aktuellen APK. Sie ersetzt weder die unabhängige Prüfung der Herkunft noch die Signaturprüfung und Installation durch Android.

## Android-APK lokal bauen

Auf einem Linux-Baurechner JDK 17 oder neuer, Python 3, zip, Android SDK mit Plattform 35 und Build Tools 35.0.0 bereitstellen. `ANDROID_HOME` muss auf das SDK zeigen. Den Signaturschlüssel einmalig außerhalb des Repos erzeugen und samt Kennwort getrennt sichern. Für Updates denselben Schlüssel verwenden. Die APK vertraut der eingebundenen CA und lädt ausschließlich die angegebene B1-Adresse.

```sh
umask 077
mkdir -p "$HOME/jarvis-keys"
keytool -genkeypair -alias jarvis -keyalg RSA -keysize 3072 -validity 3650 \
  -storetype PKCS12 -keystore "$HOME/jarvis-keys/android.p12"
sh terminals/android/build.sh 192.168.65.2 .local/terminal-tls/ca.crt \
  "$HOME/jarvis-keys/android.p12" "$HOME/JARVIS.apk"
adb install -r "$HOME/JARVIS.apk"
```

Im vollständigen Entwicklungscheckout prüft `python3 -IBS checks/android_terminal.py` mit demselben SDK den Offline-Bau, die Signatur, die eingebettete Test-CA, die Zielauswahl und verspätete Rückmeldungen. Der Test erzeugt zwei kurzlebige Testschlüssel in einem temporären Verzeichnis. Für den Geräte-Nachtest die [signierte APK installieren](#android-einrichten).

Für einen Wandbildschirm kann **JARVIS Terminal** in Android als Startbildschirm gewählt werden. Zur Rückkehr den bisherigen Launcher auswählen. Auf verwalteten Geräten unterstützt die App den vom Administrator bereits zugelassenen Lock-Task-Modus für `de.b1home.terminal`.

## ESP32-S3 bauen und anschließen

Referenz ist ein **ESP32-S3-DevKitC-1 N8R8** mit 8 MB Flash und 8 MB Octal-PSRAM, 2,4-GHz-WLAN und ST7789 im Hochformat. Das LVGL-Programm zeichnet Ring und Kurztexte direkt auf dem Display. Für andere Displaycontroller, integrierte Audiocodecs oder abweichende Pins müssen die Treiber angepasst und am Gerät erprobt werden.

| Baustein | Anschluss am ESP32-S3 |
| --- | --- |
| ST7789, 240 × 320, SPI | SCLK 12, MOSI 11, CS 10, DC 9, RESET 14, Hintergrundbeleuchtung über geeigneten PWM-Treiber an 13 |
| FT6x36, optional | I²C-Adresse 0x38, SDA 8, SCL 7. Alternativ BOOT an GPIO 0 im laufenden Betrieb kurz drücken. |
| INMP441, linker Kanal | BCLK 4, WS 5, SD 6 |
| MAX98357A | BCLK 15, LRCLK 16, DIN 17 |

Gemeinsame Masse und 3,3-V-Logik verwenden. Versorgung und Strombedarf mit den jeweiligen Modulunterlagen abgleichen. B1 muss für die TLS-Uhrzeit im LAN als Zeitserver über UDP 123 erreichbar sein. Das Docker-Terminalprofil richtet keinen NTP-Server ein.

Mit PlatformIO Core 6 im Projektstamm starten. Die erzeugte lokale Headerdatei enthält Adresse und öffentliche CA. Die erste Paketinstallation benötigt lokale Pakete oder Zugriff auf die Paketquellen. Vor dem ersten Flashen Port und Board prüfen und vorhandene Firmware sichern.

```sh
python3 terminals/provision.py 192.168.65.2 .local/terminal-tls/ca.crt terminals/esp32/src esp32
cd terminals/esp32
pio pkg install
pio run
pio run -t upload --upload-port /dev/ttyUSB0
pio device monitor -p /dev/ttyUSB0 -b 115200
```

1. Über eine vertrauenswürdige USB-Verbindung SSID und WLAN-Passwort jeweils als eigene Zeile mit Zeilenvorschub senden. Den seriellen Monitor ohne Protokollierung verwenden.
2. Auf das Display tippen, die Kennung am B1 vergleichen und **Kompakt · ESP32** wählen. Optional Sprache und Festgerät freigeben. Zum Sprechen tippen oder das Aktivierungswort verwenden. Ein erneuter Tipp beendet die Aufnahme.
3. WLAN-Zugang und bei Festgeräten der Schlüssel liegen im lokalen NVS-Speicher. Bei physischem Zugriff sind sie ohne zusätzliche Hardwareabsicherung auslesbar. Vor Weitergabe am B1 widerrufen und zum Löschen der lokalen Konfiguration BOOT erst **nach** Erscheinen des Startlogos gedrückt halten.

### Lokale Firmware-Updates

Für Folgeversionen mit demselben Partitionslayout kann ein vertrauenswürdiger Rechner die Anwendung vor dem USB-Update prüfen. Im Verzeichnis `terminals/esp32` einmalig ein eigenes Schlüsselpaar anlegen. Den öffentlichen Schlüssel getrennt vom Update auf den Prüfcomputer übertragen und verifizieren.

```sh
umask 077
mkdir -p "$HOME/jarvis-keys"
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$HOME/jarvis-keys/esp.key"
openssl pkey -in "$HOME/jarvis-keys/esp.key" -pubout -out "$HOME/jarvis-keys/esp.pub"
```

Für jede Version die neue Datei signieren und prüfen. `flash` prüft die Signatur erneut und schreibt mit dem Python-Modul `esptool` nur die Anwendung ab Adresse `0x10000`. Die Erstinstallation inklusive Partitionstabelle erfolgt über PlatformIO. Die Prüfung läuft auf dem Rechner. Secure Boot, Rollback-Schutz und Updates über Funk sind nicht eingerichtet.

```sh
image=.pio/build/station/firmware.bin
sh update.sh sign "$HOME/jarvis-keys/esp.key" "$image" firmware.sig
sh update.sh verify "$HOME/jarvis-keys/esp.pub" "$image" firmware.sig
# sh update.sh flash "$HOME/jarvis-keys/esp.pub" "$image" firmware.sig /dev/ttyUSB0
```

Bei Widerruf oder Neukopplung eines Terminals verfällt seine Auswahl als Spracheingang. Ist gerade eine Stimmaktivierung für Terminals im selben Projekt unterwegs, verwirft JARVIS die veraltete Auswahl. Auch eine bereits offene Stimmansicht muss nach einem Wechsel aktualisiert werden. Den neuen Eingang bewusst wählen. Bestehende Stimmprofile bleiben erhalten.

## Abnahme vor dem Dauerbetrieb

1. Verbindung, Mikrofon und Lautsprecher in jedem Raum mit einer berechtigten und einer unbekannten Stimme prüfen. Das Terminal darf keine Verwaltungsansicht öffnen.
2. Arbeitsstand übergeben, am zweiten Gerät übernehmen und auf dem ersten das Ausblenden prüfen. Bei Vollterminals die freigegebene Baugruppe drehen und die Freigabe entziehen.
3. WLAN unterbrechen und wieder verbinden. Nach längerer Unterbrechung müssen private Inhalte fehlen. Ein Festgerät soll nach dem Neustart bei gültiger Sitzung ohne erneute Kopplung erreichbar sein.
4. Am B1 die Kopplung eines ausgeschalteten Geräts widerrufen. Beim nächsten Start muss eine neue Kopplung erforderlich sein.

### Raumregelung stoppen

**Haushaltsregelung hier stoppen und trennen** leert die Raumansicht sofort und sperrt die automatische Wiederverbindung in diesem Browserprofil. Bleibt die Bestätigung aus, prüfe die Regelung und separate Geräteaufträge direkt am B1. Auch ein Neuladen gilt dann nicht als Erfolg. Für eine erneute Verbindung das Terminal bewusst wieder koppeln.
