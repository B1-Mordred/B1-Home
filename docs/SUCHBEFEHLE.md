# Suchaufträge per Text und Sprache

## Ein öffentliches Thema suchen

Tippe im Automatikmodus oder sprich nach der Aufnahmefreigabe einen vollständigen Satz. Bei aktiver Websuche und passender Freigabe übergibt JARVIS bei diesen Beispielen jeweils nur `Polarlicht` an den Suchdienst.

* „Suche im Internet nach Polarlicht.“
* „Suche, bitte, im Netz nach Polarlicht.“
* „Bitte suche im Web nach Polarlicht.“
* „Suche online nach Polarlicht.“

Beim Tippen funktioniert auch `/web Polarlicht`. Für ein einzelnes Befehlswort als Thema setze Anführungszeichen, etwa `Suche im Web nach „nach“.`. Satzzeichen im Thema wie in `C++, Version 3.2` bleiben erhalten.

## Wenn etwas fehlt

Bei „Im Internet nach Polarlicht“ fehlt der Auftrag, bei „Suche im Web nach“ das Thema. JARVIS fragt lokal nach. Im Textchat erscheint die Rückfrage als Eingabehinweis (HTTP 422). Sprich den ganzen Auftrag noch einmal, zum Beispiel „Meine Anfrage lautet, suche im Internet nach Polarlicht.“ Diese Einleitung funktioniert im Browser nach vollständiger Stimmprüfung. Vor dem Versand prüft JARVIS bei Sprache einige bekannte Verwechslungen im Wortlaut. Bei „Polarlich“ oder „Bullerlicht“ bleibt die Suche lokal. Auch wenn der Erkenner sich sicher ist, fragt JARVIS nach, ohne das Wort zu ersetzen. Wiederhole die ganze Suche langsam oder tippe den beabsichtigten Begriff ein. Ein bloßes „Ja“ schickt keine aufgeschobene Anfrage ab. Unbekannte Verwechslungen kann diese begrenzte Prüfung übersehen.

Für lokale Projektunterlagen tippe `/wissen Orion`. Der Text „Suche im Projekt nach Orion“ führt zum Hinweis auf diesen Befehl. Gesprochen fragt derselbe Satz mit freigegebenem Projektwissen die lokalen Unterlagen ab. Verwende für private Angaben keine Websuche. Bei einer öffentlichen Suche sieht der Anbieter den Suchbegriff und die öffentliche IP-Adresse.

## Rechte prüfen

Die Statusfrage „Hast du Internetzugriff?“ wird lokal beantwortet. Bei ausgeschalteter Websuche nennt JARVIS nach erfolgreicher Stimmprüfung den abgeschalteten Dienst, auch wenn zugleich die persönliche Freigabe fehlt. Bei unbekannter Stimme bleiben Profilangaben verborgen.

Für die ausdrückliche Sprachsuche braucht die Person im aktuellen Projekt das Recht **Websuche** und mindestens Stufe 3 für Profil, Projekt, Sprache und Recherche. Die [automatische Sprachsuche](FREIGABEN.md) ist dann voreingestellt und je Person abschaltbar. Die [Anleitung zu den persönlichen Sprachrechten](JARVIS-8.5.md#websuche-für-die-stimme-einrichten) zeigt die Einstellungen. Ein Widerruf beendet die Freigabe. Bereits versandte Suchbegriffe lassen sich nicht zurückholen.
