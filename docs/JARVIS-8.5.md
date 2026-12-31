# JARVIS 8.5 · Quellen, Rückfragen und Persönlichkeit

B1 entscheidet für jede Anfrage, welche Daten es lesen darf. „Hast du Internetzugriff?“ und „Welche Tools kannst du nutzen?“ beantworten die lokalen Dienste direkt. Im geprüften Sprachdialog gelten die Rechte des erkannten Stimmprofils im aktuellen Projekt. Der Hinweis auf die letzte Websuche bezieht sich auf das aktuelle Projekt und höchstens die letzten zehn Minuten. Er ist keine Live-Prüfung einer Website.

## Bestehendes System auf B1 aktualisieren

Für eine bestehende Installation zuerst lokale Änderungen und den genauen Zielstand prüfen. Den laufenden ALSA-Listener anhalten und den Tresorschlüssel getrennt sichern. **Die reguläre Sicherung mit `./b1 backup` enthält keine [Stimmprofile](JARVIS-4.1.md).** Deshalb den [Updateablauf mit Rückweg](UPDATESICHERUNG.md) verwenden. Der Schritt `transfer` sichert bei gestoppten Diensten auch den verschlüsselten Stimmtresor, den Arbeitsordner und optionale Konfiguration. Er übernimmt den geprüften Nachfolger per Fast-Forward und stellt die bisherigen Einstellungen einschließlich `.env` vor dem ersten Start sicher.

Erst nach erfolgreichem Vergleich und passender `restored.json` die vorbereiteten Anwendungsimages für Web, Voice und Studio auf demselben Stand aktivieren. Für den Sprachpfad aktualisiert `./b1 speakers-install` die Web- und Voice-Images sowie gegebenenfalls das Kamera-Image. Für den Dokumentenpfad das passende Studio-Image zusätzlich berücksichtigen. Keine Neuinstallation bei einem reinen Programmupdate.

