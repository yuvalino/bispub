"""Turns a mod folder and some settings into a Workshop update."""
from __future__ import annotations

import os
import re
import shutil
import tempfile
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from .mod import Mod, meta_cpp
from .steam import VISIBILITY, Item, Update

TAGS = ("Animation", "Character", "Economy", "Environment", "Equipment", "Mechanics", "Sound", "Props", "Terrain",
        "Vehicle", "Weapon", "Server")
LINKS = {"website": "bis_website", "facebook": "facebook", "youtube": "youtube", "twitter": "twitter", "reddit": "reddit"}
CONTENT_KEYS = ["bis_platform", "bis_bitness", "bis_signature", "bis_shortHash", "bis_longHash", "bis_displayName", "bis_size"]
MAX_PREVIEW = 999_999
VIDEO = re.compile(r"(?:(?:https?://)?(?:(?:www\.|m\.)?youtube\.com/(?:watch\?(?:[^#]*&)?v=|shorts/|embed/|live/)|youtu\.be/))?"
                   r"([A-Za-z0-9_-]{11})(?:[?&#/].*)?")


class SettingsError(ValueError):
    pass


def video_id(text: str) -> str:
    """The id of a YouTube video, from the id itself or from an address of the video."""
    if m := VIDEO.fullmatch(text.strip()):
        return m[1]
    raise SettingsError(f"not a YouTube video: {text!r}; give its address or its 11 character id")


@dataclass
class Settings:
    """None means: keep what the item has, or take a default for a new one."""
    id: int = 0
    title: str | None = None
    description: str | None = None
    preview: Path | None = None
    tags: list[str] | None = None
    visibility: str | None = None
    changes: str = ""
    screenshots: list[Path] | None = None       # the page's pictures in this order; [] takes them all away
    links: dict[str, str] = field(default_factory=dict)
    videos: list[str] | None = None             # the page's YouTube videos, as ids or addresses; [] takes them all away

    def check(self) -> None:
        for name, limit in (("title", 127), ("description", 7999), ("changes", 7999)):
            size = len((getattr(self, name) or "").encode())
            if size > limit:
                raise SettingsError(f"the {name} has {size} bytes, Steam takes {limit}")
        if self.title is not None and not self.title.strip():
            raise SettingsError("the title is empty")
        if self.visibility is not None and self.visibility not in VISIBILITY:
            raise SettingsError(f"unknown visibility {self.visibility!r}: use one of {', '.join(VISIBILITY)}")
        if self.tags is not None:
            known = {t.lower(): t for t in (*TAGS, "Mod")}
            for t in self.tags:
                if t.lower() not in known:
                    raise SettingsError(f"unknown tag {t!r}: use some of {', '.join(TAGS)}")
            self.tags = list(dict.fromkeys(known[t.lower()] for t in self.tags))
        for k in self.links:
            if k not in LINKS:
                raise SettingsError(f"unknown link {k!r}: use some of {', '.join(LINKS)}")
        if self.preview is not None and not Path(self.preview).is_file():
            raise SettingsError(f"no such preview image: {self.preview}")
        for p in self.screenshots or ():
            if not Path(p).is_file():
                raise SettingsError(f"no such screenshot: {p}")
        if self.videos is not None:
            self.videos = list(dict.fromkeys(video_id(v) for v in self.videos))


def plan(mod: Mod, s: Settings, item: Item | None) -> Update:
    """The update for ``mod``; ``item`` is the existing item, None for a new one."""
    s.check()
    u = Update(title=s.title.strip() if s.title else None, description=s.description, visibility=s.visibility,
               changes=s.changes, preview=s.preview)
    if s.screenshots is not None:
        u.screenshots, u.replaces = [Path(p) for p in s.screenshots], list(item.screenshots) if item else []
    if s.videos is not None and s.videos != (list(item.videos.values()) if item else []):
        u.videos, u.drops = list(s.videos), list(item.videos) if item else []
    if item is None:
        u.title = u.title or mod.name or mod.folder.resolve().name.lstrip("@")
        u.visibility = u.visibility or "private"
    if s.tags is not None or item is None:
        tags = ["Mod"] + [t for t in s.tags or () if t != "Mod"]
    else:
        tags = list(item.tags)
        if "Mod" not in tags:
            tags.append("Mod")
    # the Workshop's moderators find items to look at by these two
    if mod.needs_review and "Content Review" not in tags:
        tags.append("Content Review")
    if len([t for t in tags if t != "Tag Review"]) >= 7 and "Tag Review" not in tags:
        tags.append("Tag Review")
    if item is None or set(tags) != set(item.tags):
        u.tags = tags
    u.drop_keys = CONTENT_KEYS + [LINKS[k] for k in s.links]
    u.keys = mod.content_tags() + [(LINKS[k], v) for k, v in s.links.items() if v]
    return u


@contextmanager
def staged(mod: Mod, published_id: int, title: str):
    """The mod with a fresh meta.cpp in a temporary folder; the mod itself stays as it is.

    Files are hard links where the drive allows it, so this takes no time or space.
    """
    parent = mod.folder.resolve().parent
    try:
        tmp = Path(tempfile.mkdtemp(prefix=".bispub-", dir=parent))
    except OSError:
        tmp = Path(tempfile.mkdtemp(prefix="bispub-"))
    try:
        for p in mod.files:
            rel = p.relative_to(mod.folder)
            if rel.as_posix().lower() == "meta.cpp":
                continue
            to = tmp / rel
            to.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(p, to)
            except OSError:
                shutil.copy2(p, to)
        (tmp / "meta.cpp").write_text(meta_cpp(published_id, title), "utf-8", newline="")
        yield tmp.resolve()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@contextmanager
def preview_file(path: Path | None):
    """An image Steam accepts: as it is if it is small enough, else shrunk to a JPEG."""
    if path is None:
        yield None
        return
    path = Path(path).resolve()
    if path.stat().st_size <= MAX_PREVIEW and path.suffix.lower() in (".jpg", ".jpeg", ".png", ".gif"):
        yield path
        return
    try:
        from PIL import Image
    except ImportError:
        raise SettingsError(f"{path.name} is not a JPEG, PNG or GIF under 1 MB; `pip install bispub[image]` lets bispub convert it") from None
    with tempfile.TemporaryDirectory(prefix="bispub-") as d, Image.open(path) as im:
        out = Path(d) / "preview.jpg"
        im = im.convert("RGB")
        im.save(out, quality=80)
        while (size := out.stat().st_size) > MAX_PREVIEW:
            scale = (MAX_PREVIEW / size) ** 0.5
            im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))))
            im.save(out, quality=80)
        yield out


def publish(steam, mod: Mod, u: Update, item: Item | None, *, created=lambda id: None, progress=lambda *a: None) -> tuple[int, bool]:
    """Carry out a plan.  Returns the id and whether the Workshop agreement still has to be accepted.

    ``created`` is called with the id of a new item before anything is uploaded, so that it is not lost if that fails.
    """
    with ExitStack() as images:
        preview = images.enter_context(preview_file(u.preview))
        if u.screenshots is not None:
            u.screenshots = [images.enter_context(preview_file(p)) for p in u.screenshots]
        legal = False
        if item is None:
            id, legal = steam.create()
            created(id)
        else:
            id = item.id
        with staged(mod, id, u.title or (item.title if item else "")) as content:
            u.content, u.preview = content, preview
            return id, steam.submit(id, u, progress) or legal
