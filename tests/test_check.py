"""检查工具自己的测试：好的插件过，坏的说得出哪里坏。"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from eavekit import check

ROOT = Path(__file__).parent.parent
sys.path.append(str(ROOT / "examples"))


DOC = "\n".join(f"## {h}\n" for h in check.HEADINGS)
PLUGIN = '''
from eavekit import Permission, Plugin, Setting, public
from fastapi import APIRouter
from sqlalchemy import Column, ForeignKey, Integer, MetaData, Table
{top}
meta = MetaData()
Table("{table}", meta, Column("id", Integer, primary_key=True){column})

class P(Plugin):
    name = "{name}"
    protocol = "0.1"
    version = "0.2.0"
    metadata = meta
    settings = (Setting("{name}_max", "最多", 1),)
    def routers(self):
        r = APIRouter(prefix="/{name}")
        r.get("/a", dependencies=[public("测试")])(lambda: 1)
        return [r]
'''


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(tmp_path))
    made = []

    def plugin(name, doc=DOC, table=None, column="", top=""):
        repo = tmp_path / f"repo_{name}"
        folder = repo / name
        folder.mkdir(parents=True)
        (repo / "pyproject.toml").write_text("")
        monkeypatch.syspath_prepend(str(repo))
        (folder / "__init__.py").write_text(PLUGIN.format(name=name, table=table or f"{name}_items", column=column, top=top), "utf-8")
        (folder / "api.py").write_text("X = 1\n")
        (folder / "inner.py").write_text("X = 1\n")
        if doc is not None:
            (repo / "README.md").write_text(doc, "utf-8")
        made.append(name)
        return __import__(name).P()

    yield plugin
    for name in list(sys.modules):
        if name.split(".")[0] in made:
            del sys.modules[name]


class Kit:
    def __init__(self, *plugins):
        self.plugins = plugins


def full(name, table=None, note="", version="0.2.0"):
    more = {"设置": f"| `{name}_max` | 最多 |\n", "接口": f"| `GET /{name}/a` | 公开 |\n", "数据表": f"| `{table or name + '_items'}` | {note} |\n", "升级记录": f"### {version}\n"}
    return "\n".join(f"## {h}\n\n{more.get(h, '没有。')}" for h in check.HEADINGS)


def test_example_is_clean():
    from notes import kit
    assert check.problems(kit) == []


def test_good(make):
    assert check.problems(Kit(make("good", full("good")))) == []


def test_docs_and_code_must_agree(make):
    doc = full("a").replace("a_max", "a_old").replace("0.2.0", "0.1.0")
    assert check.problems(Kit(make("a", doc))) == ["a：说明的「设置」里没写 a_max", "a：说明的「设置」里有 a_old，代码里没有", "a：升级记录里没有 0.2.0 这一版"]
    assert check.problems(Kit(make("b", None))) == ["b：没有说明 README.md"]
    assert "标题不全" in check.problems(Kit(make("c", "## 做什么\n")))[0]


def test_changelog_in_its_own_file(make, tmp_path):
    """有 CHANGELOG.md 就查它，说明里只留链接。没有的照旧查说明。"""
    link = full("a").replace("### 0.2.0\n", "见 [CHANGELOG.md](CHANGELOG.md)。\n")
    plugin, log = make("a", link), tmp_path / "repo_a/CHANGELOG.md"
    assert check.problems(Kit(plugin)) == ["a：升级记录里没有 0.2.0 这一版"]  # 写了链接，文件却没有
    log.write_text("# 更新日志\n\n## 0.2.0 - 2026-12-31\n\n改了。\n", "utf-8")
    assert check.problems(Kit(plugin)) == []
    for other in ("## 0.2.0.1 - x", "## 0.2.01 - x", "### 0.2.0", "## 0.1.0 - x"):
        log.write_text(f"{other}\n", "utf-8")
        assert check.problems(Kit(plugin)) == ["a：CHANGELOG.md 里没有 0.2.0 这一版"]
    assert check.unrecorded("0.2.0", "见 [CHANGELOG.md](x)", None, installed=True) == ""  # 从安装包装的看不到更新日志
    assert check.unrecorded("0.2.0", "没有写", None, installed=True)


def test_readme_lives_at_the_top_of_the_repository(make, tmp_path):
    plugin, repo = make("a", None), tmp_path / "repo_a"
    (repo / "a/README.md").write_text(full("a"), "utf-8")
    assert check.problems(Kit(plugin)) == ["a：没有说明 README.md"]  # 放在包里的不认
    (repo / "README.md").write_text(full("a"), "utf-8")
    assert check.problems(Kit(plugin)) == []
    (repo / "pyproject.toml").unlink()
    assert check.problems(Kit(plugin)) == ["a：没有说明 README.md"]  # 旁边没有 pyproject.toml，不是它的仓库


def test_events_sent_and_heard_on_different_sides(make):
    a = make("a", full("a"), top="def f(kit, db):\n    kit.emit('a.done', db)\n    kit.after(db, 'a.later', 1)\n    kit.emit('b.done', db)\n    kit.emit(f.name, db)")
    b = make("b", full("b"))
    assert check.problems(Kit(a, b)) == ["a：__init__.py 替别的插件发 b.done，只能发自己名下的"]
    a.on, b.after = {"a.done": print, "a.later": print}, {"a.done": print, "a.later": print}
    assert [x.split("：")[1] for x in check.problems(Kit(a, b))] == [
        "a.done 是用 kit.emit 发的，插件 b 写在 after 里，收不到，要写在 on 里", "a.later 是用 kit.after 发的，插件 a 写在 on 里，收不到，要写在 after 里",
        "__init__.py 替别的插件发 b.done，只能发自己名下的"]


def test_events_sent_both_ways(make):
    a = make("a", full("a"), top="def f(kit, db):\n    kit.emit('a.done', db)\n    kit.after(db, 'a.done')")
    assert "都发，一个事件只用一种" in check.problems(Kit(a))[0]


def test_readme_comes_with_the_package(make, tmp_path):
    plugin = make("a", None)
    info = tmp_path / "eavekit_a-0.2.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Metadata-Version: 2.4\nName: eavekit-a\nVersion: 0.2.0\nDescription-Content-Type: text/markdown\n\n{full('a')}", "utf-8")
    (info / "top_level.txt").write_text("a\n")
    assert check.problems(Kit(plugin)) == []


def test_only_the_open_file_of_another_plugin(make):
    base = make("base", full("base"))
    ok = make("ok", full("ok"), top="from base.api import X\nfrom base import api")
    assert check.problems(Kit(base, ok)) == []
    bad = make("bad", full("bad"), top="from base.inner import X\nimport base")
    assert [p.split("内部代码 ")[1] for p in check.problems(Kit(base, bad))] == ["base.inner.X", "base"]


def test_tables(make):
    old = make("old", full("old", table="files", note="沿用老表"), table="files")
    assert check.problems(Kit(old)) == []
    new = make("new", full("new", table="things"), table="things", column=', Column("u", Integer, ForeignKey("users.id"))')
    assert check.problems(Kit(new)) == ["new：表 things 对别人的表建了外键 users.id", "new：表 things 不以插件名开头，沿用老表要在说明里写「沿用」"]


def test_missing_route(make):
    assert check.problems(Kit(make("a", full("a"))), {"a": ["GET /a/a", "GET /a/gone"]}) == ["a：少了接口 GET /a/gone"]


def test_no_commit():
    from notes import Session, engine
    with Session(engine) as db:
        with check.no_commit(db), pytest.raises(AssertionError, match="不能自己提交"):
            db.commit()
        db.commit()


def test_command_line(tmp_path):
    file = tmp_path / "api.json"

    def run(*more):
        return subprocess.run([sys.executable, "-W", "ignore", "-m", "eavekit.check", "notes:kit", "--api", str(file), *more], cwd=ROOT / "examples",
                              capture_output=True, text=True)

    assert run("--save").returncode == 0 and json.loads(file.read_text())["notes"] == ["GET /notes/count", "POST /notes"]
    file.write_text(json.dumps({"notes": ["GET /notes/old"]}))
    done = run()
    assert done.returncode == 1 and "少了接口 GET /notes/old" in done.stdout


def test_bad_icon_is_found(make, tmp_path):
    plugin = make("a", full("a"))
    (tmp_path / "repo_a/a/icon.svg").write_text("<svg/>")
    assert "a：图标要画在 0 0 24 24 的格子里" in check.problems(Kit(plugin))
