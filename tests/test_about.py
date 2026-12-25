"""给人看的简介和标签：不写、写错都不挡着装。"""
import sys
from pathlib import Path

import pytest

from eavekit import Plugin, check, written

sys.path.append(str(Path(__file__).parent.parent / "examples"))


def make(**more):
    return type("P", (Plugin,), {"name": "p", "__module__": "somewhere", **more})()


def test_written_ones_are_shown():
    assert written.about(make(about="记几句话", tags=("内容", "AI"))) == ("记几句话", ("内容", "AI"))
    assert written.about(make()) == ("", ())  # 老插件


def test_summary_of_the_wheel_is_used():
    """没写简介的，用安装包里那一句。pytest 总是装着的。"""
    assert "pytest" in written.about(make(__module__="pytest"))[0]
    assert written.about(make(__module__="pytest", about="自己写的"))[0] == "自己写的"


@pytest.mark.parametrize("tags", ["安全", ("安全", "安全"), tuple("一二三四五六"), ("一二三四五六七八九",), ("两 个",), ("",), ("换\n行",), (1,), None])
def test_bad_tags(tags):
    p = make(tags=tags)
    assert written.about(p) == ("", ()) and written.bad_tags(tags)


def test_check_tells(tmp_path, monkeypatch):
    from notes import kit
    assert check.problems(kit) == []
    monkeypatch.setattr(type(kit.plugins[0]), "tags", "内容")
    assert "逗号" in check.problems(kit)[0]


def test_read_without_running():
    got = written.constants('class P(Plugin):\n    name = "p"\n    about = "一句"\n    tags = ("甲",)', "P")
    assert got["about"] == "一句" and got["tags"] == ("甲",)
