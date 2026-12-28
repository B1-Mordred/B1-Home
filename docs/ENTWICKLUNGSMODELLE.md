# Lokale Entwicklungsmodelle

Die [Entwicklungsaufträge](../AGENTS.md) funktionieren vollständig ohne
Modell. Standardmäßig gibt `claim` nur eine Empfehlung aus. Bei separat
aktivierter P40-Hilfe holt die CLI für `tests` und `review` einen Hinweis
ein. Die produktive Modellsteuerung von JARVIS bleibt davon unabhängig.

## Ohne Modellzugriff beginnen

```sh
python3 -B -m devteam inventory
python3 -B -m devteam hub cases
python3 -B -m devteam hub compare ID
```

`inventory` liest die im Projekt hinterlegten Modellangaben und die lokale
Speicher- und CPU-Auslastung. `--gpu` ergänzt freie MiB und Auslastung über
`nvidia-smi`. Ein konfiguriertes Modell kann fehlen oder entladen sein.
`hub cases` zeigt vier feste synthetische Aufgaben. `hub compare ID`
wertet ausschließlich die im Auftrag gespeicherten Messungen aus.

Für umfangreiche Änderungen und Reviews schlägt die CLI bevorzugt Qwen4
Compact vor, für deutsche Dokumentation Bienenelfe. Das sind zunächst
Heuristiken. Bienenelfe bleibt ein Vorschlag ohne Anbindung an die
Beratungsfunktion. Für das tatsächliche Ziel zählen die geprüfte Route,
die bestätigte Version, freier Kontext und Ressourcen. Bei mehreren
bestätigten B1-Kandidaten berücksichtigt die Auswahl die jüngste passende
Messung pro Version und Laufzeit, die Rolle und die Antwortzeit. Zwei
Fehler in den beiden Aufgaben einer Rolle sperren die gemessene Version
für diese Rolle bis zu einer besseren Messung. Ohne passende Messung
bleibt die Auswahl heuristisch. Die vier Aufgaben liefern einen kleinen
Funktionstest. Für Qualitätsvergleiche der JARVIS-Routen gibt es den
[separaten Modellvergleich](../tools/B1-Modellvergleich/LIESMICH.md).

## Optionales Profil für den B1-Hub

Nur bei bestätigter lokaler Inferenz und eigenem Entwicklungszugang
verwenden. Vorher anhand der freigegebenen lokalen Konfiguration prüfen,
dass der Hub die betreffenden Aliasse fest dem erlaubten Ziel zuordnet
und keine Weiterleitung an fremde Dienste möglich ist. Allein eine Liste
installierter Modelle reicht dafür nicht aus. Fehlt der Nachweis, lokal
ohne Modellhilfe weiterarbeiten.

Das Verzeichnis `.git/b1-dev/` gehört dem aktuellen Benutzer und hat Modus
0700. Darin zwei reguläre Dateien mit Modus 0600 anlegen, ohne Links.

- `hub-ca.crt` enthält genau ein unabhängig geprüftes öffentliches
  CA-Zertifikat im PEM-Format.
- `hub.json` enthält den Zertifikatsnamen und die freigegebenen
  Modellreferenzen. Dieses Beispiel verwendet fiktive Werte.

```json
{
  "server_name": "hub.example.invalid",
  "qwen_ref": "demo-compact@v1",
  "p40_worker": "lan-qwen-worker",
  "p40_ref": "demo-nano@v1"
}
```

`server_name` ist der DNS-Name im TLS-Zertifikat. Die TCP-Verbindung geht
fest an `127.0.0.1:443`, ohne DNS-Auflösung, Proxy oder Umleitung.
`qwen_ref` ist für Qwen4 erforderlich. Für reinen B1-Betrieb beide
`p40_*`-Felder weglassen. P40 ist optional und nur als bestätigter
privater Worker über den lokalen Hub zugelassen. Keine URL, Ports,
API-Schlüssel oder persönlichen Daten ins Profil schreiben.

```sh
python3 -B -m devteam hub status --confirmed-local
```

Den separaten Entwicklungszugang bei Bedarf verdeckt am eigenen Terminal
eingeben. `status` fragt den Katalog ab und verwirft den Zugang.
`models` enthält zulässige B1-Routen, `blocked` erklärt Ablehnungen und
`synthetic_only` enthält gegebenenfalls die P40-Route. `loaded: null`
bedeutet unbekannt. Für `--ready` sowohl die vollständige Referenz
`ALIAS=ID@VERSION` als auch die tatsächliche freie Belegung prüfen.

| Alias | Zugelassener Einsatz |
| --- | --- |
| `qwen4-35b-a3b-strata-compact` | B1 über Strata, 32 768 Token und exakt bestätigte Version |
| `mistral5-nano-mxfp4-eval` | Auf B1 über LocalAI bei eindeutiger B1-Zuordnung. Auf P40 feste Messfälle und gesondert freigegebene Entwicklungshinweise |

## P40-Hilfe für die Entwicklung

