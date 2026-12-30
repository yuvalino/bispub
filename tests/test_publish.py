import pytest

from bispub import cli, config
from bispub.mod import Mod
from bispub.publish import Settings, SettingsError, plan, publish, video_id
from bispub.steam import Item, SteamError


class FakeSteam:
    def __init__(self, item=None, fail=False):
        self.user, self.stored, self.fail, self.created, self.sent = 7, item, fail, 0, None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def item(self, id):
        return self.stored if self.stored and self.stored.id == id else None

    def create(self):
        self.created += 1
        return 555, False

    def submit(self, id, u, progress):
        progress("uploading content", 1, 2)
        if self.fail:
            raise SteamError("no connection", 3)
        self.files = {p.relative_to(u.content).as_posix(): p.read_bytes() for p in u.content.rglob("*") if p.is_file()}
        self.sent = id, u
        return False


@pytest.fixture
def steam(monkeypatch):
    s = FakeSteam()
    monkeypatch.setattr(cli, "Steam", lambda: s)
    return s


ITEM = dict(title="Old", owner=7, tags=["Mod", "Weapon"], visibility="public")


def test_new_item_is_private_and_knows_its_id(folder, steam):
    before = sorted(p.name for p in folder.parent.iterdir())
    assert cli.main(["publish", str(folder), "--yes", "--tag", "terrain"]) == 0
    id, u = steam.sent
    assert (id, u.title, u.visibility, u.tags) == (555, "Test mod", "private", ["Mod", "Terrain"])
    assert b"publishedid = 555;" in steam.files["meta.cpp"]
    assert steam.files["Addons/a.pbo"] == (folder / "Addons" / "a.pbo").read_bytes()
    assert sorted(p.name for p in folder.parent.iterdir()) == before          # nothing left behind
    assert cli.main(["publish", str(folder), "--yes"]) == 2                   # now an update of 555, which the fake lacks
    assert steam.created == 1


def test_update_leaves_the_rest_alone(folder, steam):
    steam.stored = Item(9, **ITEM)
    assert cli.main(["publish", str(folder), "--id", "9", "--yes", "--changes", "fixes"]) == 0
    id, u = steam.sent
    assert id == 9 and u.changes == "fixes" and not steam.created
    assert u.title is u.description is u.preview is u.tags is u.visibility is None
    assert b'name = "Old";' in steam.files["meta.cpp"]
    assert "bis_signature" in u.drop_keys and "bis_website" not in u.drop_keys


def test_id_survives_a_failed_upload(folder, steam, tmp_path):
    steam.fail = True
    cfg = tmp_path / "bispub.toml"
    cfg.write_text('# mine\n[publish]\nmod = "@Test"  # here\ntags = ["Sound"]\n')
    assert cli.main(["publish", "--config", str(cfg), "--yes"]) == 2
    assert cfg.read_text() == '# mine\n[publish]\nid = 555\nmod = "@Test"  # here\ntags = ["Sound"]\n'
    assert config.load(cfg).settings.id == 555


def test_dry_run_and_problems_send_nothing(folder, steam):
    assert cli.main(["publish", str(folder), "--dry-run"]) == 0
    (folder / "me.biprivatekey").write_bytes(b"x")
    assert cli.main(["publish", str(folder), "--yes"]) == 1
    assert steam.sent is None and not steam.created and not (folder / "meta.cpp").exists()


def test_asks_first(folder, steam, monkeypatch):
    assert cli.main(["publish", str(folder)]) == 2                            # no terminal to ask on
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda _: "")
    assert cli.main(["publish", str(folder)]) == 1
    assert steam.sent is None and not steam.created


def test_review_tags(folder):
    (folder / "tool.py").write_text("")
    u = plan(Mod(folder), Settings(tags=["Sound", "Props", "Weapon", "Vehicle", "Economy"]), None)
    assert u.tags[-2:] == ["Content Review", "Tag Review"]
    assert plan(Mod(folder), Settings(), Item(9, **ITEM)).tags == ["Mod", "Weapon", "Content Review"]


