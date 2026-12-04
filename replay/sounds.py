"""Sound files of your own for the table screen, in place of the sounds it makes itself (effects.js).

Put a file named after the moment it is for in the sounds folder (`--sounds`, by default `sounds` in the data
folder, so a deploy never replaces it and git never sees it): `foul.mp3` plays for a foul instead of the
sad trombone made in code. The moments are `NAMES`; the file types are `TYPES`, any of which a browser plays.
A moment with no file keeps the built-in sound.

Sound files stay out of git on purpose: the repository is public, and a clip found on the web usually comes
with no right to publish it.
"""

from __future__ import annotations

from pathlib import Path

NAMES = ("pot", "foul", "replay", "win", "sound-on")
TYPES = {".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".wav": "audio/wav", ".m4a": "audio/mp4"}
LARGEST = 5_000_000  # bytes: a sound effect is seconds long; anything bigger is a mistake


def find_sounds(folder: Path | None) -> dict[str, Path]:
    """The sound file for each moment that has one. With several files for one moment, the first type in
    `TYPES` wins. Files that are too big, or named after no moment, are left out."""
    found: dict[str, Path] = {}
    if folder is None or not folder.is_dir():
        return found
    for name in NAMES:
        for suffix in TYPES:
            path = folder / f"{name}{suffix}"
            try:
                if path.is_file() and 0 < path.stat().st_size <= LARGEST:
                    found[name] = path
                    break
            except OSError:
                continue  # gone or locked while it is being copied in: try again on the next look
    return found


def sound_urls(found: dict[str, Path]) -> dict[str, str]:
    """Where the screen fetches each sound. The time the file last changed and its size are in the address, so
    a file replaced with another one of the same name is fetched again. Both, because Windows keeps a file's
    time when it is copied over another one."""
    urls = {}
    for name, path in found.items():
        try:
            stat = path.stat()
        except OSError:
            continue
        urls[name] = f"/sounds/{path.name}?v={stat.st_mtime_ns}-{stat.st_size}"
    return urls
