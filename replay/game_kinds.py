"""The kinds of game played on the table and the balls each one uses.

One entry per kind in `GAME_KINDS`: its name, its balls and whether it is scored in balls or points. The rest
of the app reads the kinds from here (the remote's choice of game, the snooker ball values, the balls the
virtual table expects), so a new kind of game is one new entry here.

Each ball has the colour it is made in, which tells the balls apart on the table camera (see layout.py), and
for pool its number and whether it is striped. The colours are the usual ones of a pool or snooker set; the
camera sees them a little differently, so they are matched to the nearest, not exactly.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BallType:
    """One kind of ball in a set: `count` of them (snooker has 15 reds, the others are one of a kind)."""

    name: str  # "cue", "1" to "15", or a snooker colour
    colour: str  # CSS #rrggbb
    number: int | None = None  # printed on the ball (pool)
    stripe: bool = False  # white with a band of `colour` (pool 9 to 15)
    points: int = 0  # what potting it scores (snooker)
    count: int = 1
    cue: bool = False


@dataclass(frozen=True)
class GameKind:
    """A kind of game: its name as shown and stored, its balls, and whether its score is in points."""

    name: str
    balls: tuple[BallType, ...]
    points: bool = False  # scored in points (snooker), not balls potted

    @property
    def ball_count(self) -> int:
        """How many balls a full set has, the cue ball included."""
        return sum(b.count for b in self.balls)


CUE_BALL = BallType("cue", "#f4f2ea", cue=True)

# The colours of pool balls 1 to 8; 9 to 15 are the stripes of 1 to 7.
POOL_COLOURS = {
    1: "#f2c200",  # yellow
    2: "#1f4fbf",  # blue
    3: "#d8262c",  # red
    4: "#5b2b8c",  # purple
    5: "#f07a1a",  # orange
    6: "#1d8a4a",  # green
    7: "#7a1f24",  # maroon
    8: "#151515",  # black
}


def pool_ball(number: int) -> BallType:
    stripe = number > 8
    return BallType(str(number), POOL_COLOURS[number - 8 if stripe else number], number=number, stripe=stripe)


GAME_KINDS: dict[str, GameKind] = {
    kind.name: kind
    for kind in (
        GameKind("8-ball", (CUE_BALL, *(pool_ball(n) for n in range(1, 16)))),
        GameKind("9-ball", (CUE_BALL, *(pool_ball(n) for n in range(1, 10)))),
        GameKind(
            "snooker",
            (
                CUE_BALL,
                BallType("red", "#c81e1e", points=1, count=15),
                BallType("yellow", "#f2c200", points=2),
                BallType("green", "#1d8a4a", points=3),
                BallType("brown", "#6b3d1f", points=4),
                BallType("blue", "#1f4fbf", points=5),
                BallType("pink", "#f08cb4", points=6),
                BallType("black", "#151515", points=7),
            ),
            points=True,
        ),
    )
}

KINDS = tuple(GAME_KINDS)  # the order the remote offers them in; the first is the default
