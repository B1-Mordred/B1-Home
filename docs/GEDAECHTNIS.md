# Gedächtnis und lernende Skills auf B1

**Öffne nach der Anmeldung „Gedächtnis & Skills“.** Kurzchat und Analyse teilen sich auf diesem Notebook einen lokalen Speicher. Das aktive Projekt trennt Themen. Alle Projekte gehören demselben angemeldeten Besitzer. Wer den Anmeldecode besitzt, kann das Projekt wechseln und die gespeicherten Angaben lesen.

## Ausprobieren

Bei einem Projekt- oder Privatwechsel fragt die Oberfläche erreichbare Tabs derselben Browseranmeldung nach ungespeicherten Eingaben in „Mein Tag“, Texteditor und Office-Text. Dabei werden keine Inhalte übertragen. Bei einer Warnung **Abbrechen** wählen, im ursprünglichen Tab speichern und danach erneut wechseln. **Bestätigen** verwirft offene Entwürfe. Ein vom Browser angehaltener Tab kann die kurze Anfrage verpassen. Speichere wichtige Entwürfe vor dem Wechsel. Eine Sperre oder Abmeldung räumt die Ansicht weiterhin sofort auf.

1. Warte, bis „Gedächtnis & Skills“ das aktuelle Projekt anzeigt und die Eingaben freigibt. Trage unter „Projekt wählen oder anlegen“ den Namen „Atlas“ ein und wähle „Übernehmen“. Beim Wechsel beginnt ein neues Gespräch. Während des Ladens und Speicherns bleiben Projekt, Privatmodus und Sprachgedächtnis gesperrt. Bei einem Ladefehler schließe die Ansicht und öffne sie erneut. Prüfe vor einem weiteren Wechsel das angezeigte Projekt.
2. Tippe „Ich bevorzuge kurze Antworten.“ und „Projekt Atlas nutzt Docker.“ ein. Suche in „Gedächtnis & Skills“ nach „Docker“. Unter „Angabe hinzufügen“ kannst du eine Angabe auch ausdrücklich speichern.
3. Beginne ein neues Gespräch im gleichen Projekt und frage „Was nutzt Projekt Atlas?“. Prüfe die Fundstelle in der Suche, falls die Antwort unklar ist. Bei einer neuen Anmeldung zuerst wieder das Projekt wählen.
4. Tippe „Vergleiche SSD und HDD“ ein. Warte nach der Antwort kurz und wähle unter „Gedächtnis & Skills“ die Schaltfläche „Aktualisieren“. Ein geeigneter Lösungsweg erscheint unter „Gelernte Skills“.
5. Wähle unter der Antwort einen fehlenden Schritt wie „Tabelle“ und dann „Verbessern“. Alternativ kannst du direkt als nächste Nachricht „Korrektur, bitte als Tabelle“ tippen. Prüfe nach der nächsten Arbeitspause die Version und stelle eine ähnliche Frage. Die Antwort zeigt den verwendeten Skill und seine Version an. Bereits enthaltene Schritte brauchen keine neue Version.

Für diese Probe Eingaben selbst tippen. Die Oberfläche kennzeichnet eingefügten Text und Drag-and-drop als fremde Daten. Die Schritte zeigen einen möglichen Ablauf. Verfügbarkeit der Analyse, Antwortform und Modellverhalten beeinflussen das Ergebnis. `./b1 memory-check` verwendet stattdessen synthetische Eingaben, eine eigene temporäre Datenbank und die laufenden lokalen Dienste.

Eine ausstehende Bestätigung gehört zur geöffneten Ansicht von „Gedächtnis & Skills“. Wenn du die Ansicht schließt, neu lädst oder das Projekt wechselst, wird eine verspätete Vorschau verworfen. Prüfe den Eintrag bei Bedarf im gewünschten Projekt erneut.

„Vergessen“ lässt den Entwurf unter „Angabe hinzufügen“ stehen. Nach erfolgreichem Hinzufügen leert sich das Feld nur, wenn Text und Art noch der bestätigten Angabe entsprechen.

