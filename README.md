# Jammerlappen-Engine 1.0.0

> Inoffizielles Hilfsprogramm. Nicht vom Verlag Denkriesen erstellt oder unterstützt.

## Herunterladen und spielen
1. Rechts auf dieser Seite unter **Releases** die Datei `Jammerlappen_Engine_1.0.0.zip` herunterladen.
2. Entpacken und der Datei [ANLEITUNG.txt](ANLEITUNG.txt) folgen.

Fehler gefunden? Siehe [FEEDBACK.md](FEEDBACK.md).

## Technisches
Entscheidungshilfe für das Kartenspiel Jammerlappen. Python 3.9+, keine Zusatzpakete
(das Fenster braucht tkinter).

- Spielen: `ANLEITUNG.txt`, Start mit `python app.py`
- Tests: `python test_engine.py`
- Einbinden: `engine.py` kopieren oder `pip install .`

```python
import engine
g = engine.Game(["Ich", "Ben"], [2, 7, 11], [[3, 4, 6], [1, 5, "WD"]])
for quote, zug in engine.best_moves(g, seconds=2):
    print(engine.describe(zug), quote)   # quote ist None bei nur einem Zug
g.play(0, "H", 7)                         # ValueError bei ungültigem Zug
g.hand[0][g.hand[0].index(None)] = 9      # gezogene Karte eintragen
g.check_counts()
```

## Verträge
- Ungültige Eingaben: `ValueError`, Spielstand unverändert.
- `best_swaps()` gibt `[]` zurück, wenn schon getauscht wurde.
- `seconds` ist die Obergrenze der Zugbewertung; `odds()` hat kein Zeitlimit.
- `seed` ist nur wiederholbar, wenn der Rechner `seconds * SEEDED_PER_SECOND` (150/s)
  Simulationen rechtzeitig schafft, bei gleicher Python-Version und gleichem Spielstand.
- Die Reihenfolge der Empfehlungen kann durch die Vorausschau von den Quoten abweichen.

## Grenzen
- Quoten sind Schätzungen aus Simulationen, keine Garantie.
- Aktionskarten-Aufteilung (DP 2, RW 3, AU 3, WD 2, NS 2) ist eine Annahme.
- Regelauslegungen stehen in `ANLEITUNG.txt`.
