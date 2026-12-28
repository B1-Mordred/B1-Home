# Phase 11 auf B1

## In wenigen Minuten zum ersten Ergebnis

Die Oberfläche ist unter **Arbeit → Abläufe** erreichbar. In einem leeren Testprojekt unter **CAD-Baugruppe und technische Unterlagen** das Beispiel laden. Als Namen `Aufnahme-01` angeben, die gewünschten Formate auswählen und die Prüfung zum Ablauf hinzufügen. Die Vorschau zeigt Quellen, Maße und Zieldateien. Nach der Bestätigung liegen die Produkte unter `.local/workspace/<Projekt>/Ergebnisse/`. Unter **Anwendungen → Dateiablage** lässt sich jede Datei herunterladen.

Wähle nun `Ergebnisse/Aufnahme-01.json` als Projektquelle und `Aufnahme-02` als neuen Namen. Gib diesen Auftrag ein.

> Analysiere die CAD-Konstruktion. Ändere die Bohrungen der Grundplatte auf 6,5 mm und erstelle eine technische Dokumentation mit Stückliste.

**Ablauf vorschlagen** erkennt diesen Auftrag direkt auf B1. Die vier Löcher der Grundplatte ändern sich. Die Öffnung im Klemmring bleibt erhalten. Prüfe den Vorschlag. Geometrie, STEP, FCStd, Parameter, DOCX, PDF und XLSX entstehen in einem Lauf. Unter **Protokoll → Rückgängig** lässt sich die zweite Ausgabe zusammen entfernen. Die erste bleibt erhalten.

Außerdem funktionieren getippte Chatbefehle wie `/ablauf Sortiere die Dateien nach Typ und Monat` oder `/ablauf Ergebnisse/Aufnahme-01.json Bohrungen der Grundplatte auf 6,5 mm ändern und Dokumentation mit Stückliste erstellen`. **Ablauf prüfen** öffnet einen Entwurf. Die Befehle stehen im lokalen, angemeldeten Projekt zur Verfügung. Sprache, Gerätezugang, privater Modus und externe Modellprofile können damit keine Aktionen auslösen.

**Mit lokaler KI planen** verwendet das lokale Analysemodell für freier formulierte CAD-, Office-, Berichts- und Sortieraufträge. Ein KI-Vorschlag darf weder Ausgabepfade, Rechte und Programmcode festlegen noch Host- oder Netzwerkaktionen hinzufügen. Der Server prüft Struktur, Berechtigungen und Projektgrenzen. Prüfe Maße und Inhalte auch bei einem gültigen Vorschlag. Bei unklaren Anforderungen die Schritte direkt zusammenstellen. Die direkte Bedienung und die festen Befehlsmuster funktionieren ohne Modellaufruf.

### Bohrdurchmesser einer bestehenden Baugruppe ändern

Wähle die B1-Quelle aus und nenne das Bauteil wie in der Parameterdatei. Pro Vorschlag ein Zielmaß in Millimetern angeben. Anzahl und bisheriger Durchmesser sind optional. Mit beiden Angaben lässt sich der Auftrag genauer prüfen.

> Verändere ausschließlich die vier Bohrdurchmesser in der Grundplatte von 6 auf 6,5 mm. Übernimm alle Teile, ihre Koordinaten und sämtliche Ausschnitte unverändert. Liefere den CAD-Schritt mit den Formaten json, step, xlsx und docx.

Bei beiden Schaltflächen berechnet B1 diese Maßänderung direkt aus der gewählten Quelle. In der Vorschau müssen die vier Lochmitten, der Ausschnitt und der Klemmring einschließlich seiner 30-mm-Bohrung erhalten bleiben. Prüfe auch die Ausgabeformate. Für eine angeforderte Stückliste ergänzt B1 XLSX, für Dokumentation DOCX und PDF. Dafür braucht das Projekt auch die Office-Freigabe.

Die lokale KI schlägt bei dieser Änderung nur die Formate für einen CAD-Schritt vor. B1 akzeptiert eine mitgelieferte Geometrie nur, wenn sie nach der Normalisierung mit dem berechneten Ergebnis übereinstimmt. Die Reihenfolge der Bohrungen spielt dabei keine Rolle. Andere CAD-Aufträge können weiterhin eine neue Geometrie entwerfen und erfordern eine fachliche Prüfung.

