"""The score of a game, worked out from its taps and its shots (decision records 0002 point 5, 0003 point 6).

Only the taps on the remotes (*Potted*, *Foul*, *Swap turn*) and the shots the app detected are saved. The
score, the fouls, who is at the table and the current run are worked out from them again after every change,
so *Undo* and *Swap turn* simply give new numbers.

Turns (0003 point 6). The game starts with the breaker at the table. A detected shot belongs to the player at
the table when it starts, and its taps are the ones made from its start until the next shot starts (so a
*Potted* tapped while the balls are still rolling, or just after, counts for that shot). When a shot's taps
are in, the shooter keeps the table if they include a *Potted* for the shooter and no *Foul* by the shooter;
otherwise the opponent comes to the table. A *Swap turn* in a shot's taps then hands the table over once more.
Taps made before the first shot was detected count for the breaker, but no turn passes on them: there was no
shot.

A run (a break in snooker) is what the player at the table potted since they came to the table: balls in pool,
points in snooker.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field

from game_kinds import GAME_KINDS
from store import Game, Tap

SNOOKER_BALLS = {b.name: b.points for b in GAME_KINDS["snooker"].balls if b.points}  # red 1 ... black 7
# How each snooker ball looks on the remote's buttons and the screen's strip. The table status sends both
# (`snooker_balls`), so the browser pages keep no copy of the balls of their own.
SNOOKER_COLOURS = {
    "red": "#c0262d",
    "yellow": "#e9c822",
    "green": "#1f7a3a",
    "brown": "#7a4a24",
    "blue": "#2457c5",
    "pink": "#e98bb0",
    "black": "#111111",
}
SNOOKER_PENALTIES = (4, 5, 6, 7)
FOUL_KINDS = ("cue_ball", "no_rail", "wrong_ball", "double_hit", "other")


@dataclass
class Side:
    """One player's part of the score."""

    player: int
    balls: int = 0  # balls potted
    points: int = 0  # snooker: points for balls potted plus the opponent's foul penalties
    fouls: int = 0
    foul_kinds: dict[str, int] = field(default_factory=dict)  # fouls given a kind, by kind
    best_run: int = 0  # the most potted in one visit to the table: balls, or points in snooker


@dataclass(frozen=True)
class Score:
    sides: tuple[Side, Side]  # in the order of the game's players
    turn: int  # the player at the table
    run: int  # what the player at the table has potted in this visit: balls, or points in snooker
    shots: int  # shots detected
    last_tap: Tap | None  # what *Undo* takes back

    def side(self, player: int) -> Side:
        return self.sides[0] if self.sides[0].player == player else self.sides[1]

    def leader(self, snooker: bool) -> int | None:
        """The player ahead, or None when level."""
        a, b = self.sides
        key = (lambda s: s.points) if snooker else (lambda s: s.balls)
        if key(a) == key(b):
            return None
        return a.player if key(a) > key(b) else b.player


def score(game: Game, shot_starts: list[float], taps: list[Tap]) -> Score:
    """The score from the game's shots (their start times) and its taps that were not taken back."""
    snooker = game.kind == "snooker"
    sides = (Side(game.player1), Side(game.player2))
    by_player = {s.player: s for s in sides}
    taps = sorted(taps, key=lambda t: (t.made_at, t.id))
    starts = sorted(shot_starts)

    for tap in taps:
        side = by_player[tap.player]
        if tap.action == "pot":
            side.balls += 1
            side.points += tap.points
        elif tap.action == "foul":
            side.fouls += 1
            if tap.foul_kind is not None:
                side.foul_kinds[tap.foul_kind] = side.foul_kinds.get(tap.foul_kind, 0) + 1
            by_player[game.opponent(tap.player)].points += tap.points

    # Taps by shot: window 0 is before the first shot, window i the taps of shot i.
    windows: list[list[Tap]] = [[] for _ in range(len(starts) + 1)]
    for tap in taps:
        windows[bisect_right(starts, tap.made_at)].append(tap)

    holder = game.breaker
    shooter_before: int | None = None
    run = 0
    for number, window in enumerate(windows):
        shooter = holder
        if shooter != shooter_before:
            run = 0
        run += sum((t.points if snooker else 1) for t in window if t.action == "pot" and t.player == shooter)
        side = by_player[shooter]
        side.best_run = max(side.best_run, run)
        if number > 0:
            potted = any(t.action == "pot" and t.player == shooter for t in window)
            fouled = any(t.action == "foul" and t.player == shooter for t in window)
            holder = shooter if potted and not fouled else game.opponent(shooter)
        if sum(t.action == "swap" for t in window) % 2:
            holder = game.opponent(holder)
        shooter_before = shooter

    return Score(
        sides=sides,
        turn=holder,
        run=run if holder == shooter_before else 0,
        shots=len(starts),
        last_tap=taps[-1] if taps else None,
    )