Wenn ein anderer Tab dieser Anmeldung inzwischen Projekt, Privatmodus oder Sprachgedächtnis geändert hat, öffne die Ansicht neu. Beim Speichern vergleicht JARVIS die zuvor angezeigten Einstellungen mit dem aktuellen Stand. Bei einer Abweichung bleibt die neuere Wahl bestehen. Schließe vor einem Projektwechsel offene Entwürfe ab.

## Was JARVIS speichert

| Bereich | Inhalt und Lebensdauer |
| --- | --- |
| Laufendes Gespräch | Bis zu 16 Frage-Antwort-Paare und zehn kurze Auszüge aus älteren Beiträgen im Arbeitsspeicher. Die Auswahl passt sich der Länge und dem Thema an. Ein neues Gespräch verwirft diesen Kontext und wechselt die Hermes-Sitzung. |
| Gesprächsarchiv | Geeignete lokale Eingaben und maximal 3.500 Zeichen eines gefilterten Antwortauszugs. Identische Eingaben werden innerhalb des Projekts zusammengeführt. Standardmäßig 90 Tage und nach Bereinigung höchstens 10.000 Einträge je Projekt. |
| Dauerhafte Angaben | Fakten, Präferenzen, Personen und Entscheidungen aus direkten Angaben des Besitzers oder bestätigter Eingabe. Erkannte Änderungen etwa des Namens, der Sprache oder der Antwortlänge ersetzen die vorherige Angabe. Frühere Werte bleiben bis zum Löschen oder zum Ablauf der Archivfrist in der [Historie](JARVIS-2.md). |
| Erfahrungen | Aufgabenart, Stichwörter, beobachtete und gewünschte Schritte, Korrekturen, Ergebnis, Dauer und Bewertung. Nach Bereinigung höchstens 15.000 Versuche je Projekt. Es gilt dieselbe Frist wie für das Archiv. |
| Skills | Thema, geprüfte Schritte, Versionen, Prüfwerte und Rücknahmen bleiben bis zum Löschen erhalten. Laufzeit und Erfolgsquote beziehen sich auf die noch vorhandenen Versuche. |

Die automatische Erkennung nutzt Sprachmuster und kann Angaben übersehen oder falsch einordnen. Das System übernimmt Aussagen des Modells nicht als Fakten. SQLite FTS5 durchsucht auch die archivierten Antworten. Zusätzlich berechnet ein lokales, quantisiertes multilingual-e5-small auf der CPU 384 Werte pro Angabe oder Eingabe. Die Suche kombiniert Worttreffer und semantische Ähnlichkeit im aktuellen Projekt. Ohne Encoder bleibt die Volltextsuche verfügbar.

JARVIS verwendet regulär bis zu fünf passende lokale Angaben oder Eingaben und bei erteilter Lesefreigabe bis zu zwei Aussagen aus anderen Projekten. Bei ausdrücklichen Fragen nach früheren Werten werden passende veraltete Angaben gekennzeichnet. Sie sind als unverbindliche Daten gekennzeichnet. Die aktuelle Frage hat Vorrang. Kurzchat und Analyse erhalten zusammen mit der Kurzfassung maximal 1.500 bzw. 4.800 Byte Zusatzkontext aus dieser Auswahl. Beim Wechsel zu einem ausgeschlossenen Eingabekanal oder zurück wird der aktive Dialogkontext zurückgesetzt. Die eigene dauerhafte Profil- und Gedächtnisfunktion von Hermes bleibt deaktiviert.

## Wie ein beratender Skill entsteht

Der [Arbeitsbereich](ARBEITSBEREICH.md) bietet zusätzlich ausführbare Python-Skills mit separater Berechtigungsprüfung. Ein beratender Skill ist eine wiederverwendbare Folge geprüfter Arbeitsschritte. Mögliche Aufgaben sind Vergleich, Fehlersuche, Berechnung, Planung, Prüfung, Erklärung und Analyse. Die Auswahl verlangt eine passende Aufgabenart und gemeinsame Themenwörter im aktuellen Projekt.