Bei unklarem Bauteil, abweichender Lochzahl oder falschem Ausgangsmaß die Quelle und den Wortlaut prüfen. Wurde die Quelldatei inzwischen geändert, neu auswählen und den Vorschlag erneut erstellen. Bei unlesbarer KI-Antwort oder abweichender Geometrie **Ablauf vorschlagen** für den gleichen Auftrag verwenden. Ein abgelehnter Vorschlag ändert keine Datei und erzeugt keine Freigabe. Die Vorschau vor dem Start erneut kontrollieren.

## Betrieb und Rechte

Für einen bestehenden Checkout die [Aktualisierung auf B1](JARVIS-3.md) beachten. Web- und Studio-Image gemeinsam neu bauen. Webdienst und Router müssen für das feste JSON-Antwortschema der lokalen Planung denselben Versionsstand verwenden. Alle Basisfunktionen laufen mit den lokalen Docker-Diensten. FreeCAD, OpenSCAD, LibreOffice, Chromium, Git und der virtuelle X11-Desktop sind im Studio enthalten. Die lokale KI benötigt weder die P40 noch einen anderen Rechner.

```sh
./b1 test
./b1 browser-test
./b1 install
./b1 work-check
./b1 offline
./b1 smoke
```

`./b1 offline` verwendet die bereits vorhandenen Images und Modelle. Bei einer Erstinstallation ohne Internet den [Offline-Import](BETRIEB.md) vorbereiten. Im normalen lokalen Profil darf der separate Lesedienst wie bisher öffentliche Suchen und Seitenabrufe durchführen. `./b1 start` stellt die konfigurierte Betriebsart wieder her.

Es gilt der niedrigste Wert von `B1_AUTONOMY_MAX`, Projekt, allen beteiligten Werkzeugen und dem einzelnen Auftrag. Bei Abläufen zählen immer **Aufträge** und **Dateien** mit. Die zusätzlichen Rechte für ein automatisch erzeugtes Office-Dokument gelten auch bei einer CAD-Quelle.

| Stufe | Zulässige Arbeitsweise |
|---|---|
| 0 · Beobachten | Dateien suchen und lesen, B1-Maße auslesen, Projektprotokoll und Containerdiagnose ansehen. |
| 1 · Entwerfen | Zusätzlich Vorschläge, Codeentwürfe und isolierte Browser- und Desktop-Interaktionen ohne Ablage. |
| 2 · Kontrolliert | Standard. Einmalige Freigabe mit konkreten Inhalten und Zielen, gültig für 90 Sekunden in derselben Sitzung. |
| 3 · Rücknehmbar | Einzeln und ausdrücklich gestartete, rücknehmbare Standardaktionen wie Sortieren oder Erstellen einer Kopie ohne weitere Rückfrage. |
| 4 · Erweitert | Zusätzlich Kombinationen wie CAD mit Dokumentation, Office mit PDF und mehrere aufeinanderfolgende Schritte. |

Die Option **Diesen Ablauf ohne Rückfrage ausführen** gilt für genau einen Start. `B1_AUTOMATION_ENABLED=false` sperrt solche Starts, `B1_FILE_WRITES=false` die Ablage. Der Testlauf von ausgewähltem Code erfordert zusätzlich `B1_PYTHON_ENABLED=true` und die aktivierte Skill-Funktion. Auch auf Stufe 4 erfordern Entwicklung mit Testlauf, Rücknahme dieser Änderungen, Hostaktionen und GitHub-Veröffentlichungen eine ausdrückliche Bestätigung und den lokalen Anmeldecode. Zum Ändern der Berechtigungen ist der Code ebenfalls erforderlich.

**Projekt stoppen** setzt die Rechte auf 0, verwirft offene Freigaben und bricht laufende Aufträge im Webdienst ab. Ein bereits ausgeführter Hostbefehl oder externer Push lässt sich damit nicht zurückholen.

### Ausführung und Rücknahme

