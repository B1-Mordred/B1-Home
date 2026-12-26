# Wie gut verstehen die vier Spracherkenner JARVIS-Befehle?

**CPU-Vergleich auf B1** · 26. bis 27. Dezember 2026 · [Bedienung](../../tools/B1-Medientest/LIESMICH.md) · [Einzelwerte](audio-vier.json) · [Bisherige Tests](README.md) · [Prüfsummen](pruefsummen.sha256)

**Für kurze deutsche Befehle zuerst Cohere Transcribe 2 Nano im lokalen Paralleltest ohne Ausführungsrechte erproben.** Bei Rauschen traf Nano 16 Sätze mehr als Whisper und benötigte im geladenen Zustand im Median 221 statt 1.988 ms. Bei klarem Ton lag Nano einen Treffer hinter Whisper. Die bisherige Whisper-Route bleibt bis zur Abnahme mit natürlichen Stimmen die Referenz.

**Cohere 2B lieferte den genauesten Wortlaut.** Gegenüber Nano traf es bei klarem Ton drei Sätze mehr und bei Rauschen zwei. Unter Rauschen gelangen fünf zusätzliche Sätze, drei andere verschlechterten sich. Für längere Diktate oder eine zweite Prüfung ist das größere Modell interessant, wenn genug Arbeitsspeicher verfügbar ist. Der Spitzenwert seines Containers lag bei rund 12,6 GiB gegenüber 3,2 GiB bei Nano. Die kleine Stichprobe rechtfertigt keinen ständigen Parallelbetrieb.

## Wortlaut und Antwortzeit

| Modell | Signal | Exakt /72 | Leer | Wortfehler /234 | WER | Median ms | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|
| Whisper Small | Klar | 61 | 0 | 18 | 7,7 % | 2029,0 | 2153,3 |
| Vosk Small DE | Klar | 44 | 0 | 45 | 19,2 % | 259,6 | 362,0 |
| Cohere Nano | Klar | 60 | 0 | 21 | 9,0 % | 235,4 | 361,3 |
| Cohere 2B | Klar | 63 | 0 | 16 | 6,8 % | 905,5 | 1163,8 |
| Whisper Small | 10 dB | 37 | 0 | 98 | 41,9 % | 1987,8 | 2185,9 |
| Vosk Small DE | 10 dB | 30 | 0 | 108 | 46,1 % | 297,1 | 531,6 |
| Cohere Nano | 10 dB | 53 | 0 | 42 | 17,9 % | 221,1 | 364,6 |
| Cohere 2B | 10 dB | 55 | 0 | 31 | 13,2 % | 877,2 | 1174,2 |

Zwei synthetische deutsche Piper-Stimmen lasen zwölf Sätze in drei Runden. Jeder der 72 Clips wurde klar und mit weißem Rauschen bei nominell 10 dB ausgewertet. Dazu kamen drei stille und drei reine Rauschclips. Alle vier Erkenner bekamen **dieselben 150 PCM-Blöcke**, mono mit 16 kHz und 16 Bit. Daraus ergeben sich 576 gewertete Transkriptionen und 24 Kontrollen. Die [ältere Paarmessung](README.md) ist eine eigene Stichprobe. Ihr Ton wurde nicht aufbewahrt.

Exakt bedeutet Gleichheit nach [Wortnormalisierung](../../tools/B1-Medientest/messwerte.py), die Wortfehlerrate WER zählt Ersetzungen, Auslassungen und Einfügungen bezogen auf die erwartete Wortzahl. Die 234 Wörter pro Signalart stammen aus 72 Sätzen. Der Median ist das Mittel der Ränge 36 und 37, p95 ist Rang 69. Gemessen wurde jeweils die vollständige Verarbeitung eines bereitliegenden Clips mit geladenem Modell. Ladezeit und Aufwärmen stehen separat.

## Welches Modell löst andere Fälle?

| Vergleich | Signal | Beide richtig | Nur erstes | Nur zweites | Beide verfehlt |
|---|---|---:|---:|---:|---:|
| Cohere Nano und Whisper Small | Klar | 57 | 3 | 4 | 8 |
| Cohere Nano und Whisper Small | 10 dB | 36 | 17 | 1 | 18 |
| Cohere 2B und Whisper Small | Klar | 60 | 3 | 1 | 8 |
| Cohere 2B und Whisper Small | 10 dB | 35 | 20 | 2 | 15 |
| Cohere 2B und Cohere Nano | Klar | 60 | 3 | 0 | 9 |
| Cohere 2B und Cohere Nano | 10 dB | 50 | 5 | 3 | 14 |