Voraussetzung ist das geprüfte Profil oben. Für die Hilfe muss der Alias
eindeutig der privaten P40 auf `lan-qwen-worker` zugeordnet sein. Die
Modellversion muss mit `p40_ref` übereinstimmen. Änderungen der Route,
der Version oder der Hub-CA vor einer neuen Freigabe unabhängig prüfen.
Nur einen eigenen Entwicklungszugang mit Modelllese- und Inferenzrechten
verwenden. Der Hub teilt die GPU zu. Er darf Nano laden oder ein
ungenutztes Modell wechseln. Laufende Aufträge haben Vorrang.

### Einmal am eigenen Terminal einrichten

```sh
python3 -B -m devteam hub p40-on --confirmed-p40 --allow-load --save-access
python3 -B -m devteam hub p40-status
```

Den Schlüssel ausschließlich verdeckt im Terminal eingeben. `p40-on`
prüft den Modellkatalog ohne Modellstart. Erst bei passender Route wird
der Zugang unter `~/.b1-home-entwicklung/p40-<Klonkennung>.json` gespeichert.
Die Datei enthält den Schlüssel im Klartext mit Modus 0600, das Verzeichnis
hat Modus 0700. Andere Programme desselben Betriebssystemkontos können
die Datei lesen. Nur vertrauenswürdige Entwicklungsstände unter diesem
Konto ausführen. Die Datei gehört weder in Git noch in Container, Logs
oder Berichte. Andere Klone, die JARVIS-Anwendung und die Messbefehle
übernehmen diese Freigabe nicht.

`p40-status` prüft offline die lokale Freigabe und das Profil. `enabled`
besagt nichts über freie GPU-Kapazität oder die Gültigkeit des Zugangs
im Hub. `off` bedeutet ausgeschaltet. Bei `invalid` Rechte und Profil prüfen.

### Im Auftrag verwenden

Ab Stufe 2 versucht `claim` pro Rolle und Arbeitsrunde höchstens eine
GPU-Zuteilung. Die automatische Anfrage enthält ausschließlich die
Rollenfrage und eines der festen Beispiele aus [p40.py](../devteam/p40.py).
Dateipfade dienen nur der Auswahl auf B1. Auftrag, Notizen, Pfade,
Tickets und Arbeitsbaum werden nie automatisch übertragen. Eine
passende Messung desselben Auftrags mit zwei Fehlschlägen für die
Rolle sperrt diese Version. Für eine konkrete Gegenprobe die Eingabe
vorher selbst prüfen und **eine** dieser Varianten wählen.

```sh
python3 -B -m devteam claim ID regression --role tests
printf '%s\n' 'Ein Timer speichert nach dem Widerruf weiter. Welcher Ablauf deckt das auf?' |
  python3 -B -m devteam claim ID regression --role tests --checked-p40
printf '%s\n' 'def mittelwerte(summe, anzahl): return summe / anzahl' |
  python3 -B -m devteam claim ID zweitpruefung --role review --checked-p40
```

Bei `--checked-p40` ersetzt der selbst bereinigte UTF-8-Text das
Standardbeispiel. Maximal 8192 Byte, nur synthetische Fälle oder
anonymisierte Codeausschnitte. Dialoge, private Daten, Zugangsdaten,
Konfigurationen, Berichte, Rohprotokolle und komplette Diffs ausschließen.
Die Musterprüfung ist unvollständig. Ohne aktive Freigabe bleibt
`claim` offline. Mit `--no-p40` lässt sich die Hilfe für eine einzelne
Zuweisung auslassen.

Für ein bereits offenes Ticket ohne bisherigen Versuch gibt es auch
eine einmalige Freigabe. Fehlt der gespeicherte Zugang, wird er verdeckt
abgefragt und nur für diesen Aufruf verwendet.

```sh
printf '%s\n' 'Ein Test verliert sein Ticket vor dem Speichern. Welche Gegenprobe fehlt?' |
  python3 -B -m devteam hub advise-p40 ID TICKET --confirmed-p40 --allow-load --checked
```

Vor dem Senden prüft die CLI Ticket, Quellstand, Profil, lokale Ressourcen
und die aktive Zuteilung erneut. Das Review verlangt bereits bestandene
Tests. Es gibt keine Werkzeuge, direkten Worker-Aufrufe, automatischen
Wiederholungen oder Ausweichmodelle. Bei `busy` oder `unavailable` bleibt
das Ticket für die eigene Arbeit erhalten. `pending` oder
`release_unconfirmed` vor weiteren Modellanfragen im Hub klären.

Nur nach passender Antwort und bestätigter Rückgabe erscheint
`unverified_hint`. Hinweise unabhängig nachprüfen. Die CLI speichert im
Auftrag unter `p40_attempts` und `advice` nur Status und Messmetadaten
wie Rolle, Version und Dauer. Der Text erscheint in der Terminalausgabe.
Die bestehende Kennzeichnung `synthetic_only` bezieht sich auf den
Messvergleich. Ein Messergebnis schaltet die Hilfe nie ein.

