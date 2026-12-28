const words = {
    "Ziel auswählen":"Choose target",
    "Ausgewählt, bereits verbunden":"Selected, already linked","Auch betroffen":"Also affected",
    "Projekt geschlossen":"Project closed","Verknüpfte Ziele":"Linked targets","Quelle":"Source","Ziel":"Target",
    "Projekte":"Projects","Neues Projekt":"New project","Projekt öffnen":"Open project",
    "Kopie zum Ausprobieren":"Try a copy","Original öffnen":"Open original",
    "Änderungen werden sofort in der geöffneten Datei gespeichert.":"Changes are saved immediately in the open file.",
    "Projektdateien":"Project files","Hochladen":"Upload","Passwort (optional)":"Password (optional)",
    "Erstellen":"Create","Klassische Oberfläche":"Classic interface","Ab dem nächsten Start":"From the next start",
    "Menü":"Menu","Darstellung":"Appearance","Hell":"Light","Dunkel":"Dark","Suche":"Search",
    "Suchen …":"Search …","Gebäude":"Building","Gebäudestruktur":"Building structure","Ohne Raum":"Unplaced",
    "Aufklappen":"Expand","Zuklappen":"Collapse","Zurück":"Back","Schließen":"Close","Übersicht":"Overview",
    "Fixiert":"Pinned","Fixierung lösen":"Follow selection","Ansicht fixieren":"Pin view",
    "Teilansicht schließen":"Close pane","Arbeitsfläche teilen":"Split workspace","Geräte":"Devices","Gerät":"Device",
    "Gerät auswählen":"Select a device","Wähle ein Gerät im Gebäude.":"Choose a device in the building.",
    "Umbenennen":"Rename","Übernehmen":"Apply","Karten":"Cards","Liste":"List","Parameter":"Parameters",
    "Seite":"Page","Gruppenadressen":"Group addresses","Gruppenadresse":"Group address",
    "Teilnehmer":"Participants","Sendet":"Sends","Empfängt":"Receives","Ohne Namen":"Unnamed",
    "Was dieser Taster erreicht":"What this switch reaches","Verbindungen":"Connections","Verbinden":"Connect",
    "Trennen":"Disconnect","von":"of","belegt":"linked","Frei":"Free","Diagramm":"Diagram","Tabelle":"Table",
    "Einzeln":"Single","Gemeinsam":"Shared","Paarweise":"Pairs","Quellen":"Sources","Ziele":"Targets",
    "Alle":"All","Auswahl":"Selection","Objekt auswählen":"Choose object","Ohne Paar":"Unpaired",
    "Wähle Quelle und Ziel oder ziehe sie zueinander.":"Choose a source and target or drag one to the other.",
    "Wähle zuerst eine Quelle.":"Choose a source first.","Wähle Quelle und Ziel.":"Choose a source and target.",
    "Adressvergabe":"Address assignment","Assistiert":"Suggested","Vorhanden":"Existing","Neu":"New",
    "Vorschau":"Preview","Hinzufügen":"Add","Weitere Teilnehmer":"Other participants","Ändern":"Change",
    "Abbrechen":"Cancel","Verbindungen entfernen?":"Remove links?","Projekt prüfen":"Check project",
    "Rückgängig":"Undo","Wiederholen":"Redo","Wird geladen …":"Loading …","Keine Einträge":"No entries",
    "Nicht geladen":"Not loaded","Erneut laden":"Reload","Verbindung unterbrochen":"Connection lost",
    "Verbindung wiederhergestellt":"Connection restored",
    "Das Projekt wurde geändert. Bitte prüfe deine Auswahl erneut.":"The project changed. Please review your selection again.",
    "info":"Info","warning":"Warning","error":"Error"
}
const severity={info:"Hinweis",warning:"Warnung",error:"Fehler"}
export function language(code) {
    document.documentElement.lang=code.toLowerCase().startsWith("de")?"de":"en"
}
export function t(key) {
    return (document.documentElement.lang==="de"?severity:words)[key]??key
}
export function count(n,one,many) {
    const singular=new Intl.PluralRules(document.documentElement.lang).select(n)==="one"
    const noun=one==="Teilnehmer" && singular && document.documentElement.lang==="en"?"Participant":t(singular?one:many)
    return n+" "+noun
}
