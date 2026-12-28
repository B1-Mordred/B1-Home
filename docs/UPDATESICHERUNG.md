# Geprüfte Updates und Rückweg

Die Prüfung läuft in der Entwicklung. Die Befehle in diesem Kapitel sind ausschließlich für eine bestehende Live-Installation nach Freigabe des geprüften Stands bestimmt. Die Sicherung läuft unter Linux mit dem lokalen Docker-Socket und dem vorhandenen Web-Image. Für den optionalen Betriebshelfer ist auf dem Host Python ab 3.11 erforderlich. Der reguläre Betrieb bekommt keine weitere Abhängigkeit.

## Was wird gesichert?

- Die regulären Befehle `./b1 backup` und `./b1 restore ID` verwenden weiter ihre eigenen numerischen IDs. Sie schließen Stimmprofile und den Arbeitsordner aus. Ein regulärer Restore übernimmt die gesicherten Anwendungsdaten und behält die aktuelle Konfiguration und Dienstschlüssel. Alte Zugangsdaten lassen sich mit `./b1 backup-recover NUMMER` getrennt in `.local/backups/recovery-NUMMER` bergen. Auch diese Bergung enthält vertrauliche Klartextdateien. Die reguläre Wiederherstellung ist für die manuelle Datenrettung vorgesehen.
- Die Updatesicherung `u…` ist für den eigenen, bereits eingerichteten Rechner bestimmt. Sie enthält in einer separaten SQLCipher-Datei die Einstellungen, Dienstschlüssel, vorhandene Kamera- und Verbindungsdateien, den vollständigen Arbeitsbereich, Notizen und den Stimmtresor. Das Gedächtnis wird mitgesichert, falls vorhanden. Die Ausgabe des Vergleichs zeigt, ob es im Archiv enthalten ist. Bei aktiviertem Gedächtnis muss es vorhanden sein.
- Sprach- und Gesichtsprofile sind besonders schutzbedürftig. Die neue Kopie ist mit dem vorhandenen Hauptschlüssel verschlüsselt. Eine Kopie kann Daten enthalten, die später gelöscht oder widerrufen werden. Frühere Berechtigungen sind keine neue Zustimmung. Der Hauptschlüssel selbst, Browserkopplungen, Live-Freigabemarker und Sitzungen gehören nicht ins Archiv.
- Vor der Übernahme die getrennte Sicherung des Hauptschlüssels und der betroffenen Gerätebestände gemäß [Sicherungsinventar](SICHERUNGSINVENTAR.md) prüfen. Das gilt insbesondere für ESP-Geräte, Valetudo und Terminalzertifikate. Docker-Volumes, Modelle und Firmwarearchive bleiben am Ort. Sind sie von der Änderung betroffen, ihren Rückweg gesondert absichern oder die Übernahme aussetzen. Die lokale Kopie schützt nicht vor Ausfall des Datenträgers.

## Ablauf des geprüften Updates

Der Betriebshelfer erzeugt in drei Schritten einen privaten Vorgangsordner unter `.local/backups/transition-ALT-ZIEL`. Ausführen im alten Installationsordner. Die Variable `HELFER` bezeichnet einen separaten, geprüften Ordner mit `update_guard.py`, `checkpoint.sh` und `checkpoint.py`. Alle drei Dateien bis zum Abschluss unverändert lassen. So funktioniert auch das erste Update, dessen Ausgangsstand die neuen Befehle noch nicht kennt. Keine Skripte vom ungeprüften Ziel direkt auf dem Host ausführen.

