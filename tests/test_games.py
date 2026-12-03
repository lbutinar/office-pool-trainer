"""The game state machine, with the cases decision record 0002 point 4 asks for: retries count once, two
*End game* taps end the game once, commands from an out-of-date view are refused."""

import itertools
from datetime import datetime

import pytest
from games import GAME_OVER_SECONDS, Table, start_of_day
from store import DB_NAME, Store

NOON = datetime(2026, 12, 3, 12, 0).timestamp()


class Clock:
    def __init__(self, now: float = NOON) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class FakeShots:
    def __init__(self) -> None:
        self.has_shot = False
        self.calls: list[str] = []

    def replay_last(self) -> bool:
        self.calls.append("replay")
        return self.has_shot

    def skip(self) -> bool:
        self.calls.append("skip")
        return True


ids = (f"command-{n:04d}" for n in itertools.count())


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / DB_NAME)
    yield s
    s.close()


@pytest.fixture
def shots():
    return FakeShots()


@pytest.fixture
def table(store, shots, clock):
    return Table(store, shots, clock=clock)


def send(
    table: Table, action: str, version: int | None = None, command_id: str | None = None, **args
) -> dict:
    """A tap on a remote that shows the current state (unless `version` says otherwise)."""
    command = {"id": command_id or next(ids), "action": action, "version": table.version, **args}
    if version is not None:
        command["version"] = version
    return table.command(command)


def ok(answer: dict) -> dict:
    assert answer["ok"], answer
    return answer


def add_players(table: Table, *names: str) -> list[int]:
    for name in names:
        ok(send(table, "add_player", name=name))
    view = table.view()
    return [next(p["id"] for p in view["players"] if p["name"] == n) for n in names]


def start(table: Table, *names: str, kind: str = "8-ball") -> list[int]:
    """Set up and start a game between two new players; returns their ids."""
    ok(send(table, "new_game"))
    ok(send(table, "kind", kind=kind))
    players = add_players(table, *names)
    ok(send(table, "start"))
    return players


def test_a_whole_game_from_the_remote(table, clock):
    view = table.view()
    assert view["state"] == "idle" and view["game"] is None and view["last"] is None
    ok(send(table, "new_game"))
    assert table.view()["setup"] == {"kind": "8-ball", "picked": [], "breaker": None}
    ok(send(table, "kind", kind="9-ball"))
    ana, bor = add_players(table, "Ana", "Bor")  # a new player is picked straight away
    assert table.view()["setup"] == {"kind": "9-ball", "picked": [ana, bor], "breaker": ana}
    ok(send(table, "breaker", player=bor))
    ok(send(table, "start"))
    clock.now += 125
    game = table.view()["game"]
    assert table.state == "playing"
    assert game["kind"] == "9-ball" and game["breaker"] == bor and game["elapsed"] == 125
    assert [p["name"] for p in game["players"]] == ["Ana", "Bor"] and game["today"] == [0, 0]

    clock.now += 475
    ok(send(table, "end", winner=bor))
    view = table.view()
    assert view["state"] == "idle" and view["game"] is None and view["game_over"]
    assert view["last"]["winner"] == bor and view["last"]["duration"] == 600
    assert view["last"]["today"] == [0, 1] and view["last"]["all_time"] == [0, 1]
    clock.now += GAME_OVER_SECONDS
    assert not table.view()["game_over"]  # the screen goes back to the free table


def test_every_change_moves_the_version_on_and_refusals_do_not(table):
    v = table.version
    ok(send(table, "new_game"))
    assert table.version == v + 1
    assert not send(table, "start")["ok"]  # nobody picked yet
    assert not send(table, "kind", kind="darts")["ok"]
    assert table.version == v + 1


def test_a_retried_command_counts_once_and_gets_the_same_answer(table):
    ok(send(table, "new_game"))
    first = send(table, "add_player", command_id="retry-0001", name="Ana")
    again = send(table, "add_player", command_id="retry-0001", name="Ana")
    assert first == {"ok": True} and again == {"ok": True, "repeat": True}
    assert [p["name"] for p in table.view()["players"]] == ["Ana"]
    add_players(table, "Bor")
    v = table.version
    ok(send(table, "start", command_id="start-0001"))
    assert send(table, "start", command_id="start-0001", version=v) == {"ok": True, "repeat": True}
    assert table.state == "playing"


def test_a_retry_after_a_restart_still_counts_once(store, shots, clock):
    table = Table(store, shots, clock=clock)
    ok(send(table, "new_game"))
    ana, bor = add_players(table, "Ana", "Bor")
    ok(send(table, "start"))
    v = table.version
    ok(send(table, "end", command_id="end-0001", winner=ana))
    restarted = Table(store, shots, clock=clock)  # a deploy, while the phone retries its End game
    assert send(restarted, "end", command_id="end-0001", version=v, winner=ana)["repeat"]
    assert restarted.view()["last"]["today"] == [1, 0]


def test_two_end_game_taps_end_the_game_once(table):
    ana, bor = start(table, "Ana", "Bor")
    seen = table.version  # both phones show the game
    ok(send(table, "end", version=seen, winner=ana))
    second = send(table, "end", version=seen, winner=bor)
    assert second == {"ok": False, "conflict": True}
    assert table.view()["last"]["winner"] == ana


