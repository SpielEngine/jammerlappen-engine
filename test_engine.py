"""Tests: python test_engine.py"""
import random
import time
import unittest
from unittest import mock
import engine as E


def game(names="AB", hand=(2, 7, 11), opn=None):
    return E.Game(list(names), list(hand), opn or [[3, 4, 6]] * len(names))


class Kanten(unittest.TestCase):
    def test_zwei_spieler(self):
        g = game()
        self.assertEqual((g.quart, g.deck["AU"], g.deck["RW"], g.deck[1]), (3, 0, 0, 3))

    def test_leerer_stapel(self):
        g = game()
        g.gone, g.pile = [None] * len(g.pile), []
        g.play(0, "H", 2)
        self.assertEqual(len(g.hand[0]), 2)

    def test_ausgeschiedener(self):
        g = game("ABC")
        g.out = [1]
        self.assertEqual(g.next_player(0), 2)
        self.assertEqual(g.moves(1), [])
        with self.assertRaises(ValueError):
            g.play(1, "H", 7)

    def test_aktion_unterbricht_quartett(self):
        g = game("ABC", (7, 7, "DP"))
        g.play(0, "H", 7, 2)
        g.turn = 0
        g.hand[0] = ["DP", 7, 7]
        g.play(0, "H", "DP")
        self.assertEqual(g.run, (None, 0))

    def test_ungueltiger_zug_aendert_nichts(self):
        g = game()
        with self.assertRaises(ValueError):
            g.play(0, "H", 9)
        self.assertEqual((g.hand[0], g.pot), ([2, 7, 11], []))

    def test_pot_aufnahme_wirkt_auf_verteilung(self):
        g = game()
        g.play(0, "H", 7)
        g.hand[0][-1] = 1
        g.play(1, "P", None, 0)
        rng = random.Random(1)
        high = sum(c not in E.ACTIONS and c >= 7
                   for _ in range(300) for c in g.determinize(rng).hand[1][:3])
        self.assertLess(high / 900, 0.2)

    def test_wiederholbar(self):
        g = game()
        a = E.best_moves(g, seed=3, rollouts=200)
        self.assertEqual(a, E.best_moves(g, seed=3, rollouts=200))
        self.assertIsNone(E.odds(g, ("H", 7, 1), 50, seed=1)[0])

    def test_lacks_nach_pot_und_hoher_karte(self):
        g = game()
        g.play(0, "H", 2)
        g.hand[0].append(1); g.hand[0].remove(None)
        g.play(1, "H", 9)                       # ueberspringt 2..8
        cards, k, strength = g.lacks[1][0]
        self.assertEqual((2 in cards, 5 in cards, 9 in cards, k, strength),
                         (True, False, False, 2, E.AFTER_HIGH_CARD))
        g.turn = 1
        g.play(1, "P", None, 0)
        self.assertEqual(g.lacks[1][-1][2], E.AFTER_PICKUP)
        self.assertEqual(g.determinize(random.Random(0)).lacks, [[], []])

    def test_widerspruch_schwaecht_annahme(self):
        g = game()
        g.lacks[1] = [[frozenset({9}), 3, 0.8]]
        g.turn = 1
        g.play(1, "H", 9)
        self.assertEqual(g.lacks[1][0][1:], [2, 0.4])

    def test_eingabe_und_simulation_getrennt(self):
        g = game()
        with self.assertRaises(ValueError):
            g.sim_play(1, "H", 9)               # Welt nicht determinisiert
        with self.assertRaises(ValueError):
            g.play(0, "H", 7, 2)                # nur eine 7 auf der Hand

    def test_gegner_schmeisst_zwischen(self):
        g = game("ABC", (4, 4, 11), [[3, 6, 8], [1, 2, 3], [9, 9, 10]])
        g.play(0, "H", 4, 2)
        g.hand[0] = [11, 1, 1]
        g.play(2, "H", 4, 2)                    # C ist nicht dran
        self.assertEqual((g.pot, g.turn), ([], 2))

    def test_seed_mit_two_ply(self):
        g = game(hand=(2, "DP", "WD"))
        args = dict(seconds=30, seed=5, rollouts=600)
        self.assertEqual(E.best_moves(g, **args), E.best_moves(g, **args))
        w = g.determinize(random.Random(1))
        w.turn = 1
        a, b = (E.second_ply(w.clone(), random.Random(7)) for _ in range(2))
        self.assertEqual(a, b)

    def test_zeitbudget(self):
        g = game("ABCDEF", (2, "DP", "WD"), [[3, 4, 6], [1, 2, 3], [9, 9, 10],
                                             [5, 6, 7], [8, 8, 11], [1, 1, "NS"]])
        for run in (lambda: E.best_moves(g, seconds=1.0), lambda: E.best_swaps(g, seconds=1.0),
                    lambda: E.best_moves(g, seconds=1.0, seed=1, rollouts=10**7)):
            t = time.monotonic()
            self.assertTrue(run())
            self.assertLess(time.monotonic() - t, 1.3)

    def test_odds_verdeckt(self):
        g = game()
        g.hand[0], g.opn[0], g.pile = [], [], []
        g.top, g.pot, g.gone = 6, [6], [None] * 10
        with mock.patch.object(E.Game, "sim_play", autospec=True, side_effect=E.Game.sim_play) as spy:
            hit = E.odds(g, ("V", None, 1), samples=1, seed=4)[0]
        card = spy.call_args_list[0].args[3]
        self.assertEqual(hit, float(card in E.ACTIONS or card >= 6))

    def test_odds_ketten(self):
        g = game("ABC", ("AU", "DP", 11))
        g.top, g.pot = 6, [g.pile.pop() or 6]
        for card in ("AU", "DP"):
            a = E.odds(g, ("H", card, 1), 100, seed=2)
            self.assertEqual(a, E.odds(g, ("H", card, 1), 100, seed=2))
            self.assertTrue(0 <= a[1] <= 1)
        r = game(names="ABC", hand=(2, "RW", 11))
        self.assertIsNotNone(E.odds(r, ("H", "RW", 1), 100, seed=2)[1])

    def test_konstruktor(self):
        for kwargs in ({"names": list("ABCDEFG"), "open_cards": [[3, 4, 6]] * 7},
                       {"starter": 2}, {"my_hand": [2, 7, 12]},
                       {"actions": dict(E.DEFAULT_ACTIONS, DP=5)}, {"my_hand": [2, 7, "AU"]}):
            args = {"names": list("AB"), "my_hand": [2, 7, 11], "open_cards": [[3, 4, 6]] * 2, **kwargs}
            with self.assertRaises(ValueError, msg=kwargs):
                E.Game(**args)

    def test_atomar(self):
        g = game()
        before = repr(vars(g))
        for call in (lambda: g.play(0, "H", 9), lambda: g.play(0, "X", 2), lambda: g.play(9, "H", 2),
                     lambda: g.play(0, "P", None, 0), lambda: g.play(1, "H", 2),
                     lambda: g.swap(0, 9, 2), lambda: g.swap(0, 3, 9), lambda: g.swap(5, 3, 2),
                     lambda: g.swap(0, 3, None)):
            with self.assertRaises(ValueError):
                call()
            self.assertEqual(repr(vars(g)), before)

    def test_nach_tausch(self):
        g = game()
        g.swap(0, 3, 2)
        self.assertEqual(E.best_swaps(g), [])
        with self.assertRaises(ValueError):
            g.swap(0, 4, 7)

    def test_interject_funktion(self):
        g = game("ABC", (4, 4, 11), [[3, 6, 8], [1, 2, 3], [9, 9, 10]]).determinize(random.Random(0))
        g.pot, g.top, g.run, g.turn = [4, 4], 4, (4, 2), 1
        with mock.patch.object(E, "ATTENTION", 1.0):
            g.hand[2] = [1, 2, 3]
            E.interject(g, 2, random.Random(0))
        self.assertEqual((g.pot, g.turn), ([], 0))

    def test_eine_skala(self):
        g = game(hand=(2, "DP", "WD"))
        options = g.moves(0)

        def apply(w, m, r):
            w.turn = 0
            E.step(w, m, r)

        with mock.patch.object(E, "second_ply", return_value=-5.0):
            for min_deep in (1, 10**9):  # Vorausschau genutzt bzw. verworfen
                with mock.patch.object(E, "MIN_DEEP", min_deep):
                    cost = 9 if min_deep == 1 else 10**12
                    with mock.patch.object(E, "DEEP_COST", cost):
                        result = E.evaluate(g, options, apply, seconds=0.3, deep=True)
                self.assertTrue(all(0 <= rate <= 1 for rate, _ in result))

    def test_odds_fehler_und_version(self):
        g = game()
        for move, samples in ((("H", 9, 1), 10), (("H", 2, 1), 0)):
            with self.assertRaises(ValueError):
                E.odds(g, move, samples)
        self.assertEqual(E.__version__, "1.0.0")

    def test_viele_partien(self):
        for i in range(600):
            r = random.Random(i)
            n = r.randint(2, 6)
            deck = [c for c, k in E.make_deck(n, E.DEFAULT_ACTIONS).items() for _ in range(k)]
            r.shuffle(deck)
            g = E.Game([str(x) for x in range(n)], deck[:3],
                       [deck[3 + 3 * p:6 + 3 * p] for p in range(n)], r.randrange(n)).determinize(r)
            for _ in range(300):
                if g.winner_over():
                    break
                E.step(g, E.policy(g, g.turn, r), r)
                g.check_counts()
                cards = sum(map(len, g.hand + g.opn + g.hid + [g.pot, g.gone, g.pile]))
                self.assertEqual(cards, sum(g.deck.values()))


if __name__ == "__main__":
    unittest.main()
