"""站点的配置文件。"""

import subprocess
import sys

import pytest

from eavekit import Kit, KitError, site, testing

CODE = '''
from eavekit import Plugin, Setting


class Door(Plugin):
    name, title, protocol, version = "door_{n}", "门", "0.1", "0.1.0"
    settings = (Setting("door_wait", "等几秒", 5),)

    def __init__(self, label="大门"):
        self.label = label
'''


@pytest.fixture
def put(tmp_path):
    def one(n: str, text: str, points: bool = True):
        home = tmp_path / f"plugins/door_{n}"
        (home / f"eavekit_door_{n}").mkdir(parents=True)
        (home / f"eavekit_door_{n}/__init__.py").write_text(CODE.format(n=n), "utf-8")
        (home / "pyproject.toml").write_text(f'[project.entry-points."eavekit.plugins"]\ndoor_{n} = "eavekit_door_{n}:Door"\n' if points else "", "utf-8")
        (tmp_path / "site.toml").write_text(text.replace("NAME", f"door_{n}"), "utf-8")
        return tmp_path / "site.toml"

    return one


@pytest.fixture
def dist(tmp_path, monkeypatch):
    """假装环境里装着 eavekit-notes 0.2.0。"""
    info = tmp_path / "env/eavekit_notes-0.2.0+eave.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: eavekit-notes\nVersion: 0.2.0+eave\n")
    monkeypatch.syspath_prepend(str(info.parent))


def test_local_plugin_with_settings_and_args(put, tmp_path):
    here = site.read(put("a", '[plugins.NAME]\npath = "plugins/NAME"\nsettings = { door_wait = 9 }\nargs = { label = "后门" }\n'))
    [door] = here.plugins()
    assert door.label == "后门" and here.settings == {"door_wait": 9}

    class Mine(testing.Site):
        def setting(self, key, default=None):
            return self.stored.get(key, here.settings.get(key, default))

    kit = Kit(Mine(tmp_path), [door])
    assert kit.host.setting("door_wait") == 9
    kit.host.stored["door_wait"] = 3
    assert kit.host.setting("door_wait") == 3
    kit.host.engine().dispose()


def test_off_is_not_made(put):
    assert site.read(put("b", '[plugins.NAME]\npath = "plugins/NAME"\non = false\n')).plugins() == []


def test_versions_must_match(tmp_path, dist):
    def write(version):
        (tmp_path / "site.toml").write_text(f'[plugins.notes]\nversion = "{version}"\nsha256 = "{"a" * 64}"\n')
        return site.read(tmp_path / "site.toml")

    assert write("0.2.0").problems() == [] and write("0.2.0").requirements() == f"eavekit-notes==0.2.0+eave --hash=sha256:{'a' * 64}\n"
    assert write("0.3.0").problems() == ["notes 要 0.3.0，装着的是 0.2.0"]
    with pytest.raises(KitError, match="对不上"):
        write("0.3.0").plugins()
    with pytest.raises(KitError, match="没说自己的类在哪"):
        write("0.2.0").plugins()


@pytest.mark.parametrize("text, why", [
    ("[plugins.a]\n", "写一个"), ('[plugins.a]\nversion = "1.0.0"\npath = "x"\n', "写一个"), ('[plugins.a]\nverion = "1.0.0"\n', "不认识的 verion"),
    ('[plugin.a]\n', "不认识的 plugin"), ('[plugins.a]\nversion = "1.0.0"\nsha256 = "x"\n', "sha256"), ('[secrets]\nkey = "abc123"\n', "不要直接写在文件里"),
])
def test_mistakes_are_told(tmp_path, text, why):
    (tmp_path / "site.toml").write_text(text)
    with pytest.raises(KitError, match=why) as e:
        site.read(tmp_path / "site.toml")
    assert "abc123" not in str(e.value)


def test_more_mistakes(put, tmp_path):
    for n, text, points, why in (("f", 'path = "plugins/NAME"\nsettings = { door_wait = "很久" }', True, "door_wait 不对：等几秒要填整数"),
                                 ("c", 'path = "plugins/NAME"\nsettings = { nope = 1 }', True, "没有设置 nope"), ("d", 'path = "plugins/NAME"', False, "没说自己的类在哪"),
                                 ("e", 'path = "nowhere"', True, "pyproject.toml")):
        with pytest.raises(KitError, match=why):
            site.read(put(n, f"[plugins.NAME]\n{text}\n", points)).plugins()


def test_secrets_are_read_when_asked(tmp_path, monkeypatch):
    (tmp_path / "key").write_text("从文件来\n", "utf-8")
    (tmp_path / "site.toml").write_text('[secrets]\na = "env:EAVE_TEST_A"\nb = "file:key"\nc = "file:gone"\n')
    here = site.read(tmp_path / "site.toml")
    monkeypatch.setenv("EAVE_TEST_A", "从环境来")
    assert (here.secret("a"), here.secret("b")) == ("从环境来", "从文件来") and "EAVE_TEST_A" not in repr(here)
    for name in ("c", "没写过"):
        with pytest.raises(KitError, match=f"没有密钥 {name}"):
            here.secret(name)


def test_command_line(tmp_path, dist):
    def run(*args):
        return subprocess.run([sys.executable, "-m", "eavekit.site", *args], capture_output=True, text=True)

    file = tmp_path / "site.toml"
    file.write_text('[plugins.not_there]\nversion = "0.1.0"\n')
    assert run(str(file)).returncode == 1 and "没有装" in run(str(file)).stderr
    assert "没写 sha256" in run(str(file), "--pip").stderr
    file.write_text("")
    assert run(str(file)).stdout == "0 个插件都对得上\n" and run().returncode == 1
