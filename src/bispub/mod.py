"""A mod folder: its PBOs, signatures, hashes, and what is wrong with it."""
from __future__ import annotations

import base64
import hashlib
import re
import struct
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

HASHED = ("dta", "addons", "bin")
#: files that make the Workshop moderators look at an item
REVIEWED = {".exe", ".dll", ".cmd", ".com", ".bat", ".py", ".ps", ".jar", ".lib", ".src"}
SHA1_PREFIX = bytes.fromhex("3021300906052b0e03021a05000414")


@dataclass
class Problem:
    text: str
    fatal: bool = True


@dataclass
class Signature:
    path: Path
    key: str
    public: bytes
    first: int

    @classmethod
    def read(cls, path: Path) -> "Signature":
        """Raises ValueError when the file is damaged."""
        data = path.read_bytes()
        try:
            end = data.index(0)
            size, = struct.unpack_from("<I", data, end + 1)
            public = data[end + 5:end + 5 + size]
            length, = struct.unpack_from("<I", data, end + 5 + size)
            sig = data[end + 9 + size:end + 9 + size + length]
        except struct.error:
            raise ValueError("cut short") from None
        if public[8:12] != b"RSA1" or len(public) != size or not length or len(sig) != length:
            raise ValueError("not a signature")
        return cls(path, data[:end].decode("latin1"), public, int.from_bytes(sig, "little"))

    def digest(self) -> bytes | None:
        """The SHA-1 that was signed."""
        e, = struct.unpack_from("<I", self.public, 16)
        n = int.from_bytes(self.public[20:], "little")
        size = len(self.public) - 20
        if not 0 < self.first < n:
            return None
        plain = pow(self.first, e, n).to_bytes(size, "big")
        pad = b"\0\1" + b"\xff" * (size - 3 - len(SHA1_PREFIX) - 20) + b"\0" + SHA1_PREFIX
        return plain[-20:] if plain.startswith(pad) else None


def pbo_digest(path: Path) -> bytes | None:
    """The SHA-1 at the end of a PBO."""
    with open(path, "rb") as f:
        size = f.seek(0, 2)
        if size < 21:
            return None
        f.seek(size - 21)
        tail = f.read(21)
    return tail[1:] if tail[0] == 0 else None


def pbo_intact(path: Path) -> bool:
    left = path.stat().st_size - 21
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while left > 0 and (block := f.read(min(left, 1 << 22))):
            h.update(block)
            left -= len(block)
    return h.digest() == pbo_digest(path)


def rs_hash(data: bytes) -> int:
    h, a = 0, 378551
    for c in data:
        h = (h * a + c) & 0xFFFFFFFF
        a = a * 63689 & 0xFFFFFFFF
    return h