Für gekoppelte LAN-Terminals zusätzlich `./b1 terminals-install` ausführen. Die Dienste greifen auf das neu gebaute Anwendungsimage zu. Der erste Build kann Paketquellen benötigen. Ein getrenntes System kann wie bisher [offline vorbereitet werden](JARVIS-4.1.md#auf-b1-aktualisieren). Es sind keine neuen Modellgewichte erforderlich.

| Gewünschter Start | Browser, USB und B1 | Zusätzlich Raumterminals |
| --- | --- | --- |
| Vollständig lokal | `./b1 offline` | `./b1 offline-terminals` |
| Öffentliche Recherche zulassen | `./b1 web` | `./b1 web-terminals` |

Für weitere bereits eingerichtete Geräte gelten die [Startvarianten](JARVIS-8.0.md#bestehende-installation-aktualisieren). Bei einer Webvariante kann `./b1 web-check` mit einem öffentlichen Testbegriff den Suchweg prüfen. Modelle, Stimmprüfung und Sprachsynthese bleiben lokal. Nur die optionale öffentliche Recherche benötigt eine Internetverbindung.

## Antworten lesen und Spracheingaben prüfen

Im Sprachmodus zeigt B1 die vollständige übermittelte Antwort unter dem Ring. Bei langen Texten folgt die Anzeige dem Vorlesen ungefähr anhand der Abspieldauer. Mit Mausrad, Wischen oder den Pfeiltasten im Text übernimmst du das Scrollen. Bei reduzierter Bewegung bleibt die Anzeige von Anfang an stehen. **Im Verlauf lesen** öffnet die letzte Antwort am Anfang. Die Längenbegrenzung des verifizierten Kurzdialogs bleibt bestehen.

Nach der letzten Textausgabe oder dem Ende des Vorlesens bleibt die Antwort noch mindestens zehn Sekunden unter dem Ring stehen. Die Lesezeit richtet sich nach der Wortzahl mit etwa drei Wörtern pro Sekunde. Für 90 Wörter sind es 30 Sekunden. Scrollen startet die Lesezeit neu. Solange du Text markiert hältst, bleibt die Antwort sichtbar. Danach blendet B1 den Text unter dem Ring aus. Unter **Gespräche** kannst du ihn weiter nachlesen.

Mit **Sprechen** startet die Aufnahme. **Fertig** sendet sie sofort zur lokalen Prüfung. Bei aktiver Stimmprüfung endet die Aufnahme nach zwei Sekunden Sprechpause auch automatisch. Im klassischen Modus bleibt die Bedienung mit zwei Klicks erhalten. Bei einem Mikrofonwechsel stellst du die erste Frage am neuen Eingang vollständig.

Wenn nach „Ich höre zu“ keine Antwort kommt, beachte den Hinweis unter dem Ring. Bei zu wenig Sprache für die Stimmprüfung hilft eine vollständige Frage mit „Meine Anfrage lautet …“. Bei einer Überschneidung mit der Wiedergabe warte, bis der Ton verklungen ist. B1 zeigt die Hinweise nur an und sendet abgelehnte Anfragen nicht automatisch erneut. Unter **Stimmen → Dialogqualität** findest du die Auswertung der beim Dienst eingegangenen Anfragen.

## Websuche für die Stimme einrichten

1. In der Projektsteuerung die Grenzen für Sprache und Recherche prüfen. Beide müssen mindestens Stufe 3 erlauben.
2. Unter **Stimmen → Bearbeiten** beim gewünschten Stimmprofil **Websuche** auswählen. Für Rückfragen **Gespräch und Rückfragen** einschalten. Unter **Erweiterter Dialog und Recherche** lässt sich die voreingestellte automatische Websuche abschalten. Änderungen mit dem lokalen Code bestätigen.
3. Unter **Stimmen → Spracheingänge für dieses Projekt** die gewünschten Eingänge auswählen und **Für diese Anmeldung aktivieren** wählen. Die Auswahl betrifft nur die Sprachaufnahme. Die Websuche ist für diese Person über alle zugelassenen Eingänge verfügbar.
4. „Hast du Internetzugriff?“ fragen. Danach „Suche im Web nach Polarlichtern“ und „Welche Quellen?“ probieren. Bei einer Sperre nennt JARVIS die fehlende Voraussetzung. Eine fehlende Stimmprüfung gibt keine Auskunft über das Profil.

## Stimmprüfung auf diesem B1 merken

1. Lokal anmelden und das gewünschte Projekt öffnen. Unter **Stimmen** die persönlichen Rechte und die Projektgrenzen prüfen. Mindestens ein Profil und die Sprachbefehle müssen mindestens Stufe 1 erlauben. Einen laufenden Stationsbetrieb zuerst mit **Sofort sperren** beenden.
2. Unter **Spracheingänge für dieses Projekt** ausschließlich **Browser und USB** auswählen. Den lokalen Anmeldecode eingeben, **Für Browser auf B1 merken** wählen und die Rückfrage bestätigen. Auf B1 kann die Wahl für genau ein Projekt gelten. Eine neue Wahl ersetzt die bisherige Sprachfreigabe.
3. Nach einer lokalen Anmeldung mit Code oder einer gültigen Browserkopplung zeigt **Stimmen** die gespeicherte Wahl und gegebenenfalls den Sperrgrund. Das gilt auch nach einem Neustart. Das Mikrofon bleibt zunächst aus, selbst wenn das Aktivierungswort früher eingeschaltet war. Mit **Sprechen** eine einzelne Frage aufnehmen oder das Aktivierungswort in den Audioeinstellungen selbst einschalten.
4. Für den Wechsel zu einem anderen Browser das Mikrofon schließen und laufende Sprachaufträge beenden. Im zweiten Browser bei Bedarf **Stimmen → Aktualisieren** wählen. Die Statusanzeige übernimmt das Mikrofon nicht. Beim nächsten Aufnahmestart prüft B1 Anmeldung, Projekt, Rechte und lokales Stimmmodell. Die neue Anmeldung übernimmt weder Rückfragen noch offene Bestätigungen. Jede persönliche Anfrage braucht weiterhin eine passende Stimme.

Die Einstellung im verschlüsselten Stimmtresor enthält nur Projekt, Rechteversion und Modellkennung. Sie setzt den ausdrücklich ausgewählten Browsereingang voraus. B1 speichert dafür weder Sitzungen noch Aufnahmen, neue Stimmvorlagen oder Mikrofonkennungen. ALSA, Kameras, Raumterminals und Dauerbetrieb benötigen ihre eigenen Freigaben. Bei privater Unterhaltung, fremdem Projekt oder ungültiger Anmeldung bleibt die Stimmprüfung für diese Sitzung gesperrt.

**Abmelden** beendet die laufende Freigabe der Sitzung. **Sofort sperren** beendet alle Sprachfreigaben und löscht auch die dauerhafte Wahl. Der globale Notstopp, geänderte Projekt- oder Stimmrechte, das Einrichten oder Entfernen eines Profils und eine reguläre Wiederherstellung erfordern eine erneute Bestätigung. **Für diese Anmeldung aktivieren** ersetzt die dauerhafte Wahl durch die bisherige zeitweilige Aktivierung mit den gewählten Eingängen. Auch das Einrichten von Sprachstationen ersetzt die Browserwahl.

## Persönliche Sprachrechte

Ein Stimmprofil hat je Projekt genau eine Rolle, eine persönliche Stufe und eine Liste zulässiger Funktionen. Gast reicht bis Stufe 2, Familie bis 3 und Administrator bis 4. Für den geprüften Sprachzugriff entscheidet die niedrigste Grenze aus Rolle, persönlicher Stufe, Projekt, globaler Höchststufe, Sprachbefehlen und beteiligten Werkzeugen. Jede zusätzliche Funktion braucht die entsprechende Erlaubnis. Ein Gerätewechsel verändert diese Rechte nicht.

Änderst du bei **Bearbeiten** nur den Namen oder speicherst dieselben Rechte erneut, bleiben persönliche Ansprache und Merkposten erhalten. Die Reihenfolge der Häkchen spielt keine Rolle. Änderungen an Rolle, Stufe, Rechten oder Gesichtsvorgaben und das Löschen des Profils entfernen diese Zuordnungen für die betreffende Person im Projekt. Andere Personen und Projekte behalten ihre Zuordnungen.

**Beim ersten Start nach der Umstellung** überträgt B1 die Profile im lokalen Stimmtresor. Die Person muss keine neuen Sprachproben einsprechen.

* B1 übernimmt die niedrigste positive Stufe und die gemeinsamen Rechte der zuvor aktiven Eingänge eines Profils. Ein ganz gesperrtes Profil bleibt gesperrt. Abweichende Einstellungen sind unter **Stimmen** zur Prüfung markiert. Die gemeinsamen Spracheingänge der aktiven Profile bilden die Vorauswahl für das Projekt. Bei leerer Schnittmenge selbst auswählen.
* Die früheren Webfreigaben für Browsermikrofone und Sperren einzelner USB-Plätze entfallen. B1 löscht die gespeicherten Zuordnungen. Wer bisher an einem Platz bewusst nur lokal arbeiten wollte, sollte vor dem Aktivieren die persönlichen Webrechte prüfen oder B1 offline starten.
* Timer, Aufgabenentwürfe, Lichtvorschläge und manuelle PTZ-Befehle haben eigene Schalter. B1 übernimmt die bisher impliziten Befugnisse bis zur übernommenen Stufe. Neue Profile starten ohne zusätzliche Rechte.
* Eine alte Freigabe für unbeaufsichtigten Stationsbetrieb wird beendet. Den gewünschten Dauerbetrieb und gegebenenfalls den automatischen Wiederanlauf unter **Stimmen → Sprachstationen im Dauerbetrieb** erneut bestätigen. Spätere Neustarts beachten die neu erteilte Freigabe.

**Grenzen der Eingänge** gelten weiterhin. Die ALSA-Gerätebindung, Kameraverbindung, Bildrechte, eine gewählte zusätzliche Gesichtsprüfung und die Kopplung eines Terminals bleiben erforderlich, wo sie eingerichtet sind. Das Mikrofon gibt keinen Zugriff auf Bilddaten. Eine Kamera darf sich nur mit eigener Bewegungsfreigabe auf Stufe 4 bewegen. Ein Raumterminal braucht eine gültige Ansicht und prüft jeden Satz vollständig. Kalender, Aufgaben und Projektwissen sind dort nur während einer gesonderten Arbeitsplatzübergabe und mit dem jeweiligen Leserecht abrufbar. Am Terminal bleiben Gerätebefehle und Rechteänderungen ausgeschlossen.

Der Browser hält je Platz eine zufällige Kennung flüchtig im Tab. Damit bleiben Rückfragen per Sprechtaste möglich. Ein erkannter Mikrofonwechsel trennt Rückfragen und Unterbrechungen. JARVIS speichert dafür keine dauerhafte Mikrofonkennung. Das Aktivierungswort ersetzt keine Stimmprüfung. Ein Wechsel der Stimme öffnet keinen fremden Verlauf. Für Änderungen, das Aktivieren und das Bestätigen sensibler Vorschläge gilt weiter der lokale Code. Eine eng begrenzte Ausnahme sind ausdrücklich freigegebene [Inventarbuchungen](INVENTAR.md) mit zweiter Stimmprüfung. Ein Widerruf beendet die Freigabe, Rückfragen und ausstehende Bestätigungen.

### Mindeststufen je Funktion

| Mindeststufe | Funktion | Zusätzliche Bedingung |
| --- | --- | --- |
| 0 | Kein Sprachzugriff | Gilt auch bei Notstopp |
| 1 | Lokale Einzelfragen und Status | Geprüfter Spracheingang |
| 2 | Rückfragen und „Vergiss die letzte Antwort“ | Gesprächsrecht und Gedächtnis ab 2. Situativer Ausdruck separat ab 2 |
| 3 | Kalender, Aufgaben, Projektwissen, Raum- und Gerätestatus | Leserecht für die jeweilige Quelle, eingerichteter Dienst und passende Werkzeugstufe |
| 3 | Lokale Auswahl von Lesefunktionen, vertiefte Analyse, Belegauswahl | Jeweils separat freigeben. Planung ab 3 und die Rechte für die jeweilige Quelle |
| 3 | Inventar, Lagerorte und Mindestbestände | Leserecht für Inventar, Sprache, Gedächtnis und Inventar jeweils ab Stufe 3 |
| 4 | Inventarzugang, Entnahme oder Umlagerung | Beide Inventarrechte, zweite Stimmprüfung, Einmalwörter und unveränderter Bestand. Auf Raumterminals nur mit übergebenem Arbeitsplatz und Freigabe auf Stufe 4 |
| 3 | Explizite Recherche | Websuche im Profil, Recherche ab 3, Webbetrieb und vollständige Stimmprüfung |
| 3 | Vorlieben, erweiterter Verlauf, Übergabe | Jeweils separat freigeben. Gespräch und Gedächtnis ab 3 |
| 3 | Automatische Recherche | Mit Websuche voreingestellt. Sprache und Recherche ab 3. Am Raumterminal auch Terminals ab 3 |

### Wie JARVIS eine Antwort sucht

* „Was steht bei mir heute an?“ und „Was muss ich noch erledigen?“ rufen direkt den Kalender beziehungsweise die Aufgaben auf, sofern das Profil die Leserechte hat. „Suche im Projekt nach Orion“ bleibt eine Projektabfrage. Solche privaten Aufträge werden auch bei leeren Ergebnissen nicht zur öffentlichen Recherche.
* Wenn Whisper eine kurze Rückfrage wie „Und morgen?“ als „Guten Morgen!“ versteht, fordert die Oberfläche im kurzen Kalenderdialog die vollständige Frage an. Dann hilft „Was steht bei mir morgen an?“. Eine unklare Rückfrage und zu wenig Sprache für die Stimmprüfung haben getrennte Hinweise.
* Bei einer gewöhnlichen Sachfrage kann JARVIS zuerst passende freigegebene Projektauszüge liefern. Dazu braucht es Projektwissen und lokale KI-Auswahl. Andernfalls versucht es eine lokale Antwort. Bei erkennbarer Unkenntnis, fehlendem Zugriff laut Modell, Zeitüberschreitung oder leerer Antwort kann es mit den erforderlichen Freigaben eine eigenständige öffentliche Frage nachschlagen. Eine überzeugend formulierte falsche Antwort lässt sich auf diesem Weg nicht zuverlässig erkennen.
* Ausdrückliche Suchaufträge und klar erkennbare aktuelle Fragen wie „Regnet es morgen in München?“ können direkt zum Suchdienst gehen. „Was ist das?“ hat allein kein öffentliches Thema. JARVIS bittet bei Bedarf um einen einzelnen Suchbegriff. Kurzäußerungen und überlappende Sprache starten keine neue automatische Suche.
* Im Automatik-Kurzchat ist die [öffentliche Recherche](FREIGABEN.md) unter **Projektwissen** bei aktivem Webbetrieb ab Recherchestufe 2 voreingestellt. Die Option gilt nur für selbst getippte Fragen. Du kannst sie für die laufende Anmeldung ausschalten.
* Der Suchdienst erhält ausschließlich das freigegebene Thema aus der aktuellen Eingabe und kann feste Zusätze wie „Erklärung“ verwenden. Anbieter sehen den Suchtext und die öffentliche IP-Adresse. Auch eine kurze Frage kann unerkannte private Details enthalten. Für vertrauliche Gespräche die automatische Recherche deaktivieren oder offline starten.
* Keine frühere Nachricht, Sprachaufnahme, Stimmvorlage, Modellantwort oder Passage aus Projektdateien wird in einen Suchauftrag kopiert. Öffentliche Belege bleiben vom persönlichen Modellverlauf und von der Befehlsausführung getrennt. Bei fehlenden Ergebnissen unterscheidet JARVIS eine gesperrte Suche, Überlastung, Nichterreichbarkeit und fehlende passende Belege.

## Was die zehn Phasen ändern

| Phase | Funktion und Prüfung |
| --- | --- |
| 22.1 | Das lokale Modell kann unter erlaubten Leseabsichten auswählen. Nur serverseitig vorgegebene Kategorien und aus der aktuellen Frage ermittelte Parameter gelten. Modelltext startet keine Aktion. |
| 22.2 | „Vergleiche das erste mit dem zweiten Angebot“, „Wie viel spare ich?“ und „Und mit Versand?“ behalten den Bezug. Bei fehlendem Vergleichswert fragt JARVIS nach. |
| 22.3 | B1 kennzeichnet Datumsangaben, doppelte Belege und abweichende Aussagen. Zwei Websites können dieselbe Quelle verwenden. Bei aktiver Automatik und fehlenden Versandkosten genügt die vollständig stimmgeprüfte Nachfrage. JARVIS prüft den öffentlichen Begriff einmal mit dem Zusatz „Versandkosten“. |
| 22.4 | Kurze Rückfragen erhalten eine zusätzliche Filterung tiefer Störgeräusche. Nach leerer Erkennung ist ein zweiter lokaler Erkennungsversuch mit demselben geprüften Signal möglich. Identität, Echo, Wiedergabe- und Ähnlichkeitsschwellen bleiben maßgeblich. |
| 22.5 | Mikrofonwechsel trennen den bisherigen Dialog am Browserplatz. Die Besitzeransicht zeigt die Rechte je Person. Ein Profil ohne Websuche darf weiterhin lokale Fragen stellen. |
| 22.6 | Eine laufende Browserantwort oder Recherche lässt sich abbrechen. Bei freigegebenem Gegensprechen kann „Bitte die Suche abbrechen“ vom selben Mikrofon und erneut erkannten Sprecher genügen. Bereits übermittelte Suchbegriffe lassen sich nicht zurückholen. |
| 22.7 | „Merke dir, ich mag sachliche Antworten“, „Was sind meine Antwortvorlieben?“ und „Vergiss meine Vorlieben“ verwalten feste Optionen pro Stimmprofil und Eingangsart. Browser und USB teilen die Vorlieben. Gesprächsverläufe bleiben pro Platz getrennt. |
| 22.8 | Vor einer vertieften Antwort prüft B1 Freigabe, Modellbereitschaft, Ressourcen und Laufzeiten. Nach Ausfall oder hoher Latenz pausiert die vertiefte Route bis zu 90 Sekunden. Ein abgelehnter Werkzeugaufruf wird nicht wiederholt. |
| 22.9 | Bekannte Wünsche aus der Soul werden zu Verhaltensregeln. Piper kann bei situativem Ausdruck Satzpausen und Sprechtempo anpassen. Die Antwort bleibt eine einzige Audiodatei. |
| 22.10 | **Stimmen → Dialogqualität** zeigt lokale Selbsttests, Laufzeiten der Verarbeitungsschritte und erkennbare Verlangsamungen. Messwerte bleiben flüchtig und enthalten keine Sprachinhalte. Der Selbsttest braucht weder Netz noch Mikrofon. |

## Persönlichkeit überprüfen

Unter **Einstellungen → Stimme & Persönlichkeit** das Profil wählen und **Übernehmen** drücken. Die Anzeige **Im aktiven Profil** listet die erkannten Regeln. „Neugierig und gelassen. Duze mich.“ setzt eine gezielte Rückfrage bei Unklarheit, eine ruhige Wortwahl und die Du-Ansprache. „Sieze mich. Kurz und präzise. Kein Sarkasmus.“ aktiviert die höfliche Anrede, das Ergebnis zuerst und eine Humorsperre. Der freie Text bleibt im lokalen Profil. Nur bekannte Verhaltensregeln erreichen das Modell. Unbekannte Wünsche werden ignoriert.

Zum Vergleich in zwei neuen Gesprächen dieselbe Frage stellen, etwa „Was kann ich heute Abend kochen?“. Die Hörprobe zeigt den Klang der Stimme. Für die Textwirkung ist ein freier Dialog nötig. Lokale Modelle können einzelne Stilregeln übergehen. Sensorwerte, Sicherheitsmeldungen, Freigaben und Quellenzitate bleiben sachlich und werden nicht vom Stilmodell umgeschrieben.

## Reproduzierbare Tests

`./b1 test` prüft die Dialogwege mit lokalen Testdiensten. `./b1 browser-test` prüft unter anderem die Profilfreigaben, die Anzeige und die einmalige Sprachausgabe. Für den Live-Test auf B1 die Antwort auf eine ausdrückliche Suche mit den angezeigten Belegen vergleichen, danach mit derselben Stimme an einem anderen Mikrofon suchen. Bei einer zweiten Person ohne Webrecht muss JARVIS am selben Mikrofon die Suche ablehnen. Die lokale Uhrzeit muss weiterhin erreichbar sein.

Bei zwei Beträgen wie „275 EUR Versandkosten 10 EUR“ rechnet der Vergleich mit
275 EUR Warenpreis und 10 EUR Versand. „Auch mit Versand?“ vergleicht die
Gesamtkosten. Bei widersprüchlichen Versandangaben entfällt der Preisvergleich.