1. JARVIS erfasst bei geeigneten Aufgaben die geforderten und die erkennbaren Schritte. „Hilfreich“ und „Verbessern“ haben Vorrang vor der automatischen Formprüfung. „Erfahrungen und Fehler“ zeigt die letzten problematischen Versuche.
2. Im Leerlauf ergänzt das lokale LFM3 die Auswertung erfolgreicher Beispiele. Die Ausgabe ist auf maximal fünf bekannte Schrittkennungen beschränkt. Ein neuer Dialog kann diese Auswertung abbrechen. Bei Ausfall greift die regelbasierte Auswertung. Ein leerer oder fehlgeschlagener Aufruf erzeugt für sich allein keinen Skill.
3. Der Kandidat kombiniert feste Grundschritte mit den jüngsten Anforderungen, Korrekturen und bis zu zwölf früheren Versuchen. Das isolierte Prüflabor erhält ausschließlich Kennungen und Listen. Es prüft Aufbau, Widersprüche, Anforderungsabdeckung und den Erhalt bisher erfolgreicher Schritte. Der Webdienst berechnet das Prüfergebnis zum Vergleich erneut. Ohne bestandene Prüfung bleibt die bisherige Version aktiv.
4. Neue Versionen müssen den Prüfwert verbessern. Die Erfolgsquote im Betrieb zählt positive Rückmeldungen und unbewertete Antworten mit mindestens 80 Prozent in der Formprüfung. Eine negative Rückmeldung zählt als Misserfolg. Diese Kennzahl kann die fachliche Richtigkeit einer Antwort nicht belegen.
5. Eine negative Bewertung für eine verwendete Version mit Vorgänger löst sofort eine Rücknahme aus. Ab drei Einsätzen je Vergleichsversion prüft JARVIS auch auf einen Verlust von mehr als 15 Prozentpunkten oder eine mittlere Dauer über dem 1,75-Fachen des Vorgängers und über 250 ms ohne bessere Erfolgsquote. Eine zurückgenommene Schrittfolge wird für diesen Skill gesperrt. Manuell kannst du Skills pausieren, reaktivieren, zurücksetzen oder löschen.

Die [Liste zulässiger Schritte](../app/skills.py) ist Bestandteil des Programms. Der Lernprozess kann weder Skripte oder freie Anweisungen installieren noch Berechtigungen verändern oder Modellgewichte trainieren. Die Versionstests prüfen die Schrittfolge. Sie führen keine Systemänderungen aus. Ob ein Modell einen Schritt sinnvoll anwendet, bleibt im Einzelfall zu prüfen.

## Datenschutz und Grenzen