@dataclass
class Mod:
    folder: Path
    files: list[Path] = field(default_factory=list)

    def __init__(self, folder):
        self.folder = Path(folder)
        if not self.folder.is_dir():
            raise FileNotFoundError(f"no such mod folder: {self.folder}")
        self.files = sorted(p for p in self.folder.rglob("*") if p.is_file())

    def _child(self, name: str) -> Path | None:
        return next((p for p in self.folder.iterdir() if p.name.lower() == name), None)

    @property
    def size(self) -> int:
        return sum(p.stat().st_size for p in self.files)

    @property
    def addons(self) -> Path | None:
        p = self._child("addons")
        return p if p and p.is_dir() else None

    @property
    def pbos(self) -> list[Path]:
        return [p for p in self.files if p.suffix.lower() in (".pbo", ".ebo")]

    @property
    def name(self) -> str | None:
        """``name`` in mod.cpp, which is what the launcher shows."""
        p = self._child("mod.cpp")
        m = p and re.search(r'^\s*name\s*=\s*"([^"]+)"', p.read_text("utf-8-sig", "replace"), re.M | re.I)
        return m.group(1) if m else None

    @property
    def published_id(self) -> int:
        """The Workshop id in meta.cpp, 0 if there is none."""
        p = self._child("meta.cpp")
        m = p and re.search(r"publishedid\s*=\s*(\d+)", p.read_text("utf-8-sig", "replace"), re.I)
        return int(m.group(1)) if m else 0

    @property
    def needs_review(self) -> list[Path]:
        return [p for p in self.files if p.suffix.lower() in REVIEWED]

    def signatures(self) -> list[Signature]:
        """Readable signatures of the PBOs in Addons."""
        out = []
        for p in self.files:
            if p.suffix.lower() == ".bisign" and p.parent == self.addons:
                try:
                    out.append(Signature.read(p))
                except ValueError:
                    pass
        return out

    def hashes(self) -> tuple[bytes, int]:
        """The long and the short hash that identify this version of the mod."""
        found = []
        for name in HASHED:
            d = self._child(name)
            if d and d.is_dir():
                found += [pbo_digest(p) or bytes(20) for p in d.iterdir() if p.is_file() and p.suffix.lower() == ".pbo"]
        full = hashlib.sha1("".join(h.hex() for h in sorted(found)).encode()).digest()
        text = full.hex().encode()
        return full, rs_hash(bytes([len(text)]) + text)

    def content_tags(self) -> list[tuple[str, str]]:
        """Key-value tags that describe the content to the launcher."""
        full, short = self.hashes()
        out = [("bis_platform", "-")]
        out += [("bis_signature", k) for k in sorted({s.key for s in self.signatures()})]
        out += [("bis_shortHash", base64.b64encode(struct.pack("<I", short)).decode()),
                ("bis_longHash", base64.b64encode(full).decode())]
        if self.name:
            out.append(("bis_displayName", self.name))
        return out + [("bis_size", str(self.size))]

    def check(self, *, deep: bool = True) -> list[Problem]:
        """What is wrong, worst first.  ``deep`` also hashes every PBO."""
        out: list[Problem] = []

        def bad(text, fatal=True):
            out.append(Problem(text, fatal))
        rel = lambda p: p.relative_to(self.folder).as_posix()
        for p in self.files:
            if p.suffix.lower() == ".biprivatekey":
                bad(f"{rel(p)} is a PRIVATE key: anyone who has it can sign as you")
        if not self.pbos:
            bad("no PBO files")
        elif not self.addons:
            bad("no Addons folder in the mod's root")
        for p in self.pbos:
            if self.addons and p.parent != self.addons:
                bad(f"{rel(p)} is not directly in the Addons folder", False)
            if pbo_digest(p) is None or (deep and not pbo_intact(p)):
                bad(f"{rel(p)} is damaged: its checksum is wrong")
        used = {}
        for p in self.pbos:
            signs = [s for s in self.files if s.parent == p.parent and s.suffix.lower() == ".bisign"
                     and s.name.lower().startswith(p.name.lower() + ".")]
            if not signs and p.parent == self.addons:
                bad(f"{rel(p)} is not signed: servers that verify signatures will refuse it", False)
            for s in signs:
                try:
                    sig = Signature.read(s)
                except ValueError as e:
                    bad(f"{rel(s)} is damaged: {e}")
                    continue
                used[sig.public] = sig.key
                if sig.digest() != pbo_digest(p):
                    bad(f"{rel(s)} does not belong to this version of {p.name}: sign it again")
        public = b"".join(p.read_bytes() for p in self.files if p.suffix.lower() == ".bikey")
        for blob, name in used.items():
            if blob not in public:
                bad(f"no .bikey for the signature {name}: server owners need it in the Keys folder", False)
        for p in self.needs_review:
            bad(f"{rel(p)} makes the item go to content review", False)
        if not self.name:
            bad("no name in mod.cpp: the launcher will show the folder's name", False)
        return sorted(out, key=lambda x: not x.fatal)


def meta_cpp(published_id: int, name: str, now: datetime | None = None) -> str:
    """The meta.cpp that the launcher reads."""
    d = (now or datetime.now(timezone.utc)) - datetime(1, 1, 1, tzinfo=timezone.utc)
    ticks = (d.days * 86400 + d.seconds) * 10_000_000 + d.microseconds * 10
    name = name.replace('"', '\\"')
    return (f'protocol = 1;\r\npublishedid = {published_id};\r\nname = "{name}";\r\n'
            f"timestamp = {ticks | 1 << 62};\r\n")