### Widerrufen

```sh
python3 -B -m devteam hub p40-off
```

Auch offline und auf Stufe 0 möglich. Vor Umzug oder Löschen des Klons
ausführen. Der Befehl entfernt den lokal gespeicherten Zugang. Eine
bereits übertragene Anfrage kann noch enden. Bei widerrufener Freigabe
wird ihre Antwort verworfen und die eigene Zuteilung zurückgegeben.
Für die Sperrung des Schlüssels selbst den Zugang zusätzlich im Hub
widerrufen. Zum Wechsel erst deaktivieren und dann neu einrichten.

## Messungen mit gesonderter Freigabe

Nur die jeweils beauftragte Variante ausführen. `ID` und `TICKET` stammen
aus einem offenen Entwicklungsauftrag. Die gemessenen Antworten bleiben
außerhalb der Ablage. Gespeichert werden unter anderem Testtreffer,
Modellreferenz, Laufzeit, Ziel und Dauer. Fehlende Freigaben, unbekannte
Ressourcen oder uneindeutige Routen führen zum Abbruch.

**Bereits geladen auf B1** · Nach Bestätigung der freien Belegung misst
`hub bench ID TICKET --confirmed-local --ready ALIAS=ID@VERSION` genau
eine Version. Die CLI sendet die vier Aufgaben in einer Anfrage.

**Zuteilung durch den Hub** · Mit einem Testticket und ausdrücklicher
Erlaubnis zum Laden oder Wechseln ungenutzter Modelle kann der Hub die GPU
zuteilen. Die folgende Variante ist auf B1 begrenzt.

```sh
python3 -B -m devteam hub measure ID TICKET b1 --confirmed-local --allow-load
```

Für das Ziel `p40` oder `both` ist zusätzlich `--confirmed-p40` erforderlich.
`both` misst nacheinander P40 und B1. Vor dem Versand werden Ticket,
Belegung und Ressourcen erneut geprüft. Die CLI trennt Vorbereitungszeit,
eventuelle Verlängerung und Antwortzeit und gibt die eigene Zuteilung
zurück. Ein ungeklärter Versuch sperrt die Wiederholung im Auftrag.
Bei unbestätigter Rückgabe zuerst den Zustand im Hub klären.

**Weitere P40-Verfahren** · `hub bench-p40 ID TICKET --confirmed-p40
--ready ALIAS=ID@VERSION --free-ram-mib RAM --free-vram-mib VRAM` verlangt
ein bereits freies, geladenes Nano und höchstens 120 Sekunden alte
Betreiberangaben mit mindestens 6912 MiB freiem RAM und 1024 MiB freiem
VRAM. `hub probe-p40 ID TICKET --confirmed-p40 --allow-load` erlaubt
einen separaten einmaligen synthetischen Startversuch über den Hub.
Dieser Versuch fließt nicht in die Modellwahl ein. Es gibt keine direkte
P40-Telemetrie. Eine reine Überschreitung der B1-VRAM-Schätzung kann bei
passender P40-Route als `b1_vram_mismatch` erscheinen. Über die tatsächliche
Zuteilung entscheidet der Hub. Alle Messbefehle bleiben auf die festen
synthetischen Aufgaben beschränkt.

## Ein einzelner Hinweis für Tests oder Review

Nur selbst geprüfte, kleine UTF-8-Ausschnitte oder synthetische Fälle bis
8192 Byte über stdin übergeben. Persönliche Informationen, Schlüssel,
Konfigurationen, Umgebungslisten und vollständige Diffs weglassen.
Der Eingabefilter erkennt nur typische Muster. Antworten als ungeprüfte
Hinweise lesen und unabhängig nachtesten. Nichts daraus direkt ausführen.

```sh
printf '%s\n' 'Welche Grenzfälle hat ein Bereich von 1 bis 8?' |
  python3 -B -m devteam hub advise ID TICKET --confirmed-local --checked --ready ALIAS=ID@VERSION
```

Alternativ unterstützt die CLI eine getrennte lokale CPU-Instanz auf
`127.0.0.1:11436` mit einem vor Ort geprüften Helfer
`~/b1-home-codex.sh` für `models PORT` und `review PORT MODELL-ID`.
Er ist optional und wird separat verwaltet. Nur bei bestätigtem lokalem
Betrieb `inventory --confirmed-local` verwenden. Die Auswahl gleicht
lokale Ollama-Manifeste unter `/usr/share/ollama/.ollama/models`, Dateien
und gemeldete geladene Versionen ab. Die Priorisierung berücksichtigt
Rolle, Eingabelänge, Kontext und Speicherreserve. Für eine bereits
geladene CPU-Version ohne GPU-Belegung lautet der entsprechende Aufruf
`advise ID TICKET --confirmed-local --checked` mit derselben geprüften
Standardeingabe. Es gibt keine automatische Suche nach anderen Servern
und keinen Ersatz über Cloud-Dienste.
