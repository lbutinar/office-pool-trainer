"""The kinds of game (game_kinds.py): their checks, the remote's ball buttons, and kinds no longer known."""

import pytest
from game_kinds import CUE_BALL, GAME_KINDS, BallType, GameKind, game_kind, luminance


def test_the_snooker_buttons_look_as_before():
    # The remote styled them by name before: black text on yellow and pink, the reds across the row, an
    # outline round the black. Now each kind's balls say so themselves.
    buttons = {b["ball"]: b for b in GAME_KINDS["snooker"].rules()["balls"]}
    assert {n for n, b in buttons.items() if b["text"] == "#000"} == {"yellow", "pink"}
    assert {n for n, b in buttons.items() if b["wide"]} == {"red"}
    assert {n for n, b in buttons.items() if b["outline"]} == {"black"}


def test_luminance():
    assert luminance("#000000") == 0 and luminance("#ffffff") == pytest.approx(1)
    assert luminance("#e9c822") > luminance("#c0262d")  # a yellow is lighter than a red


@pytest.mark.parametrize(
    ("balls", "points", "penalties"),
    [
        ((CUE_BALL, BallType("gold", "#d4af37", points=5)), False, ()),  # points on a kind scored in balls
        ((CUE_BALL, BallType("gold", "#d4af37")), True, ()),  # a ball without points, in a points kind
        ((CUE_BALL, BallType("gold", "#d4af37", points=5)), True, (0,)),
    ],
)
def test_a_kind_whose_balls_and_scoring_dont_agree_is_refused(balls, points, penalties):
    with pytest.raises(ValueError, match="bar"):
        GameKind("bar", balls, points=points, penalties=penalties)


def test_every_kind_agrees_with_its_balls():
    assert all(isinstance(kind, GameKind) for kind in GAME_KINDS.values())  # each was checked when made


def test_a_kind_no_longer_known_is_plain():
    kind = game_kind("bowls")
    assert (kind.name, kind.balls, kind.points, kind.penalties, kind.run) == ("bowls", (), False, (), "run")
    assert game_kind("snooker") is GAME_KINDS["snooker"]