1. Betriebsmodus, Dienste, frühere Sicherungen und Rückweg bestimmen. Bei laufenden Nutzertests und Geräteaufträgen warten. Den GitHub-Stand in einem getrennten Entwicklungsklon prüfen. Webtests, Browserprüfungen, betroffene Zusatztests und Review müssen für die vollständige Ziel-ID bestanden sein. Ein bereitgestelltes Archiv allein gibt keinen Commit frei. Erst danach im sauberen Live-Checkout den bereits bekannten Ursprung nur bis zur lokalen Referenz aktualisieren. Verzweigte Historien sperren die Übernahme. `ALT` und `ZIEL` müssen genau die beiden geprüften vollständigen Commit-IDs sein.
2. Einen aktiven ALSA-Listener nach Ende der Aufnahme gesondert anhalten. Der Ablauf setzt lokalen Betrieb ohne externen Adapter voraus und sperrt laufende Dienste ohne Healthcheck. Solange die übrige Installation läuft, die vorherigen Anwendungsimages für den Offline-Rückweg sichern. Der Helfer erfasst ausgewählte Metadaten ohne Ausgabe von Einstellungen oder Schlüsseln. Er verlangt einen sauberen Hauptzweig und einen geprüften Nachfolger, den die lokal aktualisierte Referenz `origin/main` bezeichnet. Bei abweichendem Stand abbrechen. Die Herkunft und die erfolgreiche Abnahme des Zielstands werden durch den Koordinator separat geprüft.

```sh
python3 -IBS "$HELFER/update_guard.py" prepare "$ALT" "$ZIEL"
```

3. Vor dem Wartungsfenster die reguläre verschlüsselte Sicherung mit dem bisherigen geprüften Betriebsweg erstellen und deren ID festhalten. Andere Schreiber einschließlich externer Arbeit am Workspace anhalten. Aktive Zusatzdienste und den ALSA-Listener gesondert berücksichtigen. Nach geordnetem Stopp die Ziel-ID auf GitHub erneut mit dem geprüften Stand und der lokalen Referenz abgleichen. Der nächste Befehl sichert die ruhenden Daten, zieht das lokale `main` auf die angegebene ID vor und übernimmt die Einstellungen noch vor jedem Programmstart. Keine weiteren Git-Befehle zum Umschalten ausführen.

```sh
python3 -IBS "$HELFER/update_guard.py" transfer "$ALT" "$ZIEL"
```

Der Schritt erstellt automatisch eine verschlüsselte Sicherung, liest alle Teile erneut und vergleicht sie bytegenau mit dem ruhenden Bestand. Er prüft SQLCipher, Integrität und charakteristische Tabellen der kopierten Datenbanken. Eine verwechselte Datenbank, ein fremder Datenträger unter einem Eingabepfad, Links, abweichende Dateimetadaten oder verbliebene Journale sperren die Freigabe. Journale niemals von Hand löschen. Bei einer Unterbrechung den Vorgangsordner prüfen und nicht ungeprüft fortsetzen. Ein vorhandener Ordner wird nicht überschrieben.

4. Erst nach Exitcode 0 und passender `restored.json` die bereits geprüften lokalen Images der betroffenen Dienste unter den bisherigen Produktivtags aktivieren. Quelle, Ziel und Archiv-ID müssen mit `ready.json` übereinstimmen. Die bisherige Dienstwahl, die Volumes und die Startvariante erhalten. Bei Fehler zuerst feststellen, ob der Versionswechsel schon erfolgt ist. Bei fehlender Einrichtung kein Startskript aufrufen, das Ersatzwerte anlegt.
5. Die bisherigen Dienste abwarten. Dienstwahl, Konfigurationsmetadaten und den Inhalt der Konfigurationsdateien vergleichen. Zusätzlich die lokal gebundene Oberfläche, Image-IDs, tatsächlich enthaltene Programmdateien und die relevanten Funktionsgrenzen prüfen. Erst danach gilt das Update als abgenommen.

```sh
python3 -IBS "$HELFER/update_guard.py" finish "$ALT" "$ZIEL"
```

Bei einer erneuten Prüfung desselben Paars aus ALT und ZIEL die vorigen Dateien erhalten. Eine abgebrochene Vorbereitung vor dem Anlegen des Vorgangsordners lässt sich wiederholen. Existiert schon ein Vorgangsordner, zuerst Anlass und Aktualität prüfen. Bei unklarer Lage den alten Ordner sicher getrennt aufbewahren und von vorn beginnen.

## Automatische Übernahme der Einstellungen

Nur `transfer` führt den Versionswechsel aus. Er benutzt ausschließlich den bereits lokal vorhandenen, geprüften Commit als Fast-Forward. Der Koordinator verantwortet Zeitpunkt, Prüfung, Stopp, Aktivierung der Images und Wiederanlauf. Die Helfer starten und stoppen selbst keine Dienste. Für reine Dokumentationsänderungen ist kein Neustart erforderlich.

