# JARVIS erklären, Einstellungen finden und per Sprache ändern

Frage im lokalen Textchat oder im geprüften Sprachchat „Wie funktioniert dein Lernmodus?“. Mit „Zeig mir das“ öffnest du den erklärten Bereich. Alternativ kannst du direkt „Zeig mir den Lernmodus auf dem Bildschirm“ sagen. Das Ziel wird auf dem B1-Bildschirm hervorgehoben. Die Anzeige allein ändert keinen Wert.

## Was JARVIS über sich weiß

| Frage | Grundlage der Antwort |
|---|---|
| „Wer bist du?“ oder „Welche Version hast du?“ | Die im Projekt ausgewiesene JARVIS-Version. |
| „Was kannst du alles?“ | Beispiele und bei geprüfter Stimme die im Projekt verfügbaren Werkzeuge. |
| „Welche Rechte habe ich?“ | Im Textchat die Projektgrenzen, bei Sprache die eigene wirksame Stufe und Freigaben. |
| „Welche Modelle fehlen auf B1?“ | Letzte lokale Dateiprüfung und [Modellwarnungen](MODELLVERSORGUNG.md). Es wird kein Download gestartet. |
| „Welches Modell nutzt du?“ | Gespeicherte Wahl und voraussichtliche Route für Text und Sprache bei aktueller Last. Die Sprachroute hängt zusätzlich vom Stimmprofil ab. Ist der Router unerreichbar, nennt JARVIS diese Einschränkung. |
| „Wie funktioniert deine Spracherkennung?“ | Regeln des lokalen Vergleichs, im Textchat die verfügbaren Erkenner und bei Sprache die persönliche Stufe sowie der Erkenner der aktuellen Frage, sofern gemeldet. |
| „Ist der Lernmodus aktiv?“ | Zustand des Projekts und Teilnahme der aktuellen Anmeldung. |
| „Wie ist deine Persönlichkeit eingestellt?“ | Ton, Antwortlänge, Humor und feste Stilmerkmale des aktiven Profils. Der persönliche Freitext wird nicht vorgelesen. |

Für diese Auskünfte nutzt JARVIS lokale Regeln und Statusdaten. Sie funktionieren ohne Websuche und ohne Antwort eines Sprachmodells. „Zeig mir das“ bezieht sich einmalig auf den zuletzt erklärten Bereich und verfällt nach zwei Minuten. Das setzt Gedächtnis ab Stufe 2 und bei Sprache das Gesprächsrecht voraus. Nach einem Wechsel von Projekt, Stimme oder Eingang bitte das Ziel erneut nennen.

## Welche Freigaben nötig sind

Unter **Stimmen → eigenes Stimmprofil → Bearbeiten** legst du die Rechte fest. Die niedrigste Grenze aus Stimmprofil, Projekt und beteiligten Werkzeugen gilt. Die Änderung der Rechte selbst erfolgt am B1 mit Anmeldecode. Beachte vor dem Speichern die Hinweise im Editor. Eine Rechteänderung setzt unter anderem die persönliche Ansprache, Merkposten, die dauerhafte Browserwahl und die Sprachmessungen zurück. Eine ausdrücklich gespeicherte Sprachoptimierung über Stufe 2 fällt auf Stufe 2 zurück. Die Voreinstellung ohne gespeicherte Wahl bleibt bei Stufe 3. Prüfe danach die Sprachoptimierung und aktiviere die Stimmprüfung wieder.

| Freigabe | Beispiel und Wirkung |
|---|---|
| Stufe 1, geprüfte Stimme | „Welche Version hast du?“ Allgemeine Erklärung und eigene Freigaben. |
| Stufe 3, Persönliche Werkstatt und Navigation | „Zeig mir die Modellwahl“, „Öffne meine Berechtigungen“ oder „Zeig mir die Spracherkennung“. Die Sprachansicht wählt dein geprüftes Profil. Bei mehreren Profilen ohne Sprachzuordnung wählst du selbst. |
| Stufe 3, Gespräch und Rückfragen sowie persönliche Antwortvorlieben | „Antworte mir kurz“, „Antworte mir ausführlich“, „Sprich mit mir langsamer“, „Duze mich“. Die persönlichen Vorlieben werden direkt nach den bestehenden Regeln gespeichert. Das Sprechtempo als Vorliebe wirkt mit situativem Ausdruck. |
| Stufe 4, Navigation und zusätzlich **B1-Einstellungen per Sprache ändern** | „Stelle die Lautstärke auf 70 Prozent“, „Setze den Tonfall auf direkt“ oder „Schalte den Lernmodus aus“. Erst die gesonderte Sprachbestätigung speichert die Änderung. |
| Gleiche Stufe 4, mit Anmeldecode am Bildschirm | „Aktiviere den Lernmodus“, „Stelle das Textmodell auf Qwen4“ oder „Stelle die Sprachoptimierung auf Stufe drei“. JARVIS öffnet den Bereich und schlägt die Auswahl vor. Der bestehende Prüfschritt, die betroffenen Werkzeugrechte und die Einwilligung bleiben erforderlich. |