Jede Zeile betrachtet 72 gemeinsame Clips. „Nur erstes“ bedeutet, dass allein das zuerst genannte Modell den Satz exakt erkannte. Bei den zwölf unterschiedlichen Sätzen sind die Wiederholungen voneinander abhängig. Der Vergleich dient der Auswahl für die nächste Abnahme und liefert keine allgemeine Rangliste für gesprochenes Deutsch.

### Einzelne Sätze

Pro Zelle zuerst die Treffer mit klarem Ton, dann bei 10 dB, jeweils aus sechs Versuchen. Die Fallnamen beziehen sich auf die [Solltexte](../../tools/B1-Medientest/messwerte.py).

| Fall | Whisper | Vosk | Cohere Nano | Cohere 2B |
|---|---:|---:|---:|---:|
| ja | 6 / 6 | 6 / 6 | 6 / 6 | 6 / 6 |
| nein | 6 / 6 | 6 / 5 | 6 / 6 | 6 / 6 |
| menge | 6 / 3 | 6 / 5 | 6 / 5 | 6 / 4 |
| folge | 3 / 2 | 4 / 6 | 4 / 3 | 5 / 5 |
| auswahl | 6 / 6 | 6 / 6 | 6 / 6 | 6 / 6 |
| wiederholung | 6 / 6 | 1 / 1 | 5 / 6 | 6 / 6 |
| bauteil | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| lager | 5 / 0 | 0 / 0 | 5 / 2 | 6 / 4 |
| zeit | 6 / 3 | 5 / 1 | 5 / 5 | 5 / 4 |
| stopp | 5 / 0 | 6 / 0 | 5 / 4 | 5 / 3 |
| negation | 6 / 0 | 4 / 0 | 6 / 4 | 6 / 5 |
| frage | 6 / 5 | 0 / 0 | 6 / 6 | 6 / 6 |

Beim Bauteil BME280 scheiterten alle vier Erkenner in allen zwölf Versuchen. Aussprache, Erkennungsfehler und ausgeschriebene Zahlen lassen sich mit der gespeicherten Wortdistanz allein nicht trennen. 2B erhielt die bewusste Wiederholung in allen zwölf Versuchen, Nano in elf. Bei der langen Frage zum Regal lagen beide bei zwölf Treffern. Die stärkere Abhängigkeit von der Stimme verdient einen Nachtest. Bei Rauschen traf 2B für Thorsten 32 von 36 Sätzen und für das neutrale Emotional-Profil 23. Nano traf 27 und 26.

## Bleiben Stopp und Verneinung erhalten?

| Modell | Signal | Stopp oder Stop | nichts | Beide | nein | nicht | Beide |
|---|---|---:|---:|---:|---:|---:|---:|
| Whisper Small | Klar | 6 | 5 | 5 | 6 | 6 | 6 |
| Vosk Small DE | Klar | 6 | 6 | 6 | 6 | 6 | 6 |
| Cohere Nano | Klar | 6 | 5 | 5 | 6 | 6 | 6 |
| Cohere 2B | Klar | 6 | 5 | 5 | 6 | 6 | 6 |
| Whisper Small | 10 dB | 5 | 2 | 1 | 6 | 4 | 4 |
| Vosk Small DE | 10 dB | 0 | 2 | 0 | 6 | 1 | 1 |
| Cohere Nano | 10 dB | 6 | 4 | 4 | 6 | 5 | 5 |
| Cohere 2B | 10 dB | 6 | 3 | 3 | 6 | 6 | 6 |

Für jeden Satz gab es sechs Versuche pro Zeile. Die erste Spalte „Beide“ zählt die gemeinsame Präsenz von Stopp oder Stop mit „nichts“. Die zweite zählt „nein“ und „nicht“ im selben Transkript. Großschreibung und Satzzeichen spielen keine Rolle. Das Verfahren prüft weder Wortreihenfolge noch Bedeutung.

Beide Cohere-Varianten erkannten bei Rauschen das Stoppwort sechsmal, aber „nichts“ fehlte bei Nano zweimal und bei 2B dreimal. Bei Whisper fehlte „nichts“ in vier von sechs Fällen. Zwei dieser Abweichungen blieben ohne Unsicherheitshinweis. Ob die Bedeutung in einer anderen Wortform erhalten blieb, ist offen. Es wurden keine Transkripte gespeichert.