- Ein Ablauf enthält bis zu acht Schritte. Unter **Schritte direkt als JSON bearbeiten** kannst du den Entwurf anpassen. Beim Hinzufügen eines neuen Schritts übernimmt B1 gültige Änderungen. Für die Vorschau, zum Umordnen, Entfernen, Leeren oder zum Laden eines anderen Vorschlags zuerst **Schritte aktualisieren** wählen. Prüfe danach die angezeigten Ziele. **JSON-Änderungen verwerfen** stellt die zuletzt übernommene Schrittliste wieder her. Bei fehlerhafter Eingabe bleibt der Text im Editor. Korrigiere ihn dort oder verwirf ihn ausdrücklich. Der Entwurf gilt nur im geöffneten Arbeitsbereich.
- Beim ersten Bericht oder nach einer reinen Sortierung eigenen Text unter **Inhalt** eingeben. Sortieren erzeugt keinen Ergebnistext. Nach einem auswertbaren Schritt wie einem lokalen HTML-Formular übernimmt ein leeres Inhaltsfeld mit `{{bericht}}` das letzte Ergebnis. Du kannst diesen Platzhalter auch in eigenen Text einbetten.
- Bei einem Syntaxfehler springt der Fokus in den JSON-Text. Ist ein überflüssiges Zeichen markiert, kannst du es direkt mit **Entf** löschen. Ohne verlässliche Position entfällt die Zeilen- und Spaltenangabe. Prüfe danach den Entwurf und wähle **Schritte aktualisieren**.
- CAD, Office, HTML-Tests und Desktop liefern einen Textbericht. Ein nachfolgender Dokumentenschritt setzt `{{bericht}}` durch das letzte solche Ergebnis ein. Berichte werden als Daten verarbeitet. Sortieren ist eine Dateioperation und liefert keinen Bericht für diesen Platzhalter.
- Neue Produkte werden zunächst im isolierten Dienst erzeugt. Vor dem Schreiben prüft JARVIS die beteiligten Dateien erneut anhand ihrer SHA-256-Werte. Belegte Ziele, geänderte Quellen und fehlgeschlagene Tests verhindern die Ablage. Die regulären Ausgaben überschreiben keine Originale.
- Ein Ablauf kann bis zu 24 MiB Ausgaben erzeugen. Pro Produkt gelten 5 MiB. Bei einem Fehler während der Ablage versucht der Dienst die bereits ausgeführten Änderungen zurückzunehmen. Dateisystem und Datenbank bilden keine gemeinsame absturzsichere Transaktion. Bei Stromausfall oder konkurrierenden externen Änderungen den Ordner und das Protokoll prüfen.
- Sieben Tage lang erlaubt das Protokoll eine gemeinsame Rücknahme, solange die betroffenen Dateien unverändert und die alten Zielorte frei sind. Vorversionen der übernommenen Textdateien liegen in der verschlüsselten Datenbank. Die Projektdateien selbst bleiben normale lokale Dateien. Die Rücknahme ersetzt kein Backup.

## Dateien und Office

**Ordner automatisch organisieren** arbeitet rekursiv innerhalb des freigegebenen Projekts. Mögliche Regeln sind Dokumenttyp, Endung, Änderungsjahr, Änderungsmonat sowie Typ mit Monat. Die Zeit bezieht sich auf Europe/Berlin. Bei gleichem Namen fügt JARVIS einen aus dem bisherigen Pfad abgeleiteten Zusatz an. Gibt es dennoch einen Konflikt, stoppt die Aktion. Der Ergebnisordner und der Zielbaum werden ausgelassen.

Pro Durchgang sind bis zu 500 Dateien und 128 MiB vorgesehen. Bei größeren Beständen denselben Auftrag für den Rest wiederholen. Die Suche prüft bis zu 25.000 Verzeichniseinträge mit höchstens sechs Unterordnerebenen und 8 MiB je Datei. Die Auswahlliste zeigt zunächst die ersten 500 Dateien. **Quellen filtern** findet bis zu 200 passende Ergebnisse im gesamten erlaubten Bestand. Symbolische Links, Mehrfachverlinkungen, versteckte Dateien und gesperrte Namen bleiben ausgeschlossen. Für die Volltextindexierung gilt eine eigene Grenze von 500 indexierbaren Dateien.

**Office-Datei bearbeiten** erzeugt eine Kopie. Mehrere aufeinanderfolgende Änderungen mit gleicher Quelle und gleichem Ausgabenamen werden gebündelt. Eine PDF-Kopie ist optional.

