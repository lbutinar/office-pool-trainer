"""Sound files of your own for the table screen (sounds.py)."""

import os

from sounds import LARGEST, find_sounds, sound_urls


def test_files_named_after_a_moment_are_found(tmp_path):
    (tmp_path / "foul.mp3").write_bytes(b"trombone")
    (tmp_path / "win.wav").write_bytes(b"fanfare")
    (tmp_path / "goal.mp3").write_bytes(b"not a moment")
    (tmp_path / "pot.txt").write_bytes(b"not a sound")
    (tmp_path / "replay.mp3").write_bytes(b"")  # empty: still being copied in
    (tmp_path / "sound-on.ogg").mkdir()  # a folder, not a file
    found = find_sounds(tmp_path)
    assert {name: p.name for name, p in found.items()} == {"foul": "foul.mp3", "win": "win.wav"}


def test_one_file_per_moment_and_no_huge_ones(tmp_path):
    (tmp_path / "foul.wav").write_bytes(b"wav")
    (tmp_path / "foul.mp3").write_bytes(b"mp3")
    (tmp_path / "pot.mp3").write_bytes(b"x" * (LARGEST + 1))
    assert {name: p.name for name, p in find_sounds(tmp_path).items()} == {"foul": "foul.mp3"}


def test_no_folder_means_no_files(tmp_path):
    assert find_sounds(None) == {} and find_sounds(tmp_path / "missing") == {}


def test_urls_change_when_the_file_does(tmp_path):
    path = tmp_path / "foul.mp3"
    path.write_bytes(b"one")
    first = sound_urls(find_sounds(tmp_path))["foul"]
    assert first.startswith("/sounds/foul.mp3?v=")
    path.write_bytes(b"two")
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    assert sound_urls(find_sounds(tmp_path))["foul"] != first


def test_urls_change_when_a_file_of_another_size_keeps_the_time(tmp_path):
    # Windows keeps a file's time when another file is copied over it.
    path = tmp_path / "foul.mp3"
    path.write_bytes(b"one")
    stat = path.stat()
    first = sound_urls(find_sounds(tmp_path))["foul"]
    path.write_bytes(b"a longer clip")
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert sound_urls(find_sounds(tmp_path))["foul"] != first
