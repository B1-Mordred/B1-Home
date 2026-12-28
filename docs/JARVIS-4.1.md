# JARVIS 4.1 · Lokale Sprechererkennung

Diese Anleitung beschreibt die sitzungsgebundene Aktivierung. [JARVIS 4.2](JARVIS-4.2.md) erweitert den Betrieb um separat erlaubte Sprachstationen, Echounterdrückung, Rückfragen und lokale Leserechte. Die folgenden Grenzen zu Anmeldung und Verlauf gelten für den Betrieb ohne diese zusätzlichen Freigaben.

JARVIS kann denselben Benutzer am Notebook, über USB und an verschiedenen Kameras erkennen. Das Aktivierungswort startet eine Frage. Der lokale Sprachdienst prüft die Stimme des **anschließenden Satzes**. Der Besitzer entscheidet am B1, wer welche Werkzeuge und Quellen nutzen darf. Alle Mikrofone bleiben bei der Installation aus.

## Auf B1 aktualisieren

Vorausgesetzt sind eine funktionierende B1-Home-Installation auf Linux x86_64 mit Docker, lokalem Chat, Sprache, Gedächtnis und Arbeitsbereich. Bei einer Neuinstallation zuerst die [Grundinstallation](../README.md) durchführen. Nutze das lokale KI-Profil. Der Stimmvergleich steht bei externer Analyse und im privaten Gespräch nicht zur Verfügung.

Für eine vorhandene Installation zuerst lokale Änderungen und die getrennte Sicherung des Tresorschlüssels prüfen. Bei laufendem ALSA-Listener vor dem Update `./b1 listener-off` verwenden. Im Checkout ausführen.

```sh
git status --short
git pull --ff-only
./b1 configure
./b1 test
./b1 backup
./b1 speakers-install
./b1 offline
```

