# Zentrales Inventar auf B1

Das Inventar läuft im bestehenden lokalen Docker-Dienst. Artikel, Mengen, Lagerorte, Projektfreigaben und Buchungsjournal liegen in der verschlüsselten Datenbank des Arbeitsbereichs. Der Betrieb benötigt weder Websuche noch einen externen Dienst. Das Inventar ist Teil der regulären Datensicherung. Nach einer Wiederherstellung bleiben Artikel, Buchungsjournal und Verknüpfungen erhalten. Projektübergreifende Freigaben müssen im Eigentümerprojekt neu erteilt werden. Reservierungen, manuelle Einkaufswünsche und Freigaben für öffentliche Suchbegriffe nach einer Wiederherstellung neu prüfen und einrichten. Bis dahin melden betroffene Verknüpfungen, dass der Bestand nicht verfügbar ist. Stimmprofile bleiben im separaten Tresor.

## In Betrieb nehmen

Eine bestehende Installation nach der [Anleitung für JARVIS 9.5](JARVIS-9.5.md) sichern, aktualisieren, neu bauen und mit der bisherigen Startvariante starten. Gedächtnis und lokaler Arbeitsbereich müssen aktiv sein. Die Tabellen entstehen beim Start. Es gibt keine automatische Übernahme alter Projektmengen und keine automatische Erweiterung der Sprachrechte.

1. Unter **Projekte → Inventar → Artikel anlegen** die Art, einen eigenen eindeutigen Artikelcode, Bezeichnung und Bestand eintragen. Der Code ist Pflicht. Er beginnt mit A–Z oder einer Ziffer und darf danach auch Punkt, Unterstrich, Bindestrich und Schrägstrich enthalten. Maximal 48 Zeichen, zum Beispiel `LAB-33`. Bei Anfangsbestand größer null auch den Lagerort angeben. Die Vorschau mit dem lokalen Anmeldecode bestätigen.
2. Für Schrauben eignet sich beispielsweise der Code `M3X12`, die Einheit Stück und der Ort „Regal A“. Für eine Bohrmaschine **Einzelgegenstand** mit individueller Nummer wählen. Zwei baugleiche Geräte brauchen verschiedene Codes. Ein Einzelgegenstand hat höchstens ein Stück an genau einem Ort oder ist ausgebucht.
3. Über die Suche Bezeichnung, Ort oder Code eingeben. Ein USB- oder Bluetooth-Scanner, der wie eine Tastatur arbeitet, kann den Code einlesen. Eingabe wählt einen eindeutigen exakten Treffer. Scannen löst keine Buchung aus.
4. Zum Auffüllen **Zugang**, zum Verbrauch **Entnahme** wählen. Eine **Umlagerung** verschiebt eine Menge in einem Schritt. **Inventur am Lagerort** ersetzt nur die Menge am gewählten Ort durch den Zählwert. Eine Fehleingabe mit einer dokumentierten Gegenbuchung oder Inventur korrigieren.
5. Unter **Fehlmengen** stehen Artikel mit offenem Einkaufsbedarf. Der Bereich **Einkaufsliste** fasst Mindestbestand, Projektbedarf und manuelle Wünsche zusammen. Die persönliche Übersicht bezieht Fehlmengen in ihre Hinweise ein. Es wird nichts bestellt.

Mengen sind ganze Einheiten. Für Teilmengen am besten Gramm, Milliliter oder Millimeter wählen. Einheit und Artikelart bleiben nach dem Anlegen fest. Pro Artikel sind bis zu einer Million Einheiten an 64 Lagerorten möglich. Das Journal zeigt Vorgang, Zeitpunkt, Erfassungsweg und Ergebnis. Ältere Buchungen sind seitenweise abrufbar. Nur leere Artikel lassen sich archivieren. Das Archiv bewahrt die Historie, die Archivierung entzieht Projektfreigaben.

## Stücklisten und Korrekturen

Unter **Eigenschaften und Dokumente** bis zu sechs eigene, gleichartige Ersatzartikel eingeben. Die Ansicht **Stückliste** zeigt ungedeckten Bedarf, andere Reservierungen und mögliche Ersatzmengen. Über **Reservierungen prüfen** alle angezeigten Zielmengen prüfen und gemeinsam bestätigen. Ersatzartikel bleiben Vorschläge. Der Preisvergleich berücksichtigt den jeweils gewählten Artikel.

