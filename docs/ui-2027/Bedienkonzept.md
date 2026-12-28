# xknx-editor 2027 · Bedienkonzept für Desktop und Smartphone

**Entwurf 0.4 · Diskussionsgrundlage**

Öffne [xknx-prototyp.html](./xknx-prototyp.html) lokal im Browser. Der Prototyp läuft ohne Installation und ohne Verbindung zum KNX-Bus.

Eine Person steht im Wohnzimmer und möchte die Tasten an der Tür anders belegen. Eine zweite richtet am Schreibtisch vier Lichtkreise in einem Zug ein. Beide sollen vor dem Speichern erkennen, welche Taste welches Licht schalten wird und welche anderen Bedienstellen die Änderung betrifft.

## Was im Entwurf feststeht

Die Oberfläche nutzt vorhandene KNX-Projekt- und Produktdaten. Wer einen Taster einrichtet, kann direkt mit den verfügbaren Kommunikationsobjekten arbeiten. Eine zweite Beschreibung der Gebäudefunktionen ist dafür entbehrlich. Bei unklarer Bedeutung bleibt die Herstellerbezeichnung sichtbar.

**Ein Projekt, mehrere Perspektiven.** Raum, Gerät, Topologie, Parameter, Kommunikationsobjekt, Gruppenadresse und Verbindung bieten unterschiedliche Zugänge zu denselben Daten. Von der Taste führt ein direkter Weg zur verknüpften Gruppenadresse und zu ihren Teilnehmern. Beim Zurückgehen bleiben Auswahl, Filter und Position erhalten.

**Freundlicher Einstieg.** Ein helles, ruhiges Layout zeigt die nächste mögliche Handlung an konkreten Objekten. Der Dark Mode bietet dieselben Funktionen und dieselbe Anordnung. Text und Symbole kennzeichnen Auswahl, Warnungen und Änderungen auch unabhängig von der Farbe. Technische Details wie Objektnummern, Datenpunkttypen und Flags sind bei Bedarf einsehbar.

## Arbeitsfläche und Navigation

Auf dem Desktop bündelt eine schmale seitliche Leiste globale Aktionen wie Suche und Ansichtswechsel. Die gesamte Höhe steht den Arbeitsbereichen zur Verfügung. Ein zusätzlicher globaler Kopfbereich entfällt. Auch die Gebäudenavigation ist eine Ansicht, die sich verschieben und schließen lässt.

Tabs lassen sich umsortieren und in einen anderen Bereich ziehen. Die Arbeitsfläche lässt sich nebeneinander und übereinander teilen. Eine Vorschau öffnet sich über der Arbeit und lässt sich schließen, ohne die Auswahl zu verlieren. Häufig benötigte Inhalte lassen sich als Tab öffnen.

### Folgen und Fixieren

Jeder kontextabhängige Tab zeigt seine Perspektive, das betrachtete Objekt und seine Bindung. **Folgen** übernimmt die jeweils passende Auswahl. **Fixieren** hält das aktuelle Objekt fest. Unabhängige Ansichten wie der Gebäudebaum bleiben bestehen.

Bei einem Vergleich bleibt die linke Parameteransicht auf dem Taster am Eingang fixiert. Rechts folgt eine zweite Ansicht der Auswahl im Gebäude. Wer dort den Taster am Sofa auswählt, sieht beide Belegungen nebeneinander. Das Lösen der Fixierung übernimmt wieder die aktuelle Auswahl.

### Suche

Die Suche ist aus jeder Ansicht erreichbar. Sie findet Räume, Geräte, Parameter, Kommunikationsobjekte, Gruppenadressen und Aktionen. Sie toleriert Tippfehler und vertauschte Suchbegriffe. Ein exakter Treffer für eine physikalische Adresse oder Gruppenadresse steht an erster Stelle. Treffer zeigen ihren Typ und genügend Kontext, um gleichnamige Einträge zu unterscheiden.

## Verbindungen bearbeiten

Ein Kommunikationsobjekt ist der Ein- oder Ausgang eines Geräts, über den es zum Beispiel einen Schaltbefehl sendet oder empfängt. Die Oberfläche darf dafür eine verständliche Kurzform wie „Wippe 1 schaltet das Deckenlicht“ verwenden. Die beteiligte Gruppenadresse und alle weiteren Teilnehmer bleiben erreichbar.

### Vom Ziehen bis zur Übernahme

