"""The ``bispub`` command."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from . import config
from .mod import Mod, meta_cpp
from .publish import TAGS, SettingsError, plan, publish
from .steam import LEGAL, VISIBILITY, Item, Steam, SteamError


def size(n: int) -> str:
    return f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{n / 1e3:.0f} KB"


def report(mod: Mod) -> bool:
    problems = mod.check()
    for p in problems:
        print(("error: " if p.fatal else "warning: ") + p.text)
    print(f"{mod.folder}: {len(mod.pbos)} PBOs, {size(mod.size)}, "
          f"signed by {', '.join(sorted({s.key for s in mod.signatures()})) or 'nobody'}")
    return not any(p.fatal for p in problems)


def show(item: Item) -> None:
    print(f"{item.title}\n  id          {item.id}\n  page        {item.url}\n  visibility  {item.visibility}\n"
          f"  updated     {time.strftime('%Y-%m-%d %H:%M', time.localtime(item.updated))}\n  tags        {', '.join(item.tags)}\n"
          f"  screenshots {len(item.screenshots)}")
    if item.videos:
        print(f"  videos      {', '.join(item.videos.values())}")
    for k, v in sorted(item.keys):
        print(f"  {k:<16}{v}")


def cmd_init(a) -> int:
    path = Path.cwd() / config.NAME
    if path.exists():
        raise SettingsError(f"{path} already exists")
    folder = Path(a.mod) if a.mod else config.bisbox_mod(Path.cwd())
    if folder is None:
        raise SettingsError("name the mod folder: bispub init P:/@MyMod")
    if not folder.is_dir():
        raise SettingsError(f"no such mod folder: {folder}")
    mod, item = Mod(folder), None
    if id := a.id or mod.published_id:
        with Steam() as steam:
            item = steam.item(id)
        if item is None:
            raise SteamError(f"item {id} does not exist, or you may not see it")
    text = config.template(folder.as_posix(), mod.name or folder.resolve().name.lstrip("@"), item)
    with open(path, "x", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"wrote {path}\n" + (f"it updates {item.title} ({item.id})" if item else "it makes a new private item"))
    return 0


def cmd_check(a) -> int:
    c = config.load(config.find(Path.cwd()) if not a.mod else None)
    c.settings.check()
    return 0 if report(Mod(a.mod or c.mod or ".")) else 1


def cmd_list(a) -> int:
    with Steam() as steam:
        for i in steam.mine():
            print(f"{i.id:<12}{i.visibility:<10}{time.strftime('%Y-%m-%d', time.localtime(i.updated)):<12}{i.title}")
    return 0


def cmd_info(a) -> int:
    if a.item:
        mod = None if a.item.isdigit() else Mod(a.item)
        id = int(a.item) if mod is None else mod.published_id
    else:
        c = config.load(config.find(Path.cwd()))
        if not c.mod:
            raise SettingsError(f"name an item or a mod folder, or set mod in {config.NAME}")
        mod = Mod(c.mod)
        id = c.settings.id or mod.published_id
    if not id:
        raise SettingsError(f"{mod.folder} has no Workshop id yet")
    with Steam() as steam:
        item = steam.item(id)
    if item is None:
        raise SteamError(f"item {id} does not exist, or you may not see it")
    show(item)
    if mod:
        # Steam does not keep the case of these values
        theirs = {v.lower() for k, v in item.keys if k == "bis_longHash"}
        same = dict(mod.content_tags())["bis_longHash"].lower() in theirs
        print(f"{mod.folder} is " + ("this version" if same else "a DIFFERENT version"))
    return 0


def shots(u, item) -> str:
    if u.screenshots is None:
        return f"{len(item.screenshots)} (unchanged)" if item else "none"
    names = ", ".join(p.name for p in u.screenshots) or "none"
    return names + (f" (in place of {len(u.replaces)})" if u.replaces else "")


def films(u, item) -> str:
    if u.videos is None:
        return f"{', '.join(item.videos.values())} (unchanged)" if item and item.videos else "none"
    return (", ".join(u.videos) or "none") + (f" (in place of {len(u.drops)})" if u.drops else "")


def cmd_publish(a) -> int:
    path = Path(a.config) if a.config else config.find(Path(a.mod) if a.mod else Path.cwd())
    c = config.load(path)
    s = c.settings
    folder = a.mod or c.mod
    if not folder:
        raise SettingsError(f"no mod to publish: make a {config.NAME} with `bispub init`")
    mod = Mod(folder)
    for name in ("id", "title", "description", "visibility"):
        if getattr(a, name) is not None:
            setattr(s, name, getattr(a, name))
    if a.description_file:
        s.description = config.read_text(Path(a.description_file))
    if a.preview:
        s.preview = Path(a.preview)
    if a.screenshot:
        s.screenshots = [Path(p) for p in a.screenshot]
    if a.video:
        s.videos = a.video
    if a.tag:
        s.tags = a.tag
    s.changes = config.read_text(Path(a.changes_file)) if a.changes_file else a.changes or ""
    s.id = 0 if a.new else s.id or mod.published_id
    s.check()
    if not report(mod):
        print("not published")
        return 1
    with Steam() as steam:
        item = None
        if s.id:
            item = steam.item(s.id)
            if item is None:
                raise SteamError(f"item {s.id} does not exist, or you may not see it; use --new for a new one")
        u = plan(mod, s, item)
        print(f"\n{'update ' + str(item.id) if item else 'NEW item'}: {u.title or item.title}")
        if item and item.owner != steam.user:
            print("  warning: this item belongs to another account")
        kept = lambda v, old: v if v is not None else f"{old} (unchanged)"
        print(f"  visibility  {kept(u.visibility, item and item.visibility)}\n"
              f"  tags        {kept(', '.join(u.tags) if u.tags is not None else None, item and ', '.join(item.tags))}\n"
              f"  description {f'{len(u.description)} characters' if u.description is not None else 'unchanged' if item else 'none'}\n"
              f"  preview     {u.preview or ('unchanged' if item else 'none')}\n"
              f"  screenshots {shots(u, item)}\n"
              f"  videos      {films(u, item)}\n"
              f"  changes     {u.changes or 'none'}")
        if a.dry_run:
            print("dry run: nothing was sent")
            return 0
        if not a.yes:
            if not sys.stdin.isatty():
                raise SettingsError("nobody to ask: add --yes to publish without a question")
            if input("publish? [y/N] ").strip().lower() not in ("y", "yes"):
                print("not published")
                return 1

        def created(id):
            print(f"created item {id}")
            (mod.folder / "meta.cpp").write_text(meta_cpp(id, u.title), "utf-8", newline="")
            if c.path:
                c.save_id(id)
                print(f"saved the id in {c.path}")
        last = [""]

        def progress(stage, done, total):
            text = stage + (f" {100 * done // total}%" if total else "")
            if text != last[0] and (sys.stdout.isatty() or stage != last[0].split(" ")[0]):
                last[0] = text
                print(f"\r{text:<40}", end="" if sys.stdout.isatty() else "\n", flush=True)
        id, legal = publish(steam, mod, u, item, created=created, progress=progress)
    print(f"\r{'published':<40}\n{Item(id).url}")
    if legal:
        print(f"the item stays hidden until you accept the Workshop agreement: {LEGAL}")
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bispub", description="Check DayZ mods and publish them to the Steam Workshop.")
    sub = p.add_subparsers(dest="command", required=True, metavar="COMMAND")
    q = sub.add_parser("init", help=f"write a {config.NAME} for a mod in this folder")
    q.add_argument("mod", nargs="?", help="the mod folder (default: from bisbox.toml)")
    q.add_argument("--id", type=int, help="an existing item to take over (default: from the mod's meta.cpp)")
    q.set_defaults(run=cmd_init)
    q = sub.add_parser("check", help="look for problems in a mod folder")
    q.add_argument("mod", nargs="?", help=f"the mod folder (default: from {config.NAME}, else this folder)")
    q.set_defaults(run=cmd_check)
    q = sub.add_parser("list", help="list your Workshop items")
    q.set_defaults(run=cmd_list)
    q = sub.add_parser("info", help="show a Workshop item, and whether a mod folder is that version")
    q.add_argument("item", nargs="?", help=f"Workshop id, or a mod folder with a meta.cpp (default: from {config.NAME})")
    q.set_defaults(run=cmd_info)
    q = sub.add_parser("publish", help="create or update a Workshop item",
                       description=f"Create or update the Workshop item that {config.NAME} describes. Options win over the file; "
                                   "on an update, everything set in neither stays as it is.")
    q.add_argument("mod", nargs="?", help=f"the mod folder (default: from {config.NAME})")
    q.add_argument("--id", type=int, help="the item to update (default: from the config, else from the mod's meta.cpp)")
    q.add_argument("--new", action="store_true", help="make a new item even if there is an id")
    q.add_argument("--title", help="default for a new item: the name in mod.cpp")
    q.add_argument("--description", metavar="TEXT")
    q.add_argument("--description-file", metavar="FILE")
    q.add_argument("--preview", metavar="IMAGE")
    q.add_argument("--screenshot", action="append", metavar="IMAGE", help="repeatable: the page's pictures, in this order")
    q.add_argument("--video", action="append", metavar="YOUTUBE", help="repeatable: the page's YouTube videos, as addresses or ids")
    q.add_argument("--tag", action="append", metavar="TAG", help=f"repeatable: {', '.join(TAGS)}")
    q.add_argument("--visibility", choices=VISIBILITY, help="default for a new item: private")
    q.add_argument("--changes", metavar="TEXT", help="change notes")
    q.add_argument("--changes-file", metavar="FILE")
    q.add_argument("--config", metavar="FILE", help=f"default: the nearest {config.NAME}")
    q.add_argument("--dry-run", action="store_true", help="show what would be done")
    q.add_argument("-y", "--yes", action="store_true", help="do not ask before publishing")
    q.set_defaults(run=cmd_publish)
    return p


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    a = parser().parse_args(argv)
    try:
        return a.run(a)
    except (SettingsError, SteamError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nstopped", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
