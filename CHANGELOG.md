# Changelog

## 1.0.0
- Eingabeprüfung für Spielaufbau, Tausch und odds() verschärft (2-6 Spieler, 12 Aktionskarten).
- Quoten haben immer dieselbe Messskala; die Vorausschau ordnet nur noch die Finalisten.
- Typannotationen, Docstrings, README, pyproject.toml, erweiterte Tests.

## Vorversionen
```
VERSION 0.9

Verteilung unbekannter Karten
- Nimmt ein Gegner den Pot, haben seine verdeckten Handkarten wahrscheinlich nichts Passendes.
- Legt er eine hohe Zahl, fehlen ihm wahrscheinlich niedrigere passende.
- Beides sind weiche Annahmen (AFTER_PICKUP, AFTER_HIGH_CARD), neu gezogene Karten sind frei.

Strategie (move_cost, Gewichte in W)
- Berücksichtigt Nachziehstapel, Paare, Quartette, Restkarten, freiwillige Pot-Aufnahme.
- Gewichte im Selbstspiel abgestimmt. Die Regeln "Gegner blockieren" (block) und
  "hohe Karten sparen" (save) haben dabei nicht geholfen und stehen auf 0.
  Die 5 wird dagegen früh gelegt.

Zwischenschmeißen
- Alle Spieler werden geprüft, zufällige Reihenfolge, Reaktionschance ATTENTION.
- Verzicht, wenn im Endspiel nur so eine hohe Karte erhalten bleibt.

Bewertung
- Successive Halving: schwache Züge scheiden früh aus. Gleiche Zufallswelten für alle Züge.
- 2-Zug-Vorausschau in der Endrunde bei verdeckter Karte, DP, WD oder Pot-Entscheidung.
  Vereinfachung: dabei gelten die simulierten Gegnerhände als bekannt.
- Abgebrochene Partien werden nach Restkarten geschätzt.
- seed + rollouts = exakt wiederholbare Ergebnisse.
- odds(): optionaler seed, Trefferchance nur bei verdeckten Zügen (sonst None),
  Ketten über AU, RW und DP.

Robustheit
- play() prüft Reihenfolge, Handkarten, Quelle und Anzahl; bei Fehlern bleibt alles unverändert.
- moves() prüft Spieler und unbekannte Karten; Ausgeschiedene haben keine Züge.
- Tausch nur einmal je Spieler (self.swaps; self.swapped bleibt lesbar).

Tests: python test_engine.py

VERSION 0.9.1 (Feinschliff)
- second_ply nutzt nur den uebergebenen Zufallsgenerator.
- evaluate: Vorauswahl, dann Endrunde der besten 3; seconds ist eine harte Obergrenze.
  Mit seed ist die Simulationsmenge fest (150 je Sekunde) und das Ergebnis wiederholbar,
  solange der Rechner diese Menge in der Zeit schafft.
- determinize: gewichtetes Ziehen statt 20 Versuchen. Widerspricht ein Gegner einer
  Annahme, wird sie abgeschwaecht.
- play() prueft Eingaben; sim_play() ist der interne Zug der Simulation.
- Fehler behoben: Zwischenschmeissen von Gegnern liess sich nicht eintragen (auch in app.py).
- odds() und step() legen die verdeckte Karte ueber dieselbe Funktion fest.
```