@pytest.mark.parametrize(
    ("action", "args"),
    [("start", {}), ("pick", {"player": "first"}), ("breaker", {"player": "first"}), ("cancel", {}),
     ("kind", {"kind": "snooker"})],
)  # fmt: skip
def test_set_up_commands_from_an_out_of_date_view_are_refused(table, action, args):
    ok(send(table, "new_game"))
    ana, _ = add_players(table, "Ana", "Bor")
    old = table.version
    ok(send(table, "kind", kind="9-ball"))  # someone else changed something meanwhile
    args = {k: ana if v == "first" else v for k, v in args.items()}
    assert send(table, action, version=old, **args) == {"ok": False, "conflict": True}
    assert table.view()["setup"]["kind"] == "9-ball" and table.state == "setup"


def test_adding_a_player_is_not_held_up_by_another_phone(table):
    ok(send(table, "new_game"))
    old = table.version
    ok(send(table, "kind", kind="snooker"))
    ok(send(table, "add_player", version=old, name="Ana"))  # typing takes time; the name isn't lost


def test_picking_players(table):
    ok(send(table, "new_game"))
    ana, bor, cene = add_players(table, "Ana", "Bor", "Cene")  # Cene isn't picked: two already
    assert table.view()["setup"]["picked"] == [ana, bor]
    assert send(table, "pick", player=cene) == {
        "ok": False,
        "error": "Two players already. Tap one to take them out first.",
    }
    ok(send(table, "pick", player=ana))  # out
    assert table.view()["setup"] == {"kind": "8-ball", "picked": [bor], "breaker": None}
    ok(send(table, "pick", player=cene))
    assert table.view()["setup"]["picked"] == [bor, cene] and table.view()["setup"]["breaker"] == bor
    assert not send(table, "breaker", player=ana)["ok"]  # not playing
    assert not send(table, "pick", player=999)["ok"]
    assert not send(table, "pick", player=True)["ok"]


def test_names_that_are_taken_or_empty_are_refused(table):
    ok(send(table, "new_game"))
    add_players(table, "Ana")
    assert send(table, "add_player", name="ana") == {"ok": False, "error": "Ana is already a player."}
    assert not send(table, "add_player", name="  ")["ok"]
    assert not send(table, "add_player", name=None)["ok"]


def test_commands_that_dont_fit_the_state_are_refused(table):
    assert send(table, "end", winner=None) == {"ok": False, "error": "No game is on."}
    assert send(table, "start") == {"ok": False, "error": "No game is on."}
    assert send(table, "rematch", breaker=1) == {"ok": False, "error": "No game to play again yet."}
    start(table, "Ana", "Bor")
    assert send(table, "new_game") == {"ok": False, "error": "A game is on."}
    assert not send(table, "end", winner=999)["ok"]


def test_cancel_and_no_result(table):
    ok(send(table, "new_game"))
    ok(send(table, "cancel"))
    assert table.state == "idle"
    start(table, "Ana", "Bor")
    ok(send(table, "end", winner=None))
    last = table.view()["last"]
    assert last["winner"] is None and last["today"] == [0, 0]  # an abandoned game counts for nothing


def test_rematch_keeps_the_players_and_the_game_and_counts_today(table, clock):
    ana, bor = start(table, "Ana", "Bor", kind="9-ball")
    ok(send(table, "end", winner=ana))
    ok(send(table, "rematch", breaker=bor))
    game = table.view()["game"]
    assert game["kind"] == "9-ball" and game["breaker"] == bor and game["today"] == [1, 0]
    ok(send(table, "end", winner=bor))
    clock.now += 60
    ok(send(table, "rematch", breaker=ana))
    assert table.view()["game"]["today"] == [1, 1]
    assert not send(table, "rematch", breaker=ana)["ok"]  # a game is on


def test_a_new_game_starts_with_the_last_kind(table):
    ana, _ = start(table, "Ana", "Bor", kind="snooker")
    ok(send(table, "end", winner=ana))
    ok(send(table, "new_game"))
    assert table.view()["setup"]["kind"] == "snooker"


def test_today_starts_at_midnight(table, clock):
    ana, bor = start(table, "Ana", "Bor")
    ok(send(table, "end", winner=ana))
    clock.now = start_of_day(NOON) + 86400 + 3600  # 1:00 the next day
    ok(send(table, "rematch", breaker=bor))
    view = table.view()
    assert view["game"]["today"] == [0, 0] and view["last"]["all_time"] == [1, 0]


def test_a_game_survives_a_restart(store, shots, clock):
    table = Table(store, shots, clock=clock)
    start(table, "Ana", "Bor")
    restarted = Table(store, shots, clock=clock)
    assert restarted.state == "playing"
    assert restarted.version > 0 and restarted.view()["game"]["players"][0]["name"] == "Ana"


def test_versions_from_before_a_restart_are_never_current(store, shots, clock):
    table = Table(store, shots, clock=clock)
    ok(send(table, "new_game"))
    clock.now += 1
    assert Table(store, shots, clock=clock).version > table.version


def test_replay_and_skip_work_in_any_state_without_a_version(table, shots):
    v = table.version
    assert send(table, "replay", version=0) == {"ok": False, "error": "No shot to replay yet."}
    shots.has_shot = True
    ok(send(table, "replay", version=0))
    ok(send(table, "skip", version=0))
    assert shots.calls == ["replay", "replay", "skip"]
    assert table.version == v  # replays don't change the game


@pytest.mark.parametrize(
    "command",
    [
        {"action": "new_game"},
        {"id": "short", "action": "new_game"},
        {"id": "command-long-enough", "action": "fly"},
    ],
)
def test_malformed_commands_raise(table, command):
    with pytest.raises(ValueError):
        table.command(command)


def test_a_command_that_fails_while_saving_changes_nothing(table, store, monkeypatch):
    ok(send(table, "new_game"))
    v = table.version

    def broken(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(store, "save_command", broken)
    with pytest.raises(OSError):
        send(table, "cancel")
    assert table.state == "setup" and table.version == v