Der einmalige Bau aktualisiert die Images für Weboberfläche und Sprachdienst. Bei bereits freigegebenen Kameras wird auch deren Image neu gebaut und geprüft. **Mit Kameras** anschließend `./b1 offline-cameras` starten. Bei erstmaliger Einrichtung oder zuvor abgeschalteten Kameras zuerst `./b1 cameras-install` und die [Gerätefreigabe](PHASE-14.md) durchführen. Anschließend den Browser neu laden und über [B1-Home](http://127.0.0.1:8787) anmelden. Der Code kommt aus `./b1 login`.

Beim Bau lädt Docker die Abhängigkeiten und prüft beide Modelle anhand ihrer SHA-256-Werte. Die zusätzlichen Modellgewichte umfassen rund 382 MB. Beim Start sind weder Internet noch ein zweiter KI-Rechner erforderlich. Beide Modelle laufen auf der CPU. Die Kameras benötigen nur die jeweils genehmigte LAN-Verbindung. Für die Offline-Installation auf einem baugleichen Linux-amd64-Rechner die Images aus demselben Commit vorbereiten. Für einen isolierten B1 neben dem [Offline-Bestand](BETRIEB.md#offline-import) die aktualisierten Images mitnehmen.

```sh
./b1 speakers-install
docker image save -o b1-stimmen.tar b1-home-web:3 b1-home-voice:1
```

Bei Kamerabetrieb auf dem Vorbereitungsrechner zusätzlich `./b1 cameras-install` und `docker image save -o b1-kameras.tar b1-home-cameras:4` ausführen. Auf B1 mit `docker image load -i b1-stimmen.tar` und gegebenenfalls `docker image load -i b1-kameras.tar` einlesen. Nur die Images übertragen. Die Stimmprofile bleiben auf dem Zielgerät. Eine Erstinstallation benötigt auch die übrigen Modelle und `./b1 offline-import`.

## Erste Stimme einrichten

1. Im gewünschten Projekt unter **Arbeit → Autonomie** die Grenzen prüfen. Das Werkzeug **Sprachbefehle** startet wie das Projekt üblicherweise auf Stufe 2. Die Änderung einer Stufe beendet bestehende Freigaben.
2. Unter **Audio** das Mikrofon für die drei Proben wählen. Im Chat **Stimmen → Stimme einrichten** öffnen. Ein Kürzel genügt. Rolle, persönliche Stufe und [Rechte](JARVIS-8.5.md#persönliche-sprachrechte) auswählen.
3. Nur mit Einwilligung der sprechenden Person fortfahren. Anmeldecode eingeben, **Drei Proben vorbereiten** wählen und die drei zufälligen Wortfolgen einzeln über **Probe starten** vorlesen. Nach dem letzten Wort **Probe beenden** drücken. Deutlich sprechen, zwischen den Wörtern kurz pausieren und die Entfernung leicht variieren. Jede Probe dauert zwei bis zwölf Sekunden. Die Einrichtung verfällt nach vier Minuten.
4. Zum Speichern erneut den Code eingeben und **Profil verschlüsselt speichern** wählen. Dann die gewünschten Spracheingänge für das Projekt auswählen, den Code nochmals eingeben und **Für diese Anmeldung aktivieren** wählen. Eine einzelne lokale Anmeldung steuert die Freigabe. Die Aktivierung schaltet selbst kein Mikrofon ein.
5. Mit **Sprechen** eine Frage testen, etwa „Wie lange kocht Reis?“. Das Aktivierungswort und Vorlesen sind bei aktivierter Stimmprüfung für den Browser voreingestellt. Die Aktion **Sofort sperren** beendet alle Sprachfreigaben, laufende Sprachtimer und Kameraverbindungen. Für den ALSA-Dienst zusätzlich `./b1 listener-off` verwenden.

Bei einem neuen Profil, einer Änderung der Rechte, Abmeldung, einem Projektwechsel, einem Projektstopp, dem Ende der Anmeldung oder Neustart ist erneut eine lokale Aktivierung nötig. Über **Bearbeiten** lässt sich ein Profil auf 0 setzen. **Profil löschen** entfernt das Profil. Nach dem Löschen des letzten Profils bleibt der Sprachzugriff gesperrt, bis der Besitzer den klassischen Sprachchat ausdrücklich mit seinem Code reaktiviert. Das Löschen eines Projektgedächtnisses löscht auch dessen Stimmprofile.

## Mikrofone und Räume

Der Haupteingang ist unter **Weitere Mikrofone** gekennzeichnet und zählt separat. Wählst du ein bisheriges Zusatzgerät als Haupteingang, entfällt seine Zusatzrolle. Bei drei Zusatzeingängen bleibt ein vierter ausgeschaltet. Wähle zum Tauschen zuerst ein Gerät ab. Du kannst weiterhin die Ausgänge der gewählten Mikrofone ändern. Ein Häkchen allein startet keine Aufnahme.

Über die Sprungleiste in **Stimmen auf B1** erreichst du unter anderem **Einrichten**, **Stationen** und **Diagnose**. Bei wenig Höhe scrollt die Kopfzeile mit. Für **Sofort sperren** oder **Schließen** dann an den Anfang des Dialogs scrollen.

Mit **Tab** und **Umschalt+Tab** bewegst du dich auch bei schmaler Anzeige durch die Sprungleiste. Die fokussierte Taste wird sichtbar. **Eingabe** öffnet den gewählten Bereich.

| Eingang | Bedienung |
| --- | --- |
| Browser | **Audio → Eingabe** für das Hauptmikrofon. **Weitere Mikrofone** erlaubt im aktivierten Modus bis zu drei zusätzliche, vom Browser freigegebene Geräte. Nach der Auswahl „Hey Jarvis“ neu einschalten. **Sprechen** verwendet nur den Haupteingang. |
| Notebook oder USB über ALSA | Karte und Gerät wie in der [Betriebsanleitung](BETRIEB.md) auswählen und nach der Aktivierung `./b1 listener-on` starten. Es gilt die Stufe „B1 · ALSA“. Nach einer Sperre den Listener neu starten. |
| ONVIF | Bis zu vier aktive Raumkarten. Jede Kamera bekommt ihre eigene Freigabe. Bei der Auswahl muss der Tab sichtbar bleiben. Die Verbindung endet nach spätestens 15 Minuten. Der Lautsprecher setzt einen funktionsfähigen RTSP-Rückkanal voraus. |

Die Eingänge dürfen gleichzeitig lauschen. Verwende verschiedene physische Geräte, wenn ein ALSA-Treiber exklusiven Zugriff verlangt. Ein verdeckter Tab beendet die geschützte Browseraufnahme und die Raumverbindungen. Der separate ALSA-Dienst kann während der aktiven Anmeldung weiterarbeiten.

Für eine Kamera vor Änderungen `./b1 cameras-off` ausführen. In `.local/cameras.json` beim betreffenden Gerät das Feld `allow` anpassen. Ein Beispiel für eine reine Sprachstation mit Antwort im Raum ist

```json
["listen", "wake", "identify", "talk", "answer"]
```

Mit `./b1 cameras-on` die Ziele prüfen und erneut freigeben. Die Kamera erscheint nun unter **Stimmen**. Die Kamera als Spracheingang des Projekts auswählen. Für die Sprachstation müssen Projekt, **Kameras und Räume**, **Regeln** und die Raumverbindung mindestens Stufe 3 erlauben und Automatik aktiv sein. Die gewünschte Befehlsstufe wird unter **Sprachbefehle** und im Stimmprofil festgelegt. Unter **Arbeit → Räume** Kameramikrofon und Aktivierungswort wählen. Bei aktiver Stimmprüfung ist `identify` zwingend. Für reine Eingabe `talk` und `answer` weglassen. Dann erscheint die Antwort in der Raumkarte. Für PTZ zusätzlich `video` und `ptz` genehmigen. Für die Objektfrage `video` und `detect` ergänzen sowie **Raumauskünfte** im Stimmprofil erlauben.

### Kameraton am B1 mithören

Bei einer Sprachstation mit „Hey Jarvis“ bleibt die Wiedergabe des Kameramikrofons am Browser anfangs aus. JARVIS hört auf der Kamera und kann im selben Raum antworten. Ohne Aktivierungswort startet ein freigegebenes Kameramikrofon mit lokaler Wiedergabe.

Über **Am B1 mithören** und **Mithören beenden** wechselst du zwischen beiden Betriebsarten. Solange B1 den Kameraton zum Mithören überträgt, pausieren die Sprachbefehle an allen Eingängen. Damit sinkt das Risiko, dass ein zweites Mikrofon die wiedergegebene Stimme mit anderen Raumrechten verarbeitet. Beim Umschalten verwirft B1 Aufnahmen, die sich mit der Wiedergabe überschneiden. Das Livebild läuft weiter.

## Kurze Eingaben im Browser

Hauptmikrofon und zusätzliche USB-Eingänge behalten beim Warten auf die Erkennung von „Hey Jarvis“ bis zu zehn Audioblöcke (800 ms) im Arbeitsspeicher. Vom Erkennungsblock selbst zählt nur der Teil nach dem Auslöser. Bei einem Überlauf verwirft der Browser die Aufnahme und bittet um Wiederholung.

- Für „Status“ und „Uhrzeit“ kann schon eine direkte Frage mit 25 bis 47 aktiven Blöcken von je 20 ms genügen. Die gesamte Aufnahme darf dafür höchstens vier Sekunden dauern. Erforderlich sind die Signal- und Synthetikprüfung, ein eindeutiger Profiltreffer, die Browserfreigabe und der Wiederholungsschutz. Die Antwort kommt direkt aus B1. Sie enthält keine persönlichen Hinweise und öffnet kein Gesprächsfenster.
- Im [laufenden Dialog](SPRACHDIALOG.md) können nach einer vollständigen Prüfung bis zu zwei eng begrenzte Rückfragen mit je mindestens 240 ms aktiver Sprache folgen. Das erfordert das Gesprächsrecht und neue, übereinstimmende Stimmnachweise am selben Eingang.
- Für neue persönliche Anfragen, Websuchen und Aktionen bleiben mindestens eine Sekunde Aufnahme und 48 aktive Blöcke (960 ms) erforderlich. Schweigen und das Aktivierungswort zählen nicht als Stimmnachweis. Wenn der Browser zur Wiederholung auffordert, sprich den vollständigen Wunsch in einem Zug, zum Beispiel „Meine Anfrage lautet, welche Termine habe ich heute?“. Bei **Sprechen** erneut die Taste verwenden. Im freihändigen Betrieb die Anzeige für das Aktivierungswort oder die Rückfrage beachten.
- Jede Wiederholung wird neu geprüft. Erst nach erfolgter Identifikation entfernt B1 die einleitenden Wörter „Meine Anfrage lautet“ und prüft den eigentlichen Wunsch mit denselben Rechten wie bisher. Die vorherige Aufnahme wird weder ergänzt noch nachträglich ausgeführt.

Für das Update Weboberfläche und Sprachdienst gemeinsam mit `./b1 speakers-install` bauen, das bisherige Offline-Profil wieder starten und die Seite neu laden. Vorhandene Stimmprofile bleiben verwendbar.

## Rollen und Befehle

Die niedrigste Grenze entscheidet. Es gelten die globale Höchststufe, das Projekt, das betroffene Werkzeug, **Sprachbefehle**, Rolle, Profil und die erforderlichen Freigaben des Zielgeräts. Ein Profil kann niemals die Projektgrenzen anheben. Alle Änderungen am Profil sowie die Aktivierung brauchen eine Eingabe des lokalen Anmeldecodes. Der Code wird nie gesprochen. Die genannten Werkzeuge sind im Stimmprofil einzeln freizugeben.

| Ab Stufe | Wer kommt infrage? | Beispiel und Wirkung |
| --- | --- | --- |
| 0 | Kein Sprachzugriff für das gesperrte Profil | Keine Befehle |
| 1 | Gast, Familie, Administrator | Freie Fragen an das lokale CPU-Modell ohne Werkzeuge, Dateizugriff, Websuche, Verlauf oder Projektgedächtnis. |
| 2 | Gast, Familie, Administrator | „Stelle einen Timer auf fünf Minuten.“ Bei freigegebenen Regeln meldet B1 den Ablauf unter **Automatik**. 1 bis 120 Minuten, höchstens acht laufende Timer. |
| 3 | Familie, Administrator | „Was siehst du?“ nennt mit Raumauskünften und Bildfreigabe aktuelle Objektklassen. „Neue Aufgabe Pflanzen gießen.“ Ein Entwurf für **Mein Tag** wartet unter **Stimmen** auf Prüfung. Das Werkzeug **Aufgaben** muss Stufe 3 erlauben. |
| 4 | Administrator | „Kamera nach rechts“ löst einen begrenzten Impuls nur an der aktuell hörenden und für PTZ freigegebenen Kamera aus. „Kamera stopp“ unterbricht die Bewegung. Die manuelle Stopptaste bleibt verfügbar. |
| 4 | Administrator | „Schalte das Licht im Arbeitszimmer aus.“ Erstellt eine Vorschau für die eindeutige Entität `light.arbeitszimmer`. Voraussetzung sind Stufe 4 für Smart Home und der bereits freigegebene Home-Assistant-Adapter. |

Eine unbekannte Stimme bekommt bei ausreichender Signalqualität auf einem aktiven Eingang höchstens Uhrzeit oder Status. Bei widersprüchlicher, zu kurzer oder verdächtiger Sprache kann die Antwort entfallen. Für eine Aufgabe oder ein Licht die Schaltfläche **Stimmen** im Chat oder Raum öffnen, das genaue Ziel und den Inhalt prüfen und innerhalb von 60 Sekunden mit dem lokalen Anmeldecode bestätigen. Der Vorschlag ist einmalig. Bei einem Fehler den tatsächlichen Zustand prüfen. Für ein Licht gilt die bestehende Projekt- und Geräteliste. Andere Aktoren, Türschlösser, Systembefehle, Löschungen, Nachrichtenversand und Änderungen an Rechten sind per Stimme gesperrt. Die lokale Modellantwort kann keine Aktion auslösen.

`./b1 offline` und `./b1 offline-cameras` deaktivieren auch den Home-Assistant-Adapter. Die Sprechererkennung, der Dialog und die lokalen Funktionen arbeiten davon unabhängig. Wer den optionalen Lichtbefehl nutzen möchte, richtet [die lokale Verbindung](PHASE-12.md) ein und startet mit `./b1 start`. Dafür ausschließlich unkritische Lampen ohne nachgeschaltete sicherheitsrelevante Automationen wählen.

## Grenzen und Datenschutz

- Die Freigabe ist an eine vom Besitzer angemeldete Sitzung gebunden. Die Sprecherkennung dient der Zuordnung. Eine ähnliche Stimme, eine noch unbekannte Aufnahme, Hall oder eine gute Imitation können das Verfahren täuschen. Für sensible Vorgänge zählt die zusätzliche Bestätigung am B1.
- Der Sprachdienst untersucht dasselbe 16-kHz-Monosignal auf ausreichende Qualität, Hinweise auf synthetische Sprache und mögliche Sprecherwechsel. Der Vergleich nutzt drei Referenzvektoren, mindestens 0,56 Kosinusähnlichkeit zum Schwerpunkt und mindestens 0,10 Abstand zum nächsten Profil. Bei einem Modellfehler gibt es keinen automatischen Wechsel in den klassischen Sprachchat.
- Bei parallelen Eingängen verarbeitet B1 jeweils eine Äußerung. Während der Wiedergabe und für eine kurze Nachlaufzeit sperrt B1 die Spracherkennung gegen akustische Rückkopplung. Das ist eine zeitliche Sperre. Ein reines Livebild unterbricht keine Spracheingabe. Gleichzeitige Fragen können entfallen. Die manuelle Gegensprechtaste bleibt unabhängig.
- B1 filtert sehr ähnliche Tonfolgen innerhalb von zwei Minuten, gleichlautende Transkripte für sechs Sekunden und identische bereits akzeptierte PCM-Daten anhand eines verschlüsselten, schlüsselgebundenen Prüfwertes für bis zu 24 Stunden. Auch eine absichtliche Wiederholung kann abgewiesen werden. Ein erstmalig abgespielter Mitschnitt bleibt ein Risiko.
- `.local/state/speakers.sqlite` wird im Docker-Betrieb mit SQLCipher und dem vorhandenen Tresorschlüssel verschlüsselt. Sie enthält Stimmvektoren, Kürzel, Freigaben, Modellversion und die zeitlich begrenzten Prüfwerte. Die Datenbank gehört nicht zur regulären B1-Sicherung. Ein Restore ersetzt bestehende Stimmprofile nicht und aktiviert keine Sitzung. Beim Umzug auf einen frischen Rechner die Profile neu anlegen.
- Keine Sprachproben, Audiomitschnitte oder vollständigen Sprachtranskripte werden im geschützten Modus archiviert oder zum Lernen verwendet. Prüftexte bleiben bis zur Entscheidung kurz im Speicher. Bestätigte Aufgaben werden wie manuell angelegte Aufgaben gespeichert. Das Protokoll enthält Aktionsarten und die regulären Einträge bestätigter Vorgänge.
- Die eigentliche Eignung hängt vom Mikrofon, der Raumakustik und der Entfernung ab. Bei Fehlablehnungen die [Hinweise zu kurzen Eingaben](#kurze-eingaben-im-browser) beachten. Die Kameraanbindung aus Phase 14 kann im LAN unverschlüsselt sein. Kamerazugriffe am Router einschränken.

## Abnahme auf dem eigenen Gerät

1. Mit einem Testprofil auf Stufe 1 jeden Eingang einzeln prüfen. Danach dieselbe Frage mit Abstand, bei Hintergrundgeräuschen und über ein zweites Mikrofon testen. Ein Gast darf keine Aufgabe anlegen.
2. Auf Stufe 2 einen Timer gleichzeitig an zwei hörbaren Eingängen starten. Es darf nur eine Meldung erscheinen. Während einer Ausgabe prüfen, dass JARVIS sich nicht selbst aktiviert.
3. Mit Einwilligung einen bekannten Befehl erneut abspielen, eine unbekannte Person und eine zweite berechtigte Person testen. Bei unsicherer Zuordnung die betroffene Quelle sperren. Fehlannahmen und Fehlablehnungen getrennt zählen.
4. Eine Aufgabe erst verwerfen und anschließend eine andere bestätigen. Nach Stopp, Ablauf oder Projektwechsel darf kein alter Vorschlag ausführbar sein. PTZ erst nach dem mechanischen Stopptest aus [Phase 14](PHASE-14.md) freigeben.
5. Ohne Internetverbindung starten und die lokale Frage wiederholen. Prüfen, dass weder die externe KI noch ein anderer Adapter erforderlich ist.

## Komponenten und Prüfnachweise

- [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 2.0.4 und [WeSpeaker VoxCeleb ResNet34-LM](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models), WeSpeaker-Mitwirkende, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), unverändertes ONNX-Modell.
- [Tamarillo Voice Deepfake Guard Base](https://huggingface.co/Tamarillo/voice-deepfake-guard-base/tree/6105a3ad3f242b839f1faaa870260406965d23fa), unveränderte mehrsprachige INT8-Ausgabe, Apache 2.0. Synthetikwert ab 0,20 führt zur Ablehnung. Das Modell liefert eine Schätzung.
- `./b1 test` prüft Rollen, Rechte, Sperren und Freigaben. `./b1 browser-test` prüft zusätzlich die Einrichtung mit simulierten Eingängen. Beim Bau laufen beide Modelle mit einem stillen Testsignal. Die Docker-Integration prüft außerdem den authentifizierten Sprachdienst und die Ablehnung von Stille.
- `./b1 doctor` und `./b1 smoke` verwenden einen eigenen Diagnoseschlüssel mit fest vorgegebenen Testanfragen. Der Audiotest von `./b1 smoke` nutzt einen eigenen Zustand für das Aktivierungswort und prüft die Modellversion. Er funktioniert auch bei gesperrten Stimmen, ohne Mikrofone zu öffnen oder eine Freigabe aufzuheben.