Für die vollständige Navigation und übergreifende Änderungen brauchen Sprachbefehle, Werkstatt und Gedächtnis die jeweilige Stufe. Das zusätzliche Recht auf Stufe 4 ist für bestehende und neue Profile zunächst aus. Mit [persönlicher Direktfreigabe](SPRACHDIALOG.md#direkte-sprachfreigaben-für-ein-stimmprofil) lassen sich vorgegebene Einstellungen für Stimme und Ausdruck auch an zugelassenen B1-Mikrofonen und privaten Festterminals ändern. Die Bestätigung erfolgt am selben Eingang. Für getippte Anfragen das Profil dort per persönlichem Code entsperren. Der Lernmodus und die Verwaltung von Freigaben bleiben dem angemeldeten lokalen Browser vorbehalten.

Am [Raumterminal](TERMINALS.md#sprechen-und-anzeigen) kannst du mit bestätigter Stimme, Navigation und Stufe 3 auch das dortige Display und Vorlesen steuern. Sage „Zeig mir die Terminaleinstellungen“ oder „Schalte den Nachtmodus ein“. Das ändert jeweils nur das aktuelle Gerät.

Unter **Stimmen** stehen beim Profil die nach Stufenprüfung gesperrten Funktionen mit ihren wirksamen Grenzen. Im angemeldeten lokalen Browser öffnen „Zeig mir die Modellwahl“ und „Zeig mir die Autonomie“ genau die benannte Seite. Dafür genügen bei aktiver Werkstatt das persönliche Navigationsrecht, eine verifizierte Stimme, Profil, Projekt und Sprachbefehle ab 3 sowie Werkstatt und Gedächtnis ab 2. Die Ausnahme gilt nur für die direkte Anfrage. Aktuelle Werte abfragen, ein anderes Ziel öffnen oder eine Änderung vorschlagen erfordert weiterhin die jeweiligen vollen Rechte. Eine Änderung der Lautstärke auf ganz B1 braucht Stufe 4 und eine zweite bestätigte Eingabe. Die persönliche Vorliebe „Antworte mir kurz“ braucht Gedächtnis und Sprachbefehle auf 3, keine Erhöhung der Werkstatt.

Im angemeldeten Browser lässt sich die Modellwahl auch direkt unter **Arbeit → System** öffnen. Das Öffnen erteilt keine Freigabe zur Ausführung. **Arbeit → Autonomie** zeigt die Projektgrenzen. Vor einer Änderung die Vorschau beachten. Die Stufen gelten auch für andere Funktionen desselben Werkzeugs.

## Sprachbestätigung

1. Stelle eine neue Anfrage, etwa „Stelle das Sprechtempo auf 105 Prozent“.
2. JARVIS nennt die Wirkung und drei zufällige Wörter für die Bestätigung.
3. Starte am selben Eingang eine neue Aufnahme und sage „Bestätige Einstellung“ mit genau diesen drei Wörtern. Die vollständige Stimmprüfung muss erneut bestehen.
4. Eine andere Antwort wie „Nein“ oder „Ja“, Ablauf nach 60 Sekunden, Widerruf oder ein zwischenzeitlicher Profilwechsel verwirft die Bestätigung.

Die Änderungen an Lautstärke (35–100 %), Sprechtempo (80–120 %), Sarkasmus (0–25 %), Tonfall (natürlich, direkt, trocken), Humor (dezent, sanft, trocken) und Antwortlänge (kurz, normal, ausführlich) gelten für das aktive Profil auf **ganz B1**. Du kannst sie mit einem neuen Befehl oder unter **Einstellungen → Stimme & Persönlichkeit** zurückstellen.

„Schalte den Lernmodus aus“ beendet nach Bestätigung den aktuellen Durchlauf für das Projekt und entfernt dessen dauerhafte Lernfreigabe. Bereits erfasste Beispiele bleiben erhalten. Zum Starten ist der lokale Code erforderlich. Sprich den Code nie ins Mikrofon.

Die Sprachsteuerung kann keine Rechte vergeben und keine beliebigen Konfigurationswerte setzen. Nur die freigegebenen Befehle in einer geprüften Aufnahme lösen Änderungen aus. Textchat, Modellantworten und Webinhalte können keine Sprachbestätigung erteilen.
