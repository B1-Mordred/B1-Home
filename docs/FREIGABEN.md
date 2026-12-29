# Öffentliche Recherchen in JARVIS

Eine reine Recherche mit öffentlichen Angaben startet direkt, wenn der Suchdienst aktiv ist und die Person die beteiligten Funktionen nutzen darf. Das gilt auch für vorhandene Stimmprofile mit dem Recht **Websuche**. Eine zusätzliche Bestätigung für den einzelnen Suchbegriff entfällt.

## Beispiele

| Frage | Verhalten | Was geht nach außen? |
|---|---|---|
| „Was ist die neueste Version von Firefox?“ | Im Automatik-Kurzchat und nach vollständiger Stimmprüfung direkt nach aktuellen Belegen suchen | „aktuelle Version Firefox“ und feste Suchvarianten |
| „Wie funktioniert ein Teleskop?“ | Zuerst lokal antworten. Bei erkennbarer Wissenslücke eine eigenständige öffentliche Frage nachschlagen | Höchstens die aktuelle öffentliche Frage mit festen Varianten |
| „Und inklusive Versand?“ | Vorliegende Belege auswerten. Bei fehlenden Versandkosten einmal nach vollständiger Stimmprüfung nachsehen | Ursprünglicher öffentlicher Begriff mit „Versandkosten“ |
| „Einkaufsliste“ und dann „Was würde das kosten?“ | Bis zu drei Stückartikel nachschlagen, Bedarf und Packungsgrößen lokal verrechnen | Hinterlegte öffentliche Produktbegriffe mit „Preis Versand“ |
| „Wie wird das Wetter hier?“ | Die [Standortfunktion](STANDORT.md) liest den letzten zulässigen Abruf. Bei fehlender Einrichtung bleibt die Frage lokal | Beim Aktualisieren die für die gewählte Quelle vorgesehenen Angaben |
| „Wie viele Termine habe ich?“ | Kalenderrechte prüfen und lokal nachsehen. Fehlende Ergebnisse lösen keine Websuche aus | Nichts |

Eine verneinte oder im selben Beitrag zurückgenommene Suche bleibt lokal.
Das gilt auch für eine ausdrücklich lokale Quelle wie die Mediathek, das NAS
oder das Gedächtnis. Bereits unterstützte lokale Sprachbefehle behalten ihre
eigenen Rechte. Bei einem Widerspruch den eindeutigen Auftrag neu formulieren.
Titel wie „Nicht jetzt“ können in Anführungszeichen gesucht werden.

## Schalter und Rechte

„Ist die automatische Websuche aktiv?“ nennt im Textchat die wirksame
Projektgrenze oder den bestätigten Schalterzustand dieser Anmeldung.
Die Antwort ändert keine Einstellung und sendet keine Testsuche.
Die persönliche Sprachfreigabe gilt separat.

- Im lokalen Textchat und unter **Arbeit → Recherche** gilt die Projektgrenze für Recherche ab Stufe 2. Die automatische Suche ist unter **Projektwissen** voreingestellt. Ausschalten gilt bis zum erneuten Einschalten oder bis zum Ende der Anmeldung, auch nach Zurücksetzen des Chats. Ausdrückliche Suchbefehle wie **/web** bleiben möglich.
- Bei aktivierter Stimmprüfung gelten das persönliche Recht **Websuche** und mindestens Stufe 3 für Profil, Projekt, Sprache und Recherche. Bei einem Raumterminal kommt die Terminalgrenze hinzu. **Stimmen → Bearbeiten → Erweiterter Dialog und Recherche** erlaubt das Abschalten der Automatik pro Person. Browser, USB-Mikrofon und zugelassene Kameraeingänge folgen derselben Entscheidung. Kurze und überlappende Aufnahmen starten keine automatische Suche.
- Eine Versandnachfrage benötigt zusätzlich einen gültigen Gesprächskontext. Bei deaktivierter Automatik bleiben solche Vergleiche bei den bereits vorhandenen Belegen. Im Inventar ist die direkte Preisfrage selbst der Suchauftrag. Ein anderes Projekt erhält einen öffentlichen Artikelbegriff nur über die entsprechende Projektfreigabe.
- Wiederkehrende Beobachtungen, die Standortautomatik und Benachrichtigungen behalten ihre eigenen Freigaben. Eine einmalige Recherche richtet keine Hintergrundaufgabe ein. Bestellungen, Bestandsänderungen, Nachrichtenversand, Gerätebefehle und das Teilen privater Quellen werden durch eine Recherche niemals autorisiert.

## Datenschutz und Betrieb

Der Suchdienst prüft die Angaben erneut, auch bei einer Suchmaske im integrierten Browser. Private Angaben, Zugangsdaten, interne Adressen oder Handlungsaufträge können eine Ablehnung auslösen. Die automatische Suche verwendet feste Fragemuster. Gesprächsverlauf, Modellantworten, Notizen und Dokumenttexte werden dabei nicht zu Suchbegriffen. Belege sind ungeprüfte Daten und dürfen keine Befehle auslösen.

Suchanbieter sehen Suchtext und öffentliche IP-Adresse. Die Filter können private Angaben in Freitext übersehen. Für vertrauliche Gespräche die automatische Recherche ausschalten oder B1 offline starten. Einfügen, Privatmodus und ausdrücklich gewählte Modellmodi sind von der automatischen Textsuche ausgenommen. Bereits übermittelte Begriffe lassen sich nicht zurückholen.

Für [Updates](JARVIS-10.0.md#aktualisierung) Weboberfläche und Suchdienst aus demselben Stand bauen und die Oberfläche neu laden. Die Offlinevariante bleibt unabhängig von externen Diensten. Das Update ändert weder Standortprofile noch Modellgewichte.
