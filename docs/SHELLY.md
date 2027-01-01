# Shelly im lokalen WLAN

Unter **Projekte → Geräte** lassen sich kompatible Shelly-Geräte der Generationen 2, 3 und 4 ohne Herstellerkonto bedienen. Für den **Plug M Gen3** stehen ein eigenes schematisches 3D-Modell und eine Anzeige für die Steckdose bereit. Die Darstellung lässt sich durch ein Objekt des [Wohnungsplans](RAUMPLAN.md) ersetzen.

## Erste Steckdose einrichten

Bei einem noch unbenannten Fund kannst du als Administrator auch **Verwaltung → Shelly → Im Geräteverzeichnis einrichten** wählen. Prüfe den passenden Eintrag. Der Sprung in die Liste startet keine Kopplung. Eine angefangene Zuordnung bleibt offen.

1. Die Geräteerkennung, die lokalen Adapter und die Hausautomation auf B1 aktiviert lassen. Den Shelly über seine lokale Weboberfläche ins WLAN aufnehmen. B1 muss die mDNS-Meldung des Shelly und seine lokale HTTP-Schnittstelle erreichen können. Die Cloud und ein Matter-Hub werden für diesen Weg nicht gebraucht.
2. Mit dem B1-Anmeldecode anmelden und **Verwaltung → Gerät einrichten** wählen. Alternativ **[Adminzugang](VERWALTUNG.md#adminzugang)** mit dem persönlichen Code entsperren. Im **Geräteverzeichnis** am Shelly **Einrichten** wählen. Name und Raum eintragen und die Zuordnung bestätigen. Bei mehreren Geräten eindeutige Namen wie „Leselampe“ und „Drucker“ wählen. Name und Raum allein erteilen keine Rechte.
3. Bei einem neuen Fund öffnet sich **Shelly · Strom & Energie** direkt. Bei einem bekannten Gerät den Eintrag **Shelly** wählen. Bei aktiviertem Geräteschutz das Shelly-Passwort eintragen. Das Feld sonst leer lassen. Mit **Kanäle einrichten** die Vorschau öffnen. Bestätige mit dem B1-Anmeldecode. Im persönlich entsperrten Adminprofil kannst du auch die eigene Admin-PIN verwenden. Das Passwort des Shelly bleibt davon unabhängig. JARVIS prüft die Identität und die vorhandenen Kanäle ohne Schaltbefehl.
4. Als Admin **Status lesen** wählen. Alle unterstützten Kanäle stehen direkt bereit. Eine Schaltung erfordert eine eigene Bestätigung. Für den bisherigen Zugang ohne Admin auf Projektstufe 4 **Lokale Geräteeinrichtung** freigeben, über **Benennen** zuordnen und die Kanäle wie oben einrichten. Unter **Bedienung und Automatik** dann den gewünschten Kanal für diesen Browser einzeln erlauben. Dafür gilt die Mindeststufe 3. Jede Stimme und die Automatik benötigen eine eigene Freigabe. Ein mehrkanaliges Gerät hat getrennte Berechtigungen ab Kanal 1.
5. Mit **Status lesen** prüfen, welcher Kanal geschaltet ist. Prüfe bei **Einschalten** und **Ausschalten** jeweils die Vorschau. Bestätige wie bei der Kanaleinrichtung mit dem B1-Anmeldecode oder im persönlich entsperrten Adminprofil mit der eigenen PIN. Bei fehlender Bestätigung des Geräts kann der Zustand bereits geändert sein. Vor einem weiteren Versuch den Status lesen.

## Passwort verwalten

**Passwort auf B1 speichern** ist standardmäßig aus. Ohne Häkchen endet die Freigabe des Passworts spätestens beim nächsten Neustart des Webdienstes. Bei einer erneuten Eingabe ohne Häkchen wird ein zuvor gespeichertes Passwort nach erfolgreicher Prüfung entfernt. Bei einem falschen Passwort bleibt die bisherige Speicherung erhalten.

Mit Häkchen bleibt das Passwort in der lokalen SQLCipher-Datenbank für Browser- und Gerätefreigaben erhalten. Es ist an Projekt und Gerätebindung gebunden. Es wird weder im Projektgedächtnis noch im Git-Repository gespeichert. Die allgemeine Gedächtnissicherung enthält diese Datenbank nicht. Die Oberfläche zeigt den Speicherstatus ohne das Passwort an. Der lokale Webdienst benötigt Zugriff auf das Passwort, um sich am Gerät anzumelden.

**Passwort übernehmen** prüft eine Änderung. **Passwort löschen** entfernt das gespeicherte und das flüchtige Passwort aus JARVIS und beendet die Regeln des Geräts. Das Kennwort im Shelly bleibt unverändert. **Bindung lösen**, Umbenennen, Wechsel des zugewiesenen Raums oder Löschen der Zuordnung entfernen außerdem die bisherigen Bedienrechte. Vor einem Gerätetausch die Bindung lösen. Bei einem geänderten Geräteprofil oder anderen Kanälen erneut einrichten.

## Sprechen und im Raum bedienen

Für ein verifiziertes Profil **Shelly · Messwerte und Schaltvorschläge** wählen. Stimmprofil, Sprachbefehle, Geräte und Smart Home müssen Stufe 3 erreichen. Dem Profil anschließend den passenden Kanal unter **Bedienung und Automatik** erlauben. Bei direkter, eindeutig erkannter Ansprache im persönlichen Sprachzugang sind beispielsweise folgende Sätze möglich.

- „Wie viel Strom verbraucht die Steckdose Leselampe?“
- „Ist die Steckdose Leselampe an?“
- „Schalte die Steckdose Leselampe aus.“
- „Schalte Shelly Schreibtisch Kanal 2 ein.“

Bei Mehrdeutigkeit den Namen um „im Wohnzimmer“ ergänzen. Schaltvorschläge innerhalb von 60 Sekunden unter **Stimmen** mit dem lokalen Code bestätigen. Eine gesprochene PIN erteilt keine Freigabe. Raumterminals haben für diese Funktion keinen eigenen Bedienkanal.

Im Verzeichnis unter **3D → 3D-Modell aus dem Grundriss** ein Objekt auswählen und **Verknüpfen** bestätigen. Im Raum öffnet ein Klick auf das Gerät die 3D-Ansicht und von dort **Shelly-Steuerung öffnen** die Bedienelemente. Der Grundriss zeigt ab Stufe 3 für Hausautomation, Geräte und Smart Home verfügbare Messwerte bis zu einem Alter von 75 Sekunden. Das Öffnen des Plans allein löst keine Abfrage aus.

## Licht und Sensoren

Wähle einen dimmbaren Lichtkanal und gib die Helligkeit zwischen 1 und 100 Prozent ein. Unter **Gemeinsam mit** kannst du eine freigegebene WLED-Gruppenszene wählen, zum Beispiel die HALO-Szene „abend“. **Lichtszene prüfen** zeigt alle Ziele. Erst nach Bestätigung des Dimmwerts am Shelly startet die WLED-Szene. Die Rückmeldung gilt je Gerät. Bei Teilerfolg schaltet JARVIS bereits bestätigte Geräte nicht automatisch zurück. Zum Ausschalten dient die eigene Taste. „HALO auf 30 Prozent“ dimmt die eindeutig als „halo“ benannte WLED-Leuchte mit der persönlichen WLED-Freigabe. „Dimme Shelly Schreibtisch auf 30 Prozent“ bereitet eine einzelne Änderung mit Bestätigung vor.

Bei Sensorkanälen zeigt JARVIS Temperatur, relative Feuchte, Beleuchtungsstärke, Batterie oder Eingangszustand mit dem Alter der Messung beim Abruf. Ein aktiver Eingang hängt von der Verdrahtung ab. Der Adapter setzt ihn nicht mit „Fenster offen“ gleich. Für Rollläden werden nur gemeldete Position und Bewegung angezeigt. Fehlende Werte bleiben unbekannt. Bei schlafenden Geräten funktioniert die direkte Abfrage nur während der Erreichbarkeit.

Die Regel **Messwerte überwachen** stellt aktuelle, gültige Messungen auch für die Sensorbedingungen der Hausautomation bereit. Beim Entzug der Freigabe oder bei einem Sensorfehler entfällt die Quelle. Eine manuelle Einzelabfrage richtet keine automatische Messung ein.

## Verbrauch und Kosten

Ab dem ersten bestätigten Zählerstand erfasst JARVIS die Differenzen in der lokalen Projekt-Datenbank. **Tageswerte und Strompreis** zeigt bis zu 31 Messtage. Der Verlauf reicht bis zu 62 Kalendertage zurück. Die erste Messung ist nur ein Ausgangswert. Ein fallender Zähler setzt den Ausgangswert neu. Zeiträume über Mitternacht werden keinem Tag zugeschlagen. Innerhalb desselben Monats fließen diese Differenzen in den Monatswert ein. Über Monatsgrenzen zählen sie für keinen Monat. Messpausen über 90 Sekunden sind markiert. Nicht beobachtete Zählerwechsel während einer Pause können die Auswertung verfälschen.

Unter **Arbeitspreis** den Preis in Cent pro kWh je Kanal eintragen. Dafür genügt der Adminzugang oder die bestätigte lokale Einrichtung auf Projektstufe 4 bei einem vorhandenen Energieeintrag. Für Livewerte und Bedienung stehen der persönliche Adminzugang und die bisherigen Einzelrechte zur Verfügung. Der aktuelle Preis gilt rückwirkend für alle angezeigten Werte. Das leere Feld schaltet die Kostenschätzung aus. Die Schätzung umfasst keine Grundgebühr. „Was hat der Drucker diesen Monat verbraucht?“ liest die erfassten Werte, wenn der Kanal eindeutig „Drucker“ heißt. Das Lösen der Bindung entfernt den Verlauf und den Preis.

## Messwerte und Regeln

Je nach Hardware liefert **Status lesen** Schaltstellung, aktuelle Wirkleistung in Watt, Energiezähler in kWh, Spannung, Stromstärke und einen Fehlerhinweis. Der Zähler stammt vom Gerät. Der Wert bezeichnet die dort gezählte Energie seit dem letzten Zurücksetzen. JARVIS setzt den Zähler nicht zurück.

Für eine Regel den Kanal einzeln für **Automatik** freigeben. Hausautomation, Regeln, Geräte, Smart Home und Projekt müssen mindestens Stufe 3 erreichen und die Automatisierung muss aktiv sein. Die Einrichtung erfolgt im berechtigten Browser. **Regel prüfen** zeigt den Auftrag vor der Bestätigung. Es gilt jeweils eine Regel je Kanal.

| Auswahl | Verhalten |
| --- | --- |
| Messwerte überwachen | Fragt im Abstand von etwa 30 Sekunden aktuelle Messwerte ab. Schaltet nichts. |
| Täglich schalten | Setzt den gewählten Zustand höchstens einmal am Tag zur lokalen Uhrzeit. Verpasste Zeiten werden nicht nachgeholt. |
| Standby abschalten | Erst nach einer aktuellen Leistungsmessung einrichten. Schaltet frühestens nach fünf Minuten fortlaufender Messungen unter der Schwelle aus, höchstens einmal am Tag. Datenlücken und Fehler unterbrechen die Beobachtung. |

Nur Verbraucher verwenden, deren unbeaufsichtigtes Ein- oder Ausschalten gefahrlos ist. Nach manueller Schaltung pausiert die automatische Schaltung dieses Kanals 30 Minuten. **Regel beenden** oder **Regeln & Lernen pausieren** entfernen die betroffenen Shelly-Regeln. Ein Widerruf entwertet den alten Auftrag auch bei neuer Freigabe. Notstopp und Privatmodus sperren weitere Aufträge. Sie lassen den physischen Schaltzustand unverändert.

## Technische Grenzen

Der Erkennungsdienst verarbeitet eindeutige lokale IPv4-Meldungen für `_shelly._tcp.local.` auf Port 80 mit dem werkseitigen Shelly-Hostnamen. Er übergibt kurzlebige Ziele im vorhandenen internen Adressverzeichnis. Der Dienst `reader` betreibt zwei getrennte Unix-Sockets. Die Sensoradapter behalten ihre reine Leseschnittstelle. Der Shelly-Socket akzeptiert ausschließlich feste Operationen. Die Webanwendung gibt keine LAN-Adresse, URL oder frei wählbare RPC-Methode vor.

Der Adapter prüft Gerätekennung, MAC-Bezug, Modell, Profil, Generation und Kanalbelegung. Er verarbeitet `switch`, `light`, `pm1`, `em1`, `em`, `temperature`, `humidity`, `input`, `illuminance`, `devicepower` und `cover`, soweit die Firmware die jeweiligen Statusfelder liefert. Nur `Switch.Set` und `Light.Set` sind als Schreibmethoden freigegeben. Keine Gen1-REST-Geräte, Rollladenbewegungen, Schließsysteme, Zigbee-only-Geräte oder Firmwareänderungen. Die lokale HTTP-Verbindung verwendet bei Geräteschutz Digest-Authentifizierung und setzt ein vertrauenswürdiges lokales Netz voraus.

Siehe [Shelly mDNS](https://shelly-api-docs.shelly.cloud/gen2/General/mDNS/), [Authentifizierung](https://shelly-api-docs.shelly.cloud/gen2/General/Authentication/), [Plug M Gen3](https://shelly-api-docs.shelly.cloud/gen2/Devices/Gen3/ShellyPlugMG3/) und [Schaltausgänge](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Switch/).
