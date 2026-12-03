"""What the table is doing: nobody playing, setting up a game, or a game being played (decision record 0002).

One state on the server, two kinds of view: the table screen and any number of phone remotes. Remotes send
commands; `Table.command` handles one at a time and saves each command's changes, with its id, in one
database transaction (`store.py`).

Several phones, one game (0002 point 4):

- The state has a `version` that goes up with every change. Every view shows the version it was drawn from.
- Every command has an `id`, made by the phone when the button is pressed and sent again unchanged on a retry.
  A command id that was seen before changes nothing and gets the first answer again.
- Commands that act on what the player saw (`VERSIONED`) also carry the version the phone was showing, and are
  refused as a conflict if the state has moved on since. Of two phones tapping *End game* at once, only the
  first ends the game; the other phone redraws and sees the result.

States:

- `idle`: nobody playing. The screen shows the live table and the QR code, and for `GAME_OVER_SECONDS` after
  a game the result. *Start game* opens the set-up; *Rematch* starts the last game's players again (0003
  point 5).
- `setup`: the kind of game, the two players and who breaks, chosen on a remote and shown on the screen.
- `playing`: a game is on. *End game* saves the winner, or no result for a game that was abandoned.

*Replay last shot* and *Skip* work in every state and are not checked against the version.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Protocol

from store import KINDS, Game, Store

log = logging.getLogger(__name__)

GAME_OVER_SECONDS = 20.0
VERSIONED = frozenset({"new_game", "kind", "pick", "breaker", "start", "cancel", "end", "rematch"})
ACTIONS = VERSIONED | {"add_player", "replay", "skip"}
REFUSED_IN = {"idle": "No game is on.", "setup": "A game is being set up.", "playing": "A game is on."}


class ShotControl(Protocol):
    """What the remote's *Replay last shot* and *Skip* need (see shot_replay.ShotReplay)."""

    def replay_last(self) -> bool: ...

    def skip(self) -> bool: ...


class Refused(Exception):
    """A command that can't be done in this state; the message is shown on the remote."""


@dataclass(frozen=True)
class Setup:
    """A game being set up: its kind, the players picked so far (in the order picked), and who breaks."""

    kind: str = KINDS[0]
    picked: tuple[int, ...] = ()
    breaker: int | None = None


@dataclass
class _State:
    name: str = "idle"
    setup: Setup | None = None
    game: Game | None = None
    extra: dict = field(default_factory=dict)


def start_of_day(now: float) -> float:
    """Local midnight before `now`, for today's tally."""
    return datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