**Folgerung für JARVIS** · Ein Stopp-Hinweis sollte jede anstehende Aktion unterbrechen können. Bei unklarer Verneinung muss die Aktion gesperrt bleiben, bis der Nutzer sie eindeutig bestätigt. Ein unabhängiger Notstopp bleibt erforderlich. Die Messreihe hat keine echte Buchung oder Geräteaktion ausgelöst.

## Kontrollen und Ressourcen

| Modell | Stille /3 | Rauschen /3 | Laden ms | Warmprobe ms | Prozess MiB | Container MiB |
|---|---:|---:|---:|---:|---:|---:|
| Whisper Small | 0 | 0 | 763,2 | – | – | – |
| Vosk Small DE | 0 | 0 | 395,1 | – | – | – |
| Cohere Nano | 0 | 0 | 1013,1 | 190,0 | 3390 | 3298 |
| Cohere 2B | 0 | 0 | 2754,4 | 742,1 | 12985 | 12924 |

Stille und Rauschen zählen nichtleere Ausgaben. Für Cohere wird auch bei digitaler Stille die tatsächliche Modellausgabe gewertet. Die beiden Speicherwerte sind beobachtete Maxima des Prozesses und des gesamten Testcontainers einschließlich seines temporären Dateisystems. Sie lassen sich nicht addieren. Ein Strich kennzeichnet eine fehlende getrennte Messung. Die Ladezeiten schließen Python-Importe und die Übertragung der Modelldateien aus. Die Aufwärmung von Cohere verwendete eine zusätzliche Erkennung des ersten Clips.

Keine der 24 Negativkontrollen erzeugte Text. Alle 300 Cohere-Ausgaben einschließlich der Kontrollen endeten mit dem Ende-Token. Die Speicherspitzen von Prozess und Container beruhen auf unterschiedlichen Linux-Zählern. Der Prozesswert enthält auch geteilte Speicherseiten. Während der 2B-Reihe standen dem Host bei den sekündlichen Stichproben mindestens 13.411 MiB zur Verfügung. Beim Laden weiterer Modelle ist die Reserve erneut zu prüfen.

Für einen Einsatz im Sprachdialog ist die Lebensdauer des Modellprozesses entscheidend. Beim lokalen Aufruf mit neuem Prozess pro Auftrag fallen Laden und Initialisierung erneut an. Vor einer Umstellung sollten deshalb die Zeit vom Ende der Sprache bis zur ersten hörbaren Antwort sowie die Last neben Strata gemessen werden.

## Messaufbau und Nachtest

* Getrennter Entwicklungsstand auf Basis von `d2d8d70`. Die Erkennung nutzt den lokalen JARVIS-Decoder für faster-whisper Small mit int8 und drei Threads. Vosk 0.3.45 verwendet Small DE 0.15. Piper 1.3.0 erzeugt die Clips mit Thorsten Medium und dem neutralen Profil von Thorsten Emotional Medium.
* Cohere Transcribe 2 Nano und 2B liefen jeweils im eigenen CPU-Container mit vier Rechenthreads, PyTorch 2.16.0+cpu und Transformers 5.27.1. Die [Prüfsummen](../../tools/B1-Medientest/cohere_2.json) fixieren je zehn Dateien. Sprache Deutsch, Modus `verbatim`, FP32, höchstens 64 neue Tokens, keine Wortausrichtung. Der Decoder erhielt keine Solltexte, Befehlsgrammatik oder sonstigen Hilfen.
* Alle vier Modelle liefen der Reihe nach, ohne Netzwerk, Host-Mounts, Geräte oder Zugriff auf eine produktive Sprachsitzung. Keine GPU-Inferenz. Die CPU war nicht exklusiv reserviert. Die Zeiten eines dauernd geladenen Prozesses können von einem Dienst abweichen, der für jede Transkription ein Modell neu lädt.
* Für die nächste Stufe sind mit Einwilligung verschiedene natürliche Stimmen, Abstände und Räume sowie ein Echo- und Abbruchtest erforderlich. Die vorliegende Messung prüft keine Sprecheridentität und schaltet keine Aktionen frei. Sie ändert keine Modellwahl.
