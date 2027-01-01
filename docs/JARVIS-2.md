# JARVIS 2.0 auf B1

Die auf diesen Funktionen aufbauenden Phasen 11 und 12 sind in [JARVIS 3.0](JARVIS-3.md) beschrieben.

Das Notebook stellt Modelle, Gedächtnis, Ausführung und Bedienoberfläche bereit. Im Normalbetrieb sind kein P40-Server, kein Netzlaufwerk und kein externer KI-Zugang nötig. Der lokale Router verwendet die B1-Hub-Schnittstelle. Für die optionale öffentliche Recherche benötigt nur der Lesedienst eine Internetverbindung. Der optionale GitHub-Adapter bleibt ausgeschaltet.

## Installation und Aktualisierung

Für eine Neuinstallation [README](../README.md) und [CODEX.md](../CODEX.md) verwenden. Für ein bestehendes System lokale Änderungen erhalten, aktive Aufträge abschließen und den bisherigen Stand sichern. Eine Sicherung mit einem älteren Stand kann Klartext enthalten. Das aktualisierte Web-Image heißt `b1-home-web:3`. Ohne dieses Image startet der neue Sicherungsdienst nicht.

```sh
git pull --ff-only
./b1 configure
./b1 test
./b1 backup
./b1 install
./b1 work-check
./b1 login
```

Bei der Umstellung eines laufenden Altsystems vor der Migration den eigenen Stack mit `./b1 stop` anhalten. Genügend freien Platz für eine vollständige Datenbankkopie und die Sicherung einplanen. Vor der ersten Migration den neu erzeugten Schlüssel separat geschützt sichern. Für die manuelle Einrichtung keine fremden Dienste ändern.

**Schlüsselverlust kann zum dauerhaften Datenverlust führen.** `.local/vault/master` enthält den zufälligen Schlüssel für die SQLCipher-Datenbanken. Er gehört auf einen getrennten, geschützten Datenträger und darf weder ins Repository noch in ein Ticket oder einen Chat. Nur Webdienst und Sicherungscontainer erhalten diese Datei als Nur-Lese-Mount. Die Verschlüsselung schützt allein kopierte Datenbanken. Wer das ganze entsperrte Benutzerkonto oder die Docker-Verwaltung kontrolliert, kann auch den Schlüssel lesen.

Beim Öffnen der Datenbanken unter `/state` wird eine ältere SQLite-Datei in eine neue verschlüsselte Datei exportiert. Der Dienst vergleicht die Tabellenumfänge, öffnet die Kopie erneut und prüft die Integrität vor dem Austausch. Bei Fehlern gibt es keinen automatischen Klartextbetrieb. Das gilt auch für den Volltextindex. Die Datenbanken für isolierte Tests mit synthetischen Inhalten dürfen außerhalb von `/state` normales SQLite verwenden.

`./b1 backup` erzeugt unter `.local/backups/<ID>` verschlüsselte Kopien von Notizen und Gedächtnis, soweit vorhanden. `secrets.sqlite` enthält Einstellungen und Dienstschlüssel. Der Hauptschlüssel ist separat aufzubewahren. Mit `./b1 restore ID` wird zunächst der aktuelle Stand gesichert. Beim Rückspielen eines Gedächtnisses gilt die jeweils niedrigere historische oder aktuelle Grenze für jedes Projekt und Werkzeug, höchstens Stufe 2. Der Notstopp bleibt erhalten. Regeln und Webbeobachtungen pausieren. Programmrechte, Freigaben zwischen Projekten und Suchindizes für Arbeitsordner müssen neu freigegeben werden. Aktuelle Gerätebindungen und ausstehende Löschungen haben Vorrang. Alte Einstellungen und Dienstschlüssel werden nur über `./b1 backup-recover ID` in einen separaten, inaktiven Ordner geschrieben. Die laufende Konfiguration bleibt erhalten. Siehe [Updatesicherung und Rückweg](UPDATESICHERUNG.md). Beobachtungen bei Bedarf löschen und neu einrichten. Vor dem Neustart lokale Einstellungen und Ziele prüfen. Das Wiederherstellen eines alten Standes kann gelöschte Angaben wieder sichtbar machen.

