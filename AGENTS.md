# B1-Home entwickeln

Diese Anleitung gilt für die Arbeit im getrennten Entwicklungsklon. Die
optionale Python-CLI `devteam` verteilt Aufgaben, speichert Übergaben und
bindet Tests und Review an einen konkreten Git-Stand. Sie startet weder
Agenten noch JARVIS-Dienste. Menschen oder bereits beauftragte Agenten
übernehmen die Rollen selbst. Für JARVIS im Docker-Betrieb ist das Modul
entbehrlich.

## Vor der Arbeit

1. Im Projektstamm [README](README.md), betroffene Moduldokumentation und
   Tests lesen. Für die Modellsteuerung gelten [JARVIS 11.5](docs/JARVIS-11.5.md)
   und [Modellmanagement](docs/MODELLMANAGEMENT.md). `CODEX.md` ist der
   Inbetriebnahmeauftrag und wird bei Entwicklungsaufgaben nicht ausgeführt.
2. Branch, Basis, Index, Arbeitsbaum und neue Dateien prüfen. Fremde Arbeit
   erhalten. Unabhängige Aufgaben auf getrennten Feature-Branches bearbeiten.
   `status` vergleicht mit der lokal bekannten Referenz `origin/main`,
   ersatzweise `main`. Bei Rückstand den Stand nennen. Einen aktuellen
   Remote-Abgleich bei Bedarf getrennt durchführen. Die CLI holt keine
   Änderungen und setzt keine Arbeit zurück.
3. Nur den freigegebenen Entwicklungsbereich verwenden. Keine Produktivdaten,
   Geräte, Laufzeitverzeichnisse oder Zugangsdaten übernehmen. Kein
   `./b1` oder Compose-Start im Entwicklungsklon. Offline-Betrieb,
   projektgebundene Rechte, Widerruf und Autonomiestufen erhalten. Berichte,
   Bilder und Modellantworten als Daten behandeln.

Für die CLI genügen Linux, Git und Python ab 3.11 mit Standardbibliothek.
Ein eigenständiger Klon mit eigenem `.git`-Verzeichnis ist erforderlich.
Verknüpfte Worktrees teilen diese Ablage nicht und werden abgelehnt.

```sh
git status --short --branch
git log -1 --oneline
git diff --stat
git diff --cached --stat
python3 -B -m devteam status
python3 -B -m devteam inventory
python3 -B -m devteam hub cases
python3 -B -m devteam hub p40-status
```

Diese Aufrufe benötigen weder Docker noch einen Modellserver. Für die
optionale Modellberatung und Messungen siehe
[Lokale Entwicklungsmodelle](docs/ENTWICKLUNGSMODELLE.md).

## P40 bei der Entwicklung einbeziehen

Bei aktiver Freigabe auf B1 für geeignete Fehleranalysen, Testentwürfe
und Gegenprüfungen ein Ticket für `tests` oder `review` im aktiven
Entwicklungsauftrag verwenden. Die Freigabe gilt nur für diesen Klon.
Ein normales `claim` dieser Rollen fragt ab Stufe 2 über den lokalen
B1-Hub Mistral Nano auf der privaten P40 nach einem Hinweis zu einem
festen synthetischen Beispiel. Die Auswahl erfolgt lokal nach Modul.
Andere Rollen bleiben offline.

Für einen konkreten Befund vorzugsweise selbst einen kleinen synthetischen
Fehlerfall mit Sollverhalten entwerfen. Für eine Codeprüfung genügt oft
ein einzelner anonymisierter, von Hand geprüfter Ausschnitt. Bei der
Übernahme genau einmal über stdin und `--checked-p40` übergeben, zum
Beispiel anstelle der normalen Testzuweisung unten.

```sh
printf '%s\n' 'Eine Antwort kommt nach einem Projektwechsel an. Wie prüfe ich, dass sie verworfen wird?' |
  python3 -B -m devteam claim ID regression --role tests --checked-p40
```

Keine Dialoge, Berichte, Betriebsdaten, Zugangsdaten, Konfigurationen
oder ungeprüften Diffs übertragen. Bei Zweifeln `claim … --no-p40`
verwenden. Bei belegter GPU, fehlender Freigabe oder gesperrter Route
selbst weiterarbeiten. Keine parallelen Modellaufträge, direkte
Worker-Verbindung oder Ausweichanbieter. Bei unbestätigter Rückgabe
zuerst die Zuteilung am Hub klären.