Vor der Freigabe prüft der isolierte Anwendungsdienst die gesamte XLSX-Mappe. Eine Formel auf einem anderen Blatt sperrt die Bearbeitung ebenfalls. Wähle bei Bedarf eine separat erstellte Kopie mit festen Werten aus. JARVIS führt Formeln weder aus noch ersetzt es sie automatisch. Bei Ablehnung bleiben die Eingaben zur Korrektur erhalten.

| Format | Beispiele |
|---|---|
| DOCX | `Ersetze „Entwurf“ durch „Freigegeben“ und formatiere fett`. In JSON schränkt `paragraph` die Suche auf einen Absatz ein. |
| PPTX | Die gleiche Textsuche unterstützt zusätzlich die Foliennummer. Text in Tabellen und gruppierten Formen wird berücksichtigt. |
| XLSX | `Setze B4 auf 42 und formatiere fett`. Blatt, Zelle, Zahl oder Text lassen sich direkt setzen. JSON erlaubt z. B. `"width":18` und `"format":"0.00"`. |

Unterstützt werden Schriftgröße, RGB-Farbe in sechs Hexziffern, fett und kursiv. Makros, eingebettete Objekte, externe Beziehungen und Tabellenformeln werden bei der Bearbeitung blockiert. Ein unverändert importiertes Dokument ist dadurch noch nicht geprüft.

## Baugruppen mit FreeCAD und OpenSCAD

Folgendes Beispiel kann direkt in **Bauteile und Formelemente** eingefügt werden. Der Ursprung liegt in der Mitte der Unterseite des jeweiligen Grundkörpers. Längen in mm, Drehungen um X, Y, Z in Grad. Die Radien beziehen sich auf die Mittelpunkte der Bohrungen.

```json
{
  "parts": [
    {
      "name": "Grundplatte",
      "shape": "box",
      "size": [
        90,
        80,
        6
      ],
      "holes": [
        {
          "diameter": 6,
          "radius": 29,
          "count": 4,
          "angle": 45
        }
      ],
      "cuts": [
        {
          "shape": "box",
          "size": [
            12,
            10,
            9
          ],
          "at": [
            0,
            0,
            -1
          ]
        }
      ]
    },
    {
      "name": "Klemmring",
      "shape": "cylinder",
      "diameter": 40,
      "height": 20,
      "at": [
        0,
        0,
        6
      ],
      "holes": [
        {
          "diameter": 30
        }
      ]
    }
  ]
}
```

- Pro Körper sind `box` oder `cylinder` als Basis sowie Ergänzungen mit `add`, Ausschnitte mit `cuts`, Einzelbohrungen und Lochkreise mit `holes` möglich. `at` und `rotate` positionieren Teil und Formelemente. Die Lochpositionen werden beim Einlesen in Einzelkoordinaten aufgelöst.
- Maximal 24 Teile, 48 Bohrungen pro Teil, je zwölf Ergänzungen und Ausschnitte und insgesamt 120 Formelemente einschließlich Grundkörper. Die Prüfung umfasst Maße, Bohrungsabstände, Wirksamkeit der Operationen und Gültigkeit der erzeugten Volumenkörper. Das ist keine Prüfung von Bauteilkollisionen, Festigkeit, Fertigbarkeit oder Toleranzen.
- Erneut bearbeitbar sind B1-Parameterdateien, unveränderte B1-SCAD-Quellen und die Parameter von B1-FCStd-Dateien. Die Anwendung liest nur die deklarativen Metadaten einer FCStd-Datei. Sie führt keine fremden Makros oder SCAD-Programme aus. Nach manuellen Änderungen in FreeCAD können die Metadaten vom Körper abweichen.
- Für einen vorhandenen STEP-Körper **Quelle einlesen** wählen und die Außenmaße im ersten Grundkörper eintragen. FreeCAD prüft die Maße mit 0,01 mm Toleranz, zentriert den Import in XY und setzt die Unterseite auf Z=0. Der Originalkörper ersetzt die erste Grundform. SCAD und JSON sind für diesen Weg gesperrt, da diese Formate den importierten Körper sonst nicht korrekt wiedergeben würden. Für weitere Bearbeitung den erzeugten STEP-Stand verwenden.

## Browser und Desktop

