# JARVIS · Kurze Rückfragen, Websuche und Gerätefreigabe

**[Persönliche Sprachrechte in JARVIS 8.5](JARVIS-8.5.md#persönliche-sprachrechte)** gelten für alle aktiven Spracheingänge im Projekt. Die Anleitung beschreibt auch den Umstieg von bisherigen Profilen und die automatische Recherche bei Wissenslücken.

Die [Erweiterungen ab JARVIS 8.0](JARVIS-8.0.md) erklären die zusätzlichen Rechte pro Person, die lokale KI-Auswertung, das Mitnehmen eines Gesprächs und die optionale automatische Recherche. Die folgenden Beispiele gelten für die bisherigen Grundeinstellungen.

## Auf einer bestehenden B1-Installation aktualisieren

Vor dem Update lokale Änderungen prüfen, einen laufenden ALSA-Listener beenden und den Tresorschlüssel getrennt sichern. Die Sprachprüfung benötigt die neue Version von Web **und** Voice. Für Raumterminals auch das Gateway aktualisieren. Der Imagebau kann auf Paketquellen zugreifen. Für getrennte Netze gelten die [Hinweise zur Offline-Übertragung](JARVIS-4.1.md#auf-b1-aktualisieren).

```sh
cd /srv/b1-home
git status --short
git pull --ff-only
./b1 backup
./b1 speakers-install
./b1 voices-install
./b1 terminals-install
./b1 test
```

`./b1 voices-install` ergänzt optional das Ausdrucksmodell für Thorsten. Ohne LAN-Terminals kann `./b1 terminals-install` entfallen. Anschließend **eine** Startvariante wählen.

| Gewünschter Betrieb | Browser und USB | Zusätzlich Raumterminals |
| --- | --- | --- |
| Lokal ohne öffentliche Suche | `./b1 offline` | `./b1 offline-terminals` |
| Lokale Modelle mit öffentlicher Suche | `./b1 web` | `./b1 web-terminals` |
| Dazu freigegebene Kameras und Gerätedienste | `./b1 web-devices-cameras` | `./b1 web-devices-cameras-terminals` |

Im letzten Fall gibt es entsprechend die Varianten mit dem Präfix `offline-`. Die Auswahl der Geräte, Kameras und optionalen Sauger bleibt erforderlich. Die Webvarianten schalten für diesen Start explizit den Recherchedienst ein, auch wenn `B1_WEB_ENABLED=false` in der Konfiguration steht. Das gilt auch für die textbasierte Suche. Externe Modelladapter, GitHub und die allgemeinen Verbindungsdienste bleiben bei diesen Startvarianten aus. `./b1 start` verwendet weiterhin die reguläre Konfiguration. Zum Abschalten der Websuche die passende Offline-Variante starten.

## Eigener Browser ohne Code

Hinter dem LAN-Proxy mit dem Anmeldecode anmelden. Wenn der Proxy nur den
Sitzungsnachweis weitergibt, kann JARVIS eine abgelaufene Sitzung dort auch mit
einem zuvor gekoppelten Browser nicht erneuern. Der direkte Zugang am B1 ist
separat gebunden. Die Kopplung eines Raumterminals bleibt ein eigener Vorgang.

1. Auf B1 [127.0.0.1:8787](http://127.0.0.1:8787) öffnen und **Ohne Code verbinden** wählen.
2. Innerhalb von zwei Minuten im Projektverzeichnis auf B1 `./b1 trust` aufrufen. Host und angezeigte Kennung vergleichen. Nur für den eigenen Browser bei Übereinstimmung mit **ja** bestätigen. Die Kennung dient dem Vergleich und muss nirgends eingegeben werden.
3. Der Browser öffnet die Konsole. Beim nächsten Aufruf dieselbe Adresse und dasselbe Browserprofil verwenden. Die Freigabe gilt höchstens 30 Tage. Der Browser kann dann die normale zwölfstündige Sitzung auch nach einem Neustart neu eröffnen. Die gesonderte Aktivierung von Mikrofonen oder Kameras bleibt eine eigene Entscheidung.

**Nur auf einem privaten Gerät freigeben.** Wer dieses Browserprofil benutzen kann, erhält regulären Zugriff auf die lokale Besitzeroberfläche. Das Stimmprofil dient ausschließlich der Sprachprüfung. Für sensible Änderungen wie neue Stimmprofile, Rechte, Sprachaktivierung und Freigabe eines Terminals bleibt die zusätzliche Bestätigung mit dem lokalen Kennwort erforderlich. Bei Bedarf zeigt `./b1 login` dieses an. Die einmalige Anmeldung per Kennwort bleibt für nicht dauerhaft vertraute Browser verfügbar.

**Abmelden** widerruft die Freigabe des aktuellen Browsers. `./b1 forget-browsers` widerruft alle gespeicherten Browserfreigaben und offenen Anfragen. Bereits per Kennwort eröffnete Sitzungen und separat genehmigte Dauerstationen haben einen eigenen Lebenszyklus. Das Gerätegeheimnis steht in einem HttpOnly-Cookie. B1 speichert nur einen an Adresse und lokalen Anmeldeschlüssel gebundenen Prüfwert im verschlüsselten Gerätespeicher. Die Browserfreigaben sind kein Bestandteil der Projektsicherung.

## Stimme und Persönlichkeit

Klicke in den Einstellungen auf **Sarkastischer Unterton**, **Sprechtempo**,
**Variation der Aussprache** oder **Lautstärke**, um den jeweiligen Regler
auszuwählen. Mit den Pfeiltasten änderst du den Wert. Speichere das Profil,
damit die Auswahl beim nächsten Öffnen erhalten bleibt.

Bei geringer Erkennungssicherheit bittet JARVIS lokal um Wiederholung, bevor eine
Sprachsuche, automatische Recherche, Inventarabfrage, Buchung oder Dialogantwort startet.
Bei einer unsicheren Buchungsbestätigung verfällt die Vorschau. Die Buchung muss
neu vorbereitet und bestätigt werden. Bitte den ganzen
Satz erneut sprechen oder den Suchbegriff eintippen. Der Sprachdienst nutzt dafür
die Wortwerte der lokalen Erkennung. Werte unter 0,55 lösen die Rückfrage aus.
Das ist eine vorsichtige Heuristik. Auch ein sicher erkanntes Wort kann falsch sein.
Der Dienst ersetzt keine Wörter und übermittelt keine Einzelwerte. Die Stimmprüfung
und die Freigabe für öffentliche Suche bleiben getrennt.

Bei einer Sprachsuche kann auch ein sehr sicher erkanntes Wort Anlass für eine
[Rückfrage zum Suchbegriff](SUCHBEFEHLE.md#wenn-etwas-fehlt) sein.
Bei gesprochenen Artikelkennungen wie BME280 und BME208 fragt JARVIS bei
ähnlichen Einträgen vor der Auskunft nach. Wähle die Nummer aus der Liste
und prüfe den Artikel. Für eine Buchung bleiben Vorschau und Bestätigung nötig.

Unter **Einstellungen → Stimme & Persönlichkeit** ein Profil wählen oder mit **Kopieren** ein neues anlegen. Bis zu acht Profile sind auf B1 verfügbar. Erst **Übernehmen** speichert alle Änderungen und aktiviert das ausgewählte Profil. **Hörprobe** spielt mit den gewählten Einstellungen einen festen deutschen Satz über den gewählten Browserausgang ab.

**Vorgaben laden** fragt vor dem Verwerfen des Entwurfs nach. **Abbrechen** erhält auch ungespeicherte Eingaben. **Bestätigen** lädt die drei Werksprofile und „Hey Jarvis“ in den Entwurf. **Übernehmen ersetzt anschließend alle Persönlichkeitsprofile auf B1 und löscht eigene Kopien.** Der gewählte Aktivierungstext gilt für alle Eingänge. Um die gespeicherten Profile zu behalten, klappe **Stimme & Persönlichkeit** ohne Übernehmen zu.

**Profilstand veraltet** erscheint, wenn inzwischen ein anderes Fenster gespeichert hat, eine bestätigte Sprachänderung den Profilstand ersetzt hat oder der Webdienst neu gestartet wurde. B1 lehnt das Überschreiben ab. Dein Entwurf bleibt im offenen Fenster sichtbar. Kopiere benötigte Änderungen, klappe **Stimme & Persönlichkeit** zu und öffne den Bereich erneut. Prüfe den neuen Stand, trage deine Änderungen erneut ein und wähle **Übernehmen**. Bei einem alten Browserfenster aus der Zeit vor dem Update lade nach dem Sichern deines Entwurfs die ganze Seite neu.

| Einstellung | Wirkung |
| --- | --- |
| Soul | Bis zu 240 Zeichen für Charakter und Ansprache. Beispiel „Du bist aufmerksam und gelassen. Duze mich und komm schnell zum Punkt.“ Keine Kennwörter, privaten Daten oder technischen Anweisungen hinterlegen. |
| Ton und Antwortlänge | Natürlich, direkt oder trocken. Ein Satz, normale Länge oder schrittweise Erklärung innerhalb des jeweiligen Antwortlimits. |
| Sarkastischer Unterton | Das Profil **Natürlich** erlaubt bei 15 von 100 geeigneten Antworten im Mittel eine trockene Bemerkung zur Situation. **Sachlich** schaltet sie aus, **Trocken** erlaubt sie höchstens bei jeder vierten geeigneten Antwort. Das Modell entscheidet, ob die Bemerkung passt. |
| Lokale Stimme | Auswahl aus installierten deutschen Piper-Modellen und, je nach Modell, deren Sprechern oder Ausdrucksvarianten. Sprechtempo von 80 bis 120 Prozent, Variation der Aussprache und Lautstärke sind getrennt regelbar. |

Die Soul gilt für den freien lokalen Sprachdialog und den lokalen Kurzchat. Ab 8.5 erhält das lokale Modell ausschließlich feste Regeln für erkannte Stilwünsche. Der eingegebene Wortlaut bleibt im Profil. Die Regeln ändern weder Berechtigungen noch Werkzeugfreigaben. Bei erkannten ernsten Themen erhält das Modell eine sachliche Stilvorgabe. Die Erkennung verwendet Schlüsselwörter und kann Kontext übersehen. Feste Systemantworten, Gerätefreigaben und Webauszüge werden unabhängig von der Soul gebildet. Im Privatmodus und für externe Modelle werden keine Soul-Texte ergänzt. Einstellungen sind B1-weit und liegen mit den Notizen im verschlüsselten lokalen Speicher.

**Mehr Ausdruck ausprobieren.** Nach `./b1 voices-install` die Einstellungen neu öffnen, **thorsten emotional-medium** auswählen und zunächst **Neutral** oder **Amüsiert** anhören. Das optionale Modell ergänzt acht Varianten. Ein amüsierter Ton gilt bei Auswahl auch für gewöhnliche Antworten. Für gelegentlichen Sarkasmus am besten eine neutrale Stimme mit dem Profil **Natürlich** kombinieren. Die Texteinstellung und der Stimmklang sind unabhängig.

Das optionale [Thorsten-Emotional-Modell](https://huggingface.co/rhasspy/piper-voices/blob/0ca208afc2a2ee102b1e961e72e0a7e4907be3d0/de/de_DE/thorsten_emotional/medium/MODEL_CARD) und die JSON-Datei werden nur bei der Installation bezogen und vor dem Einsatz anhand der [festen Prüfsummen](../config/voices.json) geprüft. Für eine Offline-Installation beide Dateien gemäß Katalog in `.local/import/voices/` bereitstellen und `B1_IMPORT_ONLY=1 ./b1 voices-install` aufrufen. Weitere vertrauenswürdige lokale Piper-Modelle können unter `.local/assets/voice/` als `de_DE-<name>.onnx` neben `de_DE-<name>.onnx.json` liegen. Das Modell muss zu Piper 1.3.0 passen und mono mit 22.050 Hz ausgeben.

### Eigener Aktivierungstext

Der Aktivierungstext ist für alle Eingänge auf B1 gleich und unabhängig vom aktiven Profil. Die Vorgabe „Hey Jarvis“ verwendet weiterhin openWakeWord. Ein anderer Text ersetzt diese Vorgabe auf allen freigegebenen Browser-, USB-, ALSA-, Kamera- und Raumterminaleingängen. Das bisherige Aktivierungswort wird dann nicht parallel ausgewertet. Zurückwechseln ist durch Speichern von „Hey Jarvis“ möglich.

1. Einen markanten, gut aussprechbaren Satz mit einem bis zehn Wörtern und höchstens 80 Zeichen wählen, beispielsweise „Hallo Computer“. Das ist kein Kennwort. Den Satz in höchstens etwa fünf Sekunden sprechen.
2. Kurz pausieren. B1 trennt den Aktivierungssatz bei rund 240 ms Sprechpause und prüft ihn lokal mit Whisper Small. Auf die Aufnahmebestätigung warten, dann die Frage stellen. Bei einem durchgesprochenen Satz samt Auftrag bleibt die Aktivierung aus.
3. Der erkannte Wortlaut muss übereinstimmen. Großschreibung und Satzzeichen spielen keine Rolle. Bei ähnlicher Schreibweise kann B1 dieselbe Aufnahme mit einem längeren Analysefenster erneut prüfen. Eine bloße Ähnlichkeit genügt nie. Bei Ablehnungen einen leichter erkennbaren Satz ausprobieren.

Der eigene Aktivierungstext erfordert mehr CPU-Zeit als der feste Detektor. Während des Lauschens analysiert B1 dafür kurze Sprachabschnitte im Arbeitsspeicher. Es speichert dafür weder Audiodateien noch Transkripte. Die Verarbeitung kann unter Last mehrere Sekunden dauern. Die Mikrofontaste bleibt verfügbar. Ein Aktivierungstreffer startet nur die Aufnahme. Für die folgende Frage gelten die gleichen Stimm- und Rechteprüfungen wie zuvor.

### Gesprochene Bestätigungen

Unter **Einstellungen → Stimme & Persönlichkeit → Bestätigungen nach dem Aktivierungswort** pro Zeile eine Antwort eintragen. Im Profil **Natürlich** sind diese vier Antworten voreingestellt.

```text
Ja?
Bitte?
Ich höre.
Ich bin ganz Ohr.
```

**Bestätigung testen** spielt einen zufälligen Eintrag mit der gerade gewählten Stimme ab. **Übernehmen** speichert die Liste im jeweiligen Profil. Das Feld leeren und übernehmen, um das Signal auszuschalten. Eine einzige Zeile ergibt eine feste Antwort. Bei mehreren passenden Einträgen vermeidet JARVIS direkte Wiederholungen. Die Liste erlaubt bis zu 16 verschiedene Antworten mit je höchstens fünf Wörtern und 48 Zeichen. Einträge mit dem aktuellen Aktivierungstext überspringt JARVIS. Nur unverfänglichen Text verwenden. Die Ansage ist im Raum vor der Stimmprüfung hörbar.

Nach dem Aktivierungstext kurz warten. Wenn in den ersten rund 320 ms schon weitere Sprache erkannt wird, entfällt die Ansage. Beim schnellen Standarddetektor kannst du damit auch direkt weitersprechen. Bei einem eigenen Aktivierungstext weiterhin die Pause zur Erkennung einhalten. Nach der Ansage wartet das Mikrofon noch rund 0,7 Sekunden auf das Abklingen des Echos. Am Lichtring oder am Terminal auf **Ich höre zu** achten. Bei manueller Aufnahme und im offenen Rückfragefenster entfällt das Signal.

Im Browser und am Raumterminal schaltet **Antworten vorlesen** auch die Bestätigung stumm. Für USB nutzt JARVIS den zum Mikrofon gewählten Ausgang. Der lokale ALSA-Dienst schließt die Aufnahme während der Ansage. Bei Kameras müssen Gegensprechen und Antworten freigegeben sein. Die Ausgabe erfolgt lokal über Piper. Bei gleichzeitigen Treffern kann nur ein Eingang die Ansage abrufen. Eine Bestätigung öffnet keine Berechtigungen und löst keinen Auftrag aus.

## Direkte Sprachfreigaben für ein Stimmprofil

Eine persönliche Freigabe erlaubt eindeutige eigene Befehle bei unveränderten [Werkzeugstufen](WERKZEUGSTUFEN.md) im Projekt. Sie ist anfangs ausgeschaltet. So kann ein freigegebenes Profil bei Kalender auf 2 und Sprachbefehlen auf 4 „Welche Termine habe ich heute?“ fragen. JARVIS prüft die Stimme bei jedem Befehl. Für getippte Befehle gibt es den [persönlichen Code](#persönlicher-code-für-getippte-befehle).

1. Im lokalen Browser das Projekt wählen und **Stimmen** öffnen. Beim gewünschten Profil **Direkte Sprachfreigaben** aufklappen. Die Auswahl ist auch aus der Terminalverwaltung beim persönlichen Stimmprofil erreichbar.
2. Die gewünschten Funktionen einzeln markieren oder **Alle auswählen** drücken. Die Liste enthält nur passende Funktionen mit bereits erteiltem Profilrecht. Dafür müssen Administratorprofil, wirksame Projektstufe und Sprachbefehle auf 4 stehen. Eine benötigte Werkzeugstufe von 0 oder 1 bleibt gesperrt. Was bereits regulär erlaubt ist, braucht keine Ausnahme.
3. Den lokalen Anmeldecode in JARVIS eingeben. **Auswahl speichern**, Projekt, Profil und Funktionen in der Vorschau prüfen und bestätigen. Anschließend die gespeicherte Anzahl kontrollieren. „Welche Rechte habe ich?“ gibt mit geprüfter Stimme eine kurze Auskunft.
4. Zum Widerruf einzelne Häkchen entfernen oder **Auswahl leeren** und **Alle widerrufen** wählen. Wieder mit dem lokalen Code bestätigen. Offene Sprachbestätigungen dieses Profils verfallen. Andere Profile, Gerätekopplungen und separat gespeicherte Stationsfreigaben bleiben erhalten.

Die Auswahl gilt im lokalen Browser, an zugelassenen B1-Mikrofonen und an [privaten Festterminals mit Sprachfreigabe](TERMINALS.md#sprechen-und-anzeigen). Für den Einzelbefehl am Festterminal ist keine Übergabe einer Arbeitsansicht nötig. Der Eingang muss im aktuellen Projekt aktiv sein. Die Grenze des Eingangs gilt weiterhin. Am Kameramikrofon muss die freigegebene Anwesenheitsprüfung eine einzelne Person bestätigen. Unsichere Sprache, gelernte Zuordnungen, KI-Zielwahl und Hintergrundaufträge erhalten keine zusätzlichen Befugnisse.

| Funktion | Umfang und bleibende Grenzen |
|---|---|
| Projektwissen, Kalender und Aufgaben | Lokale Auskünfte aus freigegebenen Quellen. Einen Aufgabenentwurf vor dem Speichern am B1 bestätigen. |
| Inventar und Buchungen | Eigener Projektbestand. Eine einzelne Buchung erfordert die passende Bestätigungsphrase am selben Eingang, bei Sprache mit erneuter vollständiger Stimmprüfung. Fremdbestände, Sammelbuchungen und externe Preisanfragen bleiben getrennt. |
| Arbeitsstand, Werkstatt und Projektaufträge | Vorschauen, bestätigte Ablageorte, Navigation, Status, Entwürfe und Stopp. Für weitere Quellen wie Kalender oder Inventar die jeweiligen Rechte prüfen. Es startet kein Auftrag. |
| Antwortvorlieben und B1-Einstellungen | „Antworte mir kurz“ speichert eine persönliche Vorliebe. Eine Einstellung für ganz B1 wie die Lautstärke braucht die angezeigte oder angesagte Bestätigungsphrase innerhalb von 60 Sekunden am selben Eingang. Die Verwaltung von Rechten bleibt getrennt. |
| Sensoren, Räume und Sauger | Nur frische, bereits freigegebene Beobachtungen. Für aktive Sensoren braucht der bestehende Betrieb unter anderem **Aufträge** auf 3. Die Sprachfreigabe startet keinen Adapter. Saugerstatus mit persönlicher Gerätefreigabe. |
| Kamerasteuerung | Manuelle Einzelbewegung an einer ausdrücklich freigegebenen Kamera mit Bewegungsgrenze 4. Ohne direkt zugeordnetes Kameramikrofon muss genau ein passender Kamerastream derselben Sitzung aktiv sein. Die Freigabe startet weder Kamera noch automatische Verfolgung. |
| Eigeninitiative | Auf Nachfrage den Zustand erklären. Hinweise benötigen weiterhin gültige Zuordnung und Quellenrechte. Keine Aktivierung der Automatik. |

Die Auswahl steht im lokalen Stimmtresor und übersteht Neustarts und reguläre [Updates mit Konfigurationserhalt](UPDATESICHERUNG.md). Die einfache Standardsicherung enthält den Stimmtresor nicht. Eine Änderung der Projektgrenzen, ein globaler Notstopp oder Änderungen an Rolle, Stufe, Rechten oder Gesichtsvorgaben machen die Freigabe ungültig. Nach einem Widerruf wird sie durch ein Update nicht neu erteilt. Eine reine Umbenennung behält sie bei.

## Persönlicher Code für getippte Befehle

Nach der direkten Anmeldung mit B1-Anmeldecode hast du bereits Systemzugang. Persönliche Textbefehle entsperrst du bei Bedarf gesondert. **Jetzt sperren** beendet diese Textfreigabe. Die Systemverwaltung kannst du über **Verwaltung → Systemadministrator · Sperren** schließen.

Ein bestätigtes Adminprofil der persönlichen Stufe 4 kann unter **[Verwaltung → Adminzugang](VERWALTUNG.md#adminzugang)** seine PIN eingeben. Damit erhält es für 15 Minuten dieselbe Systemverwaltung wie beim B1-Anmeldecode, auch bei Sprachstufe 0. Das schließt fremde Nutzerrechte im Projekt und die systemweite Dialogerfassung ein. Für manuelle Bestätigungen gilt die PIN des aktuell angemeldeten Adminprofils. Mit dem B1-Anmeldecode kannst du ebenfalls bestätigen.

Ist noch kein direkter B1-Systemzugang aktiv, öffnet das Entsperren persönlicher Textbefehle im Browser mit dieser PIN zugleich den Adminzugang. **Jetzt sperren** beendet in diesem Fall beides. Die Schaltfläche **Systemadministrator · Sperren** beendet nur die manuelle Rolle. Persönliche Befehle brauchen weiterhin ihre Profil- und Eingangsrechte. Stimmerkennung und Terminals erhalten keine Systemrolle. Zur Bestätigung eines Sprachvorschlags am B1 brauchst du weiterhin den B1-Anmeldecode.

1. Im angemeldeten B1-Browser das richtige Projekt und **Stimmen → Stimmprofil → Persönlicher Code** öffnen. Das geprüfte Administratorprofil muss Stufe 4 haben. Der Zugang ist zunächst aus.
2. Einen eigenen Code aus acht Ziffern in zwei Vierergruppen wählen und wiederholen. Keine einfache Folge, keinen Geburtstag und keinen B1-Anmeldecode verwenden. Den lokalen B1-Anmeldecode nur in das dafür vorgesehene Feld eingeben. **Code einrichten** wählen und die Änderung bestätigen.
3. Im Chat **Persönliche Befehle** öffnen und den Code in die verdeckten Felder tippen. Im Modus **Automatisch** zum Beispiel „Termine heute“ eingeben. Am zugelassenen privaten Festterminal **Persönliche Befehle** dort separat entsperren und den Befehl in diesem Bereich senden. Codes gehören nie in den Chat oder in eine Sprachaufnahme.
4. Im Browser über **Jetzt sperren** oder am Festterminal über **Persönliche Befehle sperren** den Zugang schließen. Unter **Stimmen** lässt sich der Code ändern oder widerrufen. Dafür ist der lokale Anmeldecode erneut nötig.

Ein Code gehört zu einem Profil im Projekt. Die Entsperrung gilt nur in der aktuellen Browseranmeldung oder am jeweiligen Festterminal. Sie endet nach 15 Minuten ohne Eingabe, spätestens bei Abmeldung oder Projektwechsel. Statusabfragen und Sprache verlängern sie nicht. Ein bereits gestarteter Timer darf bei weiter gültiger Anmeldung und unveränderten Rechten noch seine feste Meldung anzeigen. Er entsperrt die Texteingabe nicht. Nach fünf Fehlversuchen in fünf Minuten wartet JARVIS vor weiteren Versuchen. Wer ein entsperrtes Gerät benutzt, kann bis zur Sperre als dieses Profil handeln.

Der lokale Stimmtresor speichert einen gesalzenen Prüfwert. Bei regulären Updates mit vollständigem Konfigurationserhalt bleibt dieser erhalten. Nach dem Neustart erneut entsperren. Bei Änderung der Profilrechte oder Löschen des Profils entfällt der Code. Das Sperren des Textzugangs widerruft keine Stimmrechte und eine geprüfte Stimme entsperrt keine Tastatur.

Die getippte Eingabe verwendet dieselben freigegebenen Einzelbefehle. Für die Bedienung eines Geräts mit eigener Freigabe müssen bei getippten Befehlen sowohl das Profil als auch der Browser oder das Terminal berechtigt sein. Ein Entwurf, der eine Bestätigung am B1 verlangt, bleibt bis zur gesonderten Bestätigung unter **Stimmen** offen. Der Code aktiviert keine KI-Automatik und überträgt keine Freigaben an andere Profile.

## Kurze Rückfragen am Browser und über USB

Unter **Stimmen** das Profil bearbeiten und das Recht **Gespräch und Rückfragen** wählen. Für Gesprächskontext müssen Sprache, Gedächtnis, Projekt und Profil mindestens Stufe 2 erlauben. Für Kalenderantworten außerdem **Kalender** ab Stufe 3 aktivieren. Nach dem Speichern die Stimmprüfung für die Sitzung aktivieren und das Fenster schließen.

Bei aktivierter Stimmprüfung und freigegebenem Browsereingang sind **„Hey Jarvis“** und **Antworten vorlesen** voreingestellt. Unter **Einstellungen → Audio** lassen sie sich getrennt ausschalten. Diese Entscheidung bleibt im Browser gespeichert. Beim ersten Start ggf. das Mikrofon erlauben und für die Tonwiedergabe einmal klicken. Im verdeckten Tab wird die Aufnahme beendet. Zusätzliche USB-Mikrofone werden weiterhin einzeln ausgewählt. Ohne Stimmprüfung öffnet die Konsole das Mikrofon beim Laden nicht automatisch.

| Erste vollständig geprüfte Äußerung | Kurze Folgeäußerung im selben Gespräch |
| --- | --- |
| „Hey Jarvis, erkläre mir die Polachse einer Montierung.“ | „Weiter.“ oder „Noch einmal.“ |
| „Welche Termine habe ich heute?“ | „Und morgen?“ |
| „Suche im Internet nach Teleskopen mit 80 Millimeter Öffnung.“ | „Welche Quellen?“ oder „Unterschiede?“ |

Jede Rückfrage wird am gleichen Eingang erneut geprüft. Das Fenster läuft zwölf Sekunden nach der Ausgabe ab. Bei Bedienung über die Mikrofontaste erneut **Sprechen** drücken. Bis zu zwei kurze Rückfragen mit je 240 bis 940 ms aktiver Sprache dürfen auf einen vollständig geprüften Satz folgen. Das ist eine Untergrenze der Signalprüfung und keine Garantie für das Erkennen einzelner Wörter. Die Aufnahme darf höchstens vier Sekunden lang sein. B1 prüft die Stimme gegen alle Profile und zusätzlich gegen die erste und die bisherige Stimme im aktuellen Fenster. Das Profil muss eindeutig übereinstimmen. Das Fenster ist einmal verwendbar und wird nach einer zulässigen Antwort erneuert. Die zusätzlichen Stimmmerkmale liegen nur im Arbeitsspeicher.

„Ja“ und „Nein“ sind Gesprächsbeiträge. Sie bestätigen keine Aktion. Kurze Rückfragen können keine neue Websuche, Geräteaktion, Anmeldung oder Profiländerung auslösen. Für neue Aufträge einen vollständigen Satz sprechen. Bei einer zu kurzen Probe hilft beispielsweise „Meine Anfrage lautet, welche Termine habe ich heute?“. Stille verlängert die aktive Sprachzeit nicht. Für die [Einzelabfrage von Status und Uhrzeit](JARVIS-4.1.md#kurze-eingaben-im-browser) gelten eigene Grenzen.

### Wie korrigiere ich eine Antwort?

Mit „Korrektur, …“ oder „Nein, ich meinte …“ kannst du die letzte Antwort im freigegebenen Gespräch berichtigen. Wenn die letzte Antwort fehlt, abgebrochen wurde oder zurückgehalten werden musste, bittet JARVIS um die vollständige Frage. Frühere Antworten bleiben dabei erhalten. Eine Zeitkorrektur wie „Korrektur, der Bus startet fünf Minuten früher“ gehört zum Gespräch und löst keine Geräteaktion aus. „Anderes Thema, …“ beginnt ein neues Thema. Läuft der alte Verlauf währenddessen von selbst ab, bleibt die neue Antwort gültig. „Gespräch beenden“ löscht den vorübergehenden Gesprächsverlauf dieser Person im Projekt. Auch eine noch laufende Sprachausgabe an einer Station oder einem Raumterminal darf diesen Verlauf danach nicht wieder anlegen. „Vergiss die letzte Antwort“ entfernt am aktuellen Eingang das letzte bestätigte Paar aus Frage und Antwort. Eine laufende Korrektur dazu verfällt. Eine spätere Korrektur zum verbleibenden Gespräch wird dem entfernten Beitrag auch beim Lernen nicht mehr zugerechnet.

### Welche Antwort wird vorgelesen?

Bei einer kurzen Sachfrage entfernt JARVIS am Ende einer fertigen Modellantwort die wortgleich wiederholte Frage. Steht derselbe vollständige Aussagesatz zweimal hintereinander, bleibt er bei erkannten Satzmustern einmal stehen. Die Regel greift bei Fragen mit mindestens drei Wörtern und Fragezeichen. Ein ausdrücklicher Wiederholungswunsch, Zitate und Übersetzungsaufträge sind ausgenommen. Ohne Nachfrage zur Herkunft entfernt JARVIS bestimmte erfundene Selbstvorstellungen wie „Ich bin ein Sprachmodell von Beispielwerke.“. Das ist keine Prüfung des Wahrheitsgehalts der übrigen Antwort.

Liefert LFM3 ein einzelnes `</think>` ohne öffnenden Marker, verwirft JARVIS den Entwurf davor. Korrekt umschlossene Denkabschnitte bleiben auch bei Verschachtelung verborgen. Gewollte Wiederholungen im Antworttext bleiben erhalten. Erst danach kürzt JARVIS die Sprachantwort auf 380 Zeichen. Anzeige, freigegebener Gesprächsverlauf und Sprachausgabe verwenden denselben Text. Fehlt eine verwendbare Antwort, bittet die Oberfläche um eine neue Frage. Es gibt dann keinen neuen Gesprächseintrag und keine Sprachausgabe.

Mengen wie „Du brauchst 50 Gramm Reis pro Portion“ können im lokalen Gespräch als Ziffern stehen. Bei einer reinen Lagerauskunft kann JARVIS eine einzelne kurze Artikelkennung wie BME280 lesen. Bei ähnlich klingenden Kennungen fragt JARVIS nach. Für eine Buchung gelten weiterhin die eigenen Freigaben und Bestätigungen. Die Regeln für Bildinhalte, Lernen und öffentliche Suchbegriffe bleiben unverändert.

Hält JARVIS eine Modellantwort nach erfolgreicher Stimmprüfung zurück, meldet der Browser „Die Antwort konnte nicht sicher ausgegeben werden.“ Der verworfene Text bleibt aus Chat, Gesprächsverlauf und Sprachausgabe heraus. Die Stimmprüfung bleibt aktiv, solange die Freigabe gilt. Formuliere die Frage neu oder warte sechs Sekunden, bevor du denselben Satz wiederholst. So unterdrückt JARVIS doppelt empfangene Anfragen.

Im LFM3-Kurzchat erscheint die Route sofort und der Antworttext nach Abschluss der Generierung. So kann auch ein später Marker keinen bereits vorgelesenen Entwurf hinterlassen. Hermes überträgt sichtbaren Text weiterhin fortlaufend. Kommt dort nach der Ausgabe ein verwaister Schlussmarker, bricht JARVIS die Antwort ab und übernimmt sie nicht in den lokalen Verlauf.

Bei einem Kameraeingang mit freigegebener Anwesenheitserkennung und Raumauskunft prüft JARVIS bei Antworten mit Gesprächsverlauf erneut, ob genau eine Person zuverlässig erkannt wird. Fehlt diese Bestätigung während der Berechnung oder der Sprachausgabe, gibt JARVIS keine weiteren Audioblöcke frei. Auch wenn anschließend wieder eine Person erkannt wird, bleibt die unterbrochene Ausgabe gesperrt. Ohne Freigabe für die Raumauskunft verwendet ein solcher Eingang keine früheren Gesprächsbeiträge. Schon gesprochene Wörter lassen sich nicht zurücknehmen. Eine reine Sprachstation übernimmt die Antwort erst in den Gesprächsverlauf, wenn alle Audioblöcke übermittelt wurden. Ob der Lautsprecher hörbar war, kann JARVIS dabei nicht prüfen.

## Websuche im geprüften Sprachdialog

1. Eine Webvariante starten. Im Projekt die Grenzen für Projekt, Sprache und Recherche auf mindestens Stufe 3 stellen.
2. Unter **Stimmen** im Profil der jeweiligen Person **Websuche · Suchbegriff verlässt B1** aktivieren. Die Rolle muss mindestens Familie sein. Für Nachfragen zusätzlich **Gespräch und Rückfragen** aktivieren. Bestehende Profile erhalten kein neues Recht durch das Update.
3. Die gewünschten Spracheingänge unter **Stimmen** für das Projekt auswählen und die Stimmprüfung aktivieren. Für die Websuche genügt die einmalige Einstellung im jeweiligen Stimmprofil.
4. Explizit suchen, etwa „Suche im Internet nach Polarlichtern in Bayern“ oder „Recherchiere die aktuelle Version von FreeCAD“. Ein solcher Satz funktioniert auch nach einer lokalen Frage. „Suche im Projekt nach Orion“ bleibt eine lokale Projektabfrage.

An den getrennten Recherchedienst geht nur der erkannte Suchbegriff. Der Anbieter erhält Suchtext und öffentliche IP-Adresse. Abgerufene Websites sehen die aufgerufenen Seiten und die IP-Adresse. Persönliche Informationen können trotz Filtern in einem diktierten Suchbegriff stehen. Bei vertraulichen Inhalten offline bleiben. Audio, Stimmprofil, Projektdateien und vorangegangene Dialoge werden dem Suchbegriff nicht automatisch hinzugefügt.

B1 wählt aus den Fundstellen passende Sätze aus, ordnet sie Websites zu und vergleicht erkannte Preise, Versionen oder Verfügbarkeiten. Die Angaben sind ungeprüft. Verschiedene Preise können sich z. B. auf unterschiedliche Ausstattung beziehen. Im Browser erscheinen die HTTPS-Quellen mit Auszügen. Die Sprachausgabe nennt die Quellen und Ergebnisse. Die Nachfragen nach Quellen und Unterschieden verwenden die vorhandenen Fundstellen im kurzen Gesprächsfenster. Webtexte gelangen weder zur Befehlsausführung noch in den Modellverlauf. Bei einer nicht verfügbaren Suche meldet JARVIS das Problem.

Wer die lokale KI-Auswahl freigibt, erlaubt einem eigenen Aufruf des lokalen Kurzchatmodells die Auswertung gefilterter Belegsätze. Dieser Aufruf erhält weder den privaten Gesprächsverlauf noch Werkzeuge. Für automatische Suchen gelten eigene Freigaben. Der Offlinebetrieb sperrt beide Arten von Netzabfragen.

## Raumterminal verbinden

Die [LAN-Voraussetzungen und Zertifikate](JARVIS-7.5.md) bleiben erforderlich. Die Besitzeroberfläche bleibt auf B1.

1. Am Terminal `https://<B1-IP>:8843` öffnen und **Ohne Code verbinden** wählen.
2. Auf B1 **Projekte → Arbeitsplatz → Terminals** öffnen. Unter **Anfrage des Zielgeräts** die identische Kennung auswählen. Name, Raum, Dauer und ggf. **Stimmabfrage** wählen. Die Vorschau prüfen und am B1 bestätigen. Eine Anfrage läuft nach zwei Minuten ab.
3. Die Raumansicht oder den Arbeitsstand separat freigeben. Auf B1 unter **Stimmen** den Eingang `term/<name>` für das Projekt auswählen. Im Profil der Person mindestens Stufe 3 und **Arbeitsplatz** für Raumfragen oder **Websuche** für öffentliche Suchaufträge erlauben. Die Stimmprüfung aktivieren. Persönliche Leserechte für Kalender, Aufgaben und Projektwissen gelten am Terminal nur während einer Arbeitsplatzübergabe.
4. Bei sichtbarer, freigegebener Ansicht startet die Aktivierungsworterkennung. Die lokalen Schalter für Aktivierungswort und Vorlesen bleiben getrennt bedienbar. **Sprechen** funktioniert weiterhin manuell. Der Browser überträgt für das Aktivierungswort kurze Audioblöcke per HTTPS ausschließlich an B1. Dort hat jedes Terminal einen getrennten Erkennungszustand.

Das Terminal kann innerhalb der verbleibenden Freigabe erneut verbinden. Die ursprüngliche Laufzeit von 2 bis 60 Minuten wird dadurch nicht verlängert. Eine längere Unterbrechung kann die Übergabe oder Raumansicht löschen. Bei Trennung, Widerruf oder Ablauf endet der Zugriff. Das Terminal erhält keinen Besitzerzugang. Es prüft jede Raum- und Webanfrage vollständig. Die verkürzten Gesprächsrückfragen gelten für die Dialogeingänge, nicht für das eingeschränkte Raumterminal.

## Vorlesen und Hörproben prüfen

- **Einstellungen → Audio** speichert Vorlesen und Kurzausgabe im jeweiligen Browserprofil. Das Abschalten des Vorlesens stoppt die Wiedergabe und verwirft vorgemerkte Ausgaben in anderen offenen Tabs derselben Webadresse. Ein Mikrofon startet durch diese Meldung nicht.
- Bei vollem oder gesperrtem Speicher auf die Warnung unter den Schaltern achten. Die dort gemeldete Wahl gilt nur im betroffenen Tab bis zum Neuladen. Speicherzugriff prüfen, die Einstellung erneut setzen und nach dem Neuladen kontrollieren.
- Unter **Stimme & Persönlichkeit** wechselt ein Klick zwischen **Hörprobe** und **Bestätigung testen**. Ein erneuter Klick auf die laufende Probe beendet sie.
- Meldet die Konsole eine noch nicht bereite lokale Sprachausgabe oder Stimmprüfung, später erneut versuchen. Für eine Störung des Dienstes ist kein neues Stimmprofil nötig.
