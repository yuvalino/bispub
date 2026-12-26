<div align="center">

# bispub

**Publish DayZ mods to the Steam Workshop from the command line - checked before they go out.**

Does the job of the DayZ Tools Publisher without the window, so a script can do it too.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Platform: Windows x64](https://img.shields.io/badge/platform-Windows%20x64-0078D6.svg)](#install)

[bisbox](https://github.com/yuvalino/bisbox) ·
[terrainbuilder](https://github.com/yuvalino/terrainbuilder) ·
[navmeshgenerator](https://github.com/yuvalino/navmeshgenerator)

</div>

```
bispub check P:\@MyMod
bispub publish P:\@MyMod --tag Terrain --changes "First version"
```

## Install

Needs Windows, Python 3.11+, a running Steam, and DayZ on the account. No other packages.

```
uv pip install -e .
```

`.[image]` adds Pillow, which shrinks preview images that are over Steam's limit of 1 MB.

## Commands

| Command | What it does |
|---|---|
| `bispub check [mod]` | Look for problems in a mod folder |
| `bispub publish [mod]` | Create or update a Workshop item |
| `bispub list` | List your Workshop items |
| `bispub info id\|mod` | Show an item, and whether a mod folder is that version |

`publish` shows what it is about to do and asks. `--dry-run` stops there, `--yes` does not ask.

* A **new item** is private until you say otherwise, with `--visibility public`. Its id is written to the mod's `meta.cpp`,
  and to `bispub.toml` if there is one, so the next `publish` updates the same item.
* An **update** changes the content and only what you name. Title, description, preview, tags and visibility stay as they are.
* The mod folder is not touched otherwise: the upload is made from a temporary folder of hard links.

## Checks

These stop a publish:

* a `.biprivatekey` anywhere in the mod
* a PBO whose checksum is wrong
* a signature that is damaged, or that belongs to another version of its PBO
* no PBOs, or no `Addons` folder in the root

These are only reported: unsigned PBOs, a signature without its `.bikey`, PBOs outside `Addons`, no name in `mod.cpp`, and
files such as `.exe` and `.py` that send an item to content review.

## Configuration

Keep a `bispub.toml` next to the mod's sources, and `bispub publish` needs nothing else. Paths are relative to the file.

```toml
[publish]
mod = "P:/@MyMod"
id = 1234567890                     # written by bispub for a new item
title = "My mod"                    # default: the name in mod.cpp
description_file = "workshop.txt"   # or description = "..."
preview = "preview.jpg"
tags = ["Terrain", "Environment"]
visibility = "public"               # public, friends, private, unlisted
links = { website = "https://example.com", youtube = "" }
```

What the file sets is sent with every update. Options on the command line win over it.

Tags: Animation, Character, Economy, Environment, Equipment, Mechanics, Props, Server, Sound, Terrain, Vehicle, Weapon.

## Tests

`pytest`. They use a stand-in for Steam and publish nothing.

## License

[MIT](LICENSE)
