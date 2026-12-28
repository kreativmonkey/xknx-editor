# Umsetzungsplan: vom Prototyp zur testbaren Oberfläche

Grundlage ist das [Bedienkonzept](./Bedienkonzept.md). Ziel der ersten Fassung: Das eigene Projekt im Browser und in Home Assistant öffnen, Räume und Geräte ansehen, Verbindungen mit Vorschau ändern und rückgängig machen.

## Technik

- **Echte Weboberfläche ohne ImGui.** HTML, CSS und JavaScript des Prototyps bilden die Grundlage. Es gibt keinen Build-Schritt und keine Inhalte aus dem Internet.
- **Eigene App `apps/editor-concept`**, auswählbar mit `--interface=concept`. Sie nutzt dieselben Dienste, Projektdateien und Prüfungen wie die klassische Oberfläche.
- **Feste Schnittstelle** in `contract.py`. Die Seite rechnet nichts Fachliches selbst. Gruppierung, Vorschau und Prüfung liegen auf dem Server.
- **Mehrere Zugriffe gleichzeitig.** Jede Änderung nennt den Projektstand, auf dem sie beruht. Hat inzwischen jemand anderes etwas geändert, auch über MCP, wird sie nicht ausgeführt und die Seite lädt neu.

## Entscheidungen zu offenen Punkten des Konzepts

| Frage | Festlegung für die erste Fassung |
|---|---|
| Was ist eine „Wippe“, was ein „Kanal“? | Der Kanal der Herstellerapplikation, sonst Modul oder Parameterseite. Ohne sichere Zuordnung bleibt der Herstellertext stehen. |
| Schaltbefehl oder Status? | Aus Flags, Datenpunkttyp und Funktionstext zusammen. Passt das nicht eindeutig, muss die Person wählen. |
| Adresse „Assistiert“ | Vorhandene Adresse des Ziels wiederverwenden, sonst die nächste freie vorschlagen. Immer mit Bestätigung. |
| Adresse „Automatisch“ | Zurückgestellt, bis Regeln aus dem Test vorliegen. |
| Diagramm, Tabelle oder Matrix? | Diagramm und Tabelle. Die Matrix folgt, wenn der Test sie bestätigt. |
| „Im Raum testen“ | Der Prototyp simuliert nur Beispielgeräte. Mit echten Geräten zeigt die Ansicht, welche Objekte ein Tastendruck laut Projekt erreicht. Verhalten im Gerät sagt sie nicht voraus. |
| Fixieren und Teilen | Zwei Bereiche nebeneinander, je Bereich Folgen oder Fixieren. Freies Andocken folgt später. |

## Sicherheit beim Ausprobieren

- Diese Oberfläche baut keine Busverbindung auf und bietet kein Programmieren an.
- Beim Öffnen steht „Kopie zum Ausprobieren“ neben „Original öffnen“. Die Kopie ist vorausgewählt.
- Änderungen werden wie bisher sofort in der geöffneten Datei gespeichert und lassen sich rückgängig machen.
- Der Weg zurück zur klassischen Oberfläche ist immer im Menü. Er gilt ab dem nächsten Start.

## Etappen

1. **Testfassung.** Projekt öffnen, Gebäudebaum, Raum- und Geräteansicht, Parameter, Gruppenadressen, Suche, Verbinden und Trennen mit Vorschau, Rückgängig, hell und dunkel, Smartphone.
2. **Test am eigenen Projekt**, danach in Home Assistant. Grundlage sind die Aufgaben aus dem Bedienkonzept.
3. **Projektaufbau.** Neues Gebäude, Räume, Geräte aus dem Katalog, Matrix, automatische Adressen, je nach Ergebnis des Tests.
4. **Bus.** Programmieren mit Vorschau, Live-Werte, Zustände aus Home Assistant.

Herstellerspezifische Werkzeuge wie DALI-Inbetriebnahme oder Displayeditoren bleiben vorerst in der klassischen Oberfläche.

## Fertig ist die Testfassung, wenn

- ein Projekt mit 300 Geräten flüssig bedienbar ist (Ansicht wechseln unter 300 ms, sobald die Produktdaten geladen sind),
- jede Änderung vor dem Speichern alle weiteren Teilnehmer der Adresse nennt,
- eine abgelehnte oder veraltete Änderung nichts am Projekt ändert,
- alle Wege ohne Ziehen, per Tastatur und bei 400 Pixeln Breite funktionieren,
- sie unter dem Unterpfad von Home Assistant läuft und nur angemeldete Personen zulässt.