Bei mehreren Treffern „die ersten“ oder „Nummer zwei“ sagen. „Nein, die anderen“ wechselt bei zwei eindeutigen Kandidaten zum anderen Artikel. „Nimm doch nur zwei“ ersetzt einen offenen Einzelvorschlag. Die bisherige Bestätigung verfällt. Eine veränderte Stückliste oder eine zwischenzeitliche Buchung erfordert eine neue Vorschau.

## Ein Bestand für mehrere Projekte

Ein Artikel gehört zuerst dem Projekt, in dem er angelegt wurde. Für gemeinsam genutztes Material ein zentrales Projekt wie „Lager“ verwenden. Unter **Projektfreigaben** den exakten Namen des Zielprojekts eintragen und **Lesen** oder **Lesen und buchen** wählen. Beide Projekte sehen danach dieselben Mengen und Orte. Die Anzeige richtet sich nach der wirksamen Inventarstufe beider Projekte. Auf Stufe 1 ist auch mit gespeicherter Buchungsfreigabe nur Lesen möglich. Stammdaten, Journal und Freigaben bleiben beim Eigentümerprojekt. Bei Entzug des Zugriffs werden offene Buchungen abgelehnt. Lehnt die Prüfung eine veraltete Freigabe oder einen überholten Artikelstand ab, verwirft die Oberfläche die bisherige Auswahl und lädt die erlaubten Daten neu. Bei einem Eingabefehler lässt sich die Menge im Entwurf korrigieren.

Im Zielprojekt unter **Inventar → Projektzwilling verbinden** den Werkstatteintrag wählen. Es gibt zwei Wege.

- **Als Artikel übernehmen** legt einen neuen Artikel mit dem bisherigen Projektbestand an und verknüpft ihn. Vorher prüfen, ob diese Charge bereits erfasst ist.
- **Mit Auswahl verbinden** verwendet den ausgewählten Artikel. JARVIS addiert den früheren Projektbestand nicht. Pro Projekt darf jeder Artikel mit einem Merkmal in Stück verbunden sein.

Der Bedarf bleibt projektbezogen. Werkstatt, Planer, Prüfblatt, Arbeitsplatz und persönliche Übersicht rechnen mit dem verfügbaren Bestand. Beispiel mit acht Schrauben und zwölf benötigten Stück ergibt eine Fehlmenge von vier. Eine Entnahme von drei erhöht die Fehlmenge auf sieben. Ein geplanter Bedarf sperrt kein Material. Für die Bedarfsprüfung berücksichtigt JARVIS auch die verknüpften Projekte. Bei acht Schrauben und zweimal sechs Stück Bedarf fehlen insgesamt vier. Diese gemeinsame Lücke nur einmal beschaffen. Verbindlich zugeteilte Mengen unter **Reservierung und Einkauf** festhalten. Jede tatsächliche Entnahme reduziert den physischen Bestand für beide Projekte.

Bei fehlender Freigabe bleibt ein verknüpfter Bestand als nicht verfügbar gekennzeichnet. Die alten Modellversionen bleiben erhalten. Nur das bewusste Lösen der Verknüpfung aktiviert den früheren Projektwert wieder. Diesen Wert vor der weiteren Verwendung prüfen. Das vollständige Löschen eines Projekts mit eigenen Artikeln entfernt auch dessen Inventar und Journal. Die Vorschau verlangt dafür den lokalen Code. Eine Werkstattlöschung allein entfernt die Verknüpfungen und lässt das zentrale Inventar bestehen.

## Stimmprofil und Autonomie

Unter **Projekte → Autonomie** die Grenzen für Projekt und Werkzeuge prüfen. Unter **Stimmen → Bearbeiten** die persönlichen Rechte separat setzen. Die niedrigste zutreffende Grenze gilt. Das Stimmprofil muss für das aktive Projekt eingerichtet sein.

| Mindeststufe | Funktion | Voraussetzungen |
| --- | --- | --- |
| 0 | Gesperrt | Auch bei Notstopp, privatem oder externem Betrieb |
| 1 | Lokale Anzeige und getippte Abfragen | Inventar und Gedächtnis freigegeben |
| 2 | Änderungen im Arbeitsbereich | Vorschau und lokaler Code, bei Verknüpfungen zusätzlich Werkstatt |
| 3 | Gesprochene Auskünfte | Inventar, Gedächtnis und Sprachbefehle ab 3 und persönliches Recht „Inventar und Lagerorte lesen“ |
| 4 | Gesprochene Zu- und Abgänge, Umlagerungen, Reservierungen und Einkaufswünsche | Administratorprofil, beide Inventarrechte, Inventar, Gedächtnis und Sprachbefehle auf 4, erneute Stimmprüfung |

