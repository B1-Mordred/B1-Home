# JARVIS 9.0 auf B1

## Bestehendes System aktualisieren

Vor dem Wechsel die [Updatesicherung mit Rückweg](UPDATESICHERUNG.md) verwenden. Sie berücksichtigt auch den separaten Stimmtresor. Das neue Datenbankschema wird beim Start angelegt. Bestehende Modelle, Profile, Autonomiestufen und Geräteeinstellungen bleiben erhalten.

Für die Inventarfunktionen **Web und Studio gemeinsam** auf dem neuen Stand bauen. Das geht mit `./b1 world-install`. Wer auch die Sprachdienste aktualisiert, verwendet zusätzlich `./b1 speakers-install`. Die Images enthalten den Decoder für Barcodes. Auf einem Rechner ohne Netzzugang die passenden Images und vorhandenen Modelle vorab bereitstellen. Im laufenden Betrieb braucht die Inventarverwaltung nur B1.

Zum Start die bisherige [Gerätevariante](JARVIS-8.0.md) beibehalten. Der lokale Grundbetrieb verwendet `./b1 offline`, mit eingerichteten Raumterminals `./b1 offline-terminals`. Die optionalen Varianten `./b1 web` und `./b1 web-terminals` lassen öffentliche Recherche zu. Ein Wechsel der Betriebsart ist für das Update nicht erforderlich.

## Von der Frage zur Buchung

1. Im Projekt „Montierung“ den Werkstattbedarf von zehn Schrauben mit dem [zentralen Artikel](INVENTAR.md) verbinden. Das Lager hat acht Stück. Ein anderes Projekt hat zwei Stück reserviert.
2. „Habe ich alles für den Bau meiner Montierung?“ ergibt einen Fehlbedarf von vier Schrauben. Dieser steht bereits auf der dynamischen Einkaufsliste. Bei fehlender Verbindung weist JARVIS auf die unprüfbare Position hin.
3. „Was würde das kosten?“ startet die einmalige Recherche nach hinterlegten öffentlichen Produktbegriffen. Die Mengenrechnung erfolgt lokal. Das System bestellt nichts.
4. „Haben wir noch M3-Schrauben?“ und „Und wo liegen die?“ prüfen den aktuellen Bestand. „Ich habe vier davon verbraucht“ erstellt für berechtigte Nutzer die Buchungsvorschau. Dieselbe Person bestätigt am selben Eingang nach erneuter Aktivierung mit der angesagten Phrase. Ohne diese Bestätigung bleibt die Menge unverändert.

## Funktionen und Grenzen

| Phase | Bedienung und Verhalten |
| --- | --- |
| 23.1 | Eindeutige Kalender-, Aufgaben-, Datei- und Inventarfragen gehen direkt an lokale Funktionen. Bei entsprechender Freigabe kann das lokale Modell eine vorgeprüfte Lesefunktion auswählen. Die Argumente stammen aus der Anfrage. |
| 23.2 | Unter **Stimmen** gelten Rechte pro Person. Der wirksame Zugriff hängt zusätzlich von der Projektgrenze und den beteiligten Werkzeugen ab. Die Profilansicht zeigt auch durch Stufen gesperrte Funktionen. |
| 23.3 | Rückfragen wie „Und morgen?“, „Welche denn?“, „Welche Eigenschaften hat das?“ oder „Was steht im Datenblatt dazu?“ verwenden kurzlebige Verweise. Ein erneuter Abruf prüft Quelle und Rechte. Aktionen lassen sich mit „nochmal“ nicht wiederholen. |
| 23.4 | Sprachverweise sind an Projekt, Person, Kanal und Freigabe gebunden. Die Frist beträgt bis zu zwei Minuten. Das kürzere Zuhörfenster bleibt davon unabhängig. Texteingaben nutzen die lokale Sitzung. Beim Wechsel der Person oder des Eingangs kann niemand die Bestätigung eines anderen übernehmen. |
| 23.5 | **Eigenschaften und Dokumente** verwaltet alternative Namen, Eigenschaften, Seriennummern für Einzelgeräte, Wartungsdatum, Suchbegriff und lokale Dokumentverweise. Für gesprochene Auszüge muss genau ein gültiges Dokument zugeordnet sein. Nach einer Änderung der Quelle neu verknüpfen. Artikelbilder und private Angaben bleiben beim Eigentümer. |
| 23.6 | Pro Projekt zählt der größere Wert aus Bedarf und Reservierung. JARVIS summiert diese Werte und vergleicht sie einmal mit dem Bestand. Bei der Prüfung eines einzelnen Projekts werden die übrigen Verpflichtungen berücksichtigt. Eine eigene Reservierung hat Vorrang. Unverbindliche Bedarfe können konkurrieren. Die gemeinsame Lücke deshalb niemals über die Projektansichten aufsummieren. |
| 23.7 | Pro Artikel bestimmt die größte Menge aus Mindestbestandslücke, gemeinsamer Bedarfslücke und eigenem Einkaufswunsch den Einkauf. Zugänge reduzieren den manuellen Wunsch des buchenden Projekts. Reservierungen und Einkaufswünsche sind Zielmengen. Null im Arbeitsbereich löscht sie. |
| 23.8 | **Artikelcode einlesen** verarbeitet ein einzelnes Bild aus Datei oder freigegebener Browserkamera lokal im isolierten Studio. Unterstützt sind QR mit Artikelcode oder `B1:M3X12`, Code 128, Code 39, EAN-8, EAN-13 und UPC-A. EAN und UPC erscheinen als gruppierter Schlüssel mit Präfix `EAN.`. Ein Scan wählt einen Treffer aus oder füllt den Code vor. Fotos separat unter **Artikelbild** prüfen und bestätigen. |
| 23.9 | Verbrauch basiert auf gebuchten Entnahmen der letzten 30 Tage mit mindestens zwei verschiedenen Verbrauchstagen. Die Reichweite ist eine Schätzung für den unreservierten Vorrat. Bei höchstens 14 Tagen Restzeit oder anstehender Wartung erscheint ein Hinweis im Inventar und in der persönlichen Übersicht. |
| 23.10 | **Stimmen → Dialogqualität** zeigt zehn lokale Selbsttests, Antwortzeiten und die letzten bis zu 120 Werkzeugergebnisse pro Projekt als Zähler. Die Messwerte enthalten keine Texte, Namen oder Audiodaten. Die Inventaransicht prüft den letzten Journaleintrag und die Reservierungsmenge. |

