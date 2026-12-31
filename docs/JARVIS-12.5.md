# JARVIS 12.5 · Sensoradapter lokal entwickeln und testen

Ab [JARVIS 13.0](JARVIS-13.0.md#lernen-und-dauerbetrieb) gibt es zusätzlich eine ausdrücklich bestätigte Dauerfreigabe für Messungen nach Abmeldung oder Neustart. Die folgenden Sitzungsgrenzen gelten für den bisherigen Modus.

Öffne **Projekte → Geräte → Sensoradapter**. Bei einem passenden Fund erstellt B1 automatisch einen Leseadapter und testet ihn im netzlosen Prüfdienst. Die Karte zeigt die Messgrößen, die Version und das Testergebnis. Du brauchst keine IP-Adresse einzutragen.

**Eine bestandene Simulation belegt die Verarbeitung der Testdaten.** Erst ein bestätigter Lesetest zeigt, ob die Firmware des konkreten Geräts die erwarteten Felder liefert. Für Aktoren, Kameras, Mikrofone, Schlösser, Roboter und andere sensible Geräte bleiben die jeweiligen eigenen Integrationen zuständig. Auch die [WLED-Lichtsteuerung](WLED.md) läuft unabhängig.

## Auf B1 aktualisieren

Im Installationsverzeichnis auf B1 mit bereits eingerichteter lokaler Laufzeit und vorhandenen Modellgewichten ausführen.

```sh
git pull --ff-only
./b1 test
./b1 offline
```

Wenn du zusätzliche Dienste wie Valetudo oder Raumterminals nutzt, behalte beim letzten Schritt deine bisherige Offline-Startvariante bei. Für den Git-Abruf und gegebenenfalls das Vorbereiten der Images brauchst du Zugriff auf die jeweiligen Quellen. Die Adapterentwicklung, Simulation und Messung laufen anschließend lokal ohne Herstellercloud, externe Modell-API oder zweiten Rechner.

`B1_ADAPTERS_ENABLED=true` gilt auch in älteren Installationen, in deren `.env` der Eintrag fehlt. `false` schaltet den Adapterdienst beim nächsten Start aus. Die Funktion setzt den lokalen Arbeitsplatz, die [Geräteerkennung](JARVIS-12.0.md) und den Prüfdienst voraus. `B1_WORKBENCH_ENABLED`, `B1_DISCOVERY_ENABLED` und `B1_SKILLS_ENABLED` sind in der Standardkonfiguration aktiv. Bei `B1_AUTOMATION_ENABLED=false` entfallen automatische Entwicklung und laufende Messung.

## Was automatisch geschieht

1. Das Verzeichnis empfängt lokale Dienstmeldungen. Ein Sensor muss `_http._tcp.local.` auf Port 80 an einer eindeutigen privaten IPv4-Adresse anbieten. JARVIS erkennt die Gerätefamilie etwa an `klimabox-112233445566.local.` oder `klimabox_112233445566.local.`. Alternativ kann das Gerät Modell und MAC als mDNS-Eigenschaften `model` und `mac` veröffentlichen. Bei unvollständiger Erkennung oder Überschneidung mit einem bekannten Gerätetyp bleibt der Sensorzugriff gesperrt.
2. JARVIS vergleicht die Familie mit den lokalen Beschreibungen. Enthalten sind Beispiele für **Shelly Plus H&T** und **AirGradient**. Die Erkennung hängt von der jeweiligen Firmware, der Ankündigung und der Erreichbarkeit ab. Ein schlafender Batteriesensor kann zwischen den Suchläufen verschwinden.
3. Das für die Feldauswahl qualifizierte lokale Modell bekommt nur Feldnummern und Einheiten. Es ordnet ihnen Messgrößen zu. Bei fehlender Qualifikation, Überlast oder unzulässiger Antwort übernimmt ein fester Regelsatz. Die Bibliothek zeigt als Herkunft **Modell** oder **Regeln**. Ein Adapter besteht aus geprüften Zuordnungen mit fest vorgegebenen Umrechnungen. Er enthält keinen ausführbaren Modellcode.
4. Der netzlose Docker-Dienst `skill-lab` prüft sieben allgemeine Fälle und zehn Fehlerfälle je Messgröße. Dazu gehören die Grenzwerte, Einheiten, eine falsche Gerätekennung, fehlende Felder und unzulässige Datentypen. Nur ein vollständiger Testbericht mit passender Prüfsumme führt zu einer neuen Bibliotheksversion. Bei ausgefallenem Prüfdienst versucht JARVIS es nach einer Minute erneut.
5. Die Bibliothek gehört zum Projekt. Geräte derselben Familie verwenden die geprüfte Version wieder. Bei mehreren aktiven Projekten muss der Fund zuerst in einem Projekt benannt sein. Eine Freigabe für echte Messungen gilt nur für das einzelne Gerät und die bestätigte Version.

## Autonomie und Bedienung

Maßgeblich ist die niedrigste Grenze für das Projekt, die globale Autonomie, **Lokale Sensoradapter**, **Geräte und Räume**, Smart Home und **Aufträge**. Die automatische Entwicklung setzt zusätzlich Regeln ab Stufe 2 voraus. Für die laufende Messung brauchen auch die Regeln Stufe 4.

| Stufe | Verhalten |
| --- | --- |
| 0 | Adapter gesperrt. |
| 1 | Bereits zugeordnete, passende Sensoren und vorhandene Bibliothek anzeigen. |
| **2 · Standard** | Bei aktivem Projekt passende Funde automatisch zuordnen und simulieren. Es wird keine HTTP-Anfrage an den Sensor gesendet. |
| 3 | **Einmal lesen** prüft nach Eingabe des lokalen Anmeldecodes genau eine Messung. |
| 4 | **Testen und automatisch lesen** liest nach Bestätigung und erfolgreichem Ersttest ungefähr jede Minute. Auch auf dieser Stufe braucht jedes Gerät die Freigabe. |

Wähle im Geräteverzeichnis **Benennen** und lege Name und Raum fest. Die ersten acht Zeichen der Verzeichniskennung helfen bei der Zuordnung zur Sensorkarte. Prüfe vor dem Lesetest die letzten vier Zeichen der Hardwarekennung am Gerät, den Pfad und die Messgrößen in der Vorschau. Die Bestätigung gilt 60 Sekunden. Zwischen zwei Tests desselben Geräts müssen mindestens zehn Sekunden liegen. Die Restzeit erscheint am Sensor. Nach Ablauf den gewünschten Lesetest erneut wählen und bestätigen. Andere Sensoren und **Messung stoppen** bleiben davon unabhängig.

**Messung stoppen** entzieht die Freigabe. Ein Wechsel der Adresse, der Kennung oder der Zuordnung, ein veralteter Fund, ein Rechtewechsel, Privatmodus, Notstopp und das Ende der freigebenden Sitzung beenden die laufende Messung ebenfalls. Nach einem Neustart bleibt die Bibliothek erhalten. Für erneute Messungen ist eine neue Freigabe erforderlich. Es laufen höchstens acht Messungen gleichzeitig.

Für die Sprachabfrage aktiviere unter **Stimmen → Bearbeiten** für die jeweilige Person sowohl das Geräteverzeichnis als auch **Aktive Sensorwerte vorlesen**. Die Sprachfreigabe erfordert mindestens Stufe 3. Sagt die verifizierte Person „Hey Jarvis, welche Sensorwerte gibt es?“, liest JARVIS Werte aktiver Adapter vor, die höchstens 90 Sekunden alt sind. Die Frage startet keine Verbindung. Ergebnisse von Einzeltests bleiben in der Oberfläche.

## Neue Gerätefamilie ergänzen

Bei **Beschreibung fehlt** benötigt JARVIS ein anonymisiertes Beispiel aus der lokalen API-Dokumentation. Er probiert keine unbekannten Befehle aus. Unter **Lokale Protokollbeschreibung hinzufügen** kannst du das Beispiel einfügen, die Zuordnung prüfen und mit Anmeldecode speichern.

```json
{
  "family": "klimabox",
  "path": "/status",
  "sample": {
    "serial": "001122334455",
    "inside": {"temp_f": 68, "rh": 55},
    "pressure_pa": 101300,
    "light": 220
  },
  "units": {"light": "lx"}
}
```

Dieses Beispiel liefert Felder für Temperatur in °C, relative Luftfeuchte in %, Luftdruck in hPa und Helligkeit in lx. Die Musterseriennummer wird verworfen. Die reale Antwort muss dieselbe zwölfstellige Hex-Kennung wie die mDNS-Ankündigung enthalten. Zulässig sind `mac`, `serial`, `serialno`, `serialnumber` oder `deviceid`, auch in verschachtelten Objekten.

- `family` muss in Kleinbuchstaben der erkannten Modellkennung entsprechen. Verwende nur die dokumentierten Messfelder und eine künstliche Kennung. Keine Zugangsdaten, Freitexte, Adressen oder vollständigen Gerätedumps einfügen.
- `units` ergänzt unbekannte Feldnamen über den Punktpfad. Zulässig sind `C`, `F`, `K`, `%`, `Pa`, `hPa`, `ppm` für CO₂, `ug/m3` für PM2,5 und `lx`. Pro Messgröße wird ein Feld gewählt. Die [Protokolldefinition](../app/adapters/protocol.py) enthält die erlaubten Statuspfade, Feldnamen und Wertebereiche.
- Pro Projekt sind bis zu 24 eigene Beschreibungen möglich. Eine geänderte Beschreibung derselben Familie erzeugt bei einem passenden Fund eine neue Version. Die letzten acht Versionen je Familie bleiben wählbar. Bei einem Fehler in der laufenden Messung wechselt JARVIS auf die zuvor erfolgreich aktivierte, weiterhin gültige Version derselben Sitzung zurück. Fehlt diese, stoppt die Messung. Für einen manuellen Wechsel wähle die gewünschte Version und bestätige den Test erneut.

## Grenzen und Datenschutz

Nur für unkritische eigene Umweltsensoren im vertrauenswürdigen Heimnetz einsetzen. HTTP ist unverschlüsselt. Die Prüfung der veröffentlichten Kennung erkennt Verwechslungen, bietet aber keinen kryptografischen Identitätsnachweis. Ein fremdes Gerät kann eine Kennung vortäuschen. Die Adapter sind für Komfortanzeigen gedacht.

Für [Shelly-Geräte](SHELLY.md) betreibt der Container einen eigenen lokalen Socket mit separater Rechteprüfung. Die folgenden Grenzen gelten für die Sensoradapter.

Der Suchdienst hält Adressen in einer getrennten, kurz gültigen Datei. Nur der Lesedienst erhält darauf lesenden Zugriff. Er erlaubt ausschließlich GET auf einen fest zugelassenen Pfad, ohne Anmeldedaten, Weiterleitungen oder Proxy. Er erwartet unkomprimiertes JSON bis 16 KiB innerhalb von 2,5 Sekunden. Messungen bleiben vorübergehend im Arbeitsspeicher. In der Projektdatenbank stehen Feldzuordnungen, Versionen, Prüfzahlen und Ereignisse. Eine Projektlöschung entfernt auch die Bibliothek.

Bei fehlenden Funden die Hinweise zur [Netzwerkerkennung](JARVIS-12.0.md#technische-prüfung) prüfen. Die automatisierten [Adaptertests](../tests/test_adapters.py) verwenden synthetische Antworten. Für die Hardwareprüfung zuerst **Einmal lesen** wählen und die Anzeige mit dem Sensor vergleichen. Erst danach die automatische Messung für diesen Sensor erlauben.
