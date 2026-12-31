# Räume und Wohnungsmodell

Unter **Räume** und **Geräte → Hausautomation → Interaktiven Grundriss öffnen**
führt der erste Aufruf bei einem passenden Sweet-Home-3D-Modell zur **2D**-Übersicht.
Ohne Import öffnet sich zunächst die **Skizze**. Mit den nötigen Projektfreigaben
stehen bei hinterlegten Räumen auch die vereinfachte Draufsicht und **3D** bereit.
Modelle und Skripte kommen vom lokalen Webdienst. Die Ansicht braucht keine
Cloud und keine eigene GPU.

## Bedienen

- Raumfläche oder Raumnamen antippen oder den Raum in der Liste auswählen.
  Die Kontur mit den vier Eckmarken übernimmt die aktuelle JARVIS-Farbe.
  **Raum öffnen** vergrößert die Auswahl, **Alle Räume** kehrt zur Übersicht
  zurück. Am großen Bildschirm wechseln auch die Pfeile neben dem Zähler den Raum.
- **Temperatur**, **Feuchte** oder **Anwesenheit** unter dem Plan wählen.
  Erneutes Antippen blendet den Wert im Plan aus. Bei wenig Platz haben der
  ausgewählte Raum und die Namen Vorrang. Die Liste bietet alle Räume mit
  vollständigem Namen an. Maße, Fläche und Messwerte stehen neben dem Plan,
  auf schmalen Bildschirmen direkt darunter.
- Über **Ebenen** Möbel, Geräte, Licht und Saugerfahrweg einzeln einblenden.
  In 2D folgen die Möbellinien den sichtbaren Modellflächen. In 3D bleibt
  das importierte Netz mit Höhen und überlappenden Bauteilen erhalten.
- In 3D durch Ziehen drehen und neigen. Umschalt und Ziehen verschiebt den Plan.
  In 2D genügt einfaches Ziehen. Mit Mausrad, zwei Fingern oder den Plus- und
  Minustasten zoomen. Pfeiltasten und die Taste 0 funktionieren bei ausgewählter
  Zeichenfläche. Auf kleinen Bildschirmen bündelt die Lupe **Ansicht anpassen**
  die Tasten für Drehen, Zoomen und Einpassen. Escape schließt ein geöffnetes
  Menü und gibt der zugehörigen Taste den Fokus zurück.
- **Vollbild** nutzt den ganzen Bildschirm für den Plan. Über **Vollbild beenden**
  oder Escape zur Raumansicht zurückkehren. Bei fehlender Unterstützung für
  Worker, OffscreenCanvas oder die Dekompression steht die Skizze bereit.
- Im lokalen Chat „Öffne den Grundriss“ oder „Zeig mir das Wohnzimmer“ eingeben.
  Für Sprachbefehle im angemeldeten Browser gilt die persönliche Freigabe für
  Werkstatt und Raumstatus mit den zugehörigen Projektfreigaben ab Stufe 3.
  Ein eindeutiger eingerichteter Raumname wird lokal erkannt. Keine Navigation
  im Privatmodus oder über eine gemeinsam genutzte Sprachsitzung.

## Ansicht und Updates

JARVIS merkt sich die über **2D**, **3D** oder **Skizze** gewählte Ansicht
pro Projekt im jeweiligen Browser. Die Einstellung gilt für dieselbe Webadresse
einschließlich Protokoll und Port. Im lokalen Browserspeicher stehen dafür ein
Zufallswert und die Ansicht unter einer daraus und aus dem Projektnamen abgeleiteten
Kennung. Die Einstellung enthält keine Raumnamen, Messwerte, Zugangsdaten oder
Freigaben. Wer denselben Browser verwendet, teilt diese Ansichtswahl.
Bei gesperrtem oder geleertem Browserspeicher ist die Ansicht weiterhin bedienbar.
Das Platzieren, das Öffnen per Sprachbefehl und die automatische Ausweichansicht
überschreiben die Wahl nicht.