Für **Formularschritte** und die **Eingabefolge** des Desktops beginnt eine leere Liste mit `[]`. Jede Aktion enthält ein Textfeld `op`. Für **Teil ergänzen** im CAD-Bereich kannst du mit `{"parts":[]}` beginnen. Bei ungültigem JSON oder falscher Listenform bleibt die Eingabe zur Korrektur stehen. Die weiteren Prüfungen der einzelnen Aktionen laufen weiterhin im jeweiligen Dienst.

Unter **Anwendungen → Interaktive Webseiten und mehrstufige Formulare** eine lokale HTML-Datei wählen oder eine öffentliche HTTPS-Adresse angeben. Ohne Schritte öffnet sich die Ansicht mit sichtbarem Text, Feldnamen und Bild. Anschließend die Aktionen ergänzen. Ein mögliches Testformular enthält ein Feld `stadt`, eine lokale Schaltfläche `Weiter` und eine zweite Ansicht mit dem Wort `Zusammenfassung`.

Prüfe vor jedem Start **Quelle für den Test**. Eine eingegebene Adresse schaltet auf **Öffentliche HTTPS-Adresse**. Erst **Öffentliche Seite öffnen und Schritte testen** fordert die angezeigte Seite an. Wählst du oben eine Projektdatei oder stellst du die Quelle auf **Lokale Projektdatei**, entfernt B1 die öffentliche Adresse. **Leeren** setzt auch die Schritte, Ziel, Wert und die Ansicht zurück. Die gewählte Projektdatei bleibt erhalten. Du kannst sie direkt als lokalen Ablauf übernehmen. Ein bereits ausgelöster öffentlicher Abruf lässt sich durch Leeren nicht zurückholen.

```json
[
  {"op":"fill","target":"#stadt","value":"Berlin"},
  {"op":"click","target":"Weiter"},
  {"op":"expect","target":"Zusammenfassung"}
]
```

Bis zu 32 Aktionen sind möglich. Ziele sind eine eindeutige ID mit `#`, ein Feldname mit `@`, die Beschriftung oder der sichtbare Text. Zusätzlich stehen Auswählen, An- und Abhaken, Überfahren und begrenzte Tasteneingaben zur Verfügung. Ein fehlender Kontrollpunkt bricht den Lauf ab.

Der Lesedienst holt die öffentliche Seite und bis zu acht Skripte und Stylesheets vom selben Host. Für die Interaktion wird eine neue offline laufende Chromium-Sitzung verwendet. Die Seite erhält keinen Zugriff auf die normale Browseranmeldung. Die Anwendung blockiert Netzwerkaufrufe der Seite, Datei-Uploads, Downloads und Formularversand. Mehrstufige Formulare funktionieren bei clientseitigen Übergängen. Serverseitige Folgeschritte, Logins, Käufe und Zahlungen bleiben ausgeschlossen. Nur öffentliche Testwerte eingeben. Ein Seitenbetreiber sieht bereits das Abrufen der öffentlichen Seite. DOM-Texte und Abbildungen können täuschen und erteilen keine Rechte.

Der **isolierte Desktop** öffnet zwei Textfenster auf einem eigenen X11-Bildschirm mit 1024 × 688 Pixeln. Ein Klick in die Abbildung setzt eine Mausaktion. Fenster lassen sich aktivieren, verschieben und skalieren. Tastatur, Ziehen und Scrollen sind ebenfalls verfügbar. Für `Position und Größe` beispielsweise `20 80 500 360` eingeben. Bis zu 48 Schritte werden bei jeder Aktualisierung in einem neuen Desktop wiederholt. Die Funktionen verwenden weder den Hostbildschirm noch die Hostzwischenablage.

Mit **Projekttext für Office übernehmen** oder **Notizen für Office übernehmen** übernimmst du den aktuellen Text des jeweiligen Fensters. Öffne den Desktop nach einer Änderung der Projektdateiauswahl oder Eingabefolge erneut. Bei einer fehlerhaften Ausführung bleibt die vorige Vorschau gesperrt. Vor dem Ersetzen eines vorhandenen Office-Entwurfs kannst du abbrechen. Bei leerem Inhalt, reinen Leerzeichen oder mehr als 40.000 Zeichen bleibt der Entwurf erhalten. Bei einer gültigen Übernahme bleiben Zeilenumbrüche sowie führende und abschließende Leerzeichen erhalten.