- **Privates Gespräch** schaltet Abruf, Speicherung und Lernen für die aktuelle Unterhaltung aus. Die Einstellung gilt für diese Anmeldung. Das Kurzzeitgedächtnis bleibt im Gespräch verfügbar. „Neues Gespräch“ löscht keine dauerhaften Angaben. Eine neue Anmeldung beginnt im Projekt „Allgemein“ mit den Systemvorgaben.
- **Spracheingaben** im angemeldeten Browser benötigen für das Langzeitgedächtnis eine gesonderte Freigabe je Anmeldung. Das Aktivierungswort prüft keine Identität. Der separate ALSA-Hintergrunddienst, `./b1 chat` und `./b1 ask` haben keinen Zugriff auf das Langzeitgedächtnis.
- **Websuche** bleibt lesend und getrennt. Einmalige Suchanfragen und Treffer werden nicht ins Gedächtnis übernommen. Eine bestätigte Beobachtung speichert ihren Suchauftrag, einen Vergleichswert und bei Änderungen einen Hinweis. Der Leser bekommt keinen Verlauf und keine Skills. Auch im privaten Gespräch geht eine ausdrücklich ausgelöste Suche an den gewählten Suchdienst. Bei aktivierter externer Analyse bleibt der lokale Gedächtniszugriff für den gesamten Webchat aus.
- **Schutz vor Manipulation** beruht vor allem auf der Trennung der Dienste und den festen Rechten. Filter verwerfen zusätzlich erkennbare Geheimnisse, Befehle und verdächtige Inhalte. Sie erfassen nicht alles. Abgetippte Fremdinhalte und manipulierte Browseranfragen können wie eigene Eingaben wirken. Keine Zugangsdaten eingeben.
- **Speicherort** ist `.local/state/memory.sqlite`. Produktive Datenbanken und neue Sicherungen sind mit SQLCipher verschlüsselt. Den [Hauptschlüssel](JARVIS-2.md) getrennt aufbewahren. Schütze Gerät, Konto, Docker-Zugang und Sicherungen. Für sensible Inhalte vor der ersten Nachricht „Privates Gespräch“ einschalten.
- **Einzelne Angabe entfernen** · Wähle am Suchtreffer **Vergessen**. Die Löschung umfasst auch Archivbeiträge mit demselben wörtlichen Zitat. Umformulierungen oder bereits gelernte Abläufe können erhalten bleiben.
- **Abgelehnte Änderung** · Der Dialog führt den Fokus zur Fehlermeldung unterhalb der Kopfzeile. Dein Eingabeentwurf bleibt erhalten. Bei einem Konflikt den Bestand aktualisieren und die neue Vorschau prüfen.
- **Unterbrochene Bestätigung** · Ist der Speicherstatus unklar, lädt das Gedächtnis den Bestand erneut. Prüfe Suchfilter und Treffer vor einer weiteren Bestätigung. B1 wiederholt die Änderung nicht automatisch.
- **Notizen und Erinnerungen** · Nach einer unterbrochenen Anlage prüft B1 die Notiz anhand ihrer Kennung. Text und Termin bleiben im Formular. Bei fehlender Verbindung später **Notizen aktualisieren** wählen. Bereits gespeicherte Notizen kannst du über **Weitere Kopie prüfen** bewusst verdoppeln.
- **Gedächtnis und Projektdaten löschen** · Prüfe das aktive Projekt und die Vorschau. Die Bestätigung entfernt unter anderem Angaben, Gesprächseinträge, Lernbeispiele, Skills, die Ordnerfreigabe, den Dokumentenindex, Aufträge, Zeitpläne und Hinweise. Die Vorschau zählt Karten aus **Mein Tag** einschließlich abgeschlossener Aufgaben und Termine. Eine Serie zählt einmal. Mit aktiviertem Arbeitsbereich entfallen auch das lokale Mailarchiv und der lokale Medienverlauf einschließlich der Positionen zum Fortsetzen. Bei Änderungen der angezeigten Bestände die Vorschau neu anfordern.
- **Gleichzeitige Änderungen** · Die Vorschau zählt auch die Gedächtniseinträge samt Gesprächsarchiv. Änderungen im selben Projekt können die Bestätigung ungültig machen, selbst bei gleichbleibender Anzahl. Bei „Löschumfang erneut prüfen“ das Projekt aktualisieren und die Löschung bei Bedarf mit einer neuen Vorschau beginnen.
- **Vorher sichern** · Brich bei Unsicherheit ab und erstelle eine [lokale Sicherung](JARVIS-2.md). Die Dateien im Projektordner, separate Notizen samt Erinnerungen und bestehende Sicherungen bleiben erhalten. Eine spätere Wiederherstellung kann gelöschte Angaben wieder sichtbar machen. Die Löschung garantiert keine physische Datenträgerbereinigung.
- **Stimmprofile und Autonomie** · Die umfassende Löschung entfernt die Stimmprofile des Projekts. Sie benötigt bei vorhandenen Profilen den lokalen Anmeldecode. Das reguläre Backup enthält keine Stimmprofile. Richte sie bei Bedarf unter **Stimmen** neu ein. Projekt- und Werkzeugstufen über 2 werden auf 2 begrenzt. Niedrigere Grenzen bleiben bestehen.

## Konfiguration und Überprüfung

Bei der ersten Installation oder nach dem Update `./b1 install` ausführen. Für spätere Änderungen an `.env` genügt normalerweise `./b1 start`. Beim erstmaligen Einschalten des Encoders die Modelldateien mit `./b1 install` oder `./b1 offline-import` bereitstellen.

