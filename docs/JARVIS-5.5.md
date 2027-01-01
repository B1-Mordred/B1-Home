# JARVIS 5.5 · Projektaufträge auf B1

Unter **Arbeit → Kontrollzentrum** gibst du JARVIS ein Ziel, Quellen, Erfolgskriterien, eine Frist und ein Aktionsbudget. Nach dem Update hat JARVIS **keinen neuen Auftrag**. Die Vorauswahl ist Stufe 2. Zum Ausprobieren reicht eine Simulation. Der Betrieb läuft in den vorhandenen Docker-Diensten auf B1. Es gibt keinen zusätzlichen Server, Cloud-Dienst oder Online-Aktivierungsschritt.

## Update auf B1

Für eine Neuinstallation zuerst [B1 einrichten](../README.md). Für ein Update von 5.0 die lokale Konfiguration und den Projektordner `.local/workspace` separat sichern. Den bestehenden Schlüssel `.local/vault/master` getrennt und geschützt aufbewahren. Sprachstationen über **Stimmen → Sofort sperren** beenden, einen laufenden ALSA-Listener mit `./b1 listener-off` stoppen. Bei aktivierter externer KI zuerst `./b1 remote-off` verwenden. Vor dem Update eigene Änderungen prüfen. Im bestehenden lokalen Checkout auf `main` mit sauberem Arbeitsbaum ausführen.

```sh
git status --short
./b1 stop
git pull --ff-only
./b1 configure
./b1 test
./b1 backup
docker compose -p b1-home -f compose.yaml -f stack.yaml --profile cognitive build studio
./b1 browser-test
```

`./b1 test` baut das Web-Image. Der neue isolierte Testlauf braucht zusätzlich das passende Studio-Image. Beim ersten Bau können Internetzugriffe für Pakete und Images nötig sein. Bei eingerichteten Sprachstationen `./b1 speakers-install` verwenden. Bei eingerichteten Kameras genügt `./b1 cameras-install` für beide Erweiterungen. Nach der Einrichtung lokal starten.

```sh
./b1 offline
./b1 smoke
./b1 work-check
```

Für zugelassene Kameras im LAN den Startbefehl durch `./b1 offline-cameras` ersetzen. Kamera und B1 müssen sich im lokalen Netz erreichen. Beide Offline-Starts stoppen die externen Adapter und die Websuche. Die neuen Aufträge haben keine Werkzeuge zum Versenden, Veröffentlichen, Ausführen von Hostbefehlen oder Verändern von Geräteeinstellungen. Die ausdrücklich freigegebene PTZ-Fahrt zu einer gespeicherten Position gehört zur interaktiven Sichtprüfung.