1. Eine oder mehrere Quellen auswählen. Beim Ziehen werden mögliche Ziele hervorgehoben. Auswählen und anschließendes Antippen des Ziels bietet denselben Weg auf dem Smartphone und per Tastatur.
2. Beim Ablegen auf einem Gerät oder Kanal die verfügbaren Objekte prüfen. Bei Mehrdeutigkeit die möglichen Ziele mit ihrer Funktion anzeigen. Ein übereinstimmender Datenpunkttyp allein reicht für eine automatische Wahl nicht aus.
3. In der Vorschau Quelle, Ziel, neue oder vorhandene Gruppenadresse und betroffene weitere Teilnehmer zeigen. Die Zuordnung lässt sich korrigieren oder vollständig verwerfen.
4. Eine bestätigte Mehrfachänderung als einen Schritt im Projekt speichern. Rückgängig stellt die vorherigen Zuordnungen zusammen wieder her. Die Übertragung an reale Geräte ist ein eigener, erkennbarer Vorgang.

### Drei Wege zur Gruppenadresse

- **Assistiert als Standard.** Der Editor schlägt die Wiederverwendung einer passenden Adresse oder eine freie Adresse vor. Die Person prüft und bestätigt den Vorschlag.
- **Manuell.** Die Person legt die Adresse selbst fest und ordnet die Kommunikationsobjekte ausdrücklich zu.
- **Automatisch.** Nach bewusst gewählten Regeln übernimmt der Editor eindeutige Fälle. Bei Konflikten oder unklaren Auswirkungen hält er an und fragt nach. Die genauen Regeln sind noch festzulegen.

### Mehrere Verbindungen gleichzeitig

**Paarweise.** Vier Wippen sollen vier verschiedene Lichtkreise schalten. Die Vorschau zeigt vier einzeln korrigierbare Paare und deren Adressen. Wenn die Auswahl unterschiedlich lang ist, kennzeichnet der Editor die übrigen Elemente.

**Gemeinsam.** Zwei Taster bedienen dasselbe Licht oder ein Zentralbefehl erreicht mehrere Aktorkanäle. Die Vorschau nennt alle betroffenen Teilnehmer der gemeinsamen Adresse. Die Wahl zwischen paarweiser und gemeinsamer Zuordnung bleibt ausdrücklich sichtbar.

**Grenzfall.** Zwei Taster senden auf dieselbe Gruppenadresse. Wer einen weiteren Aktorkanal dieser Adresse zuordnet, kann das Verhalten beider Taster verändern. Vor dem Speichern muss erkennbar sein, welcher zusätzliche Taster betroffen ist. Beim Entfernen einer Zuordnung muss der Editor benennen, welches Objekt er von welcher Adresse trennt.

## Schnelle Änderungen vor Ort

Auf schmalen Bildschirmen steht eine Ansicht im Vordergrund. Zurück führt zum vorherigen Kontext. Ein typischer Ablauf ist, den Taster über die Suche zu finden, eine Wippe anzutippen, das neue Ziel zu wählen und die Änderung zu prüfen. Der Wechsel zwischen Ansichten erhält die begonnene Auswahl. Keine Aufgabe setzt eine Maus oder eine Geste ohne sichtbare Alternative voraus.

## Vom leeren Projekt zum ersten Licht

Der Prototyp öffnet das Wohnzimmer im Beispielprojekt „Haus Lindenweg“. Auf jeder Gerätekarte führen **Parameter** und **Verbinden** direkt zur jeweiligen Aufgabe. Die Liste zeigt dieselben Geräte in kompakter Form.

1. Wähle **Neues Projekt** und gib dem Projekt einen Namen. Lege nacheinander Gebäude, Etage und Raum an. Das Plus neben einem Eintrag ergänzt die jeweils nächste Ebene.
2. Öffne im Raum **Gerät hinzufügen**. Wähle im Produktkatalog einen Tastsensor und anschließend einen Schaltaktor. Prüfe bei beiden den Zielraum und die vorgeschlagene physikalische Adresse. Der Stift neben dem Gerätenamen öffnet diese Angaben erneut.
3. Stelle unter **Parameter** für Wippe 1 „Einschalten“ ein. Wähle am Aktor für Kanal A „Treppenlicht“ und eine Nachlaufzeit von fünf Sekunden.
4. Öffne am Taster **Verbinden**. Ordne Wippe 1 dem Deckenlicht zu, prüfe die Gruppenadresse und bestätige mit **Übernehmen**.
5. Drücke unter **Im Raum testen** die erste Wippe. Das Deckenlicht sollte auf „Ein“ wechseln und nach fünf Sekunden wieder ausgehen. **Projekt prüfen** zeigt alle Zuordnungen und noch freie Wippen.

### Lichter in mehreren Räumen schalten

Öffne im Beispielprojekt „Haus Lindenweg“ beim **Taster Eingang** die Ansicht **Verbinden**. Die beiden Filter arbeiten unabhängig voneinander. Mit **Alle Taster** und **Alle Aktoren** siehst du auch die Geräte in der Küche. Der Raum hilft beim Suchen und schränkt die Verbindungen nicht ein.