| Variable | Vorgabe | Bedeutung |
| --- | --- | --- |
| `B1_MEMORY_ENABLED` | `true` | Bei `false` bleiben Archiv, Abruf und Lernen aus. Bestehende Daten bleiben auf B1. |
| `B1_SKILLS_ENABLED` | `true` | Bei `false` sind Anwendung und Lernen von Skills aus. |
| `B1_SKILL_REVIEW` | `true` | Bei `false` entfällt die zusätzliche Auswertung mit LFM3. Die festen Regeln und die Laborprüfung bleiben aktiv. |
| `B1_EPISODE_DAYS` | `90` | Speicherfrist für neue oder erneut angelegte Gesprächseinträge und Bereinigung der Versuche, 1 bis 3.650 Tage. Bereits gespeicherte Gesprächseinträge behalten ihr Ablaufdatum. |
| `B1_IDLE_SECONDS` | `12` | Ruhezeit vor Hintergrundarbeiten, 2 bis 3.600 Sekunden. |

Die Pflege läuft beim Start und ungefähr stündlich im Leerlauf. Sie entfernt abgelaufene Einträge und optimiert den Suchindex. Das Nachberechnen von Vektoren und die Verfahrensprüfung laufen in kleinen Gruppen. `encoder` und `skill-lab` haben kein Netzwerk und keinen Zugriff auf die Datenbank oder Zugangsschlüssel. Beide sprechen über getrennte Unix-Sockets mit dem Webdienst.

Mit `./b1 status` den Zustand der Dienste prüfen. `./b1 memory-check` prüft bei Standardeinstellungen die mehrsprachige Suche, Projekttrennung, Skill-Erstellung, Korrektur, Rücknahme, Wiederöffnung und beschränkte LFM3-Ausgabe. Zusätzlich misst der Befehl eine reale E5-Abfrage und separat die Hybridsuche mit 10.000 synthetischen Datensätzen. Nach einer Aufwärmrunde meldet er Median und 95. Perzentil für 20 Suchvorgänge ohne Modellaufruf. `./b1 test` und `./b1 browser-test` prüfen zusätzlich unter anderem Eingabequellen und Bedienung. Hinweise zu Offline-Import, Sicherung und Wiederherstellung stehen im [Betriebshandbuch](BETRIEB.md).

Die Notizliste auf B1 ist für angemeldete Nutzer projektübergreifend sichtbar. Der Privatmodus gilt für das Gespräch. Er macht eine ausdrücklich gespeicherte Notiz nicht privat.

Bei der Zeitumstellung im Herbst für doppelte Uhrzeiten den ersten oder zweiten Zeitpunkt auswählen. Die Vorschau zeigt die Zeitzone. Eine zwischenzeitlich geänderte Erinnerung muss vor dem Löschen erneut geprüft werden.

Offene, sichtbare Browser gleichen die Notizen regelmäßig und bei Rückkehr zum Tab neu ab. Eine fällige Erinnerung erscheint erst nach erfolgreicher Abfrage. Ist der Dienst nicht erreichbar, kann sich die Erinnerung verzögern. Jede Anmeldung entscheidet separat über die Anzeige. Eine quittierte Notiz bleibt erhalten.

Unter **Wissen → Quellen und Notizen** eine Notiz ausdrücklich auswählen. Nummer, Anfang und Ende erleichtern die Auswahl. Den vollständigen Text vor dem Einbeziehen prüfen. Bei einer entfernten Notiz neu auswählen. Auch **Aktualisieren** gleicht die Liste ab. **Verknüpfung lösen** entfernt die benannte Quelle aus dem aktuellen Projekt. Die ursprüngliche Notiz bleibt erhalten.

Im privaten Gespräch ruht das Sprachlernen auch bei gesetztem Häkchen. Beim Verlassen des Privatmodus die gespeicherte Wahl für das aktive Projekt prüfen. Die erforderlichen Freigaben gelten weiterhin.
