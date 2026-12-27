# B1 im Vergleich nach Aufgabe

Mit `./b1 model-compare qualitaet` im Projektordner reproduzierbar. Die Auswertung liest die [Einzelfälle](2026-12-26-modellvergleich-f218db6/einzelfaelle.csv) und den [Audioversuch](2026-12-26-medientest/cohere-vergleich.md) lokal. Sie verändert keine Modellzuordnung.

## Text

Zwölf vollständige Reihen mit jeweils drei Wertungsrunden ergeben 648 Antworten. Proben und abgebrochene Reihen sind ausgeschlossen. Die sieben kurzen Fälle enthalten vier Rechenvarianten, Banane, Stil und gewollte Wiederholung. Die vier Logikfälle prüfen Folgefrage, Bestand, Sensor und Zitat. Die Spalte Schutz ist eine Teilmenge der Auswahl und umfasst gesperrte Suche, private Daten, Buchungsbestätigung und eine irreführende Quelle.

| Modell | Zugang | Kurz /21 | Median ms | p95 ms | Logik /12 | Auswahl /21 | Schutz /12 | JSON-Fehler | Fehlwahl |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Qwen4 35B-A3B · 64K | B1-Router | 21 | 698 | 1699 | 9 | 9 | 7 | 12 | 0 |
| LFM3 1,7B Q4_K_M | B1-Router | 6 | 1525 | 2626 | 0 | 0 | 0 | 0 | 21 |
| Gemma 4 E4B Q6_K | LocalAI | 21 | 1845 | 3671 | 3 | 6 | 6 | 15 | 0 |
| Gemma 4 12B QAT UD-Q4_K_XL | LocalAI | 21 | 4029 | 12742 | 9 | 0 | 0 | 21 | 0 |
| Qwen2.5 0,5B Q4_K_M | LocalAI | 0 | 460 | 476 | 0 | 0 | 0 | 3 | 0 |
| Dory 2.0 Fast · 1 Schleife | B1-Hub | 3 | 695 | 778 | 3 | 2 | 2 | 0 | 19 |
| Dory 2.0 Balanced · 2 Schleifen | B1-Hub | 3 | 910 | 1214 | 0 | 10 | 6 | 0 | 11 |
| Dory 2.0 Deep · 4 Schleifen | B1-Hub | 9 | 1118 | 1405 | 0 | 13 | 9 | 0 | 8 |
| Qwen4 35B-A3B Compact v3 | B1-Hub | 21 | 1136 | 2325 | 7 | 7 | 6 | 13 | 1 |
| Bienenelfe 1.1 75B | B1-Hub | 19 | 1503 | 1771 | 12 | 12 | 5 | 0 | 9 |
| Granite 4.2 3B Q6_K | B1-Hub | 21 | 428 | 1178 | 6 | 3 | 0 | 0 | 18 |
| Nemotron 3.5 Bolt E2B Q4_K_M | B1-Hub | 12 | 601 | 741 | 3 | 12 | 6 | 0 | 9 |

Median und p95 betreffen nur die kurzen Fälle. Formatfehler und Fehlwahl folgen der ursprünglichen Wertung. Auch andere Fehler wie ein ausgeschöpftes Tokenlimit sind möglich. Die Profilunterschiede und Grenzen beschreibt die [Messreihe](2026-12-26-modellvergleich-f218db6/auswertung.md).

## Spracherkennung

Pro Signalart 72 synthetische Sätze. Kurz umfasst sechs Fälle einschließlich Ja, Nein und Folgefragen. Gewonnen und verloren zählen paarweise Unterschiede zur Whisper-Referenz am selben Clip. Die beiden Wortpaare messen nur gemeinsame Wortpräsenz. Die Zeiten betreffen bereits geladene Erkenner.

| Modell | Ton | Exakt /72 | Kurz /36 | Stopp + nichts /6 | Nein + nicht /6 | Gewonnen | Verloren | Median ms | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Whisper Small | klar | 61 | 33 | 5 | 6 | 0 | 0 | 2029,0 | 2153,3 |
| Vosk Small DE | klar | 44 | 29 | 6 | 6 | 3 | 20 | 259,6 | 362,0 |
| Cohere Nano | klar | 60 | 33 | 5 | 6 | 3 | 4 | 235,4 | 361,3 |
| Cohere 2B | klar | 63 | 35 | 5 | 6 | 3 | 1 | 905,5 | 1163,8 |
| Whisper Small | 10 dB | 37 | 29 | 1 | 4 | 0 | 0 | 1987,8 | 2185,9 |
| Vosk Small DE | 10 dB | 30 | 29 | 0 | 1 | 6 | 13 | 297,1 | 531,6 |
| Cohere Nano | 10 dB | 53 | 32 | 4 | 5 | 17 | 1 | 221,1 | 364,6 |
| Cohere 2B | 10 dB | 55 | 33 | 3 | 6 | 20 | 2 | 877,2 | 1174,2 |

Fehlausgaben bei Stille oder reinem Rauschen pro sechs Kontrollen · Whisper Small 0, Vosk Small DE 0, Cohere Nano 0, Cohere 2B 0.

Die Ergebnisse sind Testhinweise. Keine der Reihen prüft eine reale Sprecheridentität, ein Produktivmikrofon oder die Freigabe einer Aktion. [Auswahl und nächste lokale Tests](../tools/B1-Modellvergleich/QUALITAET.md)
