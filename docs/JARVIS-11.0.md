# JARVIS 11.0 auf B1

## Einen Dauerauftrag anlegen

1. Aktualisiere B1-Home mit dem [bestehenden Docker-Verfahren](JARVIS-10.0.md#aktualisierung) und lade den Browser neu. Die lokale Webanwendung legt die Auftragstabellen in der vorhandenen Projektdatenbank an. Nach dem Update läuft noch kein neuer Auftrag.
2. Öffne **Arbeit → Kontrollzentrum → Daueraufträge**. Wähle ein Beispiel aus oder übernimm einen Entwurf aus dem lokalen Chat im Automatikmodus oder aus einem verifizierten Sprachdialog. Entwürfe verfallen nach zehn Minuten.
3. Wähle die Laufzeit, Priorität und Zustellung. **Plan prüfen** zeigt die Schritte, den Empfänger und gegebenenfalls den öffentlichen Suchbegriff, ohne die Recherche zu starten.
4. Über **Freigabe prüfen** siehst du die endgültigen Angaben. Bestätige mit dem lokalen Eigentümercode innerhalb von 90 Sekunden. Zum Pausieren genügt der Pausenknopf. Fortsetzen und Löschen brauchen eine neue Bestätigung.
5. Über **Verlauf** liest du die Prüfergebnisse nach erneuter Codeeingabe. **Lesen und quittieren** markiert die Hinweise als gelesen. Beim Ausblenden des Tabs oder nach zwei Minuten schließt die Detailansicht.

Für das Kontrollzentrum müssen die lokale Auftragsverwaltung und die Automatik aktiviert sein. Die vorhandenen Docker-Dienste genügen. B1 benötigt weder den P40 noch einen zusätzlichen Modellserver. Offline funktionieren etwa reine Bestandsprüfungen und die Kontrolle lokaler Sensorknoten. Für neue öffentliche Daten müssen der jeweilige Dienst und der Netzwerkzugang verfügbar sein.

## Beispiele und Grenzen

| Auftrag | Was JARVIS prüft |
|---|---|
| „Beobachte FreeCAD und informiere mich, sobald eine neue stabile Linux-Version erscheint.“ | Die erste belegte Version wird still als Ausgangswert gespeichert. JARVIS meldet erst eine höhere Version. Produkt, stabile Version und Linux-Bezug müssen im selben Satz stehen. |
| „Erinnere mich rechtzeitig vor meiner Abfahrt, falls ich einen Regenschirm brauche.“ | JARVIS gleicht die Termine von heute und morgen mit dem eingerichteten Ziel des [Hauptstandorts](STANDORT.md) ab. Er zieht die geschätzte Fahrtzeit ohne Live-Verkehr und den Puffer ab. Ab 50 Prozent Regenrisiko zur Abfahrtsstunde erscheint standardmäßig 15 Minuten vorher ein Hinweis. Dieser verfällt zur Abfahrt. |
| „Behalte meinen Filamentvorrat im Auge.“ | Ein eigener Verbrauchsartikel muss über Name oder Artikelcode eindeutig sein. Reservierungen verringern den freien Bestand. JARVIS meldet leeren Bestand, Unterschreitung des Minimums oder eine geschätzte Reichweite von höchstens sieben Tagen. Die Schätzung braucht Verbrauch an mindestens zwei Tagen innerhalb der letzten 30 Tage. |
| „Behalte meine Filamentvorräte im Auge und suche bei Bedarf günstige Angebote.“ | Nur bei Bedarf und nur für Stückartikel mit freigegebenem öffentlichem Katalogbegriff vergleicht JARVIS Angebote inklusive Versand. Fehlt der Webdienst, kann der lokale Engpass trotzdem gemeldet werden. Eine Bestellung wird nie ausgelöst. |
| „Prüfe regelmäßig, ob meine Geräte noch ordnungsgemäß funktionieren.“ | JARVIS beobachtet bis zu 64 bei der Freigabe bereite lokale Sensorknoten. Zwei aufeinanderfolgende Fehlprüfungen lösen eine Meldung aus. Nach der Erholung gibt es Entwarnung. Das ist eine Kontrolle der verfügbaren Telemetrie. |
| „Kümmere dich darum und melde dich nur, wenn du mich brauchst.“ | Ist genau ein eigener Entwurf im Projekt offen, wählt JARVIS dafür **Nur im Postfach anzeigen**. Bei mehreren Entwürfen bleibt die Auswahl dir überlassen. Die Freigabe bleibt erforderlich. |

Ein rechtzeitiger Hinweis hängt von aktuellen Wetter- und Fahrzeitdaten, einem eindeutigen Termin, der Systemlast und der Zustellung ab. Für zeitkritische oder sicherheitsrelevante Warnungen ist eine unabhängige Lösung nötig.

## Phasen 27.1 bis 27.10

| Phase | Funktionsumfang |
|---|---|
| 27.1 | Die beschriebenen deutschen Auftragsarten haben feste, lokal geprüfte Eingabefelder. Ein Modell kann keine weiteren Aktionen einfügen. Unklare Bedingungen führen zur Rückfrage oder zum Verweis auf die Beispiele. |
| 27.2 | Freigegebene Aufträge, Vergleichsstände, Fristen, Ergebnisse und ausstehende Wiederholungen bleiben in der lokalen Datenbank. Nach Neustart pausieren Aufträge standardmäßig. Nur Stufe 4 erlaubt die ausdrücklich gewählte Fortsetzung. |
| 27.3 | Änderungen an Terminen, Wetter, Fahrzeit und Bestandszeilen ziehen die nächste aktive Prüfung vor. Zeitprüfungen laufen ergänzend. Protokollierte Fehler behalten ihre Wartezeit. |
| 27.4 | Zwei unterschiedliche HTTPS-Hosts müssen dieselbe stabile Version belegen. Die Prüfung verwirft widersprüchliche Angaben, Vorabversionen und verdächtige Inhalte. Unterschiedliche Hosts können denselben Urheber haben. Bei den bisherigen Webbeobachtungen zählen die gefundenen Werte. Ein zusätzlicher Spiegel löst keine Änderung aus. Der erste Abruf nach Umstellung eines alten Vergleichswerts setzt diesen einmalig still neu. |
| 27.5 | Die Bedingungen bestimmen den nächsten Leseschritt. Beispiele sind die Angebotssuche bei knappem Vorrat und die erneute Berechnung nach einer Terminverschiebung. Ein während der Recherche geänderter Bestand entwertet den Preisvergleich. |
| 27.6 | Verbrauch, Reservierungen, Wetterstunden und Abfahrtszeiten ermöglichen frühe Hinweise. Datenlücken und widersprüchliche Termine erscheinen im Verlauf. |
| 27.7 | Je eine Warteschlange für lokale Prüfungen und für Recherchen berücksichtigt drei Prioritäten und die bisherige Wartezeit. Abfahrten bekommen Vorrang. Bei laufender Vordergrundarbeit können sich Prüfungen verzögern. |
| 27.8 | Die Zustellung gehört zum Projekt und gegebenenfalls zum Stimmprofil. Ein neutraler Hinweis kann außerhalb der Ruhezeiten auf neue Ergebnisse aufmerksam machen. Die Option **Nur im Postfach** unterdrückt ihn. |
| 27.9 | Bei vorübergehenden Fehlern folgen Wiederholungen nach einer und fünf Minuten. Nach drei Fehlern wechselt der Auftrag auf **Prüfen** und wartet auf eine neue Freigabe. Bereits laufende Prüfungen verwerfen Ergebnisse nach Widerruf, Ablauf oder Abbruch. |
| 27.10 | Das Kontrollzentrum zeigt Entwürfe, Status, Priorität, letzte und nächste Prüfung, Laufzeit, Fehler und offene Hinweise. Pro Auftrag bleiben bis zu 100 Verlaufseinträge erhalten, ungelesene bevorzugt. |

## Freigaben und Datenfluss

| Stufe | Wirkung |
|---|---|
| 0 | Kein Zugriff auf das gesperrte Werkzeug. |
| 1 | Übersicht und freigegebene Ergebnisse lesen. |
| 2 | Einen Leseplan im Kontrollzentrum prüfen. |
| 3 | Eine Prüfung mit Bestätigung und begrenzten Wiederholungen bei Fehlern. Kein automatischer Neustart. |
| 4 | Wiederkehrende Prüfungen für 1 bis 90 Tage, standardmäßig 30 Tage. Die automatische Fortsetzung nach einem Neustart ist separat wählbar. |

Erforderlich sind die Projektfreigaben für Aufträge, Gedächtnis, Regeln und Planung sowie für die gewählten Quellen. Bei Sprachentwürfen gelten zusätzlich Stimmprüfung, persönliche Auftrags- und Quellenrechte sowie die Profilstufe. Bei ausschließlich manuell erlaubter Websuche kann ein Sprachprofil keine automatische Versions- oder Preisrecherche delegieren. Eine Stimme darf einen Auftrag entwerfen und eigene Aufträge pausieren. Die eigentliche Freigabe bleibt beim Eigentümer. Unsichere Transkripte dürfen keine Entwürfe anlegen oder persönliche Ergebnisse abrufen.

- **Privatsphäre** · Persönliche Hinweise erscheinen beim verifizierten Abruf im eigenen Browser. „Welche Daueraufträge laufen?“, „Lies meine Auftragshinweise vor“ und „Stoppe meine Daueraufträge“ beziehen sich auf das eigene Stimmprofil. Ein freiwilliger Gesprächshinweis setzt zusätzlich persönliche Eigeninitiative auf Stufe 4 voraus und zählt gegen deren Zeit- und Tageslimits. Es gibt keine automatische Lautsprecherdurchsage. Im Projekt kann der Eigentümer nach Codeprüfung auch persönliche Aufträge einsehen.
- **Quellen** · Die isolierte Recherche erhält nur den geprüften öffentlichen Suchbegriff samt festen Ergänzungen. Die Abfahrtsprüfung liest bereits vorhandene Standortdaten. Kalenderinhalte, Artikelbestände, Sprachaufnahmen und Gesprächsverläufe gehen dabei nicht an die Suche. Der Verlauf enthält lokale Zusammenfassungen und bei belegten Versionen die Hostnamen. Inhalte aus Webseiten können keine Geräte, Buchungen, Installationen oder Berechtigungen verändern.
- **Grenzen** · Pro Projekt sind bis zu 32 gespeicherte Aufträge möglich. In einem gleitenden Zeitraum von 24 Stunden sind höchstens acht Rechercheläufe je Auftrag und 32 je Projekt möglich. Der vorhandene Recherchedienst kann pro Lauf mehrere Suchvarianten abfragen. Die beiden Prüfschleifen sehen alle 15 Sekunden nach fälliger Arbeit.
- **Widerruf** · Privatmodus, Notstopp und geänderte Rechte verhindern die weitere Ausführung. Änderungen an gebundenen Quellen können eine erneute Einrichtung erfordern. Das Entfernen eines Profils löscht seine Aufträge und deren Verlauf. Der Verbrauch des projektweiten Recherchekontingents bleibt bis zum Ablauf des Zeitfensters berücksichtigt.

## Modellvergleich und Tests

Die [Dialogmessungen](../testergebnisse/2026-12-26-modellvergleich-f218db6/auswertung.md) machen Granite 4.2 3B mit 414 ms Median und 27 von 33 Dialogtreffern zu einem Kandidaten für kurze Gespräche. Bei der Zielauswahl traf es nur 3 von 21 Fällen. Im [Audiotest](../testergebnisse/2026-12-26-medientest/cohere-vergleich.md) traf Cohere Transcribe 2 Nano bei Rauschen 53 von 72 Sätzen exakt, die 2B-Variante 55 und Whisper Small 37. Auch bei erkanntem Stoppwort fehlten gelegentlich Verneinungen. Diese synthetischen Messungen ersetzen keine Abnahme mit realen Stimmen und Mikrofonen. Die Modellzuordnung bleibt unverändert.

Mit `./b1 test` laufen die lokalen Tests einschließlich [Daueraufträgen](../tests/test_jarvis11.py). `./b1 browser-test` prüft unter anderem die Vorschau, Freigabe, Pause und den geschützten Verlauf im [Kontrollzentrum](../checks/delegation_browser.py). Alle neuen Szenarien verwenden synthetische Daten.
