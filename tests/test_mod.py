import base64
from datetime import datetime, timezone

import pytest
from conftest import KEY, Key, pbo

from bispub.mod import Mod, meta_cpp, rs_hash


def problems(folder, fatal):
    return [p.text for p in Mod(folder).check() if p.fatal == fatal]


def test_good_mod(folder):
    assert Mod(folder).check() == []


def test_private_key(folder):
    (folder / "Keys" / "me.biprivatekey").write_bytes(b"x")
    assert "PRIVATE" in problems(folder, True)[0]


def test_changed_pbo_needs_a_new_signature(folder):
    (folder / "Addons" / "a.pbo").write_bytes(pbo(b"new"))
    assert "sign it again" in problems(folder, True)[0]


def test_damaged_files(folder):
    p = folder / "Addons" / "a.pbo"
    p.write_bytes(b"?" + p.read_bytes()[1:])
    (folder / "Addons" / "b.pbo.tester.bisign").write_bytes(KEY.bikey()[:50])
    text = " | ".join(problems(folder, True))
    assert "a.pbo is damaged" in text and "b.pbo.tester.bisign is damaged" in text


def test_unsigned_and_missing_key_are_warnings(folder):
    (folder / "Addons" / "a.pbo.tester.bisign").unlink()
    (folder / "Keys" / "tester.bikey").write_bytes(Key("tester", 2).bikey())
    assert not problems(folder, True)
    text = " | ".join(problems(folder, False))
    assert "a.pbo is not signed" in text and "no .bikey for the signature tester" in text


def test_structure(tmp_path):
    assert problems(tmp_path, True) == ["no PBO files"]
    (tmp_path / "x.pbo").write_bytes(pbo(b"x"))
    assert "no Addons folder" in problems(tmp_path, True)[0]


def test_content_tags(folder):
    keys = Mod(folder).content_tags()
    assert ("bis_signature", "tester") in keys and ("bis_displayName", "Test mod") in keys and ("bis_platform", "-") in keys
    before = dict(keys)["bis_longHash"]
    (folder / "readme.txt").write_text("only game files count")
    assert dict(Mod(folder).content_tags())["bis_longHash"] == before
    (folder / "Addons" / "a.pbo").write_bytes(pbo(b"new"))
    assert dict(Mod(folder).content_tags())["bis_longHash"] != before


def test_short_hash_of_a_real_mod():
    text = base64.b64decode("3shUCwVNIofcP0tSXRUytDKVm8Q=").hex().encode()
    assert rs_hash(bytes([len(text)]) + text).to_bytes(4, "little") == base64.b64decode("0RBCXg==")


def test_meta_cpp(folder):
    now = datetime(2017, 11, 13, tzinfo=timezone.utc)
    text = meta_cpp(42, 'a "b"', now)
    assert 'publishedid = 42;\r\nname = "a \\"b\\"";' in text
    ticks = int(text.split("timestamp = ")[1].split(";")[0]) - (1 << 62)
    assert ticks == 636461280000000000
    (folder / "meta.cpp").write_text(text)
    assert Mod(folder).published_id == 42


def test_missing_folder(tmp_path):
    with pytest.raises(FileNotFoundError):
        Mod(tmp_path / "nope")