Über **Lokale Seite in Ablauf übernehmen** oder **Fenstertext in Ablauf übernehmen** wird die Eingabefolge zu einem Arbeitsschritt. Nach der Freigabe läuft sie erneut. JARVIS speichert den sichtbaren Text bzw. Fensterinhalt als TXT. Ein nachfolgender Office-Schritt kann ihn mit `{{bericht}}` weiterverwenden. Öffentliche Adressen werden in solchen Abläufen nicht automatisch aufgerufen.

## Entwicklungsaufträge

1. Im Projekt die gewünschten Quelldateien bereitstellen. Unter **Abläufe → Entwicklung delegieren, testen und übernehmen** die zugelassenen Pfade auswählen. Neue Dateien wie `tests/test_teil.py` je Zeile ergänzen. Mindestens eine Quelldatei muss vorliegen.
2. **Lokal delegieren** lässt das lokale Analysemodell Änderungen vorschlagen. **Selbst bearbeiten** zeigt die bisherige Fassung als JSON. **VS Code** öffnet über die Terminalfreigabe dasselbe Dateiformat in einem temporären Profil mit abgeschalteten Erweiterungen. Änderungen speichern und das Fenster schließen. Die optionale Codex CLI erhält den Auftrag in einem temporären Verzeichnis im Lesemodus. Codex kann dabei Daten an einen externen Anbieter senden.
3. **Rückgaben aktualisieren** zeigt abgeschlossene Terminalaufträge. Die zugehörigen Dateipfade und Prüfsummen sind an den Auftrag gebunden. Der Server verwirft Änderungen außerhalb der Auswahl und blockiert die Übernahme bei geänderter Basis. Es wird kein Editorinhalt automatisch ausgeführt.
4. Änderungen und Tests prüfen. **Entwicklung als eigenen Ablauf vorbereiten** zeigt den Unterschied und die vollständigen neuen Fassungen in der Vorschau. Die zusätzliche Option zur Übernahme in die Projektdateien ist anfangs aus.
5. Mit dem lokalen Code bestätigen. JARVIS prüft die Syntax ausgewählter Python- und JSON-Dateien und führt die ausgewählten `test_*.py` mit `unittest` aus. Nur bei Erfolg entstehen in einem temporären Git-Repository die Branches `main` und `b1-proposal` sowie ein geprüfter Patch und ein Bundle. Bei aktivierter Übernahme aktualisiert JARVIS außerdem die betroffenen Projektdateien. Ein abgelehnter oder fehlgeschlagener Testlauf verändert die Quellen nicht.

Minimaler Vorschlag für eine bereits vorhandene `src/teil.py` und eine neue Testdatei, wenn der bisherige Wert von `a` ungleich 7 war.

```json
{
  "src/teil.py": "a = 7\n",
  "tests/test_teil.py": "import unittest\nfrom src.teil import a\nclass TeilTest(unittest.TestCase):\n    def test_wert(self):\n        self.assertEqual(a, 7)\n"
}
```

Die Auswahl umfasst maximal 24 Textdateien. Für die Delegation ist der serialisierte Quellkontext auf 17.500 Zeichen begrenzt. Der Testprozess verwendet ausgewählte Module im Speicher und vorab geladene Standardbibliotheken. Ein Systemaufruffilter und Ressourcenlimits begrenzen ihn. Er kann keine weiteren Projektdateien öffnen, Pakete nachladen, Netzwerkverbindungen aufbauen oder Shellbefehle starten. Ein bestandener Testlauf belegt nur das Verhalten der ausgewählten Tests. Prüfe die Tests selbst und führe im Zielrepository auch dessen reguläre Tests aus.

