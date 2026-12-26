# Lokalen Eingang anhalten

Der Dienst `entry` nimmt Browserverbindungen über den in [stack.yaml](../stack.yaml) an Loopback gebundenen Port an. Der einzige Weg zum Webdienst führt über den Unix-Socket `/socket/b1.sock`. Die Prüfung ausgehender Verbindungen bleibt aktiv.

Beim regulären Stopp mit `SIGTERM` oder bei einem Abbruch per `SIGINT` beendet der Python-Hauptprozess auch als PID 1 die Annahme neuer Verbindungen. Für jede Verbindung enden beide Kopierrichtungen. Bereits gepufferte Daten dürfen noch bis zu einer Sekunde abfließen. Danach wird eine blockierte Übertragung abgebrochen. Offene Anfragen und Streams können enden, bevor die gesamte Antwort angekommen ist. Nach dem Wiederanlauf die Seite neu laden und vor einem erneuten Auftrag den bisherigen Stand prüfen.

Die optionale Kamerabrücke entfernt beim Anhalten die Bereitschaftsdatei und schließt offene Verbindungen zu den festen Zielen. Der optionale Audio-Listener beendet seine Aufnahme- und Wiedergabeprozesse. Reagiert ein Kindprozess nach zwei Sekunden nicht, beendet der Listener ihn zwangsweise. Ein zweites Stoppsignal unterbricht das Aufräumen nicht. Ein Dienststopp ändert keine gespeicherten Freigaben. Zum dauerhaften Widerruf gelten die Hinweise zu [Sprachstationen](JARVIS-4.2.md) und [Kameras](PHASE-14.md).

## Isolierte Prüfung

Im vorbereiteten Web-Testcontainer ohne Netzwerk, Host-Mounts, Geräte oder veröffentlichte Ports die beiden Module mit `python -m unittest discover -s tests -p test_entry.py -v` und `python -m unittest discover -s tests -p test_shutdown.py -v` prüfen. Die Tests verwenden ausschließlich temporäre Testverbindungen und simulierte Audio- und Kameragegenstellen. Auf dem Host ist kein Start von B1 nötig.