Die Darstellung nutzt die vorhandenen Projekt- und Modelldaten ohne Schemawechsel.
Ein gültiger Import, bestehende Geräteverknüpfungen, manuelle Positionen und
Lichtszenen bleiben erhalten. Zur Umstellung ist kein erneuter Import nötig.
Vor einem späteren Betriebsupdate offene Entwürfe abschließen und die
[Updatesicherung mit geprüftem Rückweg](UPDATESICHERUNG.md) verwenden.
Die Browserpräferenz bleibt auf dem Endgerät. Beim Nachtest Raumzahl, Maße,
Modell und Verknüpfungen mit dem gesicherten Stand vergleichen und aktuelle
Sperren beachten. Die Prüfung der Ansicht erfordert keinen Schaltbefehl.

## Geräte und Messwerte

Geräte zuerst im Geräteverzeichnis oder in der Hausautomation einem Raum zuordnen.
Unter **Gerät im Raum platzieren** die Position in der Draufsicht anklicken
oder die Maße eingeben. X und Y sind Abstände des Gerätemittelpunkts zur linken
und oberen Innenwand in cm. Die Unterkante wird ab dem Boden gemessen.
Der Winkel dreht im Uhrzeigersinn. Der Entwurf wird vor der Bestätigung gezeigt.
Bei geringer Höhe im Handyquerformat führt **Entwurf ansehen** zur markierten
Position. **Zur Eingabe** bringt dich zum zuletzt bearbeiteten Feld zurück.
Beide Tasten lassen den Entwurf unverändert.
Speichern und Entfernen erfordern Stufe 2 und den lokalen Code. Das ändert
ausschließlich die Modellposition. ESP-Sensoren verwenden ihre hinterlegten
Koordinaten. Ohne Verknüpfung gilt das schematische Gerätemodell.

## Ein Objekt aus dem Plan als Gerätemodell verwenden

1. **Projekte → Geräte → Geräteverzeichnis** öffnen. Am gewünschten Gerät **3D** wählen.
2. Unter **3D-Modell aus dem Grundriss** eine Vorschau auswählen. Oben stehen
   Vorschläge nach Modellkennung, Name oder Geräteklasse, darunter die übrigen
   Objekte nach Raum. Prüfe bei ähnlichen Geräten Raum, Bezeichnung und Maße.
   Bei älteren Importen ohne Objektdefinition verwendet JARVIS den eindeutigen
   Namen am Grundrissmittelpunkt oder eine fortlaufende Objektnummer.
3. **Verknüpfen** wählen und die Vorschau mit dem lokalen Code bestätigen.
   Dafür sind Stufe 2 für den Wohnungsplan, das Verzeichnis und das betreffende
   Gerät erforderlich. Ein schon belegtes Objekt und ein anderer zugewiesener
   Raum verhindern die Zuordnung. Ohne bisherigen Raum gilt der Modellraum
   ausschließlich für die Anzeige.
4. Unter **Räume** auf das Modell oder den Namen klicken. Über das Gerätefenster
   lassen sich je nach Einrichtung die Lichtsteuerung, der Sauger oder die
   Mediathek öffnen. Für die Bedienung gelten die bisherigen Freigaben.
   Die Verknüpfung schaltet keine Hardware und ändert keine Automationsregeln.
5. Über **Modell wechseln** oder **Lösen** die Verknüpfung ändern. Beim Lösen
   gilt wieder die bisherige manuelle Position. Die importierte Einrichtung
   bleibt erhalten. Bei einem neuen Import oder einer abweichenden Raumzuordnung
   ist eine neue Auswahl nötig.

Das Gerät erscheint einmal auf der Ebene **Geräte**, mit den Abmessungen, der
Drehung, Spiegelung und Einbauhöhe des konkreten Objekts. Der Plan und die
Detailansicht verwenden dasselbe Dreiecksnetz. Die Vorschau lässt sich drehen,
vergrößern und schneiden. Ein zusammenhängendes importiertes Netz hat keine
separaten Bauteile für die Explosionsansicht. **Standardmodell** zeigt bei
Bedarf die schematische Baugruppe zur Vorschau. Die Auswahl bleibt lokal im
jeweiligen Projekt. Messwerte erscheinen nur bei verfügbaren Datenquellen.

## Live-Anzeige

JARVIS liest die freigegebenen Zustände bei sichtbarem Plan etwa alle fünf Sekunden.
Beim Verlassen der Ansicht stoppt das Abrufen. Das Modell speichert keine Bewegungs-
oder Sensordaten. Die bisherigen Gerätesteuerungen behalten ihre Freigaben.