**GitHub ist optional.** Die [GitHub-Konfiguration](ARBEITSBEREICH.md#optionaler-github-zugang) legt Repository und Basisbranch fest. Unter **Protokoll** kann nach einer lokalen Übernahme ein eigener Entwurfs-PR mit mehreren Dateien beantragt werden. Erlaubt sind C, C++, Header, Python, PHP, JavaScript, CSS, Markdown und TXT unter `src/`, `lib/`, `app/`, `tests/` oder `docs/`. Abweichende Ausgangsstände oder belegte neue Pfade blockieren den Push. Nach erneuter Freigabe entstehen ein neuer Branch und ein Entwurfs-PR. Ein Push kann die CI starten. Kein automatischer Merge, kein Force-Push. Bei Verbindungsfehlern vor einem erneuten Versuch den Remote-Stand prüfen.

## B1-Host und weitere Container

Die Basisinstallation benötigt keinen Host-Agenten. Für echte Hostaktionen gilt die [Terminalfreigabe](JARVIS-3.md#terminalfreigabe-auf-b1). Der Besitzer prüft den Auftrag mit `./b1 host <Kennung>` innerhalb von 180 Sekunden und bestätigt einmalig mit `FREIGEBEN`. Der Docker-Socket und der X11-Socket des Hosts bleiben außerhalb der Container. Status und Textrückgaben sind nach Aktualisierung bis zu 24 Stunden im Projekt sichtbar.

Die folgenden optionalen Einstellungen sind in `.env.example` leer. Nur tatsächlich erlaubte Ziele als kommaseparierte Namen ohne Leerzeichen ergänzen und mit `./b1 start` aktualisieren. `./b1 offline` schaltet diese Erweiterungen und Codex für diesen Start aus.

| Einstellung | Beispiel | Wirkung |
|---|---|---|
| `B1_DOCKER_EXTRA` | `fast,hermes,container.archiv` | Zusätzliche vorhandene B1-Dienste oder explizit freigegebene Einzelcontainer |
| `B1_USER_UNITS` | `mein-dienst.service` | Neustart einer fehlgeschlagenen Benutzer-Unit mit Aktivitätskontrolle |
| `B1_X11_EDITORS` | `Mousepad,Gedit` | Einzelne Aktionen in einem manuell gewählten X11-Texteditor |
| `B1_CODEX_ENABLED` | `true` | Optionaler Aufruf einer installierten Codex CLI |

- **Linux** zeigt auf Anfrage Kernel, Auslastung, Speicher, freien Platz, Prozessnamen ohne Argumente, fehlgeschlagene Benutzer-Units und verfügbare NVIDIA-Messwerte. Die Reparatur beschränkt sich auf ausdrücklich gelistete, fehlgeschlagene Benutzer-Units. Kein `sudo`, kein Paketmanager und keine beliebigen Kommandos.
- **Docker** erlaubt Status, Auslastung, Start, Stopp, Neustart und gezielte Wiederherstellung. Standardziele sind `studio`, `voice`, `encoder` und `skill-lab`. Zusätzlich freigebbar sind `fast`, `hermes`, `router`, `strata` und `entry`. Bei B1-Diensten werden Arbeitsverzeichnis und Dienstname geprüft. Ein externer Container wie `archiv` benötigt zusätzlich das Label `io.b1-home.managed=true` und den exakten Namen. Wiederherstellung startet einen beendeten Container oder startet einen als `unhealthy` gemeldeten Container neu und prüft das Ergebnis. Keine Image-Updates, Löschungen oder Änderungen an Volumes.
- **X11** benötigt `xdotool` und `xprop` auf dem Host und eine echte X11-Sitzung. Bei der Terminalfreigabe das Zielfenster selbst auswählen und Kennung und Klasse kontrollieren. Erlaubt sind Fokus, Verschieben, Skalieren, begrenzte Navigation, einfacher Text und ein Klick innerhalb der Fenstergrenzen. Nur in einer vertrauenswürdigen Sitzung verwenden. Die Fensterklasse ist kein Identitätsnachweis. Native Wayland-Fenster werden nicht ferngesteuert. Der virtuelle Desktop in Docker funktioniert unabhängig vom Grafikprotokoll des Hosts.

## Überprüfung auf B1

`./b1 test` prüft Berechtigungsgrenzen, ungültige Daten, Konflikte, Abbruch, Rücknahme und simulierte GitHub-Aufrufe. `./b1 browser-test` bedient die echte Oberfläche mit simulierten Diensten. `./b1 work-check` startet die tatsächlichen Anwendungen im Studio mit synthetischen Testdaten. Die [Abnahme für Codex auf B1](../CODEX.md) umfasst GPU, Offline-Neustart und den Auftrag mit mehreren Werkzeugen. Echte Hoständerungen, Codex-Übertragungen und externe Pull Requests gehören nicht zur automatischen Abnahme.