- Unmittelbar vor dem Wechsel erzeugt der Helfer die verschlüsselte Updatesicherung. Er hält die aktuellen Dateien über offene Lesezugriffe fest. Die vollständige `.env` bleibt zusätzlich bis zum Ende des Vorgangs im Arbeitsspeicher. Eine historische Sicherungs-ID ist für diesen Vorgang unzulässig.
- Direkt danach übernimmt er die vollständige `.env`, sämtliche Dienstschlüssel, optionale Verbindungs- und Kameraeinstellungen sowie die geschlossenen Datenbanken für Notizen, Gedächtnis und Stimmprofile. Damit bleiben auch Persönlichkeit, Projekteinstellungen, Sprachrechte und Autonomiestufen erhalten. Unveränderte Dateien bleiben samt Rechten und Zeitstempeln an ihrem Platz. Während dieses einen gesperrten Wechsels verlorene Dateien werden aus dem festgehaltenen Original wieder eingesetzt. Auch eine auf die exakte mitgelieferte Vorlage zurückgesetzte `.env` erhält ihren bisherigen Inhalt zurück.
- Vor der ersten Freigabe prüft der Helfer den vollständigen ruhenden Datenbestand erneut gegen das Archiv. Bei einem Konflikt mit einer anderen Änderung, einem neuen Schlüssel, einem Widerruf, einem fremden Dateityp oder einem aktiven Schreiber stoppt die Übernahme. Keine alten Bestände automatisch über neuere Entscheidungen schreiben. Bei einem abgebrochenen Wechsel bleiben die verschlüsselte Sicherung und der vorherige Programmstand für die kontrollierte Bergung verfügbar.
- Nach dem Start gleicht `finish` die Einstellungsdateien und Dienste erneut ab. Änderungen am Datenbankschema oder an der Auswertung einer Einstellung sind vor der Freigabe zusätzlich fachlich zu prüfen. Lokale Browserpräferenzen bleiben beim jeweiligen Browser. Hauptschlüssel, eigenständige Gerätespeicher und Docker-Volumes verbleiben getrennt. Das [Inventar](SICHERUNGSINVENTAR.md) beschreibt den zusätzlichen Schutz dieser Bereiche.

## Einzelbefehle und Speicherbedarf

Die folgenden Beispiele gelten nach Installation der neuen Fassung. Beim ersten Übergang kann im Installationsordner stattdessen `/bin/sh "$HELFER/checkpoint.sh"` anstelle von `./b1` verwendet werden. Die Updatesicherung hat keinen Zugriff auf Geräte oder Netzwerk. Nur das private Verzeichnis `.local/backups/updates` ist für sie beschreibbar.

| Befehl | Wirkung |
| --- | --- |
| `./b1 update-backup "$ZIEL"` | Bei gestoppten Diensten ein Archiv mit Ausgangs- und Ziel-ID erstellen und prüfen. |
| `./b1 update-list` | Verschlüsselte Updatesicherungen, Image-Exporte und freien Platz vor dem nächsten Wechsel prüfen. Ohne Hauptschlüssel. |
| `./b1 update-check "$ID"` | Vollständigen Lesetest und Integritätsprüfung in einem temporären Verzeichnis durchführen. Keine Daten aktivieren. |
| `./b1 update-compare "$ID"` | Zusätzlich alle Eingaben bei ruhenden Schreibern mit der Kopie vergleichen. Nach produktiven Änderungen sind Abweichungen zu erwarten. |
| `./b1 update-config "$ID"` | Einstellungen, Dienstschlüssel und optionale Konfiguration nach dem Wiederanlauf inhaltlich vergleichen. Der laufende Arbeitsbereich und die aktiven Datenbanken sind dabei nicht eingebunden. |
| `./b1 update-recover "$ID"` | Nur bei bewusst gewählter Bergung in `recovery-ID` entpacken. Bestehende Ordner werden nie überschrieben. |

### Platz und Rückwege vor einem Wechsel prüfen

Im Installationsordner bei laufendem System `./b1 update-list` ausführen. Die Ausgabe trennt Dateigröße und belegte Blöcke in Byte. Die Werte für freien Platz beziehen sich auf das jeweilige Dateisystem und können denselben Speicher bezeichnen.