## Freigaben

| Stufe | Wirkung im Inventar |
| --- | --- |
| 0 | Kein Zugriff. Notstopp und Privatmodus sperren das Inventar. |
| 1 | Lokale Anzeige und getippte Leseanfragen. |
| 2 | Änderungen im Arbeitsbereich nach Vorschau und lokalem Code. Die Bildverarbeitung benötigt zusätzlich Bildfreigabe ab 2. Die Browserkamera muss bereits explizit freigegeben sein. |
| 3 | Verifizierte Sprachabfragen mit Inventarrecht. Gesprächskontext, Projektwerkstatt, Dateien und Websuche benötigen die jeweiligen zusätzlichen Rechte. |
| 4 | Buchungen per Sprache nur für Administratorprofile mit beiden Inventarrechten und voller zweiter Stimmprüfung innerhalb von 60 Sekunden. Eine Kurzantwort oder ein schlichtes „Ja“ genügt nicht. |

Die niedrigste einschlägige Stufe gilt. Für Raumterminals ist eine aktive Arbeitsplatzfreigabe erforderlich. Geteilte Artikel benötigen zum Reservieren oder Buchen **Lesen und buchen**. Ein Entzug oder eine Herabstufung auf Lesen löscht die Reservierungen und manuellen Einkaufswünsche dieses Zielprojekts. Nach einem Restore müssen diese und die Projektfreigaben neu eingerichtet werden.

## Optionale Preisabfrage

Beim Artikel einen allgemeinen Produktbegriff ohne interne Angaben eintragen. Im Zielprojekt ist zusätzlich die ausdrückliche Freigabe dieses Begriffs unter **Projektfreigaben** nötig. Eine Änderung des Suchbegriffs hebt die Freigabe auf.

Für eine Gesamtschätzung prüft JARVIS den Titel und den Auszug auf fehlende Lieferbarkeit, Nettopreise und veraltete Angaben. Nur eindeutig bedingungsloser Gratisversand zählt als null Euro.

Die [Preisrecherche](FREIGABEN.md) verwendet für bis zu drei Stückartikel die öffentlichen Produktbegriffe mit dem Zusatz „Preis Versand“. Eine getippte Anfrage braucht Inventar und Recherche ab 2. Bei Sprachfragen gelten die persönlichen Leserechte ab 3 und der aktive Gesprächskontext. B1 übermittelt nur diese Suchtexte an den vorhandenen Recherchedienst. Mengen, Lagerorte und Seriennummern werden nicht automatisch ergänzt. B1 rechnet Mengen und gegebenenfalls ganze Packungen lokal. Die Schätzung setzt getrennte Bestellungen mit jeweils eigenem Versand voraus. Bei unklarer Zuordnung, fehlendem Versand oder mehrdeutigen Preisen gibt es keinen Gesamtbetrag. Quellen und Angaben vor einem Kauf prüfen.

## Prüfen

`./b1 test` deckt die lokalen Abläufe einschließlich zweier Stimmprofile, konkurrierender Projekte, entzogener Rechte und synthetischer Preisquellen ab. `./b1 browser-test` prüft die Oberfläche einschließlich QR-Auswahl in Chromium. Für die Abnahme auf B1 mit einem Testartikel die echte Kamera, die Stimmprüfung und die Sprachausgabe bei einer Rückfrage prüfen. Im Offlinebetrieb muss die Preisabfrage lokal enden und die Inventarfunktion weiterlaufen.

Die Verbrauchsprognose erfordert Buchungen an mindestens zwei verschiedenen
Berliner Kalendertagen im zurückliegenden 30-Tage-Fenster.