Für geteilte Bestände gelten zusätzlich die Inventar- und Gedächtnisgrenzen des Eigentümerprojekts. Raumterminals benötigen einen aktiv übergebenen Arbeitsplatz und passende Freigaben für Arbeitsplatz und Terminals. Mikrofone erteilen keine persönlichen Rechte. Anmeldung, Kopplung, Echo- und Wiedergabeschutz bleiben aktiv.

## Sprachbeispiele

| Frage oder Auftrag | Ergebnis |
| --- | --- |
| „Wie viele M3-Schrauben habe ich noch?“ | Gesamtmenge, Lagerorte und gegebenenfalls Fehlmenge |
| „Wo lagert die Bohrmaschine?“ | Der gebuchte Ort. Eine persönliche Ablagenotiz oder Kamerasichtung ist eine andere Quelle. |
| „Was lagert in Regal A?“ | Artikel mit ihrer Menge an diesem Ort |
| „Was fehlt im Inventar?“ | Fehlmengen bis zum Mindestbestand |
| „Und wo liegen die?“ | Nach einer eindeutigen Artikelabfrage die aktuellen Lagerorte |
| „Was steht im Datenblatt dazu?“ | Freigegebener lokaler Auszug mit zusätzlichem Recht für Projektwissen |
| „Reserviere zwei M3X12“ | Vorschau für die neue Gesamtreservierung von zwei Stück |
| „Setze drei M3X12 auf die Einkaufsliste“ | Vorschau für den eigenen Einkaufswunsch |
| „Einkaufsliste“ und „Was würde das kosten?“ | Vorschau der öffentlichen Begriffe für eine einmalige Preisabfrage |
| „Was muss gewartet werden?“ | Fällige Wartung und Verbrauchshinweise |
| „Buche vier M3-Schrauben aus Regal A aus.“ | Vorschau einer Entnahme |
| „Buche zehn M3-Schrauben in Regal A ein.“ | Vorschau eines Zugangs |
| „Lagere zwei M3-Schrauben von Regal A nach Box 2 um.“ | Vorschau einer Umlagerung |

Die Sprachsteuerung erkennt feste Formulierungen. Bei mehreren Treffern den exakten Code nennen, bei mehreren Orten den Lagerort angeben. Für neue Orte und neue Artikel empfiehlt sich die Oberfläche. Getippte Anfragen können keine Bestandsänderung auslösen.

**Zum Buchen** einen vollständigen Sprachbefehl geben und die Ansage bis zum Ende prüfen. JARVIS nennt Artikel, Code, Bewegung, Lagerort, Gesamtmenge vorher und nachher sowie drei zufällige Wörter. Innerhalb von 60 Sekunden am selben Eingang erneut die Sprechtaste oder das Aktivierungswort benutzen. „Ich bestätige die Buchung“ gefolgt von genau den drei genannten Wörtern sagen. Die Wörter gelten für einen einzigen Vorschlag. Ein einfaches „Ja“ genügt nicht. Bei einem Fehler „Buchung abbrechen“ sagen oder die Frist verstreichen lassen.

Die zweite Aufnahme muss dieselbe Person vollständig identifizieren. Eine Kurzantwort, ein fremdes Stimmprofil, ein anderer Eingang, eine geänderte Berechtigung oder Artikelrevision sperrt die Ausführung. Änderungen und Journal werden gemeinsam in einer Datenbanktransaktion gespeichert. Nach einem Verbindungsabbruch zuerst den Bestand und das Journal prüfen. Wenn die Startseite „Bestätigung unklar“ meldet, **Bestand neu lesen** wählen. Dabei wird nichts erneut gebucht. Artikel, Menge und Journal im Eigentümerprojekt abgleichen, bevor du eine neue Buchung prüfst. Bei parallelen Buchungen die Ansicht aktualisieren.

Inventurkorrekturen, Artikelpflege, Archiv und Projektfreigaben bleiben in der Oberfläche. Die Inventarbefehle werden lokal ausgewertet. Das Sprachmodell kann keine Freigabe erzeugen. Das Inventarjournal speichert weder Tonaufnahmen noch Stimmmerkmale noch die Bestätigungswörter.