- **Licht** liest gekoppelte WLED-Controller. Helligkeit und nach Segmentlänge
  gewichtete Grundfarbe ergeben eine angenäherte Lichtwirkung. Effekte werden
  statisch dargestellt. Ohne Position gilt das Licht für den Raum. Bei
  unbekannter Farbe erscheint nur die verfügbare Helligkeit. Beim kleinsten
  positiven WLED-Wert zeigt der Plan **0,4 %**. Meldet eine eingeschaltete
  Leuchte den Wert null, steht dort **An · 0 %**. **Aus** bezeichnet eine
  ausgeschaltete Leuchte, **Unbekannt** eine fehlende Rückmeldung. Die gemeldete
  Lichtfarbe bleibt beim Wechsel des Konsolenmodus erhalten. Unter **Licht
  bedienen** stehen die Zielwerte und die bisherigen Bedienelemente. Das
  Ausblenden der Ebene schaltet keine Leuchte. Die Spalte **Verbindung** im
  Geräteverzeichnis bezieht sich auf die Geräteerkennung. Die Helligkeit kann
  bereits vorliegen, während der Verbindungsstatus dort noch unbekannt ist.
- **Temperatur** und **Feuchte** zeigen ab Stufe 3 den Mittelwert frischer,
  freigegebener Sensoren je Raum. **Anwesenheit** nutzt die bestehende
  Raumbelegung. Fehlende Werte gelten als unbekannt.
- **Sauger** benötigt eine aktuelle Valetudo-Karte und verknüpfte Raumsegmente.
  Bei unklarer Orientierung die Drehung wählen. Die Projektion auf die
  Raummaße ist eine Schätzung. Abweichende Karten, unklare Punkte und
  größere Sprünge unterbrechen die Spur. Nur der gemeldete Fahrweg wird gezeichnet.

## Einmaliger Import durch den Betreiber

Das Modell ergänzt den bestehenden Grundriss im ausgewählten Projekt.
Raumnamen und gerundete Eckkoordinaten müssen übereinstimmen. Raumzuordnungen,
Steuerung, Automationen und Rechte bleiben erhalten. Die SH3D-Datei
außerhalb des Git-Verzeichnisses aufbewahren. Am Rechner mit der Originaldatei
über eine autorisierte Verbindung zu B1 zunächst die Vorschau ausführen.

```sh
ssh "$B1_HOST" 'docker exec -i b1-home-web-1 python -B -m app.apartment_import --project Allgemein' < "$PLAN"
```

`B1_HOST` bezeichnet den SSH-Zielrechner samt Benutzer und `PLAN` den Dateipfad.
Vor dem Speichern die ausgegebenen Anzahlen und den SHA-256-Wert mit
`sha256sum "$PLAN"` prüfen. Im zweiten Lauf den geprüften Wert angeben.

```sh
ssh "$B1_HOST" 'docker exec -i b1-home-web-1 python -B -m app.apartment_import --project Allgemein --apply SHA256' < "$PLAN"
```

Ein anderes vorhandenes Modell wird nur mit zusätzlichem `--replace MODELLKENNUNG`
ersetzt. Das Programm prüft im Schreibvorgang die Grundrissversion und die
Projektfreigaben für Räume, Geräte und Hausautomation. Die Speicherung erfolgt
als Projektinhalt in der verschlüsselten Datenbank. Die Originaldatei wird nicht
auf B1 abgelegt. Nach dem Import **Aktualisieren** wählen. Änderungen am Grundriss
blenden ein nicht mehr passendes Modell aus, bis es erneut geprüft wurde.

Unterstützt werden eine Etage, rechteckige Räume, gerade achsenparallele Wände,
Öffnungen und einzelne Möbel mit eingebetteten OBJ-Netzen. Gruppierte Möbel
vorher in einer Kopie auflösen. Materialfarben kommen aus den lokalen
Kd-Koeffizienten oder der Objektfarbe. Bildtexturen, externe Referenzen und
interaktive Möbelmechanik werden nicht importiert. Die Wände sind zur besseren
Sicht auf die Einrichtung aufgeschnitten. Die Vorschau ist kein Aufmaß.
