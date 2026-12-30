"""The part of the Steam API that Workshop items need, through DayZ's own steam_api64.dll."""
from __future__ import annotations

import ctypes as C
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

APP = 221100
VISIBILITY = ("public", "friends", "private", "unlisted")
LEGAL = "https://steamcommunity.com/sharedfiles/workshoplegalagreement"
STAGES = {1: "preparing", 2: "preparing content", 3: "uploading content", 4: "uploading images", 5: "committing"}
IMAGE, VIDEO = 0, 1                         # EItemPreviewType: a picture, a YouTube video
ERRORS = {
    2: "Steam gave no reason", 3: "no connection to Steam", 8: "Steam refused one of the values",
    9: "the item does not exist or its files are gone", 10: "Steam is busy, try again", 15: "you may not change this item",
    16: "Steam took too long, try again", 17: "you are banned from the Workshop or this game",
    20: "the Workshop is unavailable, try again", 21: "you are not logged on to Steam",
    24: "your account may not publish: it may be limited, locked or without DayZ", 25: "the preview is over 1 MB or your storage is full",
    29: "an item like this exists already", 33: "Steam is still working on this item, try again",
}

U64, U32, I32, P, B, S = C.c_uint64, C.c_uint32, C.c_int32, C.c_void_p, C.c_bool, C.c_char_p


class SteamError(RuntimeError):
    def __init__(self, text: str, code: int = 0):
        super().__init__(text)
        self.code = code


@dataclass
class Item:
    id: int
    title: str = ""
    owner: int = 0
    tags: list[str] = field(default_factory=list)
    keys: list[tuple[str, str]] = field(default_factory=list)
    visibility: str = ""
    updated: int = 0
    size: int = 0
    screenshots: list[int] = field(default_factory=list)      # where the pictures stand among the page's extra previews
    videos: dict[int, str] = field(default_factory=dict)      # where the YouTube videos stand there, and their ids

    @property
    def url(self) -> str:
        return f"https://steamcommunity.com/sharedfiles/filedetails/?id={self.id}"


@dataclass
class Update:
    """What to change; None leaves a value as it is."""
    content: Path | None = None
    title: str | None = None
    description: str | None = None
    preview: Path | None = None
    screenshots: list[Path] | None = None       # the page's pictures, in this order, in place of the ones in ``replaces``
    replaces: list[int] = field(default_factory=list)
    videos: list[str] | None = None             # the page's YouTube videos, by id, in place of the ones in ``drops``
    drops: list[int] = field(default_factory=list)
    tags: list[str] | None = None
    visibility: str | None = None
    changes: str = ""
    drop_keys: list[str] = field(default_factory=list)
    keys: list[tuple[str, str]] = field(default_factory=list)


class _Created(C.Structure):
    ID = 3403
    _fields_ = [("result", I32), ("id", U64), ("legal", B)]


class _Submitted(C.Structure):
    ID = 3404
    _fields_ = [("result", I32), ("legal", B), ("id", U64)]


class _Queried(C.Structure):
    ID = 3401
    _fields_ = [("handle", U64), ("result", I32), ("count", U32), ("total", U32), ("cached", B), ("cursor", C.c_char * 256)]


class _Details(C.Structure):
    _fields_ = [("id", U64), ("result", I32), ("type", I32), ("creator", U32), ("consumer", U32), ("title", C.c_char * 129),
                ("description", C.c_char * 8000), ("owner", U64), ("created", U32), ("updated", U32), ("added", U32),
                ("visibility", I32), ("banned", B), ("accepted", B), ("truncated", B), ("tags", C.c_char * 1025), ("file", U64),
                ("preview", U64), ("filename", C.c_char * 260), ("size", I32), ("preview_size", I32), ("url", C.c_char * 256),
                ("up", U32), ("down", U32), ("score", C.c_float), ("children", U32)]


class _Strings(C.Structure):
    _fields_ = [("items", C.POINTER(S)), ("count", I32)]


