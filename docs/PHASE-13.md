# JARVIS 3.5 · Sehen auf B1

Unter **Arbeit → Sehen** kannst du ein Bild prüfen, mit einem zweiten Bild oder einer Projektquelle vergleichen und auf Wunsch im Projekt speichern. JARVIS braucht dafür weder den P40-Server noch einen externen Modellanbieter. Der Bilddienst nimmt ausschließlich lokale Aufträge über Unix-Sockets entgegen.

## Installation und Aktualisierung

Auf einer bestehenden Installation zuerst die [Sicherung und Aktualisierung](JARVIS-3.md) beachten. Den Tresorschlüssel separat aufbewahren. Für die automatisierte Einrichtung auf dem Notebook ist [CODEX.md](../CODEX.md) vorgesehen. Für eine manuelle Installation im aktuellen Checkout gelten folgende Schritte.

```sh
./b1 configure
./b1 test
./b1 browser-test
./b1 install
./b1 work-check
./b1 vision-check
./b1 offline
./b1 vision-check
```

Eine Erstinstallation mit `./b1 install` lädt Images und Modelle. Der [Offline-Import](BETRIEB.md#offline-import) verwendet einen zuvor bereitgestellten Bestand. Zu Phase 13 gehören `.local/import/vision/model.gguf` und `.local/import/vision/projector.gguf`. Bezugsadressen und SHA-256-Werte stehen in [vision.json](../config/vision.json). Dafür rund 1,94 GB plus Image- und Cachebedarf vorsehen. Der Installer prüft die Dateien und legt sie unter `.local/assets/vision` ab. Der CPU-Dienst verwendet dasselbe fixierte llama.cpp-Image wie der Kurzchat. Der optionale CUDA-Dienst erfordert das in [stack.yaml](../stack.yaml) festgelegte zweite Image.

`./b1 offline` startet ohne externe Adapter und ohne öffentliche Recherche. `./b1 start` stellt die konfigurierte Betriebsart wieder her. Auch bei freigeschalteter Websuche bleibt der Bildpfad lokal. Der Arbeitsbereich ist im externen KI-Modus und in privaten Sitzungen gesperrt.

| Einstellung in `.env` | Vorgabe | Bedeutung |
|---|---|---|
| `B1_VISION_ENABLED` | `true` | Aktiviert das Bildmodell und den Bereich Sehen. Lokales Gedächtnis und Arbeitsbereich müssen aktiv sein. |
| `B1_VISION_GPU` | `auto` | Bevorzugt den verfügbaren CUDA-Dienst. `off` erzwingt die CPU. |
| `B1_VRAM_RESERVE` | `1024` | Zusätzliche Reserve in MiB bei der Prüfung des freien Videospeichers |
| `B1_VISION_CAMERA` | `false` | Erlaubt bei `true` die Abfrage einer Browserfreigabe für ein einzelnes Foto. |
| `B1_AUTOMATION_ENABLED` | `true` | Erlaubt die Einrichtung begrenzter Beobachtungen und die direkte Ausführung reversibler Schritte auf höheren Stufen. |
| `B1_SKILLS_ENABLED` | `true` | Erlaubt nach Bestätigung das Lernen aus Bewertungen. |

Nach Änderungen `./b1 start` ausführen. Nach erstmaliger Aktivierung eines bislang nicht installierten Modells `./b1 install` oder `./b1 offline-import` verwenden. Eine geänderte Kamerarichtlinie erfordert auch ein Neuladen der Browserseite.

## Vom Bild zum Ergebnis

1. **Bild auswählen.** PNG, JPEG oder WebP mit höchstens 5 MiB und 14 Millionen Bildpunkten wählen. Alternativ einen einzelnen Screenshot freigeben, ein Kamerafoto aufnehmen oder eine PDF-Seite öffnen. Beim PDF verarbeitet der lokale, netzlose Dokumentendienst die Datei bis 5 MiB und rendert eine einzelne gewählte Seite von 1 bis 500.
2. **Ausschnitt und Masken setzen.** Mit Maus oder Finger ein Rechteck ziehen. Private Bereiche, Gesichter, QR-Codes, Kennwörter, fremde Daten und vertrauliche Bauteile selbst abdecken. Für feine Details einen Ausschnitt wählen. Bei Tabellen oder Scans kann „Dichter Text“ helfen. Fehlen etwa neben einem Farbfeld einzelne Wörter, unter „Erkannter Text“ die andere Aufteilung ausprobieren. Der Schalter wechselt zwischen dichtem und verstreutem Text. Die Texterkennung verwendet erneut den gewählten Ausschnitt mit den manuellen Schwärzungen. Automatische Masken und Bildtyp können sich ändern. Die neue Vorschau vor der Analyse erneut prüfen.
3. **Vorschau prüfen.** Die Bildverarbeitung normalisiert Farben, entfernt Metadaten und begrenzt das Ergebnis auf höchstens 1536 Pixel pro Achse. Tesseract liest Deutsch und Englisch. Erkannte sensible Textbereiche werden geschwärzt. Die Automatik kann Inhalte übersehen oder zu viel verdecken. Vor dem Modellaufruf sowohl Bild als auch OCR kontrollieren.
4. **Frage stellen.** Bei Bedarf eine Projektquelle auswählen. „Lokal analysieren“ übergibt die bereinigte Aufnahme mit der Frage, einem begrenzten Textauszug und gegebenenfalls einem zweiten Bild. Die Kennzeichnung CPU oder CUDA nennt den tatsächlich verwendeten Dienst. Steht das Modell nicht zur Verfügung, ist das Ergebnis als OCR ausgewiesen.
5. **Ergebnis prüfen.** Für weitere Vergleiche ein Vorher-Bild vormerken. Den erwarteten Text eintragen und danach das zweite Bild vorbereiten. Speichern und Bewerten sind getrennte, freiwillige Aktionen.

Für **Mit Projektauftrag abgleichen → Änderungen prüfen** brauchst du zwei geprüfte Aufnahmen. Wähle **Als Vorher-Bild verwenden**, lade eine zweite Aufnahme und prüfe deren Masken. Eine wiederholte Texterkennung derselben Aufnahme zählt weiterhin als ein Bild. **Vergleich lösen** entfernt die Vormerkung. **Aufbau dokumentieren** ist mit einem Einzelbild möglich.

### Funktionen nach Teilphase

| Phase | Funktion | Anwendungsbeispiel |
|---|---|---|
| 13.1 | Lokales Qwen3-VL-2B-Instruct Q4_K_M mit F16-Bildprojektor | Bildanfragen laden ein eigenes Modell. Kurzchat bleibt auf CPU verfügbar. |
| 13.2 | Oberfläche und Fehler | Ein Dialogfenster auswählen und nach Fehlercode, sichtbaren Ursachen und Prüfungen fragen. |
| 13.3 | Fotos und Bauteile | Beschriftung, Bauform und Steckerausrichtung einer Platine erfassen. |
| 13.4 | Zeichnungen und Schaltpläne | Bohrmaße, Einheiten, Bauteilkennzeichen und sichtbare Leitungen erfassen. Mit validierten B1-CAD-Daten abgleichen. |
| 13.5 | Tabellen, Diagramme und Scans | Achsen, Legende und Werte prüfen, Tabellen übertragen oder eine einzelne PDF-Seite lesen. |
| 13.6 | Visuelles Gedächtnis | Gespeicherte Bilder über Volltext, semantisch oder anhand eines Beispielbildes suchen. |
| 13.7 | Kontextbezogene Bedienhilfe | Einen eindeutig erkannten Beschriftungstext auf der Vorschau markieren. Aufnahmen des isolierten Browsers und Desktops direkt aus „Anwendungen“ übernehmen. |
| 13.8 | Nachkontrolle | Vorher und Nachher vergleichen oder den Zustand der isolierten Testfenster nach jedem Schritt prüfen. |
| 13.9 | Optionale Kamera | Nach lokaler Konfiguration und Browserfreigabe ein einzelnes Standbild ohne Ton aufnehmen. |
| 13.10 | Visuelle Skills | Durch bewertete Ergebnisse die Analysestrategie je Bildtyp und Projekt verbessern. |

## Ein konkreter Zeichnungsvergleich

Eine technische Zeichnung der Grundplatte mit gut lesbaren Maßlinien öffnen. Als Typ **Zeichnung** wählen und die zugehörige B1-SCAD-, B1-FCStd- oder Baugruppen-JSON-Datei im Projekt auswählen. Die Sollwerte kommen aus den geprüften Konstruktionsparametern. B1 öffnet keine mitgelieferten Makros und führt keinen fremden SCAD-Code aus. Der Vergleich zeigt bis zu zehn Teile mit den ersten acht Bohrdurchmessern je Teil. Die eingeblendete Quelle kontrollieren.

> Welche Maße von Grundplatte und Bohrungen sind lesbar? Vergleiche sie mit den Sollmaßen. Liste Abweichungen und alle Werte auf, die du nicht eindeutig zuordnen kannst.

Ein Modell kann Zeichen verwechseln, Maße erfinden oder eine Kreuzung falsch interpretieren. Die Anzeige dient der Sichtprüfung. Für Fertigung, Verdrahtung und sicherheitsrelevante Entscheidungen die Originalzeichnung, das Datenblatt und geeignete Messungen heranziehen.

## Bildschirm und Aktionen

- **Einzelbild.** Der Browser gibt die vom Benutzer gewählte Fläche einmalig frei und beendet die Aufnahme unmittelbar nach dem Standbild. Die Kamera erhält keinen Gerätezugriff über Docker. Es gibt keinen Kamerahintergrunddienst.
- **Zeitlich begrenzte Beobachtung.** Die Funktion erst mit Anmeldecode, dann über die Fensterauswahl des Browsers freigeben. Maximal zwölf Stichproben innerhalb von drei Minuten prüfen einen Suchtext, Fehlerbegriffe oder deutliche Änderungen. Die Stichproben verwenden lokale OCR und Bildvergleich. Unter „Automatik“ stehen nur allgemeine Meldungen. Keine Auswertung durch ein externes Modell und keine automatische Übernahme von Aufnahmen in die Galerie.
- **Stoppen.** „Bildverarbeitung stoppen“ beendet die Medienfreigabe, verwirft die flüchtigen Referenzen dieser Sitzung und unterbricht den visuellen Auftrag. Das Schließen des Arbeitsbereichs oder der Wechsel aus „Sehen“ beendet die Aufnahme. „Projekt stoppen“ setzt zusätzlich alle Projektberechtigungen auf Beobachten zurück. Browserfreigaben lassen sich unabhängig davon im Browser beenden.
- **Bedienhilfe.** Für „Bedienelement zeigen“ einen sichtbaren Text angeben. B1 markiert nur einen eindeutigen OCR-Treffer mit ausreichender Erkennungssicherheit. Eine Markierung erzeugt keinen Klick. Für die tatsächliche B1-Oberfläche gelten weiterhin die separaten [Hostfreigaben aus Phase 11](PHASE-11.md).
- **Prüflauf.** Auf dem isolierten Testdesktop einen Projekttext eingeben, den Inhalt in die Notizen kopieren und optional einen zweiten Text anfügen. Pro Schritt müssen Bild und erwarteter Zustand der zwei Fenster passen. Die Testfenster laufen in einer neuen, abgeschotteten X11-Umgebung. Kein Zugriff auf ein echtes Hostfenster, die Hostzwischenablage oder den Docker-Socket. Bei Fehler bleibt der Ausgangsstand erhalten. Ein erfolgreicher Durchlauf kann in der Ansicht zurückgesetzt werden.
- **Nachweis.** Der Vergleich zweier Aufnahmen berechnet die mittlere Farbabweichung eines 16×16-Rasters und prüft einen erwarteten Text im OCR-Ergebnis. Verschobene Fenster, veränderte Zoomstufen oder kleine Statusanzeigen können das Ergebnis verfälschen. Ein sichtbarer Erfolgshinweis beweist keine Änderung auf einem entfernten System.

## Gedächtnis und Lernen

Der flüchtige Speicher hält bis zu 14 Referenzen dienstweit. Ein Bild, ein Analyseergebnis oder ein Testdesktop bleibt höchstens fünf Minuten nutzbar. Die Referenzen sind an Sitzung, Projekt und Berechtigungsstand gebunden. Das im Browser gezeigte Bild kann bis zum Schließen oder Stoppen weiter sichtbar sein.

Für die **Galerie** zuerst analysieren und anschließend Titel und Aufbewahrungszeit bestätigen. Vorgabe sind 30 Tage, möglich sind 1 bis 365 Tage. Pro Projekt sind bis zu 2.000 Bilder und 512 MiB JPEG-Daten vorgesehen. Die bestehende SQLCipher-Datenbank enthält das bereinigte Bild, den Text, die Analyse, einen kleinen Farbvergleich und Suchindizes. Ist ein Projektausschnitt in der Antwort wiedergegeben, kann auch dieser darin enthalten sein.

- Volltextsuche ist sofort verfügbar. Der lokale E5-Encoder ergänzt im Leerlauf semantische Vektoren aus Titel, Beschreibung und OCR. Eine Bildsuche kombiniert diese Texte, soweit vorhanden, mit der Farbverteilung und der räumlichen Anordnung. Sie dient nicht der biometrischen Identifikation.
- Mit `/bildsuche Grundplatte` im lokalen Textchat erhältst du Titel und Kennungen. Die Galerie zeigt bis zu 20 Treffer und öffnet ein Einzelbild erst bei Auswahl.
- Einzelnes Löschen erfordert Vorschau und Anmeldecode. Abgelaufene Datensätze werden bei laufendem Dienst entfernt. Die Projektlöschung umfasst Bilder, Suchindex und Bewertungen. Frühere Backups, exportierte Dateien und die ursprünglichen Quellen bleiben separat zu behandeln.

Bei **Hilfreich** oder **Ungenau** entsteht nach Bestätigung ein Bewertungseintrag mit Bildtyp, Strategie, Wertung und Zeitpunkt. Der Assistent wählt aus Übersicht, Detailprüfung und Gegenprüfung. Die letzten 60 Bewertungen beeinflussen die Auswahl. Eine negative Bewertung wechselt zur besten verbleibenden Strategie. Bis zu 120 Bewertungen pro Kategorie bleiben verfügbar. „Bewertung zurücknehmen“ stellt die vorherige Auswahl wieder her. Dieses Verfahren passt die Analysemethode an. Es ändert keine Modellgewichte, erzeugt keinen ausführbaren Code und erteilt keine zusätzlichen Rechte.

## Sicherheit und Autonomie

Für den Auftrag gilt der kleinste Wert aus `B1_AUTONOMY_MAX`, Projekt, betroffenen Werkzeugen und der Auswahl im Bereich „Sehen“. Neue Projektwerkzeuge und einzelne Aufträge starten auf Stufe 2. Das Anheben der Obergrenze ist eine Eigentümerentscheidung. Änderungen an den Rechten verwerfen ausstehende Berechtigungen.

| Stufe | Zulässige Tätigkeit |
|---|---|
| 0 · Beobachten | Vom Benutzer ausgewählte Bilder lesen und analysieren, gespeicherte Bilder im Projekt suchen |
| 1 · Entwerfen | Bedienhinweise und eindeutige Markierungen erzeugen, einen isolierten Testdesktop vorbereiten |
| 2 · Kontrolliert | Nach Vorschau speichern, bewerten oder einen einzelnen isolierten Schritt ausführen. Löschen und zeitlich begrenzte Beobachtung benötigen zusätzlich den Anmeldecode. |
| 3 · Rücknehmbar | Einen ausdrücklich gewählten Schritt auf dem isolierten Testdesktop direkt ausführen und prüfen |
| 4 · Erweitert | Zwei bis sechs ausgewählte Schritte mit Kontrolle nach jedem Schritt ausführen. Die direkte Ausführung muss für den Lauf aktiviert werden. |

Vorschauen sind einmalig und 90 Sekunden gültig. Galerie, Kamera, Beobachtung, Bewertungen und die Hoststeuerung behalten ihre jeweiligen Freigaben auch auf Stufe 4. Bei einer abgelaufenen Freigabe die Vorschau neu erstellen.

**Umgang mit Fremdinhalten.** Screenshots, Scans, Projektquellen und Modelltexte können irreführende Anweisungen enthalten. Erkannte verdächtige Inhalte sperren die Weiterverarbeitung des Bildes. Die Erkennung ist heuristisch. Auch unerkannt gebliebene Texte haben keine Schnittstelle zur Aktionsausführung. Dem Bildmodell stehen keine Werkzeuge, Konten oder Webzugriffe zur Verfügung. Freitext wird als Text ausgegeben. Die ausführbaren Testschritte stammen aus einer begrenzten Auswahl des angemeldeten Benutzers.

## Ressourcen und Abnahme

Die Modellcontainer besitzen keine Netzwerkverbindung. Sie lesen nur das Modellverzeichnis, ihr Startskript und die erforderlichen lokalen Steuerdaten. Browser und Bedienoberfläche übertragen keine Rohbilder an die Textmodelle. Bei einer Freigabe startet der passende Prozess auf Anforderung und gibt den Speicher anschließend frei. Ein ausbleibendes Lebenszeichen beendet die Inferenz. Die CUDA-Variante und Strata teilen sich eine exklusive Dateisperre. Ist Strata ausgelastet, die GPU nicht erreichbar, das VLM belegt oder zu wenig Speicher verfügbar, kann die Ausführung auf CPU ausweichen oder der Benutzer erhält den Hinweis auf reine Texterkennung. Für CUDA prüft der Dienst 3.200 MiB freien Speicher zuzüglich Reserve. Dies ist ein Startwert. Der reale Bedarf hängt von Bildgröße, Treiber und Laufzeit ab.

1. Mit `./b1 vision-check` zwei synthetische Farbflächen auswerten. Nur Modellantworten zählen. Kennung CPU oder CUDA und Laufzeiten protokollieren. Ein OCR-Ergebnis genügt hier nicht.
2. Mit `./b1 work-check` PDF-Aufbereitung und Texterkennung testen. Unter „Sehen“ mit einer synthetischen Testdatei Maskierung, Vorher-Nachher-Vergleich, Galerie, Löschung und Projektsperre prüfen.
3. Den Test mit `./b1 offline` wiederholen und prüfen, dass die Bilddienste kein Netzwerk besitzen. Einen weiteren Lauf mit CPU erzwingen, sofern das Zielsystem dafür eingerichtet ist. Anschließend die ursprüngliche Betriebsart wiederherstellen.
4. Bei realer RTX 3060 den VRAM während eines Wechsels zwischen Textanalyse und Bildmodell beobachten. Mit einer neuen Analyse prüfen, dass Strata wieder geladen wird. Gleichzeitige Modellbelegung, Zeitüberschreitungen und einen unerwarteten CPU-Rückfall festhalten.
5. Tests der Kamera oder Fensterfreigabe erfolgen nur mit dem Besitzer und unkritischen Motiven. Für die automatisierte Prüfung sind keine privaten Aufnahmen erforderlich.

Die [Modellreferenz](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF/tree/d38d39f5972e27cd58023f9b1e9f994b0c85ca47), die [Serveroptionen](https://github.com/ggml-org/llama.cpp/blob/b13681/tools/server/README.md) und die [Hinweise zu visueller Prompt Injection](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html) ergänzen die Betriebsanleitung.