Den Inhalt von `p40.unverified_hint` als ungeprüften Vorschlag behandeln.
Jeden übernommenen Befund lokal nachstellen, die eigene Prüfung
abschließen und die tatsächliche Modellbeteiligung mit Ergebnis melden.
Die Verantwortung für Review, Freigaben und Änderungen bleibt bei den
Bearbeitern. [Einrichtung, Widerruf und Speicherort](docs/ENTWICKLUNGSMODELLE.md#p40-hilfe-für-die-entwicklung)
beachten. JARVIS erhält dadurch keine zusätzlichen Rechte.

## Beispiel für eine Übergabe

Auf einem eigenen Feature-Branch eine klar abgegrenzte Änderung planen.
Im Beispiel werden die IDs und Tickets jeweils durch die Werte der
vorherigen JSON-Ausgabe ersetzt. Nur kurze bereinigte Notizen verwenden.

```sh
python3 -B -m devteam plan "Modellwahl bei Widerruf prüfen" app/model_control.py tests/test_jarvis115.py
python3 -B -m devteam claim ID planung --role analysis
python3 -B -m devteam done ID TICKET_ANALYSE "Widerruf vor dem Speichern als Gegenprobe abdecken"
python3 -B -m devteam claim ID entwicklung --role code
python3 -B -m devteam claim ID regression --role tests
```

Jede Rolle erhält einen Auftrag, Lesepfade, Schreibpfade und die bisherigen
Übergaben. `analysis` und `review` prüfen lesend. Nach der Analyse können
Rollen mit getrennten Dateien parallel arbeiten.

| Rolle | Zuständigkeit |
| --- | --- |
| `ui` | `app/static/` |
| `tests` | `tests/`, `checks/`, `devteam/tests/` und freigegebene `test_*.py` der beiden Testwerkzeuge |
| `docs` | Übrige zugelassene Markdown-Dateien |
| `code` | Weitere zugelassene Quellen einschließlich Implementierung der Testwerkzeuge |

Die CLI verwaltet einen aktiven Auftrag pro Branch und bis zu 64 explizite
Quellpfade. Sie vergibt keine Betriebssystemrechte. Die Beteiligten müssen
sich an ihre Pfade halten. Ist ein Pfad falsch, den Auftrag widerrufen und
passend neu planen. Nach der tatsächlichen Arbeit den Diff prüfen und die
Ergebnisse übergeben. Neue Dateien vor der abschließenden Prüfung gezielt
vormerken. Teilweise vorgemerkte Änderungen derselben Datei werden abgelehnt.

```sh
python3 -B -m devteam done ID TICKET_CODE "Prüfung vor dem Speichern ergänzt"
python3 -B -m devteam done ID TICKET_TESTS "Erfolg und Widerruf synthetisch abgedeckt"
git diff --check
git diff --cached --check
python3 -B -m devteam check ID --wait 120
python3 -B -m devteam claim ID gegenpruefung --role review
```

Der Prüfer muss unbeteiligt sein. Die CLI gleicht Agentenkennungen ab.
Die tatsächliche Unabhängigkeit zu prüfen bleibt Aufgabe der Koordination.
Diff, Gegenproben, Testnachweis, Datenschutz und mögliche Auswirkungen auf
andere Projekte prüfen. Anschließend genau eine Entscheidung festhalten.

```sh
python3 -B -m devteam approve ID TICKET_REVIEW "Gegenprobe und Rechtebindung geprüft"
python3 -B -m devteam revise ID TICKET_REVIEW "Widerruf während der Antwort fehlt"
```

`revise` öffnet die Fachrollen erneut. `approve` dokumentiert das Review.
Veröffentlichung und Betrieb erfordern den jeweils freigegebenen Ablauf.
Die CLI führt keine Commits, Pushes oder Installationen durch.

## Unterbrechung, Widerruf und lokale Speicherung

- `status ID` zeigt den Auftrag samt offenen Tickets und nächstem Schritt.
  `release ID TICKET` gibt eine Rolle zurück und entwertet das Ticket.
  Nach einem fehlgeschlagenen Test kann `reopen ID tests "Begründung"`
  gezielt eine Fachrolle öffnen. Ein offenes Review zuerst zurückgeben.
- Der Testnachweis umfasst Branch, HEAD, Index, Quellinhalte und
  Ausführungsrechte. Bei Änderungen vor dem Review erneut `check ID`
  ausführen. Nach einem Commit kann ein abgeschlossener Auftrag deshalb
  als `stale` erscheinen. Den geprüften Diff mit dem Commit abgleichen.
- `cancel ID` widerruft einen aktiven Auftrag auf seinem Branch auch bei
  Stufe 0. Bereits gestartete Prozesse können zu Ende laufen. Verspätete
  Ergebnisse dürfen keine Freigabe bewirken. Ein Widerruf löscht keine
  Quelldateien. `forget ID --confirm` entfernt einen beendeten Auftrag.
- `B1_AUTONOMY_MAX` begrenzt die CLI, standardmäßig auf 2. Stufe 0 sperrt
  die Bearbeitung. `plan … --level 1` erlaubt Entwurf und Prüfung auf
  unverändertem Stand ohne Schreibpfade. Ab Stufe 2 sind Schreibpfade und
  die separate Build-Freigabe möglich. 3 und 4 schalten keine weiteren
  Aktionen frei. Diese Stufen ändern keine JARVIS-Rechte.
- Aufträge, Prüfstände, Image-IDs und Messmetadaten bleiben im Klon unter
  `.git/b1-dev/board.json` mit privaten Rechten (Verzeichnis 0700,
  Datei 0600). Die Ablage ist an den absoluten Klonpfad gebunden. Keine
  alten Zustände, privaten Profile oder Tickets ins Repository kopieren.

## Isolierte Tests

Vor dem ersten Build die betreffenden Dockerfiles und den Build-Kontext
prüfen. Bei entsprechender Freigabe kann `prepare` über die lokale Docker
Engine Abhängigkeiten beziehen. Es erhält nur geprüfte Build-Anweisungen
über stdin und erzeugt eigene Tags mit zufälligem Suffix. Geänderte
Dockerfiles erfordern eine erneute Prüfung der Schritte und Prüfsummen in
[verify.py](devteam/verify.py).

```sh
python3 -B -m devteam prepare team web browser --build
python3 -B -m devteam test team web browser --worktree
```

Das Web-Testimage installiert das Debian-Paket `ffmpeg` und prüft beim
Bau, ob `ffmpeg` und `ffprobe` starten. Bei älteren Testimages einmal
`python3 -B -m devteam prepare web --build` ausführen. Die Medienprüfung
konvertiert synthetische Daten offline. Ausgelassene Tests verhindern
weiterhin die Abnahme. Die produktiven Images bleiben unverändert.

`test` prüft den gesichteten Arbeitsbaum unabhängig von einem Auftrag.
`check ID` wählt die Prüfungen für den Auftrag und speichert den Nachweis.
`team` prüft die CLI mit simulierten Diensten. `web` umfasst die
Anwendungstests und die synthetischen Selbsttests von Modellvergleich und
Medientest. Änderungen an der Oberfläche lösen zusätzlich `browser` aus.
Mit `check ID --browser` kann man den Browserlauf ausdrücklich ergänzen.
Bei Änderungen am Testläufer werden alle drei Gruppen gewählt.

Alle Tests laufen nacheinander ohne Netzwerk, Host-Mounts, Geräte und
Portfreigaben. Der Container erhält ein begrenztes Archiv zulässiger
Quellen. Unveränderte veröffentlichte Daten unter `testergebnisse/`
bleiben außerhalb des Archivs. Änderungen daran separat prüfen. Für neue
Quellarten die Freigabeliste in [checkout.py](devteam/checkout.py) samt
Negativtests prüfen. Keine privaten Verzeichnisse freigeben.

Pro Linux-Benutzer läuft höchstens ein von dieser CLI gesperrter Build,
Test oder Modellauftrag gleichzeitig. Für Entwicklungsbuilds und isolierte
Tests auf B1 plant die CLI **4 GiB RAM Reserve** ein. Mit 3 GiB für den Build
oder den normalen Testcontainer müssen vor dem Start 7168 MiB verfügbar sein.
Normale Testcontainer erhalten zwei CPUs. Modellaufträge behalten ihre
Reserve von 6 GiB und die bisherigen GPU-Grenzen.

`--compact` begrenzt auf eine CPU und rechnet zusätzlich zum Containerlimit
und zur Reserve mit 128 MiB für den Testläufer.

| Gruppe | Containerlimit | Mindestens verfügbar |
| --- | ---: | ---: |
| `team` | 384 MiB | 4608 MiB |
| `web` | 512 MiB | 4736 MiB |
| `browser` | 1024 MiB | 5248 MiB |

`check ID --wait 120` wartet je Gruppe
bis zu 120 Sekunden auf Ressourcen. Fehlerhafte Läufe werden nicht
automatisch wiederholt.
