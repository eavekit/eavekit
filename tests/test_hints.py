"""写错了收不到、接不到的几处：查得准的报错，发的时候才知道的，正式站点只记日志。"""

import pytest
from fastapi import APIRouter

from eavekit import Kit, KitError, Plugin, public, testing

MAIL = "eavekit/eavekit-plugin-mail"


def make(name_, **attrs) -> Plugin:
    return type(name_.title(), (Plugin,), {"name": name_, "protocol": "0.1", "version": "0.2.0", **attrs})()


@pytest.fixture
def host(tmp_path, caplog):
    caplog.set_level("INFO")
    it = testing.Site(tmp_path)
    it.strict = False  # 照正式站点来
    yield it
    it.engine().dispose()


def warned(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]


def hear(*_args, **_kw):
    pass


@pytest.mark.parametrize("sent, wrong", [("emit", "after"), ("after", "on")])
def test_heard_on_the_wrong_side(host, caplog, sent, wrong):
    kit = Kit(host, [make("a", emits=("a.done",)), make("b", **{wrong: {"a.done": hear}})])
    with host.session() as db:
        for n in range(2):
            kit.emit("a.done", db, n) if sent == "emit" else kit.after(db, "a.done", n)
        db.commit()
    kit.stop()
    [said] = warned(caplog)  # 只说一次
    assert f"kit.{sent}" in said and "插件 b" in said


@pytest.mark.parametrize("sent, wrong", [("emit", "after"), ("after", "on")])
def test_the_test_site_refuses(host, sent, wrong):
    host.strict = True
    kit = Kit(host, [make("a", emits=("a.done",)), make("b", **{wrong: {"a.done": hear}})])
    with host.session() as db, pytest.raises(KitError, match="收不到"):
        kit.emit("a.done", db) if sent == "emit" else kit.after(db, "a.done")


def test_right_side_or_both_sides_say_nothing(host, caplog):
    kit = Kit(host, [make("a", emits=("a.done",)), make("b", on={"a.done": hear}), make("c", on={"a.done": hear}, after={"a.done": hear})])
    with host.session() as db:
        kit.emit("a.done", db, 1)
    assert warned(caplog) == []


def test_sent_both_ways(host, caplog):
    kit = Kit(host, [make("a", emits=("a.done",))])
    with host.session() as db:
        for _ in range(2):
            kit.emit("a.done", db, 1)
            kit.after(db, "a.done", 1)
        db.commit()
    kit.stop()
    [said] = warned(caplog)
    assert "一个事件只用一种" in said


def test_suggested_ones(host, caplog):
    a = make("a", suggests=(f"{MAIL} >=0.3",))
    Kit(host, [a])
    assert f"{MAIL} 未安装" in caplog.text
    caplog.clear()
    Kit(host, [a, make("mail", project=MAIL)])
    assert "已安装的是 0.2.0" in caplog.text
    caplog.clear()
    Kit(host, [a, make("mail", project=MAIL, version="0.3.1")])
    Kit(host, [a], replace={MAIL: "site"})
    Kit(host, [a, make("post", project="x/post", version="0.0.1")], replace={MAIL: "x/post"})
    assert "建议一起装" not in caplog.text


def paths(name, *some, method="GET"):
    def routers(self):
        r = APIRouter()
        for path in some:
            r.add_api_route(path, lambda: None, methods=[method], dependencies=[public("试试")])
        return [r]

    return make(name, routers=routers)


@pytest.mark.parametrize("first, second, hidden", [
    ("/{path:path}", "/b/one", True), ("/{one}/list", "/b/list", True), ("/{path:path}", "/b/{n:int}", True),
    ("/{id:uuid}/{name}", "/{id:uuid}/list", True), ("/{id:uuid}", "/{id:uuid}/{path:path}", False),
    ("/x/{one}", "/{kind}/list", False), ("/0/{one}", "/{n:int}/list", False),  # 各走各的，只是有一段正好叫 x、叫 0
    ("/{n:int}", "/b", False), ("/a/{path:path}", "/b/one", False), ("/{one}", "/b/one", False),
])
def test_too_wide(host, first, second, hidden):
    kit = Kit(host, [paths("a", first), paths("b", second)])
    if not hidden:
        kit.router()
        return
    with pytest.raises(KitError, match="太宽") as e:
        kit.router()
    assert first in str(e.value) and second in str(e.value)


def test_wide_but_harmless(host):
    Kit(host, [paths("a", "/a/one", "/{path:path}")]).router()  # 自己的，先后自己排
    Kit(host, [paths("a", "/{path:path}", method="POST"), paths("b", "/b")]).router()
    Kit(host, [paths("b", "/b"), paths("a", "/{path:path}")]).router()  # 宽的在后面，接不走