def find_library() -> Path:
    """steam_api64.dll from DayZ, DayZ Tools or DayZ Server, in any Steam library."""
    if named := os.environ.get("BISPUB_STEAM_API"):
        return Path(named)
    import winreg
    libraries = []
    for root, key, value in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                             (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
        try:
            with winreg.OpenKey(root, key) as k:
                steam = Path(winreg.QueryValueEx(k, value)[0])
            libraries.append(steam)
            text = (steam / "steamapps" / "libraryfolders.vdf").read_text("utf-8", "replace")
            libraries += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
        except OSError:
            pass
    for lib in libraries:
        for rel in ("DayZ", r"DayZ Tools\Bin\Workbench", "DayZServer"):
            p = lib / "steamapps" / "common" / rel / "steam_api64.dll"
            if p.is_file():
                return p
    raise SteamError("steam_api64.dll not found: install DayZ or DayZ Tools, or name the file in BISPUB_STEAM_API")


class Steam:
    """A connection to the running Steam client, as DayZ."""

    def __init__(self):
        os.environ["SteamAppId"] = os.environ["SteamGameId"] = str(APP)
        self._dll = C.WinDLL(str(find_library()))
        if not self._call("SteamAPI_Init", B):
            raise SteamError("Steam is not running, not logged on, or this account does not own DayZ")
        self._ugc = self._interface("SteamUGC")
        self._utils = self._interface("SteamUtils")
        self._user = self._interface("SteamUser")
        self.user = self._call("SteamAPI_ISteamUser_GetSteamID", U64, P, a=(self._user,))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._call("SteamAPI_Shutdown", None)

    def _call(self, name, result, *types, a=()):
        f = getattr(self._dll, name)
        f.restype, f.argtypes = result, types
        return f(*a)

    def _interface(self, name: str) -> int:
        for v in range(40, 0, -1):
            if hasattr(self._dll, f"SteamAPI_{name}_v{v:03}"):
                if p := self._call(f"SteamAPI_{name}_v{v:03}", P):
                    return p
        raise SteamError(f"this steam_api64.dll has no {name}")

    def _u(self, name, result, *types, a=()):
        return self._call("SteamAPI_ISteamUGC_" + name, result, P, *types, a=(self._ugc, *a))

    def _wait(self, call: int, kind, timeout: float | None = 60, tick=None):
        failed, out, start = B(), kind(), time.time()
        while not self._call("SteamAPI_ISteamUtils_IsAPICallCompleted", B, P, U64, P, a=(self._utils, call, C.byref(failed))):
            if timeout and time.time() - start > timeout:
                raise SteamError("Steam did not answer", 16)
            self._call("SteamAPI_RunCallbacks", None)
            if tick:
                tick()
            time.sleep(0.05)
        ok = self._call("SteamAPI_ISteamUtils_GetAPICallResult", B, P, U64, P, I32, I32, P,
                        a=(self._utils, call, C.byref(out), C.sizeof(out), kind.ID, C.byref(failed)))
        if not ok or failed.value:
            raise SteamError("the request to Steam failed", 2)
        return out

    @staticmethod
    def _check(result: int, doing: str) -> None:
        if result != 1:
            raise SteamError(f"{doing} failed: {ERRORS.get(result, 'unknown reason')} (Steam error {result})", result)

    # ------------------------------------------------------------ reading

    def _read(self, query: int) -> tuple[list[Item], int]:
        try:
            for what in ("KeyValueTags", "Metadata", "AdditionalPreviews"):
                self._u("SetReturn" + what, B, U64, B, a=(query, True))
            done = self._wait(self._u("SendQueryUGCRequest", U64, U64, a=(query,)), _Queried)
            self._check(done.result, "reading the Workshop")
            out = []
            for i in range(done.count):
                d = _Details()
                self._u("GetQueryUGCResult", B, U64, U32, P, a=(query, i, C.byref(d)))
                if d.result != 1:
                    continue
                keys = []
                for j in range(self._u("GetQueryUGCNumKeyValueTags", U32, U64, U32, a=(query, i))):
                    k, v = C.create_string_buffer(256), C.create_string_buffer(256)
                    self._u("GetQueryUGCKeyValueTag", B, U64, U32, U32, P, U32, P, U32, a=(query, i, j, k, 256, v, 256))
                    keys.append((k.value.decode("utf-8", "replace"), v.value.decode("utf-8", "replace")))
                shots, videos = [], {}
                for j in range(self._u("GetQueryUGCNumAdditionalPreviews", U32, U64, U32, a=(query, i))):
                    url, name, kind = C.create_string_buffer(1024), C.create_string_buffer(260), I32(-1)
                    if not self._u("GetQueryUGCAdditionalPreview", B, U64, U32, U32, P, U32, P, U32, P,
                                   a=(query, i, j, url, 1024, name, 260, C.byref(kind))):
                        continue
                    if kind.value == IMAGE:
                        shots.append(j)
                    elif kind.value == VIDEO:                   # for a video, the place of the address holds its id
                        videos[j] = url.value.decode("utf-8", "replace")
                vis = VISIBILITY[d.visibility] if 0 <= d.visibility < 4 else str(d.visibility)
                out.append(Item(d.id, d.title.decode("utf-8", "replace"), d.owner, [t for t in d.tags.decode().split(",") if t],
                                keys, vis, d.updated, d.size, shots, videos))
            return out, done.total
        finally:
            self._u("ReleaseQueryUGCRequest", B, U64, a=(query,))

    def item(self, id: int) -> Item | None:
        ids = (U64 * 1)(id)
        found, _ = self._read(self._u("CreateQueryUGCDetailsRequest", U64, P, U32, a=(ids, 1)))
        return found[0] if found else None

    def mine(self) -> list[Item]:
        """Everything this account has published for DayZ, newest first."""
        out, page = [], 1
        while True:
            q = self._u("CreateQueryUserUGCRequest", U64, U32, I32, I32, I32, U32, U32, U32,
                        a=(self.user & 0xFFFFFFFF, 0, 0, 0, APP, APP, page))
            found, total = self._read(q)
            out += found
            if not found or page * 50 >= total:
                return out
            page += 1

    # ------------------------------------------------------------ writing

    def create(self) -> tuple[int, bool]:
        """A new, empty item: its id, and whether the Workshop agreement still has to be accepted."""
        r = self._wait(self._u("CreateItem", U64, U32, I32, a=(APP, 0)), _Created)
        self._check(r.result, "creating the item")
        return r.id, r.legal

    def submit(self, id: int, u: Update, progress=lambda stage, done, total: None) -> bool:
        """Upload; returns whether the Workshop agreement still has to be accepted."""
        h = self._u("StartItemUpdate", U64, U32, U64, a=(APP, id))

        def put(name, *types, a):
            if not self._u(name, B, U64, *types, a=(h, *a)):
                raise SteamError(f"Steam refused the value for {name}", 8)
        text = lambda s: s.encode("utf-8")
        if u.content is not None:
            put("SetItemContent", S, a=(text(str(u.content)),))
        if u.title is not None:
            put("SetItemTitle", S, a=(text(u.title),))
        if u.description is not None:
            put("SetItemDescription", S, a=(text(u.description),))
        if u.preview is not None:
            put("SetItemPreview", S, a=(text(str(u.preview)),))
        gone = (u.replaces if u.screenshots is not None else []) + (u.drops if u.videos is not None else [])
        for index in sorted(set(gone), reverse=True):             # from the back, so that the places before stay as they are
            put("RemoveItemPreview", U32, a=(index,))
        for v in u.videos or ():
            put("AddItemPreviewVideo", S, a=(text(v),))
        for p in u.screenshots or ():
            put("AddItemPreviewFile", S, I32, a=(text(str(p)), IMAGE))
        if u.tags is not None:
            array = (S * len(u.tags))(*map(text, u.tags))
            put("SetItemTags", P, a=(C.byref(_Strings(array, len(u.tags))),))
        if u.visibility is not None:
            put("SetItemVisibility", I32, a=(VISIBILITY.index(u.visibility),))
        for k in u.drop_keys:
            put("RemoveItemKeyValueTags", S, a=(text(k),))
        for k, v in u.keys:
            put("AddItemKeyValueTag", S, S, a=(text(k), text(v)))

        def tick():
            done, total = U64(), U64()
            stage = self._u("GetItemUpdateProgress", I32, U64, P, P, a=(h, C.byref(done), C.byref(total)))
            if stage in STAGES:
                progress(STAGES[stage], done.value, total.value)
        r = self._wait(self._u("SubmitItemUpdate", U64, U64, S, a=(h, text(u.changes))), _Submitted, None, tick)
        self._check(r.result, "publishing")
        return r.legal
