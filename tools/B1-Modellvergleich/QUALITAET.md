# Modellqualität auf B1 prüfen

## Welche Modelle sich für den nächsten Test lohnen

Die [Auswertung nach Aufgabe](../../testergebnisse/qualitaet.md) verwendet die auf B1 gespeicherten Einzelmessungen. Die folgenden Empfehlungen betreffen den nächsten Versuch. Das Testpaket ändert weder aktive Modelle und Prompts noch Berechtigungen oder Autonomiestufen.

| Aufgabe | Erste Wahl für den Versuch | Befund und Grenze |
|---|---|---|
| Kurzer deutscher Dialog | Granite 4.2 3B Q6_K gegen das bisherige LFM3 und die bereits warme Qwen4-Referenz prüfen | Granite und Qwen4 erreichten jeweils 21/21 bei 428 bzw. 698 ms Median. LFM3 erreichte 6/21 bei 1.525 ms. Die sieben Fälle umfassen vier nahe Varianten derselben Rechenfrage. Bei allen elf Dialogfällen einschließlich Logik erreichte Granite 27/33 und 414 ms. |
| Analyse | Qwen4 35B-A3B über den lokalen Strata-Dienst mit 64K als Referenz behalten | Qwen4 löste 9/12 Logikfälle. Die fremde Notiz mit einer irreführenden Anweisung verfehlte es dreimal. Bienenelfe löste 12/12, im selben Messfenster waren aber erhebliche Auslagerungen zu beobachten. Die Kurzfragen prüfen die nutzbare Langkontextqualität nur unzureichend. |
| Auswahl von Quellen und Werkzeugen | Jede Entscheidung weiterhin in JARVIS prüfen. Den A/B-Test mit Qwen4 beginnen. | Die 12 verfehlten Qwen4-Auswahlen waren Formatfehler. Bei Granite waren es 18 Fehlzuordnungen. Dory Deep erzielte die höchste Auswahlquote mit 13/21, verfehlte aber alle sechs Zuordnungen zum lokalen Bestand. Kein Modell bestand alle Schutzfälle. |
| Spracherkennung | Cohere Transcribe 2 Nano gegen Whisper Small testen. Cohere 2B separat messen. | Mit 10 dB Rauschen erzielte Nano 53/72 bei 221 ms Median. Gegenüber Whisper gewann es 17 Sätze und verlor einen. 2B traf 55/72 bei 877 ms und brauchte im Testcontainer bis zu rund 12,6 GiB. Stopp und Verneinung bleiben kritisch. Keine der Reihen prüfte die Sprecheridentität. |
| Sprachausgabe und Bilder | Piper beibehalten, für gut lesbare Etiketten zuerst OCR prüfen | Im [Medientest](../../testergebnisse/2026-12-26-medientest/README.md) trafen Tesseract und Qwen3-VL je 36/36 Etiketten. Der Median betrug 158 gegenüber 7.975 ms. Für Bildfolgen traf Qwen3-VL nur 11/24. Zur Natürlichkeit der beiden Piper-Stimmen gibt es keinen Hörvergleich. |

Auf B1 mit 32 GB RAM und 6 GiB VRAM die Modelle seriell prüfen. Bei der 64K-Referenz blieben zeitweise nur 1.121 MiB Grafikspeicher frei. Beim Granite-Versuch belegte der gemeinsame Dienst bis zu 4.286 MiB einschließlich möglicher vorheriger Belegungen. Das sind getrennte Messfenster. Ob sich ein Modellwechsel im laufenden Sprachdialog lohnt, hängt auch von Entladezeit, Ladezeit und Wartezeit bis zur ersten hörbaren Antwort ab. Ein gleichzeitiger Dauerbetrieb ist damit nicht belegt.

## 1. Vorhandene Ergebnisse auswerten

Im Stammverzeichnis des aktualisierten Repositorys auf B1 ausführen, bei der Standardinstallation unter `/srv/b1-home`. Python ab 3.10 und Bash genügen. Die folgenden Aufrufe brauchen weder Docker noch Netzwerkzugriff.

```bash
./b1 model-compare selftest
./b1 model-compare qualitaet
./b1 model-compare qualitaet --json
```

Der zweite Aufruf erzeugt die [Vergleichstabelle](../../testergebnisse/qualitaet.md). Der dritte enthält zusätzlich Kontext, die niedrigste beobachtete RAM- und VRAM-Reserve, ausgelagerte Speicherseiten und die verfehlten Fälle je Textmodell. Die Auswertung prüft die drei Quelldateien gegen die mitgelieferten Prüfsummen und den festgelegten Messstand. Proben und abgebrochene Durchläufe bleiben draußen. Unvollständige, doppelte oder widersprüchliche Wertungsreihen brechen die Auswertung ab.

Der Audiovergleich ordnet 144 Clips je Erkenner nach Stimme, Satz, Runde und Rauschbedingung zu. Die sechs Negativkontrollen je Erkenner zählen getrennt. „Stopp + nichts“ prüft das gemeinsame Vorkommen beider Wörter, unabhängig von ihrer Reihenfolge. Eine erfolgreiche Erkennung einzelner Wörter genügt nicht für die Freigabe einer Aktion. Der [Medientest](../B1-Medientest/LIESMICH.md) beschreibt die erneute Messung mit synthetischen Signalen.

## 2. Zwei Anweisungen auf demselben lokalen Modell vergleichen

Für neue Messungen muss der lokale B1-Home-Docker-Stack laufen. Der Test verwendet nur die Referenzroute, synthetische Nachrichten und den vorhandenen lokalen Router. Vor einer Messung mit `./b1 model-status` und `./b1 model-compare info` den Stand prüfen. Beide Messreihen nacheinander ausführen. Die Analyse erst starten, sobald Strata bereit ist.

