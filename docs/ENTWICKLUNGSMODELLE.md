# Lokale Entwicklungsmodelle

Die [Entwicklungsaufträge](../AGENTS.md) funktionieren vollständig ohne
Modell. Eine Empfehlung in `claim` startet keine Inferenz. Die CLI kann
bei gesonderter Freigabe zur Rolle `tests` oder `review` genau einen
Hinweis einholen. Die produktive Modellsteuerung von JARVIS bleibt davon
unabhängig.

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
  "p40_worker": "demo-worker",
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
eingeben. Die CLI speichert ihn nicht. `status` fragt den Katalog ab.
`models` enthält zulässige B1-Routen, `blocked` erklärt Ablehnungen und
`synthetic_only` enthält gegebenenfalls die P40-Route. `loaded: null`
bedeutet unbekannt. Für `--ready` sowohl die vollständige Referenz
`ALIAS=ID@VERSION` als auch die tatsächliche freie Belegung prüfen.

| Alias | Zugelassener Einsatz |
| --- | --- |
| `qwen4-35b-a3b-strata-compact` | B1 über Strata, 32 768 Token und exakt bestätigte Version |
| `mistral5-nano-mxfp4-eval` | Auf B1 über LocalAI bei eindeutiger B1-Zuordnung, auf P40 ausschließlich die festen synthetischen Fälle |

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
Zuteilung entscheidet der Hub. P40 erhält weder Code noch freie Texte.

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
