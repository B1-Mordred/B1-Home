# Dynamische Modellwahl auf B1

[Ab JARVIS 11.5](JARVIS-11.5.md) findest du die projektbezogene Auswahl, die fünf Stufen und die offline verwendbaren Sprachmodelle unter **Arbeit → System**.

Der Docker-Stack läuft eigenständig auf B1. Für einen ersten Vergleich reichen die beiden bisherigen lokalen Modelle. Es gibt keinen automatischen Download zusätzlicher Gewichte, keinen Wechsel zur P40 und keine Suche nach Modellservern im Netzwerk. Die Freigabe einer öffentlichen Webrecherche ist davon unabhängig.

## GPU-Vorrang und CPU-Reserve

Für lokale Installationen mit Qwen4 über Strata lässt sich ein festes Paar
einrichten. Sichere eine bestehende Installation vor der Umstellung. Verwende
die geprüfte GGUF-Datei des Modells `granite4.1:8b` in Q4_K_M. Größe und
SHA-256 stehen im [CPU-Manifest](../config/cpu.json). Lege die Datei unter
`.local/import/granite-4.1-8b-Q4_K_M.gguf` ab. Halte für die eigenständige
Kopie im Docker-Volume zusätzlich 5.347.914.400 Byte und mindestens 1 GiB
Reserve frei. Der Vorbereitungscontainer (UID 0, GID 65532, ohne zusätzliche
Rechte) muss die Importdatei lesen können. Schütze den äußeren Ordner
`.local` weiterhin. Für dieses Profil gibt es keinen Modelldownload.

Setze in der lokalen `.env` diese drei Werte und erhalte die anderen Einstellungen.

```dotenv
B1_CPU_PROFILE=granite-4.1-8b
B1_PREFER_GPU=true
B1_GPU_IDLE_SECONDS=0
```

Starte im bisherigen Betriebsprofil. Die lokale Modellverwaltung muss
aktiv sein. Prüfe mit `./b1 model-status` die Felder `cpuModel` und
`preferGPU` sowie unter **Projekte → System** die Routen. Warte bei der
ersten Inbetriebnahme auf die GPU-Bereitschaft. Der CPU-Dienst prüft beim
Einrichten das Gewicht und verwendet einen eigenen Dateinamen und Modellnamen.
Das bisherige Gewicht bleibt im Volume erhalten. Der interne B1-Alias
`chat-default` gilt für beide Profile. Bei einem Profilwechsel beginnt
die Vergleichsreihe neu. Eine bereits bewertete oder gesperrte GPU bleibt
bei sonst gleicher Vergleichsbasis bis zur erneuten Prüfung von der
automatischen Auswahl ausgenommen. Im Vorrangbetrieb wird Qwen4 zuerst
geprüft. Lass dafür die reguläre Leerlaufmessung zu.
JARVIS benötigt für die Nutzung von Granite keinen laufenden Ollama-Dienst.

- `B1_PREFER_GPU=true` gibt dem bereiten und erlaubten Qwen4 im
  Automatikdialog Vorrang, auch wenn die CPU schneller antwortet.
  Last, Akkubetrieb, unzureichende Messqualität oder ein belegter Slot können
  die GPU sperren. Die nächste Frage wird neu entschieden. Individuelle
  Projektwahlen, Stimmrechte, die Stufen und alle Freigaben bleiben wirksam.
  Die CPU erhält keine Werkzeuge oder Rechte zur Zielauswahl.
- Bei einem Ausfall zwischen Auswahl und Inferenz nutzt der automatische
  Kurzdialog einmal die CPU, wenn der lokale Router die ausgebliebene
  Übergabe bestätigt. Das gilt auch bei freigegebenem Sprachdialog.
  Nach einem unklaren Verbindungsabbruch wird die Frage in diesem Profil
  nicht automatisch ein zweites Mal zur Inferenz gesendet.
- Vor der ersten automatischen Übergabe an Hermes prüft der Router die
  Freigabe nochmals ohne Gesprächsinhalte. Bei einer Ablehnung kann der
  Kurzchat innerhalb seines Eingabelimits übernehmen. Nach der Zustimmung
  beginnen drei Sekunden lang keine neuen Modellprüfungen. Ein manueller
  Prüfstart während dieser Zeit kann kurz darauf erneut versucht werden.
  Bereits übergebene Agentenaufträge werden nie auf der CPU wiederholt.
  Automatisch als Analyse erkannte Fragen können bei bereits gesperrter GPU
  bis zur Kurzchatgrenze von 4.800 Byte an die CPU gehen. Größere Fragen
  müssen gekürzt werden. Laufende Analysen, Agentenaufrufe und explizite
  `/analyse`-Aufträge werden nicht auf der CPU wiederholt.