@pytest.mark.parametrize("bad", [dict(title="x" * 128), dict(title=" "), dict(description="é" * 4000), dict(tags=["Guns"]),
                                 dict(visibility="secret"), dict(links={"myspace": "x"})])
def test_bad_settings(folder, bad):
    with pytest.raises(SettingsError):
        plan(Mod(folder), Settings(**bad), None)


def test_big_preview_is_shrunk(folder, tmp_path):
    import os
    Image = pytest.importorskip("PIL.Image")
    big = tmp_path / "big.png"
    Image.frombytes("RGB", (1200, 1200), os.urandom(1200 * 1200 * 3)).save(big)
    seen = []
    s = FakeSteam()
    s.submit = lambda id, u, progress: seen.append((u.preview.suffix, u.preview.stat().st_size)) or False
    publish(s, Mod(folder), plan(Mod(folder), Settings(preview=big), None), None)
    assert seen[0][0] == ".jpg" and seen[0][1] < 1_000_000


def test_screenshots_keep_the_order_of_the_file(folder, steam, tmp_path, capsys):
    for n in ("c", "a", "b"):
        (tmp_path / f"{n}.jpg").write_bytes(b"jpeg " + n.encode())
    cfg = tmp_path / "bispub.toml"
    cfg.write_text('[publish]\nmod = "@Test"\nscreenshots = ["c.jpg", "a.jpg", "b.jpg"]\n')
    assert [p.name for p in config.load(cfg).settings.screenshots] == ["c.jpg", "a.jpg", "b.jpg"]
    assert cli.main(["publish", "--config", str(cfg), "--yes"]) == 0
    u = steam.sent[1]
    assert [p.name for p in u.screenshots] == ["c.jpg", "a.jpg", "b.jpg"] and u.replaces == []
    assert all(p.is_absolute() for p in u.screenshots)
    # an update takes the old pictures away, and leaves what is not a picture (the fake's item has a video at 1)
    steam.stored = Item(555, **ITEM, screenshots=[0, 2, 3])
    assert cli.main(["publish", "--config", str(cfg), "--yes"]) == 0
    assert steam.sent[1].replaces == [0, 2, 3] and "in place of 3" in capsys.readouterr().out
    cfg.write_text('[publish]\nid = 555\nmod = "@Test"\nscreenshots = []\n')
    assert cli.main(["publish", "--config", str(cfg), "--yes"]) == 0
    assert steam.sent[1].screenshots == [] and steam.sent[1].replaces == [0, 2, 3]
    cfg.write_text('[publish]\nid = 555\nmod = "@Test"\n')
    assert cli.main(["publish", "--config", str(cfg), "--yes"]) == 0
    assert steam.sent[1].screenshots is None and steam.sent[1].replaces == []                 # not named: left alone
    assert cli.main(["publish", "--config", str(cfg), "--yes", "--screenshot", str(tmp_path / "b.jpg")]) == 0
    assert [p.name for p in steam.sent[1].screenshots] == ["b.jpg"]
    cfg.write_text('[publish]\nid = 555\nmod = "@Test"\nscreenshots = ["missing.jpg"]\n')
    assert cli.main(["publish", "--config", str(cfg), "--yes"]) == 2


@pytest.mark.parametrize("text", ["dQw4w9WgXcQ", " https://youtu.be/dQw4w9WgXcQ?t=5", "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                  "youtube.com/watch?list=PL1&v=dQw4w9WgXcQ&t=3s", "https://youtube.com/shorts/dQw4w9WgXcQ",
                                  "https://www.youtube.com/embed/dQw4w9WgXcQ"])
def test_video_id(text):
    assert video_id(text) == "dQw4w9WgXcQ"


@pytest.mark.parametrize("text", ["", "short", "https://vimeo.com/12345678901", "https://youtu.be/", "dQw4w9WgXcQx", "a b c d e f"])
def test_not_a_video(text):
    with pytest.raises(SettingsError):
        video_id(text)


