"""``bispub.toml``: what to publish and how, kept next to the mod's sources."""
from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .publish import TAGS, Settings, SettingsError
from .steam import Item

NAME = "bispub.toml"
TYPES = {"mod": str, "id": int, "title": str, "description": str, "description_file": str, "preview": str, "screenshots": list, "videos": list,
         "tags": list, "visibility": str, "links": dict}


@dataclass
class Config:
    path: Path | None = None
    mod: Path | None = None
    settings: Settings = None

    def save_id(self, id: int) -> None:
        """Write the id of a new item into the file, leaving the rest of it alone."""
        with open(self.path, encoding="utf-8", newline="") as f:
            text = f.read()
        nl = "\r\n" if "\r\n" in text else "\n"
        head = re.search(r"^[ \t]*\[publish\][^\r\n]*(\r?\n|$)", text, re.M)
        end = re.search(r"^[ \t]*\[", text[head.end():], re.M)
        end = head.end() + end.start() if end else len(text)
        body, n = re.subn(r"^([ \t]*id[ \t]*=[ \t]*)\d+", rf"\g<1>{id}", text[head.end():end], count=1, flags=re.M)
        if not n:
            body = f"id = {id}{nl}" + body
        start = text[:head.end()]
        with open(self.path, "w", encoding="utf-8", newline="") as f:
            f.write(start + ("" if start.endswith("\n") else nl) + body + text[end:])


def find(folder: Path) -> Path | None:
    """The bispub.toml in ``folder`` or the nearest folder above it."""
    folder = folder.absolute()
    return next((d / NAME for d in (folder, *folder.parents) if (d / NAME).is_file()), None)


def load(path: Path | None) -> Config:
    if path is None:
        return Config(settings=Settings())
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise SettingsError(f"{path}: {e}") from None
    if set(data) - {"publish"} or not isinstance(data.get("publish"), dict):
        raise SettingsError(f"{path}: expected one [publish] table")
    t = data["publish"]
    for k, v in t.items():
        if k not in TYPES:
            raise SettingsError(f"{path}: unknown key {k!r}")
        if type(v) is not TYPES[k] or (k in ("tags", "screenshots", "videos") and not all(isinstance(x, str) for x in v)):
            raise SettingsError(f"{path}: {k} must be a {TYPES[k].__name__}")
    here = path.absolute().parent
    if "description" in t and "description_file" in t:
        raise SettingsError(f"{path}: description and description_file are both set")
    text = t.get("description")
    if "description_file" in t:
        text = read_text(here / t["description_file"])
    return Config(path, here / t["mod"] if "mod" in t else None,
                  Settings(t.get("id", 0), t.get("title"), text, here / t["preview"] if "preview" in t else None,
                           t.get("tags"), t.get("visibility"), "",
                           [here / p for p in t["screenshots"]] if "screenshots" in t else None, t.get("links", {}),
                           t.get("videos")))


def bisbox_mod(folder: Path) -> Path | None:
    """The mod folder that a bisbox.toml in ``folder`` builds to."""
    try:
        with open(folder / "bisbox.toml", "rb") as f:
            mod = tomllib.load(f).get("build", {}).get("mod")
    except (OSError, ValueError, AttributeError):
        return None
    return folder / mod if isinstance(mod, str) else None


def template(mod: str, title: str, item: Item | None) -> str:
    """The text of a new bispub.toml.  An existing item's settings are taken over, so that publishing changes none of them."""
    q = lambda v: json.dumps(v, ensure_ascii=False)
    tags = [t for t in item.tags if t in TAGS] if item else []
    return f"""# Workshop settings for bispub.  Publish with:  bispub publish --changes "What is new"

[publish]
{f"id = {item.id}{chr(10)}" if item else ""}mod = {q(mod)}
title = {q(item.title if item else title)}
visibility = {q(item.visibility if item else "private")}  # public, friends, private, unlisted
# {", ".join(TAGS)}
tags = {q(tags)}
# preview = "preview.jpg"
# screenshots = ["shots/harbour.jpg", "shots/castle.jpg"]      # the page shows them in this order
# videos = ["https://youtu.be/xxxxxxxxxxx"]                    # YouTube videos, shown before the pictures
# description_file = "workshop.txt"
# links = {{ website = "https://example.com" }}
"""


def read_text(path: Path) -> str:
    try:
        return path.read_text("utf-8-sig").strip()
    except (OSError, UnicodeDecodeError) as e:
        raise SettingsError(f"cannot read {path}: {e}") from None
