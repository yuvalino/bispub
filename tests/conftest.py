import hashlib
import random
import struct

import pytest

from bispub.mod import SHA1_PREFIX


def _prime(bits, rnd):
    while True:
        n = rnd.getrandbits(bits) | 1 | 3 << bits - 2
        if n % 65537 != 1 and all(pow(a, n - 1, n) == 1 for a in (2, 3, 5, 7)):
            return n


class Key:
    def __init__(self, name, seed):
        r = random.Random(seed)
        p, q = _prime(512, r), _prime(512, r)
        self.name, self.n, self.d = name, p * q, pow(65537, -1, (p - 1) * (q - 1))
        self.public = bytes.fromhex("0602000000240000") + b"RSA1" + struct.pack("<2I", 1024, 65537) + self.n.to_bytes(128, "little")

    def bikey(self):
        return self.name.encode() + b"\0" + struct.pack("<I", len(self.public)) + self.public

    def sign(self, digest):
        plain = b"\0\1" + b"\xff" * (128 - 3 - len(SHA1_PREFIX) - 20) + b"\0" + SHA1_PREFIX + digest
        sig = pow(int.from_bytes(plain, "big"), self.d, self.n).to_bytes(128, "little")
        return self.bikey() + struct.pack("<I", 128) + sig


def pbo(content):
    return content + b"\0" + hashlib.sha1(content).digest()


KEY = Key("tester", 1)


@pytest.fixture
def folder(tmp_path):
    """A mod without any problem."""
    d = tmp_path / "@Test"
    (d / "Addons").mkdir(parents=True)
    (d / "Keys").mkdir()
    for n in ("a", "b"):
        data = pbo(n.encode() * 1000)
        (d / "Addons" / f"{n}.pbo").write_bytes(data)
        (d / "Addons" / f"{n}.pbo.tester.bisign").write_bytes(KEY.sign(data[-20:]))
    (d / "Keys" / "tester.bikey").write_bytes(KEY.bikey())
    (d / "mod.cpp").write_text('picture = "x.paa";\nname = "Test mod";\n')
    return d