class Table:
    """The state machine. Thread-safe: commands take turns."""

    def __init__(
        self,
        store: Store,
        shots: ShotControl | None = None,
        clock: Callable[[], float] = time.time,
    ):
        self._store = store
        self._shots = shots
        self._clock = clock
        self._lock = threading.Lock()
        # Starts from the time in milliseconds, so a version from before a restart is never mistaken for a
        # current one.
        self._version = int(clock() * 1000)
        self._state = _State()
        game = store.current_game()  # a game survives a restart (a deploy)
        if game is not None:
            self._state = _State("playing", game=game)

    @property
    def version(self) -> int:
        return self._version

    @property
    def state(self) -> str:
        return self._state.name

    # --- commands

    def command(self, command: dict) -> dict:
        """Handle one remote command: `{"id": ..., "action": ..., "version": ..., ...}`.

        Answers `{"ok": True}`, `{"ok": False, "conflict": True}` (sent from an out-of-date view) or
        `{"ok": False, "error": "..."}`, plus `"repeat": True` when this command id was handled before.
        Raises ValueError for a command that is malformed (no id, unknown action).
        """
        command_id = command.get("id")
        if not isinstance(command_id, str) or not 8 <= len(command_id) <= 64:
            raise ValueError("a command needs an id of 8 to 64 characters")
        action = command.get("action")
        if action not in ACTIONS:
            raise ValueError(f"unknown action {action!r}")
        with self._lock:
            saved = self._store.command_answer(command_id)
            if saved is not None:
                return {**saved, "repeat": True}
            now = self._clock()
            before = self._state
            changed = False
            try:
                with self._store.transaction():
                    if action in VERSIONED and command.get("version") != self._version:
                        answer: dict = {"ok": False, "conflict": True}
                    else:
                        try:
                            changed = self._apply(action, command, now)
                            answer = {"ok": True}
                        except Refused as refused:
                            answer = {"ok": False, "error": str(refused)}
                    self._store.save_command(command_id, action, answer, now)
            except BaseException:
                self._state = before  # nothing was saved, so nothing happened
                raise
            if changed:
                self._version += 1
            if not answer["ok"]:
                log.info("remote %s: %s", action, answer.get("error", "conflict"))
            return answer

    def _apply(self, action: str, c: dict, now: float) -> bool:
        """Do one command. Returns whether the state changed. Raises Refused before writing anything."""
        s = self._state
        if action == "replay":
            if self._shots is None or not self._shots.replay_last():
                raise Refused("No shot to replay yet.")
            return False
        if action == "skip":
            if self._shots is not None:
                self._shots.skip()
            return False

        if action in ("new_game", "rematch"):
            self._need("idle")
            if action == "new_game":
                last = self._store.last_game()
                self._state = _State("setup", setup=Setup(kind=last.kind if last else KINDS[0]))
                return True
            last = self._store.last_game()
            if last is None:
                raise Refused("No game to play again yet.")
            breaker = self._player_in(c.get("breaker"), last.players)
            self._state = _State(
                "playing", game=self._store.start_game(last.kind, last.player1, last.player2, breaker, now)
            )
            log.info("game %d: rematch", self._state.game.id)
            return True

        if action == "end":
            self._need("playing")
            game = s.game
            winner = c.get("winner")
            if winner is not None:
                winner = self._player_in(winner, game.players)
            self._store.end_game(game.id, winner, now)
            self._state = _State("idle")
            log.info("game %d ended, winner %s", game.id, winner)
            return True

        # The rest happen while setting up a game.
        self._need("setup")
        setup = s.setup
        if action == "cancel":
            self._state = _State("idle")
        elif action == "kind":
            kind = c.get("kind")
            if kind not in KINDS:
                raise Refused("Unknown game.")
            self._state = replace(s, setup=replace(setup, kind=kind))
        elif action == "pick":
            player = self._existing_player(c.get("player"))
            self._state = replace(s, setup=self._toggle(setup, player))
        elif action == "add_player":
            name = c.get("name")
            if not isinstance(name, str):
                raise Refused("Type a name.")
            try:
                player = self._store.add_player(name, now)
            except ValueError as error:
                raise Refused(str(error)) from None
            if len(setup.picked) < 2:
                setup = self._toggle(setup, player.id)
            self._state = replace(s, setup=setup)
        elif action == "breaker":
            breaker = self._player_in(c.get("player"), setup.picked)
            self._state = replace(s, setup=replace(setup, breaker=breaker))
        elif action == "start":
            if len(setup.picked) != 2 or setup.breaker is None:
                raise Refused("Pick two players first.")
            game = self._store.start_game(setup.kind, *setup.picked, setup.breaker, now)
            self._state = _State("playing", game=game)
            log.info("game %d started: %s", game.id, setup.kind)
        return True

    def _need(self, state: str) -> None:
        now = self._state.name
        if now != state:
            raise Refused(REFUSED_IN[now])

    def _existing_player(self, player: object) -> int:
        if type(player) is not int or self._store.player(player) is None:
            raise Refused("Unknown player.")
        return player

    @staticmethod
    def _player_in(player: object, players: tuple[int, ...]) -> int:
        if type(player) is not int or player not in players:
            raise Refused("That player isn't in this game.")
        return player  # type: ignore[return-value]

    @staticmethod
    def _toggle(setup: Setup, player: int) -> Setup:
        """Pick a player, or unpick one already picked. The first player picked breaks unless changed."""
        if player in setup.picked:
            picked = tuple(p for p in setup.picked if p != player)
        elif len(setup.picked) >= 2:
            raise Refused("Two players already. Tap one to take them out first.")
        else:
            picked = (*setup.picked, player)
        breaker = setup.breaker if setup.breaker in picked else (picked[0] if len(picked) == 2 else None)
        return replace(setup, picked=picked, breaker=breaker)

    # --- what the screen and the remotes show

    def view(self) -> dict:
        """Everything the screen and the remotes draw from, with the version it belongs to."""
        with self._lock:
            now = self._clock()
            s = self._state
            players = self._store.players()
            names = {p.id: p.name for p in players}
            view: dict = {
                "version": self._version,
                "state": s.name,
                "kinds": list(KINDS),
                "players": [{"id": p.id, "name": p.name} for p in players],
                "setup": None,
                "game": None,
                "last": None,
                "game_over": False,
            }
            if s.setup is not None:
                setup = s.setup
                view["setup"] = {"kind": setup.kind, "picked": list(setup.picked), "breaker": setup.breaker}
            if s.game is not None:
                g = s.game
                view["game"] = {
                    **self._game_view(g, names, now),
                    "breaker": g.breaker,
                    "elapsed": round(max(0.0, now - g.started_at)),
                }
            last = self._store.last_game()
            if last is not None and last.ended_at is not None:
                view["last"] = {
                    **self._game_view(last, names, now),
                    "winner": last.winner,
                    "duration": round(last.ended_at - last.started_at),
                    "ago": round(max(0.0, now - last.ended_at)),
                    "all_time": list(self._store.wins(last.player1, last.player2, last.kind)),
                }
                view["game_over"] = s.name == "idle" and now - last.ended_at < GAME_OVER_SECONDS
            return view

    def _game_view(self, g: Game, names: dict[int, str], now: float) -> dict:
        return {
            "id": g.id,
            "kind": g.kind,
            "players": [{"id": p, "name": names.get(p, "?")} for p in g.players],
            # Today's tally between the two, in the order of `players` (0003 point 5).
            "today": list(self._store.wins(g.player1, g.player2, g.kind, since=start_of_day(now))),
        }