- **Image-Exporte** zeigt pro Wechsel die gekürzten Commit-IDs und den Zustand von `images.tar`. Die Anzeige auf dem Host nutzt nur Dateimetadaten. Als vollständig gelten die Abschlussmarker, wenn `before.json`, `ready.json`, `restored.json` und `after.json` als nicht leere private Dateien vorliegen. Daraus folgt keine Integritätsprüfung. Bei „Export fehlt“ oder „Export leer“ steht in diesem Ordner kein nutzbares Programmarchiv bereit. Bei „Abschluss unklar“ den Vorgang getrennt prüfen und erhalten. Gesonderte Arbeitsordner der Vorbereitung zählen außerhalb der Exportgröße.
- **Platzvorschau** zählt jedes ausgewählte lokale Anwendungsimage einmal. Vor dem Export muss mehr als die doppelte von Docker gemeldete Größe plus 1 GiB frei sein. Die Anzeige nennt den Abstand zu diesem Mindestwert. Die tatsächliche Größe der TAR-Datei kann abweichen. Eine Station ohne Zustandsprüfung bleibt in der Vorschau wie nach dem vorgesehenen Stationsstopp außen vor. Die Prüfung beim Wechsel bleibt verbindlich. Ohne Python 3 auf dem Host entfällt die Image-Übersicht. Ohne eindeutige laufende Grunddienste entfällt die Schätzung.
- **Verschlüsselte Updatesicherungen** zählt nur die Archive unter `.local/backups/updates`. Der Container erhält für die Liste nur diesen Ordner. Temporäre Arbeitsverzeichnisse werden getrennt gezählt. Bergungsordner sind in den Summen nicht enthalten. Die Erstellung verlangt zusätzlich Platz für zwei Rohkopien, die größte zu prüfende Datenbank, Verwaltungsdaten und 1 GiB Reserve.

Fehlt der Ordner `.local/backups/updates`, endet die Liste nach der Vorschau mit einem Fehler. Erst die Erstellung einer Updatesicherung legt ihn an. Auch bei erfolgreicher Auflistung die Platzwarnungen beachten.

Jeder neue Wechsel benötigt einen eigenen Export. Bei Platzmangel zuerst den letzten geprüften Rückweg sichern und frühere Vorgänge einzeln prüfen. Es gibt keine automatische Löschung. Nach einer Unterbrechung können temporäre private Verzeichnisse zurückbleiben. Auch eine abgebrochene Bergung kann bereits entschlüsselte Dateien enthalten. Zugriff darauf wie auf die Originaldateien beschränken.

## Bei einem fehlgeschlagenen Update

- Den erreichten Stand, noch aktive Dienste und Schreibzugriffe ermitteln. Die bisherige Commit-ID bleibt bei einem Fast-Forward lokal erreichbar. Der Vorgangsordner enthält `before.json` mit früheren Dienst- und Image-IDs sowie dem SHA-256-Wert von `images.tar`. Vor einer Nutzung den Wert abgleichen. Nur wenn Seiteneffekte, Schema und neue Eingaben es zulassen, den geprüften bisherigen Quellstand und die dazugehörigen lokalen Images wieder bereitstellen. Keine Konfigurationsdateien pauschal ersetzen.
- Bei Datenmigration oder abweichenden Freigaben zunächst beide Stände schützen. `update-recover` schreibt in einen privaten Bereich mit Zugriffsrechten 0700 und Dateien mit 0600. Einstellungen liegen dort unter `settings`, Dienstschlüssel unter `keys`, Arbeitsdateien unter `workspace` und weiterhin verschlüsselte Datenbanken unter `state`. Einstellungen und Schlüssel liegen nach dem Entpacken im Klartext vor. Den Ordner nicht als aktive Installation einbinden.
- Vor jeder gezielten Übernahme alle neueren Widerrufe, Notstopp, Projektgrenzen, Schlüsselrotationen und neueren Nutzerinhalte abgleichen. Alte Stationsfreigaben, Konten und Kopplungen niemals automatisch aufleben lassen. Bei Unsicherheit die betroffene Funktion gesperrt lassen und den Besitzer informieren.