**Zwei Lampen an einer Wippe.** Wähle **Mehrere Lichter** und am Taster Eingang die freie **Wippe 3**. Markiere **Deckenlicht** im Wohnzimmer und **Küchenlicht** in der Küche. Wähle **Umschalten** und bestätige mit **Übernehmen**. Unter **Im Raum testen** schaltet Wippe 3 beide Lampen gemeinsam. Ist nur eine an, schaltet der erste Druck beide ein und der nächste beide aus.

**Alle Lichter ausschalten.** Öffne am selben Taster erneut **Mehrere Lichter** und wähle **Wippe 4**. Stelle unter **Tastendruck** den Befehl **Ausschalten** ein. Wähle bei den Lichtkreisen **Alle** und prüfe die acht markierten Ziele. Mit **Übernehmen** speicherst du die Zuordnung. Auch ein zweiter Druck lässt die Lampen aus. Später hinzugefügte Lichtkreise musst du ausdrücklich ergänzen.

**Einzelbedienung bleibt erhalten.** Die ausgewählten Kanäle hören zusätzlich auf eine gemeinsame Gruppenadresse. Drücke am Eingang erst Wippe 4 und dann Wippe 1. Nur das Deckenlicht geht an. Wenn mehrere Taster dieselbe Gruppe bedienen und du die Auswahl für einen davon änderst, behalten die übrigen Taster ihre bisherige Zuordnung.

**Umfang der Simulation.** Der Katalog enthält zwei Beispielprodukte. Jeder Aktorkanal erhält im Entwurf eine eigene Gruppenadresse. Schaltzustände und Zeitverhalten werden lokal simuliert. Über das Projektmenü lässt sich zwischen Entwürfen wechseln. Beim Neuladen gehen die Änderungen verloren.

## Was der Prototyp klären soll

Der Prototyp zeigt dieselben Verbindungen in drei Ansichten. Im Diagramm verzweigen sich die Linien einer Wippe zu den gewählten Lichtkreisen. Die Tabelle listet die Ziele je Wippe auf. In der Matrix lässt sich jede Zuordnung am Schnittpunkt von Wippe und Kanal ändern. Ob die Matrix eine eigene dauerhafte Ansicht erhält, ist offen.

**Aufgaben für eine erste Erprobung**

- Finde über „schltaktr“ den Schaltaktor und über eine genaue Adresse den zugehörigen Eintrag. Ist bei jedem Treffer klar, was sich öffnet?
- Ordne vier Wippen vier Lichtkreisen zu, tausche zwei Ziele und prüfe das Ergebnis. Welche Darstellung macht eine versehentliche Vertauschung am deutlichsten?
- Fixiere eine Ansicht und wechsle das ausgewählte Gerät. Ist vorhersehbar, welche Ansicht sich ändert?
- Ändere auf dem Smartphone die Zuordnung einer Taste ohne Ziehen. Brich einmal ab und mache eine bestätigte Änderung wieder rückgängig.
- Wechsle zwischen heller und dunkler Darstellung. Bleiben die aktuelle Auswahl und die noch ausstehenden Änderungen erkennbar?

**Auswertung.** Pro Aufgabe festhalten, ob sie ohne Hilfe gelang, wo jemand zögerte und welche Wirkung vor der Bestätigung erwartet wurde. Die Rückmeldungen entscheiden über die Standardansicht und den Umfang der Matrix.

### Nächster Test mit echten Gerätedaten

Lade die Produktdaten eines Tasters und zweier Aktoren mit unterschiedlichen Applikationen. Prüfe an einer Wippe, welche Kommunikationsobjekte bei den jeweiligen Parametereinstellungen verfügbar sind. Lässt sich der Schaltbefehl eindeutig von der Statusrückmeldung unterscheiden? Zeigt die Vorschau, welche Kanäle den Befehl empfangen können und weshalb andere ausscheiden?

Wiederhole die gemeinsame Zuordnung mit diesen Geräten. Wenn der Taster erst nach einer Parameteränderung „Ausschalten“ senden kann, soll der Editor direkt zum betreffenden Parameter führen. Prüfe anschließend, ob vorhandene Zuordnungen noch gültig sind. Für diesen Test reichen zunächst die Produktdaten und ein Projekt ohne Busverbindung.

## Bewusst zurückgestellt

Eine automatische Umparametrierung von Herstellerapplikationen bleibt eine spätere Option. Für den ersten Entwurf stehen ausschließlich die durch die aktuelle Parametrierung verfügbaren Objekte zur Auswahl. Vorschläge dürfen keine Geräteparameter stillschweigend verändern. Auch Regeln für die automatische Adressvergabe und die Behandlung unvollständiger Produktdaten brauchen vor der Umsetzung eigene Prüffälle.