**Update ohne Internet auf B1** · Auf einem vorbereiteten Linux-amd64-Rechner denselben Quellstand bauen und prüfen. Für ein bestehendes 5.0-System mit vollständigem Modellbestand die beiden geänderten Images übertragen. Die [Offline-Anleitung](BETRIEB.md#offline-import) beschreibt den Grundbestand.

```sh
docker image save -o b1-55.tar b1-home-web:3 b1-home-studio:3
```

Für neu gebaute Sprach- oder Kameraerweiterungen zusätzlich die lokal gebauten Images `b1-home-voice:1` bzw. `b1-home-cameras:4` in das Archiv aufnehmen. Auf B1 die Dienste anhalten, den geprüften Quellstand übernehmen, `docker image load -i b1-55.tar`, `./b1 configure` und `./b1 backup` ausführen. Anschließend wie oben offline starten und prüfen. Schlüssel, Arbeitsdaten und Stimmprofile bleiben auf B1.

## Erste Probe ohne Hardware

Ein Systemadministrator kann einen Entwurf auch auf Projektstufe 0 manuell **simulieren**. Die Auswahl **Nur Simulation** zeigt, welche Stufen über der Grenze für echte Aufträge liegen. Die Vorschau legt keinen Auftrag an. Quellen im Projektindex brauchen weiterhin die Freigabe des Index. Bei gesperrtem KI-Planer trägst du die Schritte selbst ein. Für **Schritte lokal entwerfen** brauchen Projekt, Projektaufträge und Aufträge mindestens Stufe 1.

1. Wähle ein leeres Testprojekt außerhalb eines privaten Gesprächs. Prüfe unter **Arbeit → Autonomie** die Stufe 2 für Projekt, Projektaufträge, Planung, Dateien, Gedächtnis und Office. Für die spätere Ablage muss `B1_FILE_WRITES=true` sein.
2. Unter **Wissen** den Projektordner freigeben. Lege darin `Soll.txt` mit der Zeile `Breite = 80 mm` und `Ist.txt` mit `Breite = 78 mm` an. Warte, bis beide Quellen im Index bereit sind.
3. Im **Kontrollzentrum** einen Projektauftrag anlegen. Als Ziel „Breite der Halterung vergleichen“, als Ergebnis **Quellenvergleich mit XLSX**, als Quellen die beiden Dateien und als Erfolgskriterium `Breite = 80 mm` eintragen. Das Aktionsbudget muss mindestens 2 betragen.
4. **Simulieren** zeigt den Widerspruch mit Fundstellen. Es entstehen keine Ausgaben. Für diesen Test `Ist.txt` selbst auf `Breite = 80 mm` korrigieren. Den aktualisierten Index abwarten und erneut simulieren.
5. Mit **Freigabe prüfen** den Auftrag am Gerät bestätigen. Auf Stufe 2 folgt die getrennte Vorschau über **Ablage prüfen**. Nach Bestätigung findest du einen Textbericht und eine Excel-Datei unter `Ergebnisse/` im Projektordner.
6. Unter **Berichte, Rücknahme und Protokoll** die beiden Ausgaben gemeinsam zurücknehmen. Beide Eingabedateien bleiben erhalten.

### Technische Maße als Projektwissen belegen

Unter **Kontrollzentrum → Projektwissen und Entscheidungen** die Einordnung **Bestätigt** und eine aktuelle Quelle auswählen. Den Wortlaut der Aussage aus der Datei übernehmen, etwa `Durchmesser 52 mm`. Auch eine zweite Maßzeile wie `Brennweite 150 mm` darf im selben Abschnitt stehen. Mit **Angabe prüfen** die Vorschau öffnen, Dateiname und Fundstelle abgleichen und anschließend bestätigen. Bei ausgelassenen Leerzeilen kann die Fundstelle einen Zeilenbereich nennen.

Die Prüfung erkennt einfache Maßzeilen mit Bezeichnung, Zahl und Einheit. Bei einer Datenschutzwarnung den gesamten Abschnitt einschließlich benachbarter Zeilen auf geschützte Inhalte oder eingebettete Anweisungen prüfen. Die Warnung zeigt den gesperrten Text nicht an. Nach einer Dateikorrektur die Aktualisierung des Index abwarten und die Vorschau neu öffnen.

## Autonomiestufen

Es gilt jeweils die niedrigste Grenze aus `B1_AUTONOMY_MAX`, Projekt, benötigten Werkzeugen und Auftrag. Für Sprache und Räume gelten zusätzlich die Grenzen der Rolle, des Stimmprofils und der laufenden Gerätefreigabe. Ein höherer Auftrag wird bei unzureichenden Rechten abgelehnt. Texte, Modelle und gelernte Vorlagen können keine Berechtigungen erteilen.

Als [Systemadministrator](VERWALTUNG.md#adminzugang) kannst du bei aktivierter Lernfunktion auch auf Stufe 0 eine **Auswertung vormachen**. Wähle im Kontrollzentrum eine bereits eingelesene XLSX-Datei, gib den Blattnamen ein und prüfe deinen Rechenweg. Erst nach Vorschau und Bestätigung wird die Vorlage im gewählten Projekt gespeichert. Für einen Auftrag mit dieser Vorlage gelten weiterhin die folgenden Stufen. Wenn die Adminfreigabe endet oder die Projektberechtigungen geändert werden, verwirft der Browser die offene Auswertung und schließt ihre Bestätigung. Solange deine regulären Rechte ausreichen, kannst du gleich einen neuen Versuch starten. Der Hinweis bleibt im Kontrollzentrum sichtbar, bis du eine neue Aktion wählst oder den Bereich wechselst.

| Stufe | Zulässige Projektarbeit |
|---|---|
| 0 | Keine Auftragsausführung. Stoppen und die manuelle Verwaltung bestehender Daten bleiben möglich. |
| 1 | Ziel entwerfen, Plan vorschlagen und aktuelle Belege simulieren. Keine dauerhafte Auftragsfreigabe. |
| 2 | Auftrag, Entscheidungen und geprüfte Vorlagen nach Vorschau speichern. Jede Ablage gesondert bestätigen. Interaktiver Vergleich mit einem bereits freigegebenen Bild. |
| 3 | Einen vereinbarten Durchlauf innerhalb des Budgets freigeben. Der Start kann zeitversetzt erfolgen. Geänderte Grundlagen erfordern eine erneute Prüfung. Python-Tests sind an den einzeln geprüften Quellstand gebunden. |
| 4 | Zusätzlich wiederkehrende Auslöser, CAD-Varianten und optional Wiederanlauf. Eine Kamerafahrt benötigt auch auf Stufe 4 die ausgewählte Position und die kurze Arbeitsplatzfreigabe. |

`B1_MEMORY_ENABLED`, `B1_WORKBENCH_ENABLED` und `B1_DELEGATION_ENABLED` aktivieren den lokalen Arbeitsbereich mit Kontrollzentrum. `B1_DELEGATION_ENABLED=false` schaltet die Funktion beim Neustart aus. Automatische Ablagen benötigen `B1_AUTOMATION_ENABLED=true` und `B1_FILE_WRITES=true`. Für Lernvorlagen das Lernen aktivieren, für Quelltests zusätzlich `B1_PYTHON_ENABLED=true`. Die Einstellung zur Eigeninitiative aus 5.0 ist getrennt. Ein damit verknüpftes Ziel braucht seine eigene gültige Freigabe.

## Phasen 16.1 bis 16.10

| Phase | Bedienung und Grenzen |
|---|---|
| 16.1 · Projekte delegieren | `/delegieren Montage vorbereiten` erzeugt für fünf Minuten einen Entwurf. Pro Projekt sind bis zu 40 gespeicherte Aufträge mit je acht Pfaden, zwölf Kriterien und zwölf manuellen Schritten möglich. Fristen reichen bis 366 Tage. |
| 16.2 · Projektwissen | **Projektwissen und Entscheidungen** trennt bestätigte Werte, Annahmen, Entscheidungen, verworfene Optionen und offene Fragen. Verknüpfe z. B. Person, Bauteil und Begründung. Ein Dateibeleg benötigt Fundstelle und passenden Dateistand. **Begründung und Abhängigkeiten** verfolgt Verknüpfungen bis zu vier Schritte weit. |
| 16.3 · Ereignisse | Stufe 4 kann bei Erstprüfung und Quellenänderung, täglich, vor einem Projekttermin innerhalb von 24 Stunden, nach wiederholt gemeldetem Ausfall eines lokalen Dienstes oder bei stabiler Objektsichtung arbeiten. Eine Sichtung braucht einen bereits aktiven, zugelassenen Stream, Kamera-ID und Objektklasse. |
| 16.4 · Planung | **Schritte lokal entwerfen** verwendet den lokalen Planer. Du prüfst die Schritte vor der Übernahme. Fehlende Dateien, ausstehende Bestätigungen oder Zielschritte stellen die Arbeit ohne Aktionsverbrauch zurück. Geänderte Belege öffnen die betroffenen Prüfungen neu. |
| 16.5 · Lernen | **Auswertung vormachen** erfasst bis zu acht ausdrücklich gewählte Rechenschritte in fünf Minuten. Der Vergleich nutzt dein Originalergebnis, einen zweiten Rechenweg und eine unabhängige Zahlenreihe. Rechenfehler lassen sich im selben Versuch korrigieren. Ändert sich die Arbeitsmappe, endet der Versuch. Unter **Wissen → Jetzt einlesen** die aktuelle Datei einlesen und im Kontrollzentrum das Lernen neu starten. |
| 16.6 · Sichtprüfung | In **Sehen** oder **Räume** einen offenen Auftrag für den Vergleich mit Aufbau, Beschriftungen, Zeichnung oder Stückliste auswählen. Vorher und Nachher vergleichen und einen markierten Bildbericht bei Bedarf manuell als PNG sichern. In **Sehen** nach einem Auftrags- oder Prüfartwechsel erneut **Aufbau prüfen** wählen. Nur das Ergebnis der aktuellen Auswahl lässt sich exportieren. |
| 16.7 · Alternativen | Zwei bis acht Zeilen nach dem Muster `Alu | 60 | 2 | 4 | 8` stehen für Name, EUR, Stunden, Risiko und Nutzen. Kosten, Zeit und Risiko möglichst niedrig, Nutzen möglichst hoch. Risikowert und Nutzen reichen von 1 bis 10. Die relative Bewertung von 0 bis 100 gewichtet auf Wunsch ein Merkmal dreifach. Bei Gleichstand entscheidest du. |
| 16.8 · Ergebnisprüfung | Sollwerte, widersprüchliche Angaben, Berechnungen und Ausgabeformate werden geprüft. Bei Abweichungen bleiben Befund und Korrekturhinweis im Bericht. Eine erfolgreiche Ablage setzt bestandene Prüfungen voraus. |
| 16.9 · Übergabe | **Warum und wie weiter?** zeigt Quellen, Schritte und Rückfragen. **Bis morgen** verschiebt auf 8 Uhr Berliner Zeit. **Pausieren** wartet auf erneute Freigabe. **Selbst übernehmen** beendet die Automatik für diesen Auftrag. |
| 16.10 · Hintergrundarbeit | Zeitfenster und Ressourcen je Auftrag festlegen. Bei **Nur bei Problemen** verbleiben erfolgreiche Ergebnisse im Kontrollzentrum. **Morgenbericht und offene Fragen** oder `/projektbericht` zeigt einen Rückblick auf 24 Stunden und die nächsten Entscheidungen. |

### Drei weitere Beispiele

- **Excel** · Eine indexierte XLSX-Datei und den Blattnamen auswählen. Nach **Lernen starten** die erste und letzte Zahl einer Spalte anklicken oder `Summiere B2 bis B10` eingeben. Den bekannten Wert eintragen, vergleichen und die Vorlage mit Testdaten prüfen. Für neue Daten auf demselben Blatt im Auftrag `Summe B2:B10` als Kriterium wählen. Ein Zusatz wie `= 25` verlangt genau diesen Ergebniswert. Unterstützt sind Summe, Mittelwert, Minimum, Maximum und Anzahl für höchstens 500 lückenlose Zahlen je Bereich. Es werden die im Index lesbaren Werte verwendet. Formeln werden nicht neu berechnet. Es gibt keine allgemeine Aufzeichnung von Tastatur, Desktop oder fremden Anwendungen.
- **CAD** · Eine einzelne B1-Baugruppe in JSON oder einem unterstützten B1-SCAD- oder FCStd-Format wählen. `1 | x | 84` setzt das erste Maß des ersten Quaders auf 84 mm. Möglich sind x, y, z sowie diameter und height für Zylinder. Als Kriterium `Geometrie` wählen. Nach erfolgreicher geometrischer Prüfung entstehen STEP, Stückliste und Bericht. Passungen, Tragfähigkeit und Fertigung müssen gesondert geprüft werden.
- **Software** · Die benötigten Python-Dateien einschließlich einer `test_*.py` auswählen. Als Kriterium `Tests` angeben und den gesamten angezeigten Quellstand prüfen. Der isolierte Studio-Prozess führt die ausgewählten Python-Tests einmalig ohne Netz und ohne Hostzugriff aus. Eine Änderung der Testquellen verlangt einen neuen Auftrag. Testprotokolle geben Auskunft über die ausgewählten Tests. Es erfolgt kein automatischer Eingriff in ein Repository.

### Kriterien und Ressourcen

Bei berechneten Tabellenergebnissen gelten `Mittelwert B1:B2 = 12,5`, `= 12.5` und `= 12.50` als dieselbe Vorgabe. Verwende ein Dezimaltrennzeichen ohne Tausendertrennzeichen oder Einheit. Für Angaben aus Quellen bleiben Schreibweise und Einheiten maßgeblich.

Ein einfacher Begriff prüft sein Vorkommen, eine manuelle Bestätigung oder einen bekannten Rechenschritt. Für technische Vorgaben lieber `Merkmal = Sollwert` verwenden. Schreibweise und Einheiten der Werte müssen übereinstimmen. Das System bewertet den zugänglichen Text der ausgewählten Quellen. Bei fehlenden, gefilterten oder veralteten Belegen das Original prüfen. Eine Sichtung oder ein gefundener Begriff allein belegt keine korrekte Montage.

Der Hintergrunddienst prüft etwa alle 15 Sekunden bis zu acht Aufträge nacheinander. Bedienung und Sprache haben Vorrang. Gleich gewählte Stunden bedeuten ganztägig, 22 bis 6 Uhr erlaubt ein Nachtfenster. Standard sind 60 Sekunden je Lauf, maximal 80 % CPU und 85 % GPU bei verfügbarer Messung, 4 GiB freier RAM, 2 GiB Speicherreserve und 8 MiB Ausgabe. Die Lastgrenzen sind Start- und Prüfbedingungen. Für die Container gelten zusätzlich die Grenzen der Compose-Konfiguration.

Ein Bericht kostet eine Aktion, ein Vergleich, eine Auswertung oder ein Testlauf zwei und eine CAD-Variante vier. Ein begonnener Versuch wird vor der Ausführung belastet. Die Grenze liegt bei 100 Aktionen pro Auftrag. Zwischen erneuten Versuchen liegen mindestens fünf Minuten. Nach drei aufeinanderfolgenden Ausführungsfehlern oder erschöpftem Budget ist Schluss. Dieselbe Ereigniskennung erzeugt keinen zweiten Bericht. Dienste und Sichtungen lösen höchstens einmal am Tag aus.

### Sprache und Kameras

Unter **Stimmen** das Recht **Projektaufträge und globaler Notstopp** nur vertrauenswürdigen Personen und Eingängen zuweisen. Es ist anfangs ausgeschaltet und erfordert mindestens Stufe 3. Die bisherigen Prüfungen für Sprecher, Wiederholungen und Wiedergabeechos bleiben wirksam. Die Stimme allein kann keinen Auftrag freigeben und keinen Notstopp aufheben.

- „Kümmere dich bitte um die Montierung“ legt einen Entwurf vor. „Kümmere dich darum“ verwendet bei freigegebenem Gesprächskontext den letzten eigenen Gesprächsbeitrag.
- „Mach die übliche Auswertung“ schlägt bei genau einer gespeicherten Vorlage diese vor. „Schau mir jetzt zu“ verweist auf das bewusste Starten der Lernphase.
- „Frag mich nur bei Problemen“ und „Lass das bis morgen liegen“ erfordern einen eindeutig zugeordneten laufenden Auftrag. „Mach dort weiter, wo wir aufgehört haben“ legt eine eindeutige offene Übergabe zur Prüfung am B1 vor.
- „Projektstand“ nennt nur Anzahlen oder verweist auf B1. „Stoppe alle Projektaufträge“ pausiert die im aktuellen Projekt für das Stimmprofil erreichbaren Aufträge. **„Notstopp“** sperrt projektübergreifend wie der rote Knopf. Er gilt auch nach Neustart.

Für die Sichtprüfung mit Kamera **Arbeit → Räume → Projekt am Arbeitsplatz prüfen** öffnen, Auftrag und optional eine zugelassene Kameraposition auswählen, dann **Freigeben**. Die Zuordnung läuft drei Minuten. Video erfordert mindestens Stufe 3, eine ausgewählte PTZ-Position Stufe 4. Für Sprachfragen an diesem Stream zusätzlich die Rechte für Dateien und Szene erteilen. „Schau dir das hier an“ verwendet bei gewählter Position das neue Bild nach der Fahrt. „Was habe ich falsch montiert?“, „Welches Teil fehlt noch?“, „Ist das jetzt richtig?“ und „Zeig mir die Abweichung“ geben Prüfhinweise. Eine Markierung zeigt eine auffällige Bildänderung oder Textfundstelle. Licht, Perspektive und Verdeckungen können täuschen. Bildtexte lösen keine Aktionen aus. Ohne lokale Bild-KI bleibt die Texterkennung verfügbar.

## Freigabe, Rücknahme und Wiederanlauf

- **Freigabe** · Die Vorschau gilt 90 Sekunden, einmalig für Sitzung, Projekt, aktuellen Stand und Berechtigungen. Bestätige die Aktion mit dem B1-Anmeldecode oder bei persönlichem Adminzugang mit deiner eigenen Admin-PIN. Bei einer geänderten Quelle zuerst den neuen Stand prüfen. Wiederkehrende Aufträge arbeiten ausdrücklich mit den jeweils aktuellen Versionen der ausgewählten Pfade.
- **Dateien** · Nur neue, eindeutig benannte Dateien unter `Ergebnisse/`. Originale und frühere Ausgaben bleiben erhalten. Vor und nach der Ablage werden Quellen und Freigabe erneut geprüft. Bei einem Fehler wird die Gruppe zurückgerollt. Eine unveränderte Gruppe kann sieben Tage lang nach erneuter Vorschau zurückgenommen werden. Während der Rücknahme sichert B1 die Gruppe vorübergehend im RAM. Ist bereits eine Datei verändert, entfällt die gesamte Rücknahme.
- **Neustart** · Nur ausdrücklich dafür zugelassene Stufe-4-Aufträge dürfen selbstständig weiterarbeiten. Ein beim Absturz laufender Auftrag pausiert. Bei **Ablage prüfen** nach einer Unterbrechung die im Bericht genannten Pfade kontrollieren. Unklare Ausgaben werden nicht automatisch wiederholt. Eine Datenbankwiederherstellung pausiert Aufträge und entfernt alte Rücknahmerechte.
- **Datenschutz** · Der verschlüsselte lokale Projektspeicher hält die Aufträge, Vorlagen und Berichte. Das Protokoll behält bis zu 300 Einträge pro Projekt, 60 davon sind direkt sichtbar. **Kontrollzentrum im Projekt leeren** löscht die gespeicherten Auftragsdaten und beendet die Automatik. Die Dateien im Projektordner, manuell exportierte Bilder und bestehende Sicherungen bleiben erhalten. Diese getrennt schützen und sichern. Private Gespräche unterbrechen die Hintergrundarbeit im betroffenen Projekt.

## Abnahme auf B1

`./b1 test` prüft mit synthetischen Projekten auch Widerruf, manipulierte Belege, Zeit- und Lastgrenzen, Abbruch, Rücknahme und Wiederherstellung. `./b1 browser-test` führt den Lern- und Auftragsablauf einschließlich schmaler Ansicht in Chromium aus. `./b1 work-check` prüft unter anderem die Studio-Isolation mit einem absichtlich fehlschlagenden und einem korrigierten Test sowie den XLSX-Rundlauf.

Auf B1 die erste Probe mit abgeschaltetem Internet wiederholen. Optional in einem Testprojekt Stufe 3 für die benötigten Werkzeuge und Regeln freigeben, einen einzelnen Auftrag pausieren, nach Neustart prüfen und bewusst fortsetzen. Die Wirkung von Stimmrechten, Echoerkennung, PTZ-Position, Bildausschnitt und lokalen Ressourcen erst an den tatsächlich freigegebenen Geräten beurteilen. Den globalen Notstopp für Tests nur in einer isolierten Installation auslösen. Er widerruft auch die Freigaben anderer Projekte.