def test_videos(folder, steam, tmp_path, capsys):
    a, b = "aaaaaaaaaaa", "bbbbbbbbbb_"
    cfg = tmp_path / "bispub.toml"
    cfg.write_text(f'[publish]\nmod = "@Test"\nvideos = ["https://youtu.be/{a}", "{b}", "{a}"]\n')
    assert cli.main(["publish", "--config", str(cfg), "--yes"]) == 0
    u = steam.sent[1]
    assert u.videos == [a, b] and u.drops == [] and u.screenshots is None
    # the page has other videos: they go, and the pictures stay
    steam.stored = Item(555, **ITEM, screenshots=[0, 2], videos={1: "ccccccccccc", 3: a})
    assert cli.main(["publish", "--config", str(cfg), "--yes"]) == 0
    u = steam.sent[1]
    assert u.videos == [a, b] and u.drops == [1, 3] and u.replaces == [] and "in place of 2" in capsys.readouterr().out
    # the page has these videos already: nothing to do
    steam.stored = Item(555, **ITEM, videos={0: a, 4: b})
    assert cli.main(["publish", "--config", str(cfg), "--yes"]) == 0
    assert steam.sent[1].videos is None and f"{a}, {b} (unchanged)" in capsys.readouterr().out
    cfg.write_text('[publish]\nid = 555\nmod = "@Test"\nvideos = []\n')
    assert cli.main(["publish", "--config", str(cfg), "--yes"]) == 0
    assert steam.sent[1].videos == [] and steam.sent[1].drops == [0, 4]
    cfg.write_text('[publish]\nid = 555\nmod = "@Test"\n')
    assert cli.main(["publish", "--config", str(cfg), "--yes"]) == 0
    assert steam.sent[1].videos is None                                                       # not named: left alone
    assert cli.main(["publish", "--config", str(cfg), "--yes", "--video", "ccccccccccc"]) == 0
    assert steam.sent[1].videos == ["ccccccccccc"]
    assert cli.main(["publish", "--config", str(cfg), "--yes", "--video", "https://example.com/x"]) == 2


@pytest.mark.parametrize("text", ["[publish]\nnmae = 'x'", "[publish]\nid = '5'", "[build]\nx = 1", "[publish]\ntags = [1]", "[",
                                  "[publish]\nscreenshots = 'a.jpg'", "[publish]\nscreenshots = [1]", "[publish]\nvideos = 'x'",
                                  "[publish]\nvideos = [1]"])
def test_bad_config(tmp_path, text):
    (tmp_path / "bispub.toml").write_text(text)
    with pytest.raises(SettingsError):
        config.load(tmp_path / "bispub.toml")


def test_init_then_publish(folder, steam, tmp_path, monkeypatch):
    src = tmp_path / "src"
    src.mkdir()
    monkeypatch.chdir(src)
    assert cli.main(["init"]) == 2                                            # no mod named
    (src / "bisbox.toml").write_text('[build]\nmod = "../@Test"\n')
    assert cli.main(["init"]) == 0
    assert cli.main(["init"]) == 2                                            # never overwrites
    assert cli.main(["check"]) == 0
    assert cli.main(["publish", "--yes"]) == 0
    id, u = steam.sent
    assert (id, u.title, u.visibility, u.tags) == (555, "Test mod", "private", ["Mod"])
    assert config.load(src / "bispub.toml").settings.id == 555


def test_init_takes_over_an_item(folder, steam, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    steam.stored = Item(9, title='My "old" \\ mod é', owner=7, tags=["Mod", "Weapon", "Content Review"], visibility="public")
    assert cli.main(["init", str(folder), "--id", "8"]) == 2                  # no such item
    assert not (tmp_path / "bispub.toml").exists()
    assert cli.main(["init", str(folder), "--id", "9"]) == 0
    s = config.load(tmp_path / "bispub.toml").settings
    assert (s.id, s.title, s.tags, s.visibility) == (9, steam.stored.title, ["Weapon"], "public")
    assert cli.main(["info"]) == 0
    assert cli.main(["publish", "--yes"]) == 0
    assert steam.sent[0] == 9 and not steam.created and steam.sent[1].visibility == "public"