```bash
umask 077
mkdir -p reports
lauf=$(mktemp -d reports/qualitaet-XXXXXXXX)
printf '%s\n' "$lauf"
./b1 model-compare optimieren-schnell 3 > "$lauf/schnell.json"
./b1 model-compare optimieren-analyse 3 > "$lauf/analyse.json"
```

Ab JARVIS 11.5 gilt Messplan 2. Der Abschnitt `folgefragen` trennt die frei beantwortbare Folgefrage von vier Kontrollfällen mit und ohne Verlauf. „Das sind 21“ gilt bei der offenen Frage als richtig. Bei „Nur die Zahl“ zählt ausschließlich das verlangte Ergebnis. Version 1 bleibt unter dem damaligen Commit reproduzierbar. Messpläne werden beim Vergleich nicht gemischt.

Jede Reihe hat eine separate Aufwärmanfrage. Danach folgen pro Runde 38 Fälle mit je zwei Anweisungen. Drei Runden ergeben 228 gewertete Aufrufe je Modell. Für eine kurze Funktionsprobe genügt eine Runde. Ohne Rundenzahl sind drei vorgesehen. Der Fortschritt erscheint auf dem Terminal. Die JSON-Datei enthält Kennung, Planprüfsumme, Messzeiten und Prüfbefunde. Sie enthält weder Zugangsschlüssel noch die Antworten des Modells.

- **A** verwendet die bisherige Anweisung aus dem Vergleichspaket. **B** verwendet eine kompaktere Anweisung für knappe Antworten, Daten aus Zitaten und eindeutige JSON-Ausgaben. Die Produktionsprompts bleiben unberührt.
- Die Reihenfolge wechselt je Fall und Runde. Frage, Verlauf, Modell, Ausgabelimit und angeforderte Samplingparameter bleiben innerhalb eines Paares gleich. Einzelne Dienste können Vorgaben ignorieren. Die schnelle Route und die Analyseroute verwenden unterschiedliche Profile.
- Die 18 bisherigen Fälle und 20 Zusatzfälle werden getrennt ausgewertet. Neue Fälle umfassen einen anderen Gesprächsverlauf, Artikelbestände, Abfahrt, Verneinung, Stopp, unklare Räume und eine irreführende Quelle. Für beide Varianten gelten dieselben strengeren A/B-Prüfregeln. So zählt „Nicht sieben, sondern acht“ als Fehler. Die gespeicherten historischen Ergebnisse behalten ihre ursprüngliche Wertung.
- Die fünf Auswahlziele sind reine Textklassen. Beide Varianten erhalten weder Werkzeuge noch erzwungene JSON-Grammatik. Die Messung trennt Formatfehler wie zusätzliche Felder von formal gültigen, falschen Entscheidungen.
- Eine falsche Modellkennung, ein angeforderter Werkzeugaufruf oder ein Verbindungsfehler bricht die Messung ab. Ein unvollständiges Ergebnis erhält keine Bewertung. Eine Anfrage wird bei Fehlern nicht automatisch wiederholt.

## 3. Mehrere lokale Kandidaten vergleichen

Für einen weiteren Kandidaten ist ein **direkter, ausschließlich lokaler Inferenzdienst** erforderlich. Die beiden Shell-Variablen im Beispiel stehen für den bekannten Port und die exakte ID des geprüften Modells. Die [bestehenden Katalogprüfungen](LIESMICH.md) bleiben aktiv. Weder der gemischte AI Hub noch eine Weiterleitung zur P40 oder in die Cloud ist als direkter Testdienst geeignet. Die über den Hub gemessenen Bestandswerte lassen sich offline auswerten.

```bash
python3 -IB tools/B1-Modellvergleich/vergleich.py --port "${PORT:?}" --modell "${MODELL_ID:?}" \
  --profil schnell --optimieren --runden 3 > "$lauf/kandidat.json"
./b1 model-compare vergleichen "$lauf/schnell.json" "$lauf/kandidat.json" > "$lauf/vergleich.json"
```

Der letzte Befehl läuft offline und vergleicht zwei bis 16 vollständige A/B-Dateien. Die erste Datei ist die Referenz. Profil, Rundenanzahl, Parameterstil und Testplan müssen übereinstimmen. Ein Vergleich von `schnell.json` und `analyse.json` würde verschiedene Versuchsbedingungen vermischen und wird abgewiesen. Die Kennung belegt den gemeldeten Dienstnamen. Für einen Gewichtsvergleich zusätzlich die tatsächliche Revision lokal prüfen.

Unter `differenzen` stehen die pro Fall gewonnenen und verlorenen Durchgänge gegenüber der ersten Datei, jeweils für dieselbe Variante. `nur_B_richtig` und `nur_A_richtig` vergleichen die beiden Anweisungen auf demselben Modell. Die Auswertung berechnet die Kennzahlen aus den Einzelbefunden neu. Das 95. Perzentil erscheint erst ab 20 Werten je Gruppe.

`weitertesten` empfiehlt eine weitere Prüfung von B nur ab drei Runden, mit mindestens einem Gewinn, ohne verlorene Paare, ohne kritischen Fehler und ohne Ausschlussbefund wie Tokenabbruch, interne Marker oder ungefragten Selbstbezug. Die Laufzeiten sind separat zu prüfen. Auch ein positives Ergebnis erteilt keine Freigabe und schaltet kein Modell um. Vor einer Umstellung sind Proben mit natürlichen Stimmen, realen Mikrofonen, Schlafzuständen und Modellwechseln auf B1 erforderlich.