Originaldateien und Berichte unter `.local/workspace`, aktive Dienstschlüssel, Modellablagen, ältere Sicherungen sowie Testprotokolle sind von der Datenbankverschlüsselung ausgenommen. Das Löschen einer Datei garantiert keine physische Entfernung auf dem Datenträger. Ein verschlüsseltes Benutzerlaufwerk bleibt sinnvoll.

## Autonomie im Arbeitsbereich

Die [lokale Einrichtung auf Stufe 4](WERKZEUGSTUFEN.md#lokale-einrichtung-auf-stufe-4) hat eine eigene Bestätigung. Sie erlaubt es, Geräte und lokale Profile vorzubereiten. Die Ausführungsgrenzen für JARVIS bleiben dabei unverändert. Für die [Bedienung und Automatik](WERKZEUGSTUFEN.md#bedienung-und-automatik) gibt es je Gerät und Zugang eine eigene, widerrufbare Freigabe.

**Arbeit → Autonomie** zeigt die Projektstufe und die einzelnen Werkzeuggrenzen. Änderungen erfordern eine Vorschau, die aktive Besitzersitzung und die erneute Eingabe des lokalen Anmeldecodes. Der wirksame Wert ist das Minimum aus `B1_AUTONOMY_MAX`, Projekt, betroffenem Werkzeug und gegebenenfalls Auftragsgrenze. Neue Projekte, Werkzeuggrenzen und Aufträge beginnen auf Stufe 2. Eine höhere Projektstufe allein genügt also nicht. Die [Übersicht für alle 41 Werkzeuge](WERKZEUGSTUFEN.md) zeigt Mindeststufen, Abhängigkeiten und Nebenwirkungen je Funktion.

Unter jedem Werkzeug stehen die aktuelle wirksame Stufe und bei Änderungen der Entwurf. Wähle **Grenzen prüfen** und lies vor der Bestätigung, welche Einstellungen gültig bleiben. Beim Öffnen oder Abbrechen ändern sich die Rechte nicht. Das Speichern gleicher Werte hat keine Nebenwirkungen.

Wenn die Projektstufe ab 2 gleich bleibt und du ausschließlich Werkzeuggrenzen erhöhst, prüft JARVIS die gespeicherten Optionen mit den bisherigen und den neuen Rechten. Erhalten bleibt nur, was im selben Projekt zur aktuellen Rechteversion gehört und schon vorher erlaubt war. Die heutige Projektstufe 4 belegt keine frühere Zustimmung. Eine höhere Grenze kann weitere Bedienwege erlauben. Prüfe deshalb die Vorschau und die persönlichen und gerätebezogenen Freigaben.

| Einstellung | Was bei einer reinen Erhöhung erhalten bleibt |
| --- | --- |
| [Persönlicher Lernmodus](LERNMODUS.md) | Aktueller Lauf, Restlaufzeit und gültige Browserfreigaben. Steigt die wirksame Grenze für Sprachbefehle oder erreichen Aufträge bei gewählter Schattenbewertung neu Stufe 4, endet der Lernlauf. Die Freigabe ist dann je Browser neu zu bestätigen. |
| [Standorte](STANDORT.md) | Jedes gültige Profil behält Abrufmodus, Genauigkeit, Routen und Warnungen. Gesperrte oder veraltete Profile fallen auf lokale Nutzung zurück. |
| [Arbeitszeiten und Planaktualisierung](PHASE-12.md) | Zeiten und gewählte Optionen. Eine abgewählte automatische Planaktualisierung bleibt aus. Eine gewählte Aktualisierung muss schon vorher für Kalender, Aufgaben, Regeln und Aufträge auf 4 erlaubt gewesen sein. |
| Morgenroutine | Bisherige Uhrzeit, letzter Lauf und gewählte Funktion. Für automatische Dateien müssen auch die Dateirechte bereits ausgereicht haben. |

Eine Absenkung, ein Wechsel der Projektstufe, ein Stopp oder eine Änderung mit privater Projektsitzung widerruft alle vier Gruppen. Die Standortprofile bleiben lokal gespeichert. Jede tatsächliche Änderung verwirft offene Bestätigungen, unterbricht laufende Aufträge und deaktiviert die Eigeninitiative und die Stimmprüfung. Abgelaufene oder entzogene Freigaben werden bei einer späteren Erhöhung nicht wiederhergestellt.

| Stufe | Was JARVIS ausführen darf |
| --- | --- |
| 0 · Beobachten | Chat, Lesen, lokale Auskunft und unmittelbar angeforderte öffentliche Suche. Keine neuen Lernspuren, Aufträge oder Dateiänderungen. |
| 1 · Entwerfen | Zusätzlich lokale Entwürfe, Analyseaufträge und isolierte Tests. Entwürfe und Prüfstände bleiben lokal einsehbar. |
| 2 · Kontrolliert | Explizit gestartete Werkzeuge, aktiviertes Lernen, bestätigte Zeitpläne und einzeln bestätigte Änderungen. Eine bestätigte Regel gilt für die beschriebenen Wiederholungen. |
| 3 · Rücknehmbar | Zusätzlich neue geprüfte Berichte im eigenen Projekt bei ausgewähltem Ausgabeformat. Nur im festen Unterordner `Ergebnisse` und mit einmaligem Dateinamen. |
| 4 · Erweitert | Zusätzlich automatische Wahl der Anwendung und eines eindeutig passenden, ausdrücklich erlaubten Skills für die gewählte Datei. Unterbrochene Aufträge dieser Stufe dürfen nach einem Neustart weiterlaufen. |

Ein ausdrücklich für alle Projektstufen bestätigter [systemweiter Lernmodus](LERNMODUS.md) erfasst zugelassene Dialoge auch nach einem Projektstopp. Privatmodus und Notstopp unterbrechen die Erfassung. Zum Beenden wähle **Verwaltung → Lernmodus für Dialoge → Lernmodus für ganz B1 ausschalten**.

**Projekt stoppen** setzt das aktuelle Projekt auf Stufe 0, entzieht offene Bestätigungen, stoppt die Auftragswarteschlange des Projekts und pausiert Regeln und Beobachtungen. Ein bereits ausgelöster externer Abruf lässt sich nicht zurückholen. Änderungen an den Rechten entwerten frühere Auftragsfreigaben. Lege solche Aufträge bei Bedarf neu an. Zum systemweiten Begrenzen `B1_AUTONOMY_MAX=0` bis `4` in `.env` setzen und `./b1 start` ausführen. Die eigenständigen Schalter für Dateiänderungen, Automatik, Skills, Websuche und GitHub bleiben wirksam.

Weder Modell noch Dokument oder Webseite können Rechte ändern. Freie Shell-Befehle, vom Modell bestimmte Dateipfade und beliebiger ausführbarer Code sind gesperrt. Ersetzen bestehender Dateien, Aktivieren ausführbarer Skills und GitHub-Exporte erfordern weiterhin eine ausdrückliche Bestätigung. Auch ein freigegebener Skill erhält nur Text, keine Dateien, Schlüssel oder Netzwerkverbindungen.

## Phasen 6 und 7 · Vom Auftrag zum geprüften Ergebnis

Bei „Information fehlt“ bleibt der angezeigte Schritt offen. JARVIS reicht die
Nichtantwort an keinen Folgeschritt weiter. Ergänze einen geeigneten lokalen
Beleg und starte den Auftrag erneut. Ohne lokale Belegpflicht kannst du zu
einem öffentlichen Thema eine neue Suche im Chat formulieren. Der Planer
übernimmt dafür weder die Chatfreigabe noch Angaben aus deinem Projekt.

Der Planer verarbeitet bis zu zwölf strikt vorwärts ausgeführte Teilschritte. Jeder Schritt kann frühere Ergebnisse anfordern. Bei mehr als zwölf ausdrücklich genannten Schritten lehnt er den Auftrag ab. Insgesamt warten oder laufen höchstens 20 Aufträge. Auf B1 läuft jeweils einer, mit einem Zeitlimit von 20 Minuten. Unter **Aufträge → Details** stehen Fortschritt, gewählte Modelle, Wiederholungen und Fundstellen.

Die Anwendung speichert geprüfte Zwischenergebnisse im Projekt. Bei einer Wiederaufnahme lädt sie die Belege neu und berechnet bei geändertem Kontext die Schritte nochmals. Sie prüft referenzierte Quelldateien vor Abschluss gegen ihre Prüfsummen. Eine unterbrochene Ausgabe mit reserviertem Dateinamen wird nicht automatisch wiederholt. Vergleiche bei einem Stromausfall die angezeigte Datei mit dem Projektordner.

Der Prüfpfad kontrolliert erforderliche Begriffe, Belegnummern, ausgewählte Messwerte mit Einheiten und einfache Rechnungen. Für `Berechne 17 * 6` verwendet er den lokalen Dezimalrechner. Komplexere Entwürfe erhalten einen getrennten LFM3-Prüfdurchgang ohne Werkzeuge. Bei Lücken folgen höchstens zwei Korrekturen oder Umplanungen, auch über die lokale Qwen4-Route. Die Fehlerkategorien beeinflussen weitere Aufträge derselben Art für 30 Tage. Der Status „Abgeschlossen“ beschreibt den Ablauf. Ein Hinweis „Fachprüfung offen“ kennzeichnet eine vorläufige Antwort. Die Modellprüfung kann sachliche Fehler übersehen. Eine offene Bewertung sperrt die automatische Dateiablage. Freier Programmcode in Antworten wird nicht ausgeführt.

### Einen Quellenvergleich ausprobieren

Bei einer einfachen Frage wie „Nenne den Werkstoff des Bauteils Orion mit Beleg [1].“
prüft JARVIS eine einzelne wörtliche Angabe samt Belegnummer direkt. Zusätzliche
oder abweichende Angaben lassen die Prüfung offen. Bei mehrteiligen Zielen muss
die Zweitprüfung einen Widerspruch mit einer Textstelle aus der Antwort und einem
Zitat aus dem nummerierten Beleg belegen. Fehlt der Nachweis, bleibt das Ergebnis
vorläufig. Die Projektgrenzen gelten auch für die Ablage geprüfter Ergebnisse.

1. Im neuen Testprojekt in **Werkzeuge** die Dateien `A.txt` und `B.txt` mit je einer Zeile `Breite: 9 mm` bzw. `Breite: 12 mm` anlegen.
2. Unter **Wissen** den Ordner freigeben, einlesen und die zwei Quellen prüfen.
3. Unter **Aufträge** als Ziel „Vergleiche die Breiten“ eingeben, den Vergleich aller indexierten Quellen aktivieren und XLSX wählen. Keine einzelne Eingabedatei auswählen.
4. Über **Details** die Arbeitsmappe laden oder die Ablage bestätigen. Erwartet wird eine Abweichung mit zwei Fundstellen. Die Blätter enthalten Ergebnis, Vergleich, Quellen und Schritte. Zellen werden als Text geschrieben. Die Arbeitsmappe enthält keine aktiven Formeln oder automatisch angelegten Links.

Der feste Vergleich erfasst benannte Werte wie „Gewicht ist 4 kg“, „Breite = 10 mm“, Einträge mit Doppelpunkt und zweispaltige XLSX-Zeilen. Er vergleicht Wortlaut, ohne Einheiten umzurechnen. Grenzen sind 2.000 indexierte Abschnitte, 120 Fundstellen und 120 Merkmale. Die automatische Ergebnisablage wird als Eingangsquelle für diesen Vergleich übersprungen. Für eine fachliche Einordnung freier Texte den normalen Auftrag mit Projektbelegen verwenden.

Auf Stufe 3 müssen **Aufträge**, **Dateien**, Projekt und einzelner Auftrag mindestens 3 erlauben. Das Rückgängigmachen verlangt eine Bestätigung und die unveränderte Prüfsumme. Beim Löschen des Auftrags bleibt die erstellte Datei erhalten. Browserdownloads sind davon unabhängig.

## Phase 8 · Projektgedächtnis

Unter **Wissen** erscheinen im Leerlauf verdichtete Angaben, Entscheidungen, letzte Aufträge und mögliche widersprüchliche Beziehungen. Die Suche gewichtet Texttreffer, Vektorähnlichkeit, Alter und Eingabequelle. Korrigierte stabile Angaben bleiben befristet als veraltet nachvollziehbar. Bei Fragen nach „früher“ oder „vorher“ kann JARVIS passende frühere Werte mit Datum finden. Für die Historie gilt die Frist `B1_EPISODE_DAYS`. Unter **Wissen** lassen sich frühere Werte entfernen. Einzelne Löschungen erfassen zugehörige frühere Werte und wörtliche Archivzitate. Aufträge, alte Sicherungen, Umformulierungen und bereits exportierte Berichte gesondert beachten.

Projektübergreifende Abfragen sind standardmäßig aus. Teile eine einzelne bestätigte Aussage unter **Wissen** mit einem benannten Zielprojekt. Die Verbindung ist widerrufbar und erlischt beim Ersetzen oder Löschen. Gesprächsarchive, Arbeitsordner, Zugangsdaten und Rechte werden dadurch nicht geteilt. Projekte sind Bereiche desselben Besitzers.

## Phase 9 · Getrennte öffentliche Recherche

`/web Polarlicht` liest bis zu drei Treffer. `/recherche Polarlicht` oder **Arbeit → Recherche** vergleicht bis zu drei Suchvarianten mit festen Zusätzen, sechs Treffer und zwei passende weiterführende Links auf demselben Host. Das Zeitlimit im Leser beträgt 45 Sekunden. Zwei PDF-Dateien mit jeweils höchstens 3 MiB dürfen zur Textextraktion an den isolierten, netzlosen Dokumentendienst gelangen. Gescannte PDFs ohne Textschicht können ausfallen.

Auszüge werden als Text dargestellt. Fundstellen, übereinstimmende Begriffe, Domainnamen, vorkommende Jahreszahlen, Preise, Versionen und Verfügbarkeitsangaben sind Hinweise. Ein genanntes Jahr ist kein gesichertes Veröffentlichungsdatum. Verschiedene Preise können unterschiedliche Varianten betreffen. Einzelne Quellen können falsch oder bösartig sein. Der Dienst übergibt keine Fundstellen als Anweisungen an Modelle oder Skills. Ein manuell im Browser geöffneter Link verlässt den geschützten Leser.

Einzelne Suchabfragen brauchen keine Bestätigung. Eine dauerhafte Beobachtung erfordert eine Bestätigung für den öffentlichen Suchbegriff, das Merkmal und das Intervall von mindestens einer Stunde. Gespeichert werden Auftrag, Vergleichshash und Hinweise aus erkannten Werten und Hostnamen. Keine Bestellungen, Kontozugriffe oder Updates. `B1_WEB_ENABLED=false ./b1 start` lässt die lokalen Funktionen ohne Leser laufen.

## Phase 10 · Werkzeuge entwickeln und testen

Bei wiederholt erkannten getippten Aufgaben schlägt JARVIS im Leerlauf ausführbare Werkzeuge oder eine passende Folgeversion vor. Unter **Python-Skills** stehen häufige Aufgaben und ungedeckte Anforderungen. Beispielziele sind `Ohne Kopfzeile Spalte 2 summieren` und `Zeile beginnt mit "ID-" und Duplikate entfernen`. Spalten verwenden einfache Semikolon-Zeilen. Die Summenfunktion verarbeitet ganze Zahlen mit höchstens 14 Stellen.

Der Generator kombiniert bis zu sieben erlaubte Operationen und begrenzte Textparameter. Der netzlose Prüfdienst führt den erzeugten Python-Code mit Zeit- und Speicherlimit aus. Eine unabhängige Referenzrechnung, generierte Grenzfälle und frühere Beispiele prüfen das Ergebnis. Der Vergleich mit der aktiven Version zeigt Laufzeit und übereinstimmende Ergebnisse. Eigene Beispiele mit bekannten Sollwerten erhöhen die Aussagekraft. Nach der Aktivierung gilt zunächst nur manueller Texteinsatz. Dateiaufträge, Zeitpläne und automatische Auswahl werden je Version gesondert bestätigt. Automatische Auswahl verlangt zusätzlich Stufe 4 für den Python-Skill-Bereich. Die beratenden Ablauf-Skills haben keine Ausführungsrechte.

## Phase 15 · Ressourcen auf dem Notebook

**Arbeit → System** zeigt CPU, verfügbaren RAM, GPU-Auslastung, VRAM, Akkustatus und den Umfang der Gesprächshistorie. Fehlende Sensoren erscheinen als unbekannt. Das Verlaufsbudget umfasst je nach Last 3.700 bis 7.000 Byte im Kurzchat und 16.000 bis 48.000 Byte in der Analyse. Die tatsächlichen Modellfenster bleiben unverändert. Sprache erhält Vorrang vor neuen Hintergrundaufrufen. Laufende Modelloperationen werden nicht hart abgebrochen.

LFM3 bleibt auf der CPU. Die Strata-Steuerung läuft im GPU-Container. Sie verwendet die Start- und Stopproutine des festgelegten Images. Der Router aktualisiert ausschließlich eine lokale Bedarfsdatei. Kein Docker-Socket wird in einen Container durchgereicht. `B1_GPU_IDLE_SECONDS=900` gibt das Modell nach 15 Minuten Leerlauf frei. Zulässig sind 120 bis 86.400 Sekunden oder 0 für dauerhaft geladenes Qwen4. Der nächste Analyseauftrag startet das Laden erneut. Der erste Aufruf kann deutlich länger dauern und bei langsamer Hardware auslaufen. Der Kurzchat bleibt getrennt.

Bei belegtem Grafikspeicher zeigt **Einstellungen → System** den Status **Wartet auf GPU**. Der [Betriebsleitfaden](BETRIEB.md#wenn-die-analyse-auf-die-gpu-wartet) erklärt die Prüfung vor dem Laden und das Zusammenspiel mit anderen lokalen Anwendungen.

Mit `B1_BATTERY_SAVER=true` pausieren bei erkennbarer Akkuentladung aufwendige Hintergrundaufgaben und der Leerlauf verkürzt sich auf höchstens 180 Sekunden. Erinnerungen bleiben aktiv. Bei `B1_AUTO_BENCH=true` misst JARVIS im Leerlauf drei feste synthetische Kurzaufgaben pro erreichbarem Modell und Konfiguration. Mit der lokalen Modellverwaltung in [JARVIS 11.5](MODELLMANAGEMENT.md#so-entscheidet-jarvis) darf die Automatik Strata für ausstehende Qwen4-Aufgaben im Leerlauf wecken. Die drei Beispiele prüfen Rechnen, Sortieren und Textauswahl. Sie liefern einen Funktionstest mit Zeit- und Speicherwerten vor und nach dem Lauf. Für einen bewusst neuen Messlauf `B1_BENCH_PROFILE` in `.env` ändern und `./b1 start` ausführen. Es werden keine Treiber-, Leistungs- oder Hosteinstellungen automatisch verändert.

Analyse und Projektfrage benötigen für eine Zeitregel Planung ab Stufe 2.
Solange die Freigabe fehlt, zeigt die Automatik den Grund an. Die Regel
bleibt gespeichert. Pro Durchlauf zählen nur tatsächlich übernommene
Aufträge zum Limit von zehn. Fällige Hinweise anderer Projekte kommen auch
bei wartenden Analysen an die Reihe.

Bei der Umstellung auf Winterzeit kann eine Uhrzeit zweimal vorkommen.
Für eine Zeitregel zuerst den ersten oder zweiten Zeitpunkt wählen, dann
die Vorschau mit der angezeigten UTC-Zeit prüfen.
