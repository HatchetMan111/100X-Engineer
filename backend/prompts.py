"""Der 100x-Workflow als Prompt – die Methode, die das Original-Skill beschreibt.

Aus einem Satz Brief wird ein vollständiger Auftrag: Ziel, Regeln, die sechs
Eigenschaften pro Block, die acht Schritte und die harte Prüfung, die nicht
brechen darf. Der Agenten-Befehl des Benutzers bekommt diesen Text.
"""

from __future__ import annotations

MODES = {
    "100x": "Normaler Lauf: bauen, polieren, testen, zweites Modell reviewt.",
    "100x-mockup": "Schneller erster Eindruck. Nur der Moment muss laufen, kein Review.",
    "100x-solo": "Alles in einem Chat, ohne Subagenten und ohne zweites Modell.",
    "100x-overnight": "Langer Lauf über Nacht, trifft Entscheidungen selbst und protokolliert sie.",
    "100x-judge": "Nur reviewen, nichts Neues bauen.",
}

SIX = """State:        Was kann existieren (Zustände, die das Modell kennt).
Transitions:  Wie es sich ändern kann (jede erlaubte Übergangsart).
Preconditions: Wann ein Schritt erlaubt ist.
Postconditions: Was nach einem Schritt wahr sein muss.
Invariants:   Was immer gilt, auch über mehrere Schritte.
Liveness:     Was irgendwann passieren muss – und was das voraussetzt."""

STEPS = """1. Plan:      Auftrag in Blöcke zerlegen, pro Block die sechs Eigenschaften.
2. Core:      Das riskanteste Stück zuerst bauen, solange der Plan noch offen ist.
3. Build:     Erste Version plus die wahrscheinlich nächsten Wünsche.
4. Polish:    Layout und Details; nach jedem Durchgang Screenshots prüfen.
5. Test:      Die eine Sache testen, die den Auftrag ruinieren würde – und erst
               zeigen, dass der Test einen eingebauten Fehler auch findet.
6. Review:    Zweites Modell reviewt Code und Screens; jeder Fund wird gefixt
               oder begründet abgelehnt.
7. Finish:    Belege prüfen, bevor der Report geschrieben wird.
8. Report:    Ergebnis, Screenshots, offene Punkte."""

RULES = """- Impressive first: In 60 Sekunden muss man etwas fühlen.
- Ein Satz für den Moment, der jemanden sagen lässt: will ich haben.
- Optionen an Geschmacks-Gabeln: beide bauen, bessere als Default.
- Keine grauen Kästen, keine Emoji-Icons, keine Platzhalter.
- Kurz schreiben, aber keine Fakten weglassen: Fehler, Trade-offs, Zahlen.
- Nichts auf dieser Maschine mit Ton abspielen.
- Am Ende: Was sich geändert hat, was fehlschlägt, was offen bleibt."""


def expand(brief: str, mode: str = "100x", project: str = "") -> str:
    brief = (brief or "").strip() or "Ein kleines, nützliches Werkzeug."
    mode_text = MODES.get(mode, MODES["100x"])
    return f"""Du arbeitest im Projektordner {project or '.'} nach der 100x-Methode.

## Auftrag
{brief}

## Modus
{mode_text}

## Vorgehen – diese acht Schritte
{STEPS}

## Die sechs Eigenschaften, pro Block
{SIX}

## Regeln
{RULES}

## Was am Ende im Projekt liegen muss
- Die fertige App, die man starten kann (npm run dev oder python …).
- Ein Test für die eine Sache, die nicht brechen darf, inkl. Nachweis, dass
  der Test einen absichtlich eingebauten Fehler findet.
- Screenshots in mehreren Breiten (Desktop, Tablet, Mobil) unter
  .100x/screens/.
- Ein Report .100x/REPORT.html mit: dem Moment, dem Test, den Ergebnissen
  und allem, was offen ist.

Schreibe deine Entscheidungen in .100x/decisions.tsv, damit niemand raten muss.
Arbeite jetzt. Keine Rückfragen, wenn der Auftrag klar genug ist."""