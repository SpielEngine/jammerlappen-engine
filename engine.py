"""Jammerlappen-Engine 1.0.0: Spielregeln und Entscheidungslogik (Monte-Carlo-Simulation).

Konventionen
    Karte: int 1..11 oder Aktionskürzel aus ACTIONS. None = unbekannte Karte.
    Spieler 0 ist der Nutzer. Zug (Move): (Quelle, Karte, Anzahl) mit Quelle
    "H" Hand, "O" offen, "V" verdeckt, "P" Pot nehmen.
Fehlervertrag
    Ungültige Eingaben lösen ValueError aus; der Spielstand bleibt dann unverändert.
    Interne Simulationsfunktionen (sim_play, pickup, step, interject) prüfen Züge
    nicht und sind nur für determinisierte Welten bzw. Züge aus moves() gedacht.
Threads
    Ein Game-Objekt darf nicht gleichzeitig aus mehreren Threads verändert werden.

API und Änderungen: README.md und CHANGELOG.md.
"""
from __future__ import annotations

import copy
import math
import random
import time
from typing import Any, Callable, Optional, Sequence, TypeVar, Union

__version__ = "1.0.0"

Card = Union[int, str]
Move = tuple[str, Any, int]  # Karte: Card, bei "P"/"V" None
Option = TypeVar("Option")

ACTIONS = ["DP", "RW", "AU", "WD", "NS"]
NAMES = {"DP": "Dein Problem", "RW": "Richtungswechsel", "AU": "Aussetzen",
         "WD": "Weg damit", "NS": "Neustart"}
# Die Spielanleitung nennt nur die Gesamtzahl (12), nicht die Aufteilung. Diese
# Aufteilung ist eine Annahme der Engine; abweichende Werte: Game(..., actions=...).
DEFAULT_ACTIONS = {"DP": 2, "RW": 3, "AU": 3, "WD": 2, "NS": 2}
# Wie sicher schliesst man aus einem Verhalten auf fehlende Karten? (weiche Annahmen)
AFTER_PICKUP = 0.85     # Pot aufgenommen: hatte wohl nichts Passendes
AFTER_HIGH_CARD = 0.35  # hohe Zahl gelegt: hatte wohl keine niedrigere passende
ATTENTION = 0.85        # Reaktionschance beim Zwischenschmeissen


def label(card: Card) -> str:
    """Anzeigename einer Karte."""
    return NAMES.get(str(card), str(card))


def make_deck(n: int, actions: dict[str, int]) -> dict[Card, int]:
    """Kartenbestand für n Spieler. Bei n=2: je Zahl 3, ohne RW und AU. KeyError bei fehlender Aktion."""
    deck: dict[Card, int] = {v: (3 if n == 2 else 4) for v in range(1, 12)}
    for a in ACTIONS:
        deck[a] = 0 if (n == 2 and a in ("RW", "AU")) else actions[a]
    return deck


class Game:
    """Spielstand. Öffentlich lesbar: names, n, deck, hand, opn, hid, pile, pot, gone,
    out, turn, dir, top, down, lacks, swaps."""

    def __init__(self, names: list[str], my_hand: list[Card], open_cards: list[list[Card]],
                 starter: int = 0, actions: Optional[dict[str, int]] = None) -> None:
        """Neues Spiel nach dem Austeilen (2-6 Spieler). ValueError bei ungültigen Angaben."""
        self.names = names
        # Kartenlisten enthalten Card oder None (unbekannt)
        self.hand: list[list[Any]]
        self.opn: list[list[Any]]
        self.hid: list[list[Any]]
        self.pile: list[Any]
        self.pot: list[Any]
        self.gone: list[Any]
        self.out: list[int]
        self.run: tuple[Any, int]
        self.top: Any
        self.n = n = len(names)
        actions = DEFAULT_ACTIONS if actions is None else actions
        if not 2 <= n <= 6:
            raise ValueError("Jammerlappen ist für 2 bis 6 Spieler.")
        if set(actions) != set(ACTIONS) or min(actions.values()) < 0 or sum(actions.values()) != 12:
            raise ValueError("Es müssen alle fünf Aktionskarten angegeben sein, zusammen 12.")
        if len(open_cards) != n or len(my_hand) != 3 or any(len(o) != 3 for o in open_cards):
            raise ValueError("Es müssen jeweils genau 3 Karten eingetragen werden.")
        if not 0 <= starter < n:
            raise ValueError("Diesen Startspieler gibt es nicht.")
        self.deck = make_deck(n, actions)
        if any(not self.deck.get(c) for cards in [my_hand, *open_cards] for c in cards):
            raise ValueError("Unbekannte oder in dieser Spielerzahl entfernte Karte.")
        self.quart = 3 if n == 2 else 4
        self.hand = [list(my_hand)] + [[None] * 3 for _ in range(n - 1)]
        self.opn = [list(o) for o in open_cards]
        self.hid = [[None] * 3 for _ in range(n)]
        self.pile = [None] * (sum(self.deck.values()) - 9 * n)
        self.pot, self.gone, self.out = [], [], []
        self.turn, self.dir = starter, 1
        self.swaps: set[int] = set()   # Spieler, die schon getauscht haben
        self.lacks: list[list[list[Any]]] = [[] for _ in range(n)]  # je Spieler: [ausgeschlossene Karten, Anzahl Plaetze, Sicherheit]
        self._reset()
        self.check_counts()

    def _reset(self):
        self.top, self.down, self.run, self.acts = None, False, (None, 0), 0

    @property
    def swapped(self) -> bool:
        """True, wenn Spieler 0 bereits getauscht hat."""
        return 0 in self.swaps

    def _exclude(self, p: int, cards: set[int | str], strength: float) -> None:
        """Merkt, dass die unbekannten Handkarten von p diese Karten wohl nicht enthalten."""
        k = self.hand[p].count(None)
        if p and k and cards:
            self.lacks[p].append([frozenset(cards), k, strength])

    def _fits_set(self) -> set[Card]:
        """Alle Karten, die jetzt gelegt werden dürften."""
        return {c for c, k in self.deck.items() if k and self.legal(c)}

    def clone(self) -> Game:
        """Unabhängige Kopie des veränderlichen Spielstands."""
        g = copy.copy(self)
        g.hand = [h[:] for h in self.hand]
        g.opn = [h[:] for h in self.opn]
        g.hid = [h[:] for h in self.hid]
        g.lacks = [[x[:] for x in l] for l in self.lacks]
        g.swaps = set(self.swaps)
        g.pile, g.pot, g.gone, g.out = self.pile[:], self.pot[:], self.gone[:], self.out[:]
        return g

    # ---------- Kartenzählen ----------
    def unseen(self) -> dict[Card, int]:
        """Anzahl je Karte, deren Ort unbekannt ist."""
        left = dict(self.deck)
        for group in self.hand + self.opn + self.hid + [self.pot, self.gone, self.pile]:
            for c in group:
                if c is not None:
                    left[c] -= 1
        return left

    def check_counts(self) -> None:
        """ValueError, wenn mehr Karten einer Sorte eingetragen sind als existieren."""
        for c, k in self.unseen().items():
            if k < 0:
                raise ValueError(f"Zu viele Karten '{label(c)}': So viele gibt es nicht. Eingabe prüfen!")

    # ---------- Regeln ----------
    def legal(self, c: Card) -> bool:
        """Darf c auf den Pot gelegt werden?"""
        if c in ACTIONS or self.top is None:
            return True
        return c <= self.top if self.down else c >= self.top

    def free_hidden(self, p: int) -> int:
        """Anzahl freigegebener verdeckter Karten von p."""
        return max(0, len(self.hid[p]) - len(self.opn[p]))

    def winner_over(self) -> bool:
        """True, wenn nur noch der Jammerlappen übrig ist (Spielende)."""
        return len(self.out) >= self.n - 1

    def next_player(self, p: int, steps: int = 1) -> int:
        """Index des steps-ten aktiven Spielers nach p in Spielrichtung."""
        for _ in range(steps):
            for _ in range(self.n):
                p = (p + self.dir) % self.n
                if p not in self.out:
                    break
        return p

    def moves(self, p: int) -> list[Move]:
        """Mögliche Züge von p (ohne Zwischenschmeißen). Leer, wenn p oder das Spiel fertig ist.

        ValueError bei ungültigem p oder unbekannten Handkarten."""
        if not 0 <= p < self.n:
            raise ValueError("Diesen Spieler gibt es nicht.")
        if p in self.out or self.winner_over():
            return []
        hand, opn = self.hand[p], self.opn[p]
        result = []
        if hand:
            if None in hand:
                raise ValueError("Handkarten unbekannt (gezogene Karte eintragen bzw. determinisieren).")
            for c in dict.fromkeys(hand):
                if self.legal(c):
                    result += [("H", c, k) for k in range(1, hand.count(c) + 1)]
            if self.pot:
                result.append(("P", None, 0))
            return result
        for c in dict.fromkeys(opn):
            if self.legal(c):
                result += [("O", c, k) for k in range(1, opn.count(c) + 1)]
        if self.free_hidden(p):
            result.append(("V", None, 1))
        if not result:
            result = [("O", c, 1) for c in dict.fromkeys(opn)]  # Zwang: Karte + Pot aufnehmen
        return result

    def _take(self, lst: list, c: Card, k: int) -> int:
        """Entfernt k-mal c (ersatzweise None); gibt die Zahl der verbrauchten None zurück."""
        if lst.count(c) + lst.count(None) < k:
            raise ValueError(f"Diese Karte ({label(c)}) kann der Spieler dort nicht haben.")
        unknown = 0
        for _ in range(k):
            if c in lst:
                lst.remove(c)
            else:
                lst.remove(None)
                unknown += 1
        return unknown

    def pickup(self, p: int) -> None:
        """Intern, ohne Prüfung: p nimmt den Pot, der nächste Spieler beginnt."""
        self.hand[p] += self.pot
        self.pot = []
        self._reset()
        self.turn = self.next_player(p)

    def _check_input(self, p: int, source: str, c: Any, k: int) -> None:
        """Prüft eine Eingabe, ohne den Spielstand zu ändern. ValueError bei Regelverstoß."""
        if not 0 <= p < self.n or p in self.out or self.winner_over():
            raise ValueError("Dieser Spieler bzw. das Spiel ist schon fertig.")
        if p == 0 and None in self.hand[0]:
            raise ValueError("Bitte zuerst die gezogenen Karten eintragen.")
        if source != "P" and (not self.deck.get(c) or k < 1):
            raise ValueError("Ungueltige Karte oder Anzahl.")
        if p != self.turn:  # nur Zwischenschmeissen erlaubt
            done, have = self.run
            if source not in ("H", "O") or not self.pot or c != done or k < self.quart - have:
                raise ValueError("Dieser Spieler ist nicht dran.")
        if source == "P":
            if not self.pot or not self.hand[p]:
                raise ValueError("Pot aufnehmen ist hier nicht moeglich.")
        elif source == "H":
            if not self.legal(c):
                raise ValueError(f"{label(c)} darf hier nicht gelegt werden.")
            self._check_hand(p, c, k)
        elif source == "O":
            if self.hand[p] or self.opn[p].count(c) < k:
                raise ValueError("Diese offene Karte kann jetzt nicht gespielt werden.")
            if not self.legal(c) and (k != 1 or self.free_hidden(p) or any(map(self.legal, self.opn[p]))):
                raise ValueError("Es gibt noch eine passende Moeglichkeit.")
        elif source == "V":
            if self.hand[p] or not self.free_hidden(p) or k != 1:
                raise ValueError("Keine verdeckte Karte freigegeben.")
            if c not in self.hid[p] and (None not in self.hid[p] or self.unseen()[c] < 1):
                raise ValueError(f"So viele Karten '{label(c)}' gibt es nicht.")
        else:
            raise ValueError("Unbekannte Quelle.")

    def _check_hand(self, p: int, c: Card, k: int) -> None:
        """Kann p die k Karten c auf der Hand haben?"""
        need = k - self.hand[p].count(c)
        if need <= 0:
            return
        if p == 0 or self.hand[p].count(None) < need or self.unseen()[c] < need:
            raise ValueError(f"Diese Karte ({label(c)}) kann der Spieler nicht auf der Hand haben.")

    def play(self, p: int, source: str, c: Any, k: int = 1) -> None:
        """Geprüfter Zug. Bei "P" sind c=None, k=0 üblich. ValueError lässt den Stand unverändert.

        Spieler außer der Reihe: nur Zwischenschmeißen. Eigene Nachziehkarten erscheinen
        als None in hand[0] und müssen vor dem nächsten eigenen Zug ersetzt werden."""
        self._check_input(p, source, c, k)
        self._apply(p, source, c, k)

    def sim_play(self, p: int, source: str, c: Any, k: int = 1) -> None:
        """Ungeprüfter Simulationszug. ValueError, wenn p noch unbekannte Karten hat."""
        if None in self.hand[p] or None in self.hid[p]:
            raise ValueError("Simulation braucht eine determinisierte Welt.")
        self._apply(p, source, c, k)

    def _consume_lacks(self, p: int, c: Card, used: int) -> None:
        """Gleicht lacks ab, nachdem sich used unbekannte Plätze als c herausgestellt haben."""
        if not used:
            return
        unknown = self.hand[p].count(None)  # Stand nach dem Entfernen
        before = unknown + used
        for lack in self.lacks[p]:
            cards, k, _ = lack
            if c not in cards:
                lack[1] -= used
            elif used > before - k:  # Annahme war falsch: abschwaechen
                lack[1] -= used - (before - k)
                lack[2] *= 0.5
            lack[1] = min(lack[1], unknown)
        self.lacks[p] = [x for x in self.lacks[p] if x[1] > 0]

    def _apply(self, p: int, source: str, c: Any, k: int) -> None:
        """Führt einen bereits geprüften Zug aus."""
        if source == "P":
            self._exclude(p, self._fits_set(), AFTER_PICKUP)
            self.pickup(p)
            return
        fits = self.legal(c)
        if source == "H":
            low: set[Card] = set()
            if c not in ACTIONS and self.top is not None and c != self.top:
                low = set(range(c + 1, self.top + 1) if self.down else range(self.top, c))
                if not self.down:
                    low.discard(5)
            self._consume_lacks(p, c, self._take(self.hand[p], c, k))
            self._exclude(p, low, AFTER_HIGH_CARD)
        elif source == "O":
            for _ in range(k):
                self.opn[p].remove(c)
        else:
            self._take(self.hid[p], c, 1)
        self.pot += [c] * k
        if not fits:
            self.pickup(p)
            return
        again, steps = False, 1
        if c in ACTIONS:
            self.acts += k
            self.run = (None, 0)
            if self.acts >= 4 or c == "WD":
                again = True
                self._burn()
            elif c == "NS":
                self.top, self.down = None, False
            elif c == "AU":
                steps += k
            elif c == "RW" and k % 2:
                self.dir = -self.dir
        else:
            self.acts = 0
            self.run = (c, k + (self.run[1] if self.run[0] == c else 0))
            self.top = c
            self.down = self.down or c == 5
            if self.run[1] >= self.quart:
                again = True
                self._burn()
        if source == "H":
            while len(self.hand[p]) < 3 and self.pile:
                self.hand[p].append(self.pile.pop())
        if not (self.hand[p] or self.opn[p] or self.hid[p]):
            self.out.append(p)
            again = False
        self.turn = p if again else self.next_player(p, steps)

    def _burn(self) -> None:
        """Nimmt den Pot aus dem Spiel."""
        self.gone += self.pot
        self.pot = []
        self._reset()

    def swap(self, p: int, from_open: Card, from_hand: Card) -> None:
        """Einmaliger Tausch offene Karte gegen Handkarte. ValueError lässt den Stand unverändert."""
        if not 0 <= p < self.n or p in self.out or self.winner_over():
            raise ValueError("Dieser Spieler bzw. das Spiel ist schon fertig.")
        if not self.deck.get(from_hand) or not self.deck.get(from_open):
            raise ValueError("Unbekannte Karte.")
        if p == 0 and None in self.hand[0]:
            raise ValueError("Bitte zuerst die gezogenen Karten eintragen.")
        if p in self.swaps:
            raise ValueError("Dieser Spieler hat schon getauscht.")
        if from_open not in self.opn[p] or not self.hand[p]:
            raise ValueError("Tausch nicht moeglich.")
        if from_hand not in self.hand[p] and (None not in self.hand[p] or self.unseen()[from_hand] < 1):
            raise ValueError("Diese Handkarte ist nicht vorhanden.")
        self._consume_lacks(p, from_hand, self._take(self.hand[p], from_hand, 1))
        self.opn[p].remove(from_open)
        self.opn[p].append(from_hand)
        self.hand[p].append(from_open)
        self.swaps.add(p)

    def can_interject(self, p: int) -> Optional[tuple[Card, int]]:
        """(Karte, Mindestanzahl), falls p mit bekannten Karten ein Quartett vervollständigen kann."""
        c, have = self.run
        if c is None or not self.pot:
            return None
        need = self.quart - have
        src = self.hand[p] if self.hand[p] else self.opn[p]
        return (c, need) if src.count(c) >= need else None

    # ---------- Simulation ----------
    def determinize(self, rng: random.Random) -> Game:
        """Kopie, in der alle unbekannten Karten unter Beachtung von lacks verteilt sind."""
        g = self.clone()
        pool = [c for c, k in g.unseen().items() for _ in range(k)]
        rng.shuffle(pool)
        for p in range(g.n):  # zuerst die eingeschraenkten Plaetze
            slot = 0
            for i, card in enumerate(g.hand[p]):
                if card is not None:
                    continue
                rules = [x for x in g.lacks[p] if x[1] > slot]
                slot += 1
                if not rules:
                    continue
                # Gewicht = 1 - staerkste zutreffende Ausschluss-Sicherheit
                weights = [1.0 - max((st for cards, _, st in rules if x in cards), default=0.0)
                           for x in pool]
                if sum(weights) > 0:
                    pick = rng.choices(range(len(pool)), weights)[0]
                else:  # alles ausgeschlossen: gleichverteilt
                    pick = rng.randrange(len(pool))
                pool[pick], pool[-1] = pool[-1], pool[pick]
                g.hand[p][i] = pool.pop()
        for group in g.hand + g.opn + g.hid + [g.pile]:
            for i, c in enumerate(group):
                if c is None:
                    group[i] = pool.pop()
        g.lacks = [[] for _ in range(g.n)]  # verbraucht: in der Welt ist alles bekannt
        return g


def size(g: Game, p: int) -> int:
    """Gesamtzahl der Karten von p."""
    return len(g.hand[p]) + len(g.opn[p]) + len(g.hid[p])


def strength(c: Any, down: bool) -> int:
    """Höhe einer Zahlenkarte bezogen auf die Spielrichtung."""
    return 12 - c if down else c


# Gewichte der Heuristik, per Selbstspiel abgestimmt (0 = Regel wirkt nicht)
W = {"pickup": 1.0, "block": 0, "save": 0.0, "pair": 2.0, "multi": -0.5, "action": 17.0, "five": -5.0}


def move_cost(g: Game, p: int, move: Move) -> float:
    """Heuristische Kosten eines Zugs (kleiner = besser)."""
    src, c, k = move
    hand = g.hand[p]
    nxt = g.next_player(p)
    danger = W["block"] and size(g, nxt) <= 4
    if src == "P":
        if not W["pickup"]:
            return 99
        # Freiwillig aufnehmen lohnt bei kleinem, wertvollem Pot und frueh im Spiel
        gain = sum(2.5 if x in ACTIONS else 1.2 if x in hand else
                   0.6 if x != 5 and x >= 9 else -0.4 for x in g.pot)
        return 19 + 1.5 * len(g.pot) - 1.5 * gain + (0 if g.pile else 5) + (6 if danger else 0)
    if src == "V":
        return 14
    if src != "P" and size(g, p) == k and g.legal(c):
        return -100
    if not g.legal(c):  # Zwangsaufnahme: die wertvollste Karte mitnehmen
        return -20 if c in ACTIONS else -strength(c, g.down)
    group = hand if hand else g.opn[p]
    if c in ACTIONS:
        cost = W["action"] if (g.pile or len(hand) > 2) else W["action"] - 3
        if c == "WD":
            cost += 4 - 0.8 * min(len(g.pot), 10)
        elif c in ("AU", "RW") and danger:
            cost -= 6
        elif c == "NS" and danger:
            cost += 5
        if g.acts + k >= 4:
            cost -= 6
        return cost + 2 * (k - 1)  # Aktionskarten einzeln aufheben
    run = k + (g.run[1] if g.run[0] == c else 0)
    if run >= g.quart:
        return -15 - len(g.pot) * 0.2
    cost = strength(c, g.down)
    if danger:
        cost = 10 - 0.7 * cost  # blockieren
    cost -= W["multi"] * (k - 1)
    cost += W["pair"] * (group.count(c) - k)  # Paare/Drillinge nicht zerreissen
    if c == 5 and not g.down:
        cost += W["five"]
    if g.pile and len(hand) <= 3:
        cost += W["save"] * strength(c, g.down)  # hohe Karten fuer spaeter sparen
    return cost


def policy(g: Game, p: int, rng: random.Random, noise: float = 0.05) -> Move:
    """Zug der Simulationsstrategie. Voraussetzung: moves(p) ist nicht leer."""
    moves = g.moves(p)
    if len(moves) == 1:
        return moves[0]
    if rng.random() < noise:
        return rng.choice([m for m in moves if m[0] != "P"] or moves)
    return min(moves, key=lambda m: move_cost(g, p, m))


def resolve(g: Game, p: int, move: Move, rng: random.Random) -> Move:
    """Ersetzt bei V die Karte durch genau einen Zufallszug (determinisierte Welt)."""
    src, c, k = move
    return (src, rng.choice(g.hid[p]), k) if src == "V" else move


def step(g: Game, move: Move, rng: random.Random) -> None:
    """Simuliert den Zug des Spielers am Zug samt Zwischenschmeißen."""
    p = g.turn
    g.sim_play(p, *resolve(g, p, move, rng))
    interject(g, p, rng)


def interject(g: Game, last: int, rng: random.Random) -> None:
    """Lässt höchstens einen anderen Spieler als last zwischenschmeißen."""
    if g.winner_over():
        return
    willing = []
    for q in range(g.n):
        if q == last or q in g.out:
            continue
        hit = g.can_interject(q)
        if not hit:
            continue
        c, need = hit
        src = "H" if g.hand[q] else "O"
        blocker = (not g.pile and size(g, q) - need > 0 and c != 5
                   and strength(c, g.down) >= 9 and size(g, q) <= 4)
        if size(g, q) == need or not blocker:
            willing.append((q, src, c, need))
    rng.shuffle(willing)
    for q, src, c, need in willing:
        if rng.random() < ATTENTION:
            g.sim_play(q, src, c, need)
            return


def burden(g: Game, p: int) -> float:
    """Schätzung, wie schwer p noch fertig wird."""
    total = 1.4 * len(g.hid[p])
    for c in g.hand[p] + g.opn[p]:
        total += 0.4 if c in ACTIONS else 1.3 - 0.07 * (c or 6)
    return total


def cutoff_score(g: Game) -> float:
    """Geschätzte Chance von Spieler 0 bei abgebrochener Simulation (0..1)."""
    weights = {p: math.exp(min(burden(g, p), 60) / 2.5) for p in range(g.n) if p not in g.out}
    return 1.0 - weights.get(0, 0) / sum(weights.values())


class _Timeout(Exception):
    pass


def rollout(g: Game, rng: random.Random, limit: int = 300, deadline: Optional[float] = None) -> float:
    """Spielt g (wird verändert) zu Ende. 1.0 = Spieler 0 nicht Jammerlappen.

    Intern: löst _Timeout aus, wenn deadline (time.monotonic) überschritten ist."""
    for _ in range(limit):
        if deadline is not None and time.monotonic() > deadline:
            raise _Timeout
        if 0 in g.out:
            return 1.0
        if g.winner_over():
            return 0.0
        step(g, policy(g, g.turn, rng), rng)
    return cutoff_score(g)


def second_ply(g: Game, rng: random.Random, tries: int = 3, deadline: Optional[float] = None) -> float:
    """Wie rollout, testet aber beim nächsten eigenen Zug bis zu drei Züge."""
    for _ in range(3 * g.n):
        if 0 in g.out or g.winner_over() or g.turn == 0:
            break
        step(g, policy(g, g.turn, rng), rng)
    if g.turn != 0 or 0 in g.out or g.winner_over():
        return rollout(g, rng, deadline=deadline)
    moves = sorted(g.moves(0), key=lambda m: move_cost(g, 0, m))[:3]
    seeds = [rng.getrandbits(64) for _ in range(tries)]  # fuer alle Zuege gleich
    scores = []
    for m in moves:
        total = 0.0
        for seed in seeds:
            h, r = g.clone(), random.Random(seed)
            r.shuffle(h.pile)  # Nachziehstapel nicht "kennen"
            step(h, m, r)
            total += rollout(h, r, 200, deadline)
        scores.append(total / tries)
    # Mittel aus bestem Zug und Standardzug daempft den Auswahl-Optimismus
    return (max(scores) + scores[0]) / 2


TOP = 3                # Kandidaten in der Endrunde
SEEDED_PER_SECOND = 150  # feste Simulationsmenge je Sekunde, wenn ein seed gesetzt ist
DEEP_COST = 9          # eine 2-Zug-Bewertung kostet etwa so viel wie 9 Simulationen
MIN_DEEP = 4           # weniger Welten: 2-Zug-Ergebnis verwerfen


def evaluate(game: Game, options: Sequence[Option], apply: Callable[[Game, Option, random.Random], None],
             seconds: float = 4.0, seed: Optional[int] = None, rollouts: Optional[int] = None,
             deep: bool = False) -> list[tuple[float, Option]]:
    """Successive Halving, dann Endrunde der besten TOP. Beste Option zuerst.

    Die Quote ist immer der Mittelwert einfacher Simulationen. Mit deep=True bestimmt
    die 2-Zug-Vorausschau (ab MIN_DEEP Welten) nur die Reihenfolge der Finalisten,
    die Quoten müssen daher nicht absteigend sein.

    seconds ist eine harte Obergrenze; nur die allererste Runde läuft immer zu Ende.
    Reproduzierbarkeit: Mit seed (ohne rollouts) ist die Menge fest, nämlich
    seconds * SEEDED_PER_SECOND. Schafft ein langsamer Rechner sie nicht in der Zeit,
    bricht die Deadline ab und Ergebnisse können abweichen. Dann seconds erhöhen und
    rollouts fest vorgeben."""
    n = len(options)
    if not n:
        return []
    start = time.monotonic()
    deadline = start + seconds
    rng = random.Random(seed)
    if rollouts is None and seed is not None:
        rollouts = max(1, int(seconds * SEEDED_PER_SECOND))

    total, count = [0.0] * n, [0] * n

    def run(alive, total, count, end, quota, two_ply=False, must=False):
        done = 0
        while done < (quota if quota is not None else 1500):
            if not (must and done == 0) and time.monotonic() >= end:
                break
            world_seed = rng.getrandbits(64)
            world = game.determinize(random.Random(world_seed))
            limit = None if must and done == 0 else end
            results = []
            try:
                for i in alive:
                    g, r = world.clone(), random.Random(world_seed)
                    apply(g, options[i], r)
                    results.append(second_ply(g, r, deadline=limit) if two_ply
                                   else rollout(g, r, deadline=limit))
            except _Timeout:
                break  # halbe Runden zaehlen nicht (fairer Vergleich)
            for i, score in zip(alive, results):
                total[i] += score
                count[i] += 1
            done += 1

    def mean(i):
        return total[i] / count[i]

    sizes = [n]
    while sizes[-1] > TOP:
        sizes.append(max(TOP, (sizes[-1] + 1) // 2))
    screens = max(1, len(sizes) - 1)
    share = 0.6 if deep else 0.7  # Zeitanteil der Vorauswahl
    alive = list(range(n))
    for stage in range(screens):
        quota = None if rollouts is None else max(1, int(rollouts * share) // (screens * len(alive)))
        end = start + seconds * share * (stage + 1) / screens
        run(alive, total, count, end, quota, must=stage == 0)
        alive.sort(key=lambda i: -mean(i))
        alive = alive[:sizes[min(stage + 1, len(sizes) - 1)]]

    left = None if rollouts is None else int(rollouts * (1 - share))
    order: dict[int, float] = {}
    if deep and len(alive) > 1:
        d_total, d_count = [0.0] * n, [0] * n
        quota = None if left is None else max(MIN_DEEP, left // (DEEP_COST * len(alive)))
        run(alive, d_total, d_count, deadline, quota, two_ply=True)
        if d_count[alive[0]] >= MIN_DEEP:  # nur fuer die Reihenfolge, nie fuer die Quote
            order = {i: d_total[i] / d_count[i] for i in alive}
    elif len(alive) > 1:
        run(alive, total, count, deadline, None if left is None else max(1, left // len(alive)))
    alive.sort(key=lambda i: (-order.get(i, mean(i)), -mean(i)))
    rest = sorted((i for i in range(n) if i not in alive), key=lambda i: -mean(i))
    return [(mean(i), options[i]) for i in alive + rest]


def best_moves(game: Game, seconds: float = 4.0, seed: Optional[int] = None,
               rollouts: Optional[int] = None) -> list[tuple[Optional[float], Move]]:
    """Bewertet die Züge von Spieler 0 (er muss dran sein), siehe evaluate().

    [] ohne möglichen Zug; bei nur einem Zug ist die Quote None."""
    options = game.moves(0)
    ranked: list[tuple[Optional[float], Move]]
    if len(options) <= 1:
        return [(None, m) for m in options]

    def apply(g, m, r):
        g.turn = 0
        step(g, m, r)

    critical = any(m[0] in ("V", "P") or m[1] in ("DP", "WD") for m in options)
    ranked = [*evaluate(game, options, apply, seconds, seed, rollouts, deep=critical)]
    return ranked


def best_swaps(game: Game, seconds: float = 6.0, seed: Optional[int] = None,
               rollouts: Optional[int] = None) -> list[tuple[float, Optional[tuple[Card, Card]]]]:
    """Bewertet (offen, Hand)-Tausche; None = nicht tauschen.

    Gibt [] zurück, wenn Spieler 0 bereits getauscht hat."""
    if game.swapped:
        return []
    options = [None] + list(dict.fromkeys(
        (o, h) for o in game.opn[0] for h in game.hand[0] if o != h))

    def apply(g, m, r):
        if m:
            g.swap(0, *m)

    return evaluate(game, options, apply, seconds, seed, rollouts)


def odds(game: Game, move: Move, samples: int = 800,
         seed: Optional[int] = None) -> tuple[Optional[float], Optional[float]]:
    """(Trefferchance, Chance auf Pot-Aufnahme durch einen Gegner) nach move von Spieler 0.

    Trefferchance nur bei V, sonst None; zweiter Wert None, wenn kein Gegner reagieren
    muss. ValueError bei unmöglichem Zug oder samples < 1. Ohne Zeitlimit."""
    if samples < 1:
        raise ValueError("samples muss mindestens 1 sein.")
    if move not in game.moves(0):
        raise ValueError("Dieser Zug ist für Spieler 0 nicht möglich.")
    rng = random.Random(seed)
    hit = stuck = opp = 0
    for _ in range(samples):
        g = game.determinize(rng)
        g.turn = 0
        src, c, k = resolve(g, 0, move, rng)
        if src == "V":
            hit += g.legal(c)  # dieselbe Karte, die gleich gespielt wird
        g.sim_play(0, src, c, k)
        if not g.pot or g.turn == 0:
            continue
        opp += 1
        for _ in range(2 * g.n):
            q = g.turn
            if q == 0 or g.winner_over() or not g.pot:
                break
            m = policy(g, q, rng, noise=0)
            src, card, num = resolve(g, q, m, rng)
            if src == "P" or not g.legal(card):
                stuck += 1
                break
            g.sim_play(q, src, card, num)
            if card not in ("AU", "RW", "DP"):
                break
    return (hit / samples if move[0] == "V" else None), (stuck / opp if opp else None)


def describe(move: Move) -> str:
    """Deutsche Beschreibung eines Zugs."""
    src, c, k = move
    if src == "P":
        return "Nimm den Pot freiwillig auf"
    if src == "V":
        return "Spiele blind eine freigegebene verdeckte Karte"
    where = "aus der Hand" if src == "H" else "von deinen offenen Karten"
    return f"Lege {k} × {label(c)} {where}"