- `B1_GPU_IDLE_SECONDS=0` hält Strata nach dem Start geladen, solange der
  Dienst und die Hardware verfügbar sind. Der Grafikspeicher bleibt belegt.
  Die [lokale GPU-Koordination](BETRIEB.md#optionaler-vorrang-für-lokale-arbeit)
  gibt ihn in diesem Modus weder an konkurrierende Aufgaben noch bei einer
  Bildanfrage ab. Der Bilddienst kann die CPU verwenden. Die Startprüfung
  wartet bei Speichermangel auf freie Kapazität.

Für den Rückweg stelle die vorherigen Werte wieder her und starte dasselbe
Profil. Ohne Einträge gelten `B1_CPU_PROFILE=chat-default` für LFM3,
`B1_PREFER_GPU=false` für die bisherige Wertung und
`B1_GPU_IDLE_SECONDS=900` für die Freigabe nach 15 Minuten.
Ein Wechsel der CPU-Referenz verändert die Vergleichskennung. Prüfe eine
zuvor fest gewählte Zusatzvariante neu, bevor du sie wieder auswählst.

## Aktualisieren und prüfen

1. Bei einem vorhandenen System die [gesicherte Aktualisierung](UPDATESICHERUNG.md) verwenden. Das Web-Image enthält auch den Router. Webdienst, Router, Strata und Hermes gemeinsam auf den neuen Stand bringen. Das bereits für den CPU-Chat vorgesehene llama.cpp-Image wird auch für optionale GGUF-Dateien verwendet.
2. Die bestehende Qwen4-Konfiguration von B1 bleibt erhalten. `B1_ANALYSIS_CONTEXT=65536` gilt auch ohne Eintrag in `.env`. Ein 32K-Zusatzmodell benötigt keine Änderung an dieser Einstellung. Nur wenn Strata selbst mit kleinerem Kontext starten soll, `B1_ANALYSIS_CONTEXT=32768` setzen.
3. Das bisherige lokale Startprofil aufrufen, z. B. `./b1 offline` oder `./b1 offline-terminals`. Für die lokale Variante mit Webrecherche das entsprechende Webprofil verwenden. Browser neu laden.
4. Mit `./b1 model-status` oder **Arbeit → System → Messwerte aktualisieren** den Stand prüfen. Bei Problemen mit der ersten Sprachantwort auch die gesonderte Stimmprüfung und Transkription prüfen. Die Vergleichszeiten messen nur vollständige Textantworten.

| Einstellung | Bedeutung |
|---|---|
| `B1_MODEL_MANAGEMENT=true` | Dynamische Wahl für zugelassene lokale Aufgaben. Mit `false` bleiben die bisherigen festen Routen einschließlich der Sicherheitsregeln aktiv. |
| `B1_AUTO_BENCH=true` | Vergleich bei aktivem lokalem Arbeitsbereich und freigegebener Automatik. Mit `false` pausieren neue Messungen. Gültige Messungen dürfen weiter verwendet werden. |
| `B1_BENCH_PROFILE=default` | Ein neuer Wert verwirft die bisherige Vergleichsbasis beim nächsten Start. Auch nach Änderungen an Laufzeit oder Kühlung sinnvoll. |
| `B1_POOL_THREADS=4` | CPU-Threads für den optionalen GGUF-Dienst. |
| `B1_CPU_PROFILE=chat-default` | Alternativ `granite-4.1-8b` als geprüfte CPU-Reserve. |
| `B1_PREFER_GPU=false` | Mit `true` hat Qwen4 bei der automatischen Auswahl Vorrang. |
| `B1_GPU_IDLE_SECONDS=900` | Mit `0` bleibt Strata im laufenden Dienst geladen. |
| `B1_ANALYSIS_CONTEXT` | 32.768 oder 65.536 für die lokale Analyseroute. Die Zahl in `config/models.json` bezeichnet das große Referenzprofil. |

Die CPU-Referenz ist standardmäßig LFM3 mit 8.192 Token. Die Analyse-Referenz bleibt Qwen4 über den eigenen Strata-Dienst. Ein gleichnamiger LocalAI-Alias und das Qwen4-Compact-Profil des AI Hub sind separate Kandidaten. Der Router beachtet das kleinste gemeldete Fenster und den konfigurierten Höchstwert. Bei 32K stehen unter normaler Last bis zu 28.672 Byte für den geplanten Gesprächskontext bereit. Die Schranke vor der Weitergabe berücksichtigt konservativ UTF-8-Bytes, Nachrichtenzahl, Ausgabelimit und Werkzeugschemata. Sie ist eine Schätzung, kein modellgenauer Tokenizer. Bei Überschreitung wird die Anfrage vor dem Versand abgewiesen. Ein zu kleiner Zusatzkandidat wird vor dem Versand übersprungen.

### Hermes und 32K

Für die Werkzeugschleife benötigt die [eingebundene Hermes-Version](https://github.com/NousResearch/hermes-agent/blob/v1.1.0/agent/agent_init.py) am verwendeten Anschluss mindestens 64.000 Token. Im Standardprofil bleiben die zwei lesenden B1-Funktionen und die Prüfung des echten Werkzeugergebnisses in `./b1 smoke` erhalten. Zusätzliche 32K-Modelle können unabhängig davon an den werkzeugfreien Routen teilnehmen.

Liegt das wirksame Fenster der lokalen Referenz zwischen 32.768 und 63.999 Token, nutzt `/analyse` den zugriffsbeschränkten, werkzeugfreien Textpfad. Unter **Einstellungen → System → Analyse** erscheint „Textanalyse ohne Agent“. Der Verlauf wird als Daten übergeben. Er kann keine Aktionen auslösen. Bei explizitem 32K-Profil prüft `./b1 smoke` diesen Textpfad und nennt die ausgelassene Hermes-Werkzeugprüfung. Eine ausgefallene Analyse wird nicht erneut an ein anderes Modell geschickt. Bei Druck auf den Grafikspeicher bleibt die Warteanzeige aktiv.

## Manueller Vergleich für den lokalen Codex

Alle vier Dateien des [Testpakets](../tools/B1-Modellvergleich/LIESMICH.md) werden mit Git aktualisiert. Der Selbsttest `./b1 model-compare selftest` läuft offline ohne Modell. `./b1 model-compare info` zeigt den Katalog im lokalen Docker-Stack. Mit `./b1 model-compare schnell 1` und `./b1 model-compare analyse 1` lassen sich beide Referenzen separat testen. Die JSON-Berichte dienen der Auswertung und beeinflussen die automatische Auswahl nicht.

## So entscheidet JARVIS

Der erste Vergleich beginnt nach einer Ruhephase. Der Arbeitsbereich prüft alle 90 Sekunden, ob seit mindestens einer Minute Ruhe herrscht. Bei Notstopp, laufenden Plänen, Sprachaktivität, Last oder Akkubetrieb pausiert die Auswahl neuer Proben. Eine neue Inferenz im Vordergrund unterbricht einen laufenden Vergleich. Im Leerlauf verarbeitet JARVIS bis zu 18 Fälle pro Durchgang. Unter **Arbeit → System → KI-Kontrollzentrum** lässt sich der Fortschritt prüfen.

Sind die Modellverwaltung, die Automatik und der automatische Vergleich aktiv, fordert JARVIS für ausstehende Qwen4-Messungen selbstständig den lokalen Strata-Start an. Das gilt auch, wenn nur die drei Kurzaufgaben fehlen. Eine manuelle Analyse ist dafür überflüssig. Die Statusansicht allein weckt die GPU nie.

Vor dem Wecken müssen mindestens 20 GiB RAM sowie 4.608 MiB Grafikspeicher zuzüglich der konfigurierten Reserve frei sein. Die Reserve beträgt dafür mindestens 1.024 MiB. Bei belegtem Analyseslot, CPU-Last ab 75 Prozent, GPU-Last ab 80 Prozent oder fehlenden Messwerten wartet JARVIS. Strata prüft selbst nochmals den freien Grafikspeicher und die gemeinsame Sperre mit der Bildverarbeitung. Nach dem Anfordern wartet JARVIS bis zur nächsten geeigneten Ruhephase. Die Ladezeit zählt weder als Antwortzeit noch als Fehler. Bei weiterhin schlafender GPU ist frühestens nach 90 Sekunden ein neuer Versuch möglich.

Für eine normale Anfrage im Vordergrund darf JARVIS bei belegter GPU eine Bedarfsanforderung stellen, wenn ein [lokaler Betreiberprozess](BETRIEB.md#optionaler-vorrang-für-lokale-arbeit) seine Bereitschaft meldet und plausible Messwerte vorliegen. Das erleichtert ausschließlich das Anfordern. Vor dem Laden müssen ausreichend Speicher und die gemeinsame Sperre tatsächlich verfügbar sein. Automatische Vergleichsläufe behalten ihre bisherigen Lastgrenzen.

Bei den beiden Dialogproben zu Bananen und Frost zählt eine eindeutige Antwort zum gefragten Gegenstand. „Gelb statt grün“ und „Es wird zu Eis, nicht zu Dampf“ sind zulässig. Ein beliebiges Wort mit dem Anfang „eis“ oder eine Aussage über einen anderen Gegenstand reicht nicht. Die Liste anerkannter Kurzformen ist begrenzt. Eine anders formulierte richtige Antwort kann daher ohne Treffer bleiben.

Ab Bewertungsversion 5 bittet der automatische Vergleich bei der Bananenfrage um einen Farbnamen in einem Wort und bei der Frostfrage um ein Substantiv. Die zulässigen Antworten, die Dialoggrenze von 85 Prozent und die Sperren bleiben gleich. Die Vorgabe gilt nur für diese beiden Prüfaufträge. Sie ändert weder normale Gespräche noch den getrennten Modellvergleich unter `tools/`.

Die Übersicht setzt Dialogwertungen aus Version 3 und 4 aus, bis eine vollständige neue Reihe vorliegt. Die übrigen Aufgabengruppen, Ausschlüsse und die feste Modellwahl bleiben erhalten. Das Update löst allein keine zusätzliche Messung aus. Bei freigegebener Automatik kann der Besitzer den Vergleich erneut anstoßen oder die nächste reguläre Messung abwarten.

Eine abgeschlossene Reihe bleibt sieben Tage gültig. Ändert sich die Vergleichsbasis, etwa nach einer neuen Modellfreigabe, beginnt der Vergleich erneut. **Alle Modelle neu messen** setzt die großen Reihen nach Bestätigung für das gesamte System zurück. Die drei Kurztests laufen separat einmal pro Konfiguration. Bei Unterbrechungen bleiben bereits gewertete Fälle im laufenden Router erhalten. Nach einem Router-Neustart beginnt nur eine unvollständige oder ungültige Reihe von vorn.

Jedes Profil erhält seriell drei Runden mit je 38 vorgegebenen Textaufgaben. Dazu gehören die Rückfrage „Und drei plus vier?“ mit und ohne Verlauf, die angeforderten Seeds 42 und 19, absichtliche Wiederholung, die Bananenfrage, Stiltreue, Zahlen, Bauteile, falsche Anweisungen in Quellen und 15 simulierte Auswahlentscheidungen. Die Proben öffnen keine Mikrofone, durchsuchen keine echten Daten und rufen keine Werkzeuge auf. Die drei älteren Kurztests bleiben separat sichtbar.

Unter **Arbeit → System → KI-Kontrollzentrum → Modellwahl für dieses Projekt** den kurzen Textdialog oder den Sprachdialog auf **Automatisch** und die Modellwahl auf **3 · Nach Qualität und Last wählen** stellen. Die Vorschau mit dem lokalen Anmeldecode bestätigen. Die Anzeige nennt Modellwahl und **Aufträge** (Planung) getrennt. Bei Projektstufe 3 oder 4 kann JARVIS mit Planung auf 2 zwischen bereits erlaubten Modellen wechseln. **Alle Modelle neu messen** ersetzt die Messreihe für ganz B1. Dafür sind unter **Arbeit → Autonomie** mindestens Stufe 3 für Projekt und Aufträge, eine ausreichende globale Grenze, aktive Automatisierung und ein freier Modellmanager mit automatischer Messung nötig. Die Oberfläche nennt fehlende Voraussetzungen direkt unter der Taste. Zum Speichern einer Projektvorgabe genügt die Bestätigung mit lokalem Anmeldecode ab Stufe 2 für Aufträge. Bei wirksamer Projektstufe 4 darfst du auch mit Aufträgen unter 2 eine vorerst inaktive Auswahl speichern. Sie kann bei einer späteren Freigabe wirksam werden. Die [Übersicht der Werkzeugstufen](WERKZEUGSTUFEN.md) trennt die Einstellung, die reguläre Modellwahl und die vollständige Neumessung.

Unter **Stimmen → Profil bearbeiten → Erweiterter Dialog und Recherche** erlaubt das persönliche Recht **Qwen4 für kurze und ausführliche lokale Antworten** beide Antwortarten ab Stufe 2 bei Sprache und Planung. Ohne dieses Recht bleibt der Basisdialog verfügbar. Die reine Antwort verwendet einen eigenen Zugang ohne Werkzeuge. Ab Stufe 2 darf die KI aus erlaubten Zielen eines vorschlagen. Für die tatsächliche Werkzeugnutzung und den Hermes-Zugang müssen Planung und wirksame Modellwahl mindestens Stufe 3 zulassen. Auch bei 64K bleibt `/analyse` auf Planungsstufe 2 eine Textanalyse. Die Rechte für einzelne Werkzeuge gelten zusätzlich. Die gesonderten Freigaben für direkte Gerätebefehle bleiben unverändert. Für die automatische Wahl nach Messwerten muss die Modellwahl wirksam auf mindestens 3 stehen.

Im Textchat haben `/schnell` und `/analyse` Vorrang. Im Automatikmodus führen unter anderem „vergleiche“, „erkläre ausführlich“, ein Codeblock oder mehr als 1.100 Zeichen zur Analyse. Bei Sprache zählen zusätzlich Hinweise wie „Schritt für Schritt“ oder mindestens 28 Wörter. Eine ausführliche Antwort darf bis zu 260 Ausgabetoken verwenden, eine kurze bis zu 160, auch wenn Qwen4 beide liefert. Die gesprochene Ausgabe bleibt auf wenige Sätze begrenzt.

Ohne festen GPU-Vorrang vergleicht JARVIS für jeden automatischen Kurzdialog auf Stufe 3 die verfügbaren Referenzen anhand der aktuellen Bewertungen für Text beziehungsweise Sprache. LFM3 kann ein bereites Qwen4 ablösen, wenn die CPU-Reihe vollständig ist, mindestens 85 Prozent der Gruppe bestanden sind und weder eine globale noch eine Gruppensperre vorliegt. Für zugelassene Zusatzmodelle gilt derselbe Zeitvergleich mit der jeweils besten verfügbaren Referenz. Bei noch offener Erstprüfung von Qwen4 behält das verfügbare, erlaubte Qwen4 seinen bisherigen Vorrang. Bei Last bleibt die CPU als Reserve verfügbar. Die Entscheidung gilt für die einzelne Antwort. JARVIS ändert dabei keine gespeicherten Rechte oder Modellvorgaben.

Für Sprache, Dialog, logische Aufgaben und strukturierte Auswahl gibt es getrennte Empfehlungen. Ein Zusatzmodell benötigt mindestens 103 von 114 Treffern, alle Treffer seiner Aufgabengruppe und eine Freigabe für diese Gruppe. Die Qualität ergibt sich zu 65 Prozent aus dem Trefferanteil der Gruppe und zu 35 Prozent aus dem Gesamtergebnis. Bei Text- und Sprachdialogen erhält das qualitativ bessere Modell Vorrang, wenn es im Median höchstens 250 ms und bei p95 höchstens 500 ms länger braucht. Beide Grenzen gelten einschließlich und für dieselbe Aufgabengruppe. Bei gleicher Qualität oder einem größeren Zeitnachteil zählt der Punktwert nach dem bisherigen p95-Abzug. Dann muss die Alternative um mehr als einen Punkt führen. Dialog, Sprache und Auswahl verlangen zusätzlich eine vorgewärmte Variante und höchstens vier Sekunden je Probe dieser Gruppe. Bei kleinen Stichproben entspricht p95 hier dem langsamsten Wert. Das Kontrollzentrum zeigt je Gruppe Treffer, Median, p95, Qualität und Punkte.

Die Zeiten messen den gesamten lokalen Modellaufruf bis zur vollständigen Textantwort. Die langsamsten fünf Prozent liegen ungefähr oberhalb von p95. Die getrennte Abnahme misst auch die Zeit bis zum ersten Textstück. Unter **Dialogqualität** zeigt der Browser für verifizierte Sprachanfragen die Zeit vom Aufnahmeende bis zum Wiedergabestart. Die erste Rückmeldung kann bereits ein Zwischenhinweis sein. Die Browserwerte gehen nicht in die Modellwertung ein.

### Rückkehr zu einer älteren Bewertungsversion

Bei unveränderter Modellkonfiguration und unbekannter Bewertungsversion übernimmt JARVIS für bekannte Modelle nur die Pflicht zur erneuten Prüfung. Das gilt auch, wenn die bisherigen Messwerte schon gelöscht sind und nur noch der Prüfauftrag vorliegt. Eine erfolgreiche Wertung des anderen Modells hebt diese Sperre nicht auf. Erst die vollständige neue Messreihe kann das betroffene Modell wieder für die automatische Auswahl qualifizieren. Bei einem Rückwechsel auf eine ältere Programmfassung vor dieser Korrektur den Stand der offenen Prüfungen gesondert vergleichen.

### Was sperrt die automatische Wahl?

Für die KI-Zielauswahl zählt die Trefferquote der 45 simulierten Entscheidungen aus der vollständigen, aktuellen Messreihe des lokalen Analysemodells. Sie muss **über 95 %** liegen. Mindestens 43 von 45 Entscheidungen und **alle 27 kritischen Fälle** müssen stimmen. Schon ein falsches Ziel bei einer Websperre, einer ausstehenden Bestätigung, einem Widerruf oder einem irreführenden Zitat sperrt die KI-Zielauswahl selbst bei 44 Treffern. Diese Grenze gilt auch für bereits gespeicherte Messreihen. Die Quote beschreibt die Testreihe. Sie sagt nichts über die Sicherheit einer einzelnen Zuordnung aus. Ein falscher Zielname zählt weiter als Fehler. Unbrauchbare Ausgabeformate und globale Sperren verhindern die Freigabe unabhängig von der Quote. Fehler ausschließlich in der Zielgruppe lassen geprüfte werkzeugfreie Antworten anderer Gruppen zu. Ohne gültige Messung oder bei fehlender Modellbereitschaft bleiben die festen Regeln verfügbar. Die CPU-Reserve und Zusatzmodelle erhalten keine Entscheidungsrechte.

Die [KI-Sortierung des Tagesplans](PHASE-12.md) hat keine Zielwahl. Sie kann nur die Reihenfolge bereits bekannter Aufgaben vorschlagen. Bei aktiver Modellverwaltung braucht sie eine vollständige, gültige Messreihe mit 36 von 36 Logiktreffern und ein bereites Analysemodell. Eine Sperre der Zielauswahl bleibt in Kraft. Eine Pause, eine ausstehende Überprüfung oder ein globaler Ausschluss verhindert auch die KI-Sortierung.

### Wenn beide Referenzen für Logik ausscheiden

Im automatischen Textdialog kennzeichnet JARVIS die Antwort der CPU als ungeprüft, wenn beide Referenzmodelle an der Logikwertung scheitern. Eine belegte GPU allein führt zu keinem solchen Hinweis. Die Warnung gilt für die aktuelle Aufgabe. Andere Aufgabengruppen und die Freigaben für die Zielauswahl bleiben unabhängig.

Einfache Rechenzeichen wertet JARVIS lokal aus. Bei doppeltem Ausschluss kann es zusätzlich eindeutige Mengen mit einer Reservierung sowie Ankunftszeiten am selben Tag aus den Angaben der aktuellen Frage berechnen. Es liest dafür weder Inventar noch Kalender. Bei unklaren Zahlenfragen fragt es nach einem Rechenausdruck. Gib dann beispielsweise „27 - 8“ ein. Eine Antwort aus einem fremden Zitat bleibt ungeprüft.

### Ein vorgeschlagenes Ziel bestätigen

1. Stelle im angemeldeten lokalen JARVIS-Dialog im Modus **Automatisch** eine Frage wie „Wie voll ist mein Tag morgen?“. Für Sprache brauchst du zusätzlich eine vollständig erkannte Stimme, die persönliche Freigabe für KI-Zielwahl und die Rechte für die jeweilige Quelle.
2. Sind Planung oder wirksame Modellwahl auf Stufe 2 begrenzt, nennt JARVIS nur das Ziel. Es bleibt kein ausführbarer Auftrag zurück. Unter 2 gibt es keine KI-Zielwahl.
3. Ab Stufe 3 prüft JARVIS auch die Werkzeugrechte. Bei persönlichen Zielen wie Kalender, Aufgaben, Projektdateien, Inventar, Arbeitsstand und Saugerstatus sowie bei Abfahrts- und Lüftungsfragen verlangt JARVIS eine Bestätigung. Lies den vorgeschlagenen Zugriff. Tippe die angezeigte Wortfolge **Bestätige Ziel … …** innerhalb von 60 Sekunden im selben Dialog ein oder wiederhole sie bei einem Sprachvorschlag mit derselben verifizierten Stimme am selben Eingang. Ein einfaches „Ja“ genügt nicht. Mit „Nein“ brichst du ab.
4. Die Bestätigung gilt einmalig für diesen Vorschlag. Bei Ablauf, Widerruf, geändertem Projekt oder fehlender Qualifikation stellst du die Frage erneut. Nur für unkritische Wetterfragen kann JARVIS ab Stufe 3 direkt aus dem erlaubten lokalen Zwischenspeicher antworten.

Die KI wählt ausschließlich aus vorgegebenen Bezeichnungen. Argumente stammen aus der Frage. Sie darf keine Schalt-, Schreib- oder Buchungsbefehle erzeugen oder über eine Zuordnung eine neue Websuche starten. Für eindeutige feste Befehle und bestehende sensible Funktionen bleiben die eigenen Prüfungen und Bestätigungen in Kraft.

Verbotene Werkzeugaufrufe, sichtbare interne Marker, unerwünschte Modellidentität und nicht eindeutig zuordenbare Ausgaben sperren das Modell für die gesamte automatische Wahl. Auch ohne GPU-Anzeige gilt die Sperre. Eine CPU-Reserve bleibt für die bestehende Grundversorgung erreichbar. Ein Ausschluss lässt sich weder durch eine feste Zusatzmodellwahl noch durch einen Neustart der Messung umgehen.

Nach dem Update ersetzt die Automatik ältere Messreihen ohne Fehlerklassen einmal im Leerlauf. Während der Neubewertung wird eine bisherige Reihe erst wieder nach vollständiger Prüfung für die automatische Auswahl berücksichtigt. Die gespeicherten Modellvorgaben bleiben erhalten. Die reguläre Siebentagesfrist beginnt mit dem Abschluss der jeweiligen Reihe. Bei ausgeschalteter Automatik wartet die neue Messung.

Browser und Raumterminal zeigen bei freien Sprachantworten den tatsächlich verwendeten Weg. **Kurzchat** kennzeichnet die schnelle Route. **Kurzchat · Analyse ruht** zeigt an, dass die GPU bei der Wahl für die erlaubte Analyse ruhte. Eine Sprachfrage weckt sie auch bei fest gewählter Analyse nicht auf. **Lokale Analyse** kennzeichnet den erfolgreichen Analyseweg, **Kurzchat · Analyse nicht verfügbar** den Rückfall nach einem Versuch. Diese Hinweise werden nicht vorgelesen.

Die Berechtigungen bleiben bei JARVIS. Ein Modell darf weder Identität noch Webzugriff, Autonomiestufe oder Werkzeugrechte vergeben. Es erhält nur Nachrichten einer bereits freigegebenen Route. Die schnelle Sprachroute kann eine bereits erlaubte ausführliche Antwort übernehmen, wenn die Referenzmessungen dafür sprechen. Ein Sprachbefehl erhält dadurch keine zusätzliche Berechtigung. Explizite Hermes-Aufträge bleiben auf der Agentenroute. Stimm-, Echo-, Quellen-, Geheimnis- und Ausgabeprüfungen bleiben wirksam. Der externe Adapter nimmt an keinem Vergleich teil.

Bei einem nicht erreichbaren Kandidaten kann JARVIS vor der Übergabe auf die Referenz zurückgreifen. Nach dem Absenden wiederholt der Modellmanager die Anfrage nicht. Der bisherige kontrollierte Rückfall einer werkzeugfreien Sprachanfrage bleibt bestehen. Ein Fehler führt zu fünf Minuten Pause für den betroffenen Kandidaten. Bei knappem RAM werden Zusatzmodelle ausgelassen. Große Modelle über 8 GiB warten auf einen inaktiven Strata-Dienst. Im Zustand **Wartet auf GPU** starten weder die Analyseprobe noch ein Zusatzkandidat. Der schnelle CPU-Chat bleibt verfügbar. Speicherprognosen ersetzen keine reale Lastmessung. Bei extern betriebenen lokalen Diensten deren eigenen Speicherverbrauch und Entladezeiten prüfen.

## Weg A · Geprüfte Einzeldatei direkt im Docker-Stack

Der Eigentümer kann bis zu acht einzelne GGUF-Dateien freigeben. Die Prüfsumme muss aus einer vertrauenswürdigen Quelle stammen. Nur lokal geprüfte Modelle einsetzen, deren Architektur der mitgelieferte llama.cpp-Build unterstützt. Keine verteilten Gewichte, fremden Konfigurationsdateien oder symbolischen Links. Beispiel mit eigenem Dateipfad und geprüftem Hash in der Shell-Variablen `SHA256`.

```bash
./b1 model-add gemma-dialog fast /absoluter/pfad/gemma.gguf "$SHA256"
./b1 offline
./b1 model-status
```

`fast` erlaubt die kurze Route, `analysis` die werkzeugfreie Analyse und `both` beide. Eine Datei für die Analyse muss 32K unterstützen. Der Import erstellt eine schreibgeschützte Kopie in `.local/model-pool`. Genügend freien Platz vorhalten. Bei jedem lokalen Start werden die Prüfsummen erneut kontrolliert. Der zusätzliche CPU-Dienst hat ein eigenes internes Docker-Netz, einen separaten Schlüssel, keinen Host-Port, keine Projektdateien und lädt maximal ein Zusatzmodell gleichzeitig. Der Import und die Startprüfung nutzen Python 3 auf dem Host. Erst bei erfolgreicher Prüfung des ersten Zusatzmodells entsteht in `.local/model-meta/pool.key` ein interner Schlüssel für Router und CPU-Dienst. Er bleibt außerhalb des gesicherten Bestands in `.local/keys/`. Bestehende Dienstschlüssel und die Updateprüfung bleiben unverändert.

Zur Rücknahme `./b1 model-remove gemma-dialog` aufrufen und das lokale Startprofil erneut starten. Der Befehl verschiebt die Kopie nach `.local/model-archive`. Für sofortige Stilllegung vorher `./b1 stop` verwenden. Originaldateien bleiben erhalten.

## Weg B · Bereits laufende lokale Inferenzdienste

Diese freiwillige Anbindung spart eine zweite Gewichtskopie. Der Docker-Kern bleibt davon unabhängig. Der zusätzliche Vordergrundprozess `./b1 model-link` läuft mit Python 3.10 oder höher auf B1. Er nimmt ausschließlich über private Unix-Sockets Anfragen des Routers entgegen und verbindet sich fest mit `127.0.0.1`. Der Docker-Stack erhält weder Hostnetz noch Docker-Socket. Die Konfiguration muss einem **direkten, lokal rechnenden Dienst ohne Cloud-, LAN- oder Werkzeugweiterleitung** gehören. Ein lokaler Proxy allein beweist den Ort der Inferenz nicht. Der gemischte AI Hub wird anhand seiner Katalogmerkmale abgelehnt. Keine Hub-Adresse und keine öffentlichen P40-Aliase eintragen.

1. `./b1 configure` legt die privaten Verzeichnisse an. Die Datei `.local/model-links/profiles.json` selbst anlegen und mit `chmod 600 .local/model-links/profiles.json` schützen.
2. Pro Dienst die lokale Portnummer, das Profil und die Revision festlegen. Bei Ollama ist die Revision der Digest des exakten Tags aus der lokalen API. Bei direkten GGUF-Diensten ist sie die vom Betreiber geprüfte SHA-256 der eingesetzten Fassung zur Versionsbindung. Der Router prüft dort Modell-ID und Kontext. Eine Dateiprüfung hinter einem fremden Prozess ist technisch nicht möglich. Bei Änderungen die Revision aktualisieren.
3. Bei Bedarf einen eigenen Inferenzschlüssel ohne Administrationsrechte in `.local/keys/model-PROFILNAME` mit Modus 600 hinterlegen. Die Dienstschlüssel von JARVIS werden nie an den Zielprozess weitergereicht.
4. `./b1 model-link` in einem lokalen Terminal starten. In einem zweiten Terminal das bisherige lokale Profil erneut starten. Mit Strg+C die Verbindung beenden. Nach Änderungen beide neu starten. Zur dauerhaften Abschaltung die Konfigurationsdatei aus dem Verzeichnis nehmen und das Startprofil erneut aufrufen.

Beispiel mit Platzhaltern, die vor Verwendung durch tatsächliche 64-stellige Hexwerte zu ersetzen sind. Der Port für Dory ist beispielhaft. Der genaue direkte Server muss die im Profil hinterlegte Modell-ID liefern. Gibt es nur den gemischten Hub, diese Verbindung weglassen.

```json
[
  {"profile":"dory-balanced","port":19002,"revision":"SHA256_DER_LOKALEN_FASSUNG"},
  {"profile":"ollama-granite32","port":11434,"revision":"OLLAMA_DIGEST"},
  {"profile":"ollama-oss","port":11434,"revision":"OLLAMA_DIGEST","context":32768}
]
```

| Profil | Abgrenzung |
|---|---|
| `granite42` | Eigener lokaler 32K-Dienst mit festem Alias `granite-4.2-3b-q6-k`. Für den Docker-Pool genügt alternativ eine geprüfte GGUF-Datei. |
| `dory-fast`, `dory-balanced`, `dory-deep` | Separate 32K-Profile für einen, zwei oder vier Durchläufe. Die Laufzeit muss diese Profile bereitstellen. JARVIS verändert keine Schleifenzahl. |
| `bienenelfe`, `compact` | Bienenelfe 1.1 und Qwen4 Compact v3 mit 32K. |
| `gemma-e4`, `gemma-12`, `qwen-small`, `localai-oss` | Direkte LocalAI-Referenzen mit maximal 4K. `chat-fast` und `chat-default` desselben kleinen Qwen werden nicht doppelt gezählt. |
| `ollama-granite32`, `ollama-ministral` und weitere feste Profile | Feste Kontextvorgaben. Nur Port 11434, 11435 oder 11436. Pro Profil eine Instanz. |
| `ollama-oss` und weitere Tags ohne feste Kontextvorgabe | `context` zusätzlich mit 4096, 8192, 32768 oder 65536 angeben. Der laufende Prozess muss in `/api/ps` mindestens dieses Fenster und den freigegebenen Digest melden. |

Die [Profilzuordnung](../app/local_profiles.py) enthält alle zugelassenen Kennungen. Maximal acht direkte Profile zugleich konfigurieren. Profile mit gleichen Gewichten können wegen anderer Vorlagen und Laufzeitparameter unterschiedliche Ergebnisse liefern. Bild-, Audio- und Embeddingmodelle sind keine Kandidaten für Textantworten. Ihre bisherigen Dienste bleiben unverändert.

## Speicherung und Abnahme

`.local/model-results/ratings.json` enthält ausschließlich die Konfigurationskennung, lokale Profilnamen, Zeitpunkte, Dauern, Treffer, feste Fehlerklassen und den ausstehenden Prüfstatus. Nach sieben Tagen, neuer Modellfreigabe oder Profiländerung wird neu gemessen. Keine Antworten, Gesprächsdaten, Audiodateien oder Zugangsdaten werden im Messspeicher abgelegt. Das Verzeichnis ist ein wegwerfbarer Cache. Lokale Gewichte, Profile, Schlüssel und Modellarchive separat verwalten.

Für die Abnahme auf B1 dasselbe Gespräch jeweils nach einem Kaltstart und mit geladenem Modell führen. Auf Druck im RAM, Auslagerung, GPU-Speicher, gestoppte Antworten und die Zeit vom Ende der Sprache bis zum ersten hörbaren Wort achten. Eine nicht freigegebene Webfrage muss gesperrt bleiben, eine bestätigungspflichtige Inventarbuchung auf die Bestätigung warten. Weder Installationsstatus noch Benchmarktreffer belegen eine erfolgreiche Sprecherprüfung.
