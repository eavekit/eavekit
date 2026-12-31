"""站点的配置文件。"""

import base64
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from eavekit import Kit, KitError, Plugin, Setting, site, testing

CODE = '''
from eavekit import Plugin, Setting


class Door(Plugin):
    name, title, protocol, version = "door_{n}", "门", "0.1", "0.1.0"
    settings = (Setting("door_wait", "等几秒", 5),)

    def __init__(self, label="大门", key=""):
        self.label, self.key = label, key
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


def test_official_list_and_what_the_site_changes(tmp_path):
    base = site.official()
    file = tmp_path / "site.toml"
    file.write_text('official = true\n[plugins.mail]\nsettings = { mail_host = "x" }\n[plugins.backup]\non = false\n[plugins.door]\npath = "door"\n')
    by = {w.name: w for w in site.read(file).wanted}
    assert set(by) == {*base, "door"} and by["login"].on and by["login"].fixed and not by["sso"].on
    assert by["mail"].on and by["mail"].version == base["mail"]["version"] and by["mail"].web == base["mail"]["web"]  # 写到了就是要，版本用名单里的
    assert not by["backup"].on and site.read(file).fixed == {"login", "safety", "manager"}
    file.write_text(f'official = true\n[plugins.mail]\nversion = "9.9.9"\nsha256 = "{"a" * 64}"\n')
    mail = next(w for w in site.read(file).wanted if w.name == "mail")
    assert mail.version == "9.9.9" and mail.web == ""  # 自己写了版本的，不混着用名单里的哈希


def test_official_list_is_well_written():
    for name, x in site.official().items():
        assert len(x["sha256"]) == len(x["web"]) == 64 and isinstance(x["on"], bool) and x["version"].count(".") == 2, name


def test_keys_are_made_once_and_handed_over(put, tmp_path):
    here = site.read(put("g", '[plugins.NAME]\npath = "plugins/NAME"\nargs = { key = "secret:door_key" }\n[secrets]\ndoor_key = "file:keys/door"\nenv_key = "env:NOPE"\n'))
    with pytest.raises(KitError, match="没有密钥 door_key"):
        here.plugins()
    made = here.new_key("door_key")
    assert made.stat().st_mode & 0o777 == 0o600 and len(base64.b64decode(made.read_text())) == 32
    assert here.plugins()[0].key == made.read_text() and here.kinds()["door_g"].name == "door_g"
    with pytest.raises(KitError, match="不覆盖"):
        here.new_key("door_key")
    with pytest.raises(KitError, match="file:文件"):
        here.new_key("env_key")


def test_front_end_must_be_the_same_version(tmp_path):
    (tmp_path / "site.toml").write_text(f'[plugins.notes]\nversion = "0.2.0"\nweb = "{"a" * 64}"\n')
    here, file = site.read(tmp_path / "site.toml"), tmp_path / "package.json"
    for text, fine in (("0.2.0", True), ("file:vendor/eavekit-notes-web-0.2.0.tgz", True), ("0.2.01", False), ("10.2.0", False), ("^0.1.0", False), (None, False)):
        file.write_text(json.dumps({"dependencies": {"eavekit-notes-web": text} if text else {}}))
        assert (here.web_problems(file) == []) == fine, text


def test_downloads_are_checked(tmp_path, monkeypatch):
    def write(sha):
        (tmp_path / "site.toml").write_text(f'[plugins.notes]\nversion = "0.2.0"\nsha256 = "{sha}"\n')
        return site.read(tmp_path / "site.toml")

    asked = []

    def run(args, **_):
        asked.append(args)
        (Path(args[args.index("-D") + 1]) / args[args.index("-p") + 1]).write_bytes(b"wheel")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(site.subprocess, "run", run)
    good = hashlib.sha256(b"wheel").hexdigest()
    assert write(good).get(tmp_path / "vendor") == ["eavekit_notes-0.2.0+eave-py3-none-any.whl"] and write(good).get(tmp_path / "vendor") == [] and len(asked) == 1
    with pytest.raises(KitError, match="对不上"):
        write("b" * 64).get(tmp_path / "vendor")
    assert list((tmp_path / "vendor").iterdir()) == []


def test_versions_must_match(tmp_path, dist):
    def write(version):
        (tmp_path / "site.toml").write_text(f'[plugins.notes]\nversion = "{version}"\nsha256 = "{"a" * 64}"\n')
        return site.read(tmp_path / "site.toml")

    assert write("0.2.0").problems() == [] and write("0.2.0").requirements() == f"eavekit-notes==0.2.0+eave --hash=sha256:{'a' * 64}\n"
    assert write("0.3.0").problems() == ["notes 需要 0.3.0，已安装的是 0.2.0"]
    with pytest.raises(KitError, match="对不上"):
        write("0.3.0").plugins()
    with pytest.raises(KitError, match="没说自己的类在哪"):
        write("0.2.0").plugins()


@pytest.mark.parametrize("text, why", [
    ("[plugins.a]\n", "写一个"), ('[plugins.a]\nversion = "1.0.0"\npath = "x"\n', "写一个"), ('[plugins.a]\nverion = "1.0.0"\n', "无法识别的 verion"),
    ('[plugin.a]\n', "无法识别的 plugin"), ('[plugins.a]\nversion = "1.0.0"\nsha256 = "x"\n', "sha256"), ('[secrets]\nkey = "abc123"\n', "不要直接写在文件里"),
])
def test_mistakes_are_told(tmp_path, text, why):
    (tmp_path / "site.toml").write_text(text)
    with pytest.raises(KitError, match=why) as e:
        site.read(tmp_path / "site.toml")
    assert "abc123" not in str(e.value)


def test_more_mistakes(put, tmp_path):
    for n, text, points, why in (("f", 'path = "plugins/NAME"\nsettings = { door_wait = "很久" }', True, "door_wait 不对：等几秒须为整数"),
                                 ("c", 'path = "plugins/NAME"\nsettings = { nope = 1 }', True, "没有设置 nope"), ("d", 'path = "plugins/NAME"', False, "没说自己的类在哪"),
                                 ("e", 'path = "nowhere"', True, "pyproject.toml")):
        with pytest.raises(KitError, match=why):
            site.read(put(n, f"[plugins.NAME]\n{text}\n", points)).plugins()


def test_secret_setting_in_the_file_is_refused(put, monkeypatch):
    class Door(Plugin):
        name, protocol = "door_h", "0.1"
        settings = (Setting("door_key", "钥匙", "", secret=True),)

    monkeypatch.setattr(site.SiteFile, "kind", lambda *_: Door)
    here = site.read(put("h", '[plugins.NAME]\npath = "plugins/NAME"\nsettings = { door_key = "" }\n'))
    assert here.plugins()  # 空着的等于没写
    here.wanted[0].settings["door_key"] = "abc123"
    with pytest.raises(KitError, match="door_key") as e:
        here.plugins()
    assert "abc123" not in str(e.value)  # 只说名字，不把值带出来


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
    assert run(str(file)).returncode == 1 and "未安装" in run(str(file)).stderr
    assert "没写 sha256" in run(str(file), "--pip").stderr
    file.write_text("")
    assert run(str(file)).stdout == "0 个插件都对得上\n" and run().returncode == 1


def test_the_page_lists_the_same_plugins():
    """说明里的开关表和名单对得上。"""
    root = Path(__file__).parent.parent
    titles = dict(re.findall(r"^\[plugins\.(\w+)\]  # (.+?)：", (root / "eavekit/official.toml").read_text("utf-8"), re.M))
    told = dict(re.findall(r"^\| (开|关) \| (.+) \|$", (root / "docs/site-file.md").read_text("utf-8"), re.M))
    for way, on in (("开", True), ("关", False)):
        want = {titles[n] for n, x in site.official().items() if x["on"] is on}
        assert {re.sub("（.*）", "", x) for x in told[way].split("、")} == want


def test_absent_tells_the_real_reason(tmp_path):
    with pytest.raises(KitError, match="找不到它的包"):
        Kit(testing.Site(tmp_path), [site.absent({"name": "a"}, KitError("找不到它的包"))])
