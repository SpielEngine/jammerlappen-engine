"""Fenster-Programm für die Jammerlappen-Engine."""
import tkinter as tk
from tkinter import messagebox, simpledialog

import engine as E


def parse(text, amount=None):
    cards = []
    for word in text.replace(",", " ").split():
        word = word.upper()
        if word in E.ACTIONS:
            cards.append(word)
        elif word.isdigit() and 1 <= int(word) <= 11:
            cards.append(int(word))
        else:
            raise ValueError(f"Unbekannte Karte: {word}")
    if amount and len(cards) != amount:
        raise ValueError(f"Bitte genau {amount} Karten eintragen (war: {text!r}).")
    return cards


def show(cards):
    known = sorted((c for c in cards if c is not None), key=str)
    text = ", ".join(E.label(c) for c in known) or "–"
    if None in cards:
        text += f"  (+{cards.count(None)} unbekannt)"
    return text


LEGEND = "Zahlen 1–11  |  DP = Dein Problem, RW = Richtungswechsel, AU = Aussetzen, WD = Weg damit, NS = Neustart"


class App:
    def __init__(self, root):
        self.root = root
        root.title(f"Jammerlappen-Engine {E.__version__}")
        self.setup()

    def clear(self):
        for w in self.root.winfo_children():
            w.destroy()

    # ---------- Einrichtung ----------
    def setup(self):
        self.clear()
        f = tk.Frame(self.root, padx=12, pady=12)
        f.pack()
        tk.Label(f, text=LEGEND + "\nKarten mit Leerzeichen trennen, z. B.: 3 7 WD").grid(row=0, columnspan=3)
        tk.Label(f, text="Name (im Uhrzeigersinn)").grid(row=1, column=0)
        tk.Label(f, text="3 offene Karten").grid(row=1, column=1)
        rows = []
        for i in range(6):
            name, cards = tk.Entry(f), tk.Entry(f)
            name.grid(row=i + 2, column=0, pady=1)
            cards.grid(row=i + 2, column=1, pady=1)
            rows.append((name, cards))
        rows[0][0].insert(0, "Ich")
        tk.Label(f, text="← Zeile 1 bist du; leere Namen = spielt nicht mit").grid(row=2, column=2)
        tk.Label(f, text="Deine 3 Handkarten:").grid(row=8, column=0, sticky="e")
        hand = tk.Entry(f)
        hand.grid(row=8, column=1, pady=6)
        tk.Label(f, text="Wer beginnt? (Zeile 1–6):").grid(row=9, column=0, sticky="e")
        start = tk.Spinbox(f, from_=1, to=6, width=4)
        start.grid(row=9, column=1, sticky="w")
        tk.Label(f, text="Anzahl Aktionskarten im Spiel (Vorschlag prüfen, zusammen 12):").grid(row=10, columnspan=3, pady=(8, 0))
        box = tk.Frame(f)
        box.grid(row=11, columnspan=3)
        spins = {}
        for a in E.ACTIONS:
            tk.Label(box, text=E.NAMES[a]).pack(side="left")
            s = tk.Spinbox(box, from_=0, to=12, width=3)
            s.delete(0, "end")
            s.insert(0, E.DEFAULT_ACTIONS[a])
            s.pack(side="left", padx=(2, 8))
            spins[a] = s

        def go():
            try:
                used = [(n.get().strip(), c.get()) for n, c in rows if n.get().strip()]
                if len(used) < 2:
                    raise ValueError("Mindestens 2 Spieler.")
                first = int(start.get()) - 1
                if not 0 <= first < len(used):
                    raise ValueError("Startspieler gibt es nicht.")
                actions = {a: int(s.get()) for a, s in spins.items()}
                self.g = E.Game([n for n, _ in used], parse(hand.get(), 3),
                                [parse(c, 3) for _, c in used], first, actions)
            except ValueError as err:
                messagebox.showerror("Eingabe prüfen", str(err))
                return
            self.history = []
            self.main()

        tk.Button(f, text="Spiel starten", command=go).grid(row=12, columnspan=3, pady=10)

    # ---------- Spielansicht ----------
    def main(self):
        self.clear()
        f = tk.Frame(self.root, padx=10, pady=10)
        f.pack(fill="both", expand=True)
        self.status = tk.Label(f, justify="left", anchor="w", wraplength=760)
        self.status.pack(fill="x")
        self.advice = tk.Label(f, justify="left", anchor="w", bg="#ffec00", fg="black",
                               font=("TkDefaultFont", 12, "bold"), wraplength=740, padx=8, pady=8)
        self.advice.pack(fill="x", pady=8)

        self.who = tk.IntVar(value=self.g.turn)
        row = tk.Frame(f)
        row.pack()
        tk.Label(row, text="Wer legt?").pack(side="left")
        for i, name in enumerate(self.g.names):
            tk.Radiobutton(row, text=name, variable=self.who, value=i).pack(side="left")

        row = tk.Frame(f)
        row.pack(pady=4)
        tk.Label(row, text="Anzahl gleicher Karten:").pack(side="left")
        self.count = tk.Spinbox(row, from_=1, to=4, width=3)
        self.count.pack(side="left")
        self.blind = tk.BooleanVar()
        tk.Checkbutton(row, text="war eine verdeckte Karte (blind)", variable=self.blind).pack(side="left", padx=10)

        grid = tk.Frame(f)
        grid.pack(pady=4)
        for i, c in enumerate(list(range(1, 12)) + E.ACTIONS):
            tk.Button(grid, text=E.label(c), width=14, height=2,
                      command=lambda c=c: self.card(c)).grid(row=i // 6, column=i % 6)

        row = tk.Frame(f)
        row.pack(pady=6)
        for text, cmd in [("Nimmt den Pot auf", self.pick), ("Kartentausch eintragen", self.swap),
                          ("Tausch empfehlen", self.advise_swap), ("Rückgängig", self.undo),
                          ("Neues Spiel", self.new)]:
            tk.Button(row, text=text, command=cmd).pack(side="left", padx=3)
        self.refresh()

    def change(self, action):
        before = self.g.clone()
        try:
            action(self.g)
            self.g.check_counts()
        except ValueError as err:
            self.g = before
            messagebox.showerror("Geht nicht", str(err))
            return
        self.history.append(before)
        self.blind.set(False)
        self.count.delete(0, "end")
        self.count.insert(0, "1")
        self.refresh()

    def card(self, c):
        g = self.g
        if None in g.hand[0]:  # gezogene Karte nachtragen
            def draw(g):
                g.hand[0][g.hand[0].index(None)] = c
            self.change(draw)
            return
        p, k = self.who.get(), int(self.count.get())

        def act(g):
            if g.winner_over() or p in g.out:
                raise ValueError("Dieser Spieler bzw. das Spiel ist schon fertig.")
            if g.hand[p]:
                source = "H"
            elif self.blind.get() or c not in g.opn[p]:
                source = "V"
            else:
                source = "O"
            g.play(p, source, c, k)

        self.change(act)

    def pick(self):
        def act(g):
            p = self.who.get()
            if p != g.turn or not g.pot:
                raise ValueError("Nur wer dran ist, kann einen vorhandenen Pot nehmen.")
            if not g.hand[p] and g.opn[p]:
                raise ValueError("Ohne Handkarten: die offene Karte anklicken, die mit aufgenommen wird.")
            g.pickup(p)
        self.change(act)

    def swap(self):
        p = self.who.get()
        text = simpledialog.askstring(
            "Tausch", f"{self.g.names[p]}: ERST die offene Karte, die auf die Hand geht,\n"
                      "DANN die Handkarte, die offen hingelegt wird (z. B.: 3 WD)")
        if not text:
            return

        def act(g):
            old, new = parse(text, 2)
            g.swap(p, old, new)
        self.change(act)

    def undo(self):
        if self.history:
            self.g = self.history.pop()
            self.refresh()

    def new(self):
        if messagebox.askyesno("Neues Spiel", "Aktuelles Spiel verwerfen?"):
            self.setup()

    def busy(self, text):
        self.advice.config(text=text)
        self.root.update()

    def advise_swap(self):
        g = self.g
        if g.swapped or not g.hand[0] or not g.opn[0] or None in g.hand[0]:
            messagebox.showinfo("Tausch", "Gerade ist kein Tausch möglich.")
            return
        self.busy("Rechne alle Tauschmöglichkeiten durch …")
        lines = []
        for rate, m in E.best_swaps(g)[:3]:
            what = "Nicht tauschen" if m is None else \
                f"Offene {E.label(m[0])} auf die Hand, {E.label(m[1])} offen hinlegen"
            lines.append(f"{what}  ({rate:.0%} nicht Jammerlappen)")
        self.advice.config(text="TAUSCH:\n1. " + "\n2. ".join(lines[:1]) +
                           "".join(f"\nAlternative: {x}" for x in lines[1:]) +
                           "\nWenn du tauschst, danach „Kartentausch eintragen“ klicken.")

    def refresh(self):
        g = self.g
        lines = [f"Pot: {len(g.pot)} Karten" +
                 (f", zu schlagen: {g.top} ({'abwärts ↓' if g.down else 'aufwärts ↑'})" if g.top else ", freie Wahl") +
                 f"   |   Nachziehstapel: {len(g.pile)}   |   Richtung: {'im' if g.dir == 1 else 'gegen den'} Uhrzeigersinn",
                 f"Deine Hand: {show(g.hand[0])}"]
        for i, name in enumerate(g.names):
            hand = "" if i == 0 else f"Hand {len(g.hand[i])}: {show(g.hand[i])};  "
            done = "  ✔ fertig" if i in g.out else ""
            lines.append(f"{'▶ ' if i == g.turn else '    '}{name}: {hand}offen: {show(g.opn[i])};  verdeckt: {len(g.hid[i])}{done}")
        self.status.config(text="\n".join(lines))
        self.who.set(g.turn)
        self.advise()

    def advise(self):
        g = self.g
        missing = g.hand[0].count(None)
        hit = None if 0 in g.out or missing else g.can_interject(0)
        if 0 in g.out:
            text = "Geschafft – du bist NICHT der Jammerlappen! 🎉"
        elif g.winner_over():
            text = "Spiel vorbei: Du bist diesmal der Jammerlappen."
        elif missing:
            text = f"Ziehe {missing} Karte(n) und klicke an, was du gezogen hast."
        elif hit and g.turn != 0:
            text = f"⚡ SOFORT ZWISCHENSCHMEISSEN: {hit[1]} × {E.label(hit[0])}! (Dann bei „Wer legt?“ dich wählen.)"
        elif g.turn != 0:
            text = f"{g.names[g.turn]} ist dran. Trage ein, was gelegt wird."
        else:
            self.busy("Du bist dran – ich rechne …")
            ranked = E.best_moves(g)
            rate, move = ranked[0]
            hidden, stuck = E.odds(g, move)
            if any(m[0] == "V" for _, m in ranked):
                hidden = E.odds(g, ("V", None, 1))[0]
            text = "DU BIST DRAN:  " + E.describe(move)
            if move[0] == "O" and not g.legal(move[1]):
                text += "\n(Nichts passt: Diese Karte mitsamt Pot aufnehmen.)"
            if rate is None:
                text += "\n(Einzig möglicher Zug.)"
            else:
                text += f"\nChance, nicht Jammerlappen zu werden: ca. {rate:.0%}"
                if any(r > rate for r, _ in ranked[1:4]):
                    text += " (Reihenfolge berücksichtigt die Vorausschau)"
                for r, m in ranked[1:4]:
                    text += f"\n   Alternative: {E.describe(m)} ({r:.0%})"
            if any(m[0] == "V" for _, m in ranked):
                text += f"\nTrefferchance verdeckte Karte: {hidden:.0%}"
            if stuck is not None:
                text += f"\nChance, dass nach diesem Zug ein Gegner den Pot nehmen muss: ca. {stuck:.0%}"
        self.advice.config(text=text)


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
