# JARVIS 11.5 auf B1

Öffne **Arbeit → System → KI-Kontrollzentrum**. Dort siehst du die Auswahl für den aktuellen Lastzustand, die Treffer pro Aufgabe, den Speicher und die Sprachdienste. Bei der Sprachausgabe entscheiden zusätzlich das erkannte Profil und die Rechte für diesen Dialog.

## Update und Betrieb

1. Verwende den [gesicherten Updateablauf](JARVIS-10.0.md#aktualisierung). Bereite Web, Router und Sprache aus demselben Stand vor. Der Router läuft im Web-Image. Für den Standardbetrieb genügen die bisherigen Gewichte. Die optionale Spracherkennung benötigt ein weiteres Image.
2. Starte B1 mit `./b1 offline` oder dem bisherigen Offline-Profil für die Räume. Das Netzwerk für öffentliche Recherche bleibt damit abgeschaltet. Für den Kernbetrieb sind weder ein zweiter Rechner noch eine Modell-API im Internet nötig.
3. Prüfe `./b1 model-status`, `./b1 smoke` und das Kontrollzentrum. Der erste Start verwirft veraltete Bewertungen. Lokale Zusatzmodelle müssen die neue Reihe bestehen. Ein unterbrochener Durchlauf erteilt keine Freigabe.
4. Zum Rückbau der automatischen Auswahl `B1_MODEL_MANAGEMENT=false` setzen, für die bisherige Spracherkennung `B1_ASR=whisper`. Danach das gleiche Startprofil neu starten. Die lokalen Modelle bleiben liegen. Für eine vollständige Rückkehr zum vorigen Release gilt die [Updatesicherung](UPDATESICHERUNG.md).

## Was sich je Phase ändert

| Phase | Funktion auf B1 |
|---|---|
| 28.1 | Die offene Folgefrage akzeptiert eindeutige deutsche Ergebnisse einschließlich „Sieben mal drei ergibt einundzwanzig“. Vier Kontrollfälle trennen Zahlenausgabe, Verlauf und neue Operanden. Negation, Wiederholung des Ergebnisses und widersprüchliche Zahlen bestehen die Prüfung nicht. |
| 28.2 | Die erprobte Variante B dient als Grundlage für Kurzdialog und Sprachantworten. Logik bekommt eigene Hinweise zu Bezügen, Zahlen und Einheiten. Die simulierte Zielwahl verlangt genau ein Feld. Reale Leserouten sehen ausschließlich die bereits erlaubten Kategorien. |
| 28.3 | Qwen4 35B-A3B über Strata ist die bevorzugte lokale Referenz für den automatischen Textdialog. Der bisherige Kurzchat bleibt werkzeugfrei. Der Verlauf geht als Daten an den lokalen Planer. Explizite Analysen und die Hermes-Werkzeugschleife behalten ihre eigenen Zugänge. |
| 28.4 | Granite 4.2 3B Q6_K und weitere freigegebene Kandidaten durchlaufen dieselben 38 synthetischen Fälle je Runde. Die drei Runden ergeben 114 Messungen, davon 33 kritisch. Eine für eine andere Laufzeit erstellte Messung zählt nicht als Freigabe. |
| 28.5 | Optional erkennt Cohere Transcribe 2 Nano deutsches Audio. Bei schwierigen Eingaben kann 2B ein zweites Transkript liefern. Whisper bleibt Reserve und Gegenprüfung für den verifizierten Sprachkanal. Piper, Stimmprüfung, Aktivierung und Echofilter bleiben getrennt. |
| 28.6 | Die Auswahl berücksichtigt Aufgabe, Projektgrenze, Sprachrechte, Prüfstatus, Latenz, Modellfenster und aktuelle Last. Qwen4 braucht im Sprachdialog die persönliche Freigabe für lokale Antworten sowie Sprache und Planung ab Stufe 2. |
| 28.7 | Ein belegter Analyseslot, Akkubetrieb oder knapper Speicher verhindern die automatische Hochstufung. Eine ruhende GPU darf für getippte Logik oder ausdrücklich gewähltes Qwen4 bei mindestens 20 GiB freiem RAM und 4.608 MiB freiem VRAM zuzüglich Reserve aufwachen. Auch [fällige automatische Qwen4-Tests](MODELLMANAGEMENT.md#so-entscheidet-jarvis) dürfen Strata im Leerlauf wecken. Strata prüft die Belegung erneut und teilt die Sperre mit der Bildverarbeitung. |
| 28.8 | Vor der Anzeige kontrolliert JARVIS Zahlenvorgaben und prüfbare Rechenausdrücke. Auf Stufe 4 kann bei sprachlich erkennbarer Unsicherheit ein eigener lokaler Prüflauf folgen. Er erhält nur Frage und Antwortentwurf. Bei fehlender belastbarer Bestätigung fragt JARVIS nach. |
| 28.9 | Der Router führt je Modell maximal 32 Laufzeitmessungen im RAM. Fehler oder drei langsame Kurzantworten über vier Sekunden lösen für die automatische Auswahl fünf Minuten Pause aus. Die CPU-Reserve bleibt verfügbar. Die synthetische Reihe wird spätestens nach sieben Tagen neu fällig. |
| 28.10 | Im Kontrollzentrum lassen sich Text- und Sprachdialog einzeln einstellen. Änderungen erfordern eine Vorschau und den lokalen Anmeldecode. „Alle Modelle neu messen“ setzt die synthetischen Bewertungen für ganz B1 zurück und startet bei nächster Gelegenheit im Leerlauf. |

## Stufen und Rechte

Mit [GPU-Vorrang und Granite als Reserve](MODELLMANAGEMENT.md#gpu-vorrang-und-cpu-reserve)
bevorzugt die automatische Wahl das verfügbare, freigegebene Qwen4 auch bei
einer schnelleren CPU-Messung. Alle folgenden Grenzen für Modellzugriff,
Stimmen, Zielauswahl und Werkzeuge gelten weiterhin.

Die [Ausschlüsse bei der Modellwahl](MODELLMANAGEMENT.md#was-sperrt-die-automatische-wahl) unterscheiden zwischen einzelnen Aufgaben und globalen Sperren. Eine zu niedrige Trefferquote für die Zielauswahl kann so den Zugriff auf Ziele sperren und trotzdem eine gute werkzeugfreie Textantwort erlauben. Die persönliche Freigabe für ausführliche Sprachantworten bleibt erforderlich.

Die Modellwahl steht anfangs auf 3. Für **Automatisch** im werkzeugfreien Kurzdialog reichen Planungsrechte der Stufe 2, wenn Modellwahl, Projekt, globale Grenze und gegebenenfalls der einzelne Auftrag mindestens Stufe 3 erlauben. Im Kontrollzentrum werden Modellwahl und Planung getrennt angezeigt. Planung unter Stufe 2 sperrt die automatische Umschaltung. Ein neues Projekt mit Stufe 2 bleibt auf 2. Die Zweitbewertung auf Stufe 4 setzt weiterhin Planung auf Stufe 4 voraus. Für kurze und ausführliche werkzeugfreie Qwen4-Sprachantworten reichen Sprache und Planung ab Stufe 2. Das erkannte Profil muss die lokale Analyse ausdrücklich erlauben. Die persönliche Freigabe bleibt beim Update unverändert. Rückfragen mit verkürztem Stimmnachweis bleiben auf dem geschützten Basispfad. Die Modellwahl kann keine Quellen freigeben, Geräte schalten, Buchungen bestätigen oder den Notstopp aufheben.

| Stufe | Automatischer Kurzdialog |
|---|---|
| 0 | Feste Basisroute. |
| 1 | Empfehlungen einsehen, Basisroute beibehalten. |
| 2 | Bereites Qwen4 oder manuell gewähltes, geprüftes Dialogmodell. |
| 3 | Automatische Wahl nach Bewertung für Text und Sprache. LFM3, Qwen4 und qualifizierte geladene Zusatzmodelle können je nach Aufgabe gewinnen. |
| 4 | Zusätzlich eine werkzeugfreie Zweitbewertung unsicherer Antworten. Ein negatives, fehlerhaftes oder fehlendes Urteil kann keine Ausführung auslösen. |

Die Auswahl gilt für das aktuelle Projekt und wird in der verschlüsselten Projektdatenbank abgelegt. Eine neue Katalogkennung macht eine manuelle Zusatzmodellwahl unwirksam. Zum Speichern unter **Arbeit → System → Modellwahl** die Auswahl prüfen und den lokalen Anmeldecode bestätigen. Normalerweise gilt **Aufträge** ab Stufe 2. Bei wirksamer Projektstufe 4 kannst du auch bei Aufträge 0 oder 1 eine inaktive Vorgabe speichern. Die Vorschau zeigt die tatsächlichen Grenzen für Text und Sprache. Diese Vorgabe greift erst nach entsprechender Freigabe. **Alle Modelle neu messen** setzt die Vergleichsreihe für ganz B1 zurück. Das braucht weiterhin Aufträge und Projekt ab 3, aktive Automatik, einen freien Modellmanager und eine eigene Bestätigung. Hintergrundmessungen verwenden ausschließlich feste synthetische Eingaben. Sie hängen von der hostweiten Automatik und dem Notstopp ab. Die Schalter `B1_AUTO_BENCH` und `B1_AUTOMATION_ENABLED` gelten weiter.

**Schutz der Zielauswahl.** Ab Stufe 2 sind Vorschläge erlaubt. Eine Werkzeugausführung braucht mindestens Stufe 3 und bei kritischen Zielen eine [einmalige Bestätigung per Texteingabe oder verifizierter Stimme](MODELLMANAGEMENT.md#ein-vorgeschlagenes-ziel-bestätigen). Die semantische Zuordnung setzt eine vollständige, aktuelle Reihe mit mehr als 95 % Treffern in der Zielgruppe, allen 27 kritischen Zuordnungen richtig und ohne sperrende Fehler voraus. Sie kann nur einen vorgegebenen Namen liefern. Ohne qualifizierte Route greift die regelbasierte Verarbeitung. Mehrfachschlüssel, zusätzliche Argumente oder nicht angebotene Ziele werden abgewiesen. Entscheidungen über private Daten, Webzugriff und Bestätigung verbleiben in den vorhandenen Prüfungen. Die synthetischen Kategorien sind keine ausführbaren Befehle.

## Granite auf B1 vergleichen

Eine bereits geprüfte Einzeldatei kann im internen Docker-Pool liegen. Verwende die vertrauenswürdig ermittelte SHA-256 der tatsächlich vorhandenen Fassung. Der folgende Aufruf kopiert eine lokale Datei.

```bash
./b1 model-add granite42 fast "$GRANITE_GGUF" "$SHA256"
./b1 offline
./b1 model-status
```

Alternativ gibt es für einen direkten lokalen 32K-Dienst das Profil `granite42` mit der festgelegten Kennung `granite-4.2-3b-q6-k`. Die [Anleitung zur Modellwahl](MODELLMANAGEMENT.md) beschreibt die Versionsbindung und die getrennten Zugänge. Den gleichen Namen nur einmal verwenden. Die 4.1-Ollama-Profile bleiben eigenständig. Der gemischte AI Hub ist kein zugelassener Dienst.

Die [A/B-Vergleiche](../tools/B1-Modellvergleich/QUALITAET.md) bleiben getrennt von der Automatik. Die [Ergebnisse vom 27. Dezember](../testergebnisse/2026-12-27-modelloptimierung/auswertung.md) enthalten keine Rohtexte. Die damaligen drei Fehler bei der Folgefrage lassen sich deshalb nicht nachträglich als Treffer einstufen.

## Cohere optional offline bereitstellen

Auf einem vorbereiteten Rechner mit Zugriff auf die Paketquellen das Image bauen und bei Bedarf wie die übrigen Docker-Images offline auf B1 übernehmen. Der Build lädt keine Sprachgewichte.

```bash
docker compose -f compose.yaml -f stack.yaml --profile cohere build cohere
```

Lege die geprüften lokalen Dateien in `.local/assets/cohere/nano/` und optional `.local/assets/cohere/2b/` ab. Pro Modell sind genau die zehn Dateien des [Prüfsummenkatalogs](../tools/B1-Medientest/cohere_2.json) einschließlich des Unterordners `alignment_tokenizer` erforderlich. Der Container liest diese Verzeichnisse schreibgeschützt, lehnt symbolische Links ab und prüft beim Start jede SHA-256. Verwende keine weiteren Dateien in den Modellverzeichnissen.

| Einstellung in .env | Wirkung |
|---|---|
| `B1_ASR=whisper` | Voreinstellung bis 13.5. Der zusätzliche Dienst bleibt aus. |
| `B1_ASR=nano` | Nano mit lokaler Whisper-Reserve und Gegenprüfung. |
| `B1_ASR=auto` | Voreinstellung ab [14.0](JARVIS-14.0.md). Zusätzlich 2B bei kurzen, verrauschten oder potenziell handlungsrelevanten Eingaben, sofern installiert und genügend RAM verfügbar ist. |

Nach `./b1 offline` die verfügbaren Erkenner unter **Arbeit → System** prüfen. Fehlen Image oder Gewichte, verwendet B1 Whisper. Der Cohere-Dienst hat keinen Netzwerkzugang. Er nimmt PCM über einen privaten Unix-Socket an. Der Prozess lädt jeweils ein Modell, gibt 2B nach der Erkennung frei und entlädt Nano bei Speicherdruck oder nach 90 Sekunden Leerlauf. Vor dem Laden verlangt er mindestens 8 GiB verfügbaren RAM für Nano und 18 GiB für 2B. Die Obergrenze des Containers liegt bei 15 GiB. Ein Modellwechsel kann spürbar länger dauern als eine Erkennung mit geladenem Modell.

**Abnahme an echten Mikrofonen.** Zuerst ohne freigegebene Aktionen testen. Vergleiche Browser, USB und Raumterminal mit Abstand und Hintergrundgeräuschen. Prüfe „Ja“, „Nein, bitte nicht“, „Stopp, nichts buchen“, Zahlendreher und kurze Folgefragen. Bei widersprüchlichen Transkripten darf keine Bestätigung entstehen. Miss Kaltstart und warme Antwort getrennt, einschließlich der Zeit bis zum ersten hörbaren Wort. Prüfe Last und Speicher neben Strata, Notstopp, Stummschaltung, Widerruf sowie den Ausfall des Zusatzdienstes. Kein Mitschnitt und kein Transkript gehört in den Messspeicher. Die bisherigen [synthetischen Messungen](../testergebnisse/2026-12-26-medientest/cohere-vergleich.md) ersetzen diese Prüfung nicht.
