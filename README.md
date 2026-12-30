<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/icon.png" />
  <img alt="bispub" src="docs/images/icon.png" width="96" height="96" />
</picture>

# bispub

**Publish DayZ mods to the Steam Workshop from the command line - checked before they go out.**

Does the job of the DayZ Tools Publisher without the window, so a script can do it too.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11+-blue.svg)](pyproject.toml)
[![Platform: Windows x64](https://img.shields.io/badge/platform-Windows%20x64-0078D6.svg)](#install)

[Install](#install) ·
[bispub.toml](#bispubtoml) ·
[Commands](#commands) ·
[bisbox](https://github.com/yuvalino/bisbox)

</div>

```
bispub init P:\@MyMod                       # once: writes bispub.toml
bispub publish --changes "First version"
```

## Install

Needs Windows, Python 3.11+, a running Steam, and DayZ on the account. No other packages.

```
uv pip install -e .
```

`.[image]` adds Pillow, which shrinks preview images that are over Steam's limit of 1 MB.

## bispub.toml

Everything about the Workshop item is in one file, kept next to the mod's sources. `bispub init` writes it: for a new mod
with sensible defaults, for one that is already on the Workshop with the item's current title, tags and visibility. In a
folder with a `bisbox.toml` it finds the mod by itself.

```toml
[publish]
id = 1234567890                     # written by bispub for a new item
mod = "P:/@MyMod"
title = "My mod"
visibility = "private"              # public, friends, private, unlisted
tags = ["Terrain", "Environment"]
preview = "preview.jpg"
screenshots = ["shots/harbour.jpg", "shots/castle.jpg"]
videos = ["https://youtu.be/xxxxxxxxxxx"]
description_file = "workshop.txt"   # or description = "..."
links = { website = "https://example.com", youtube = "" }
```

Only `mod` is required. Paths are relative to the file. `screenshots` are the pictures on the item's page: they are shown in
the order of the list, and every publish puts this list in place of the pictures that are there (videos stay). Leave the
key out to leave the page's pictures alone; `[]` takes them all away. `videos` are YouTube videos on the page, given as
addresses or ids; Steam shows them before the pictures. They work like `screenshots`, except that a publish leaves them
alone while the page already has exactly this list.
 What the file sets is sent with every update, so change it there
and not on the Workshop page; what it leaves out stays as it is.

Tags: Animation, Character, Economy, Environment, Equipment, Mechanics, Props, Server, Sound, Terrain, Vehicle, Weapon.

## Commands

Run them in the folder of the `bispub.toml`, or below it.

| Command | What it does |
|---|---|
| `bispub init [mod]` | Write a `bispub.toml`; `--id` takes over an existing item |
| `bispub check` | Look for problems in the mod |
| `bispub publish` | Create or update the Workshop item |
| `bispub info` | Show the item, and whether the mod folder is that version |
| `bispub list` | List your Workshop items |

`publish` shows what it is about to do and asks. `--dry-run` stops there, `--yes` does not ask. `--changes` and
`--changes-file` give the change notes.

* A **new item** is private until the file says otherwise. Its id is written to `bispub.toml` and the mod's `meta.cpp`
  before the upload, so the next `publish` updates the same item.
* The mod folder is not touched otherwise: the upload is made from a temporary folder of hard links.

For a one-off without a file, `check`, `info` and `publish` also take a mod folder, and `publish` has an option for most
settings (`bispub publish --help`). Options win over the file.

## Checks

These stop a publish:

* a `.biprivatekey` anywhere in the mod
* a PBO whose checksum is wrong
* a signature that is damaged, or that belongs to another version of its PBO
* no PBOs, or no `Addons` folder in the root

These are only reported: unsigned PBOs, a signature without its `.bikey`, PBOs outside `Addons`, no name in `mod.cpp`, and
files such as `.exe` and `.py` that send an item to content review.

## Tests

`pytest`. They use a stand-in for Steam and publish nothing.

## License

[MIT](LICENSE)
