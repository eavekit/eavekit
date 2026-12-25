"""坏了的插件跳过，不能跳过的照样报错，和强制加载。"""

import tomllib
from pathlib import Path

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, MetaData, Table, inspect, select

from eavekit import VERSION, Kit, KitError, Migration, Plugin, Task, testing

MAIL = "eavekit/eavekit-plugin-mail"


def make(name_, provides=(), **attrs) -> Plugin:
    def setup(self, kit):
        self.kit = kit
        for what in provides:
            kit.provide(what, f"{name_} 给的")

    def routers(self):
        api = APIRouter()
        api.get(f"/{name_}")(lambda me=self.kit.host.user(): name_)
        return [api]

    return type(name_.title(), (Plugin,), {"name": name_, "protocol": "0.1", "version": "0.2.0", "provides": provides, "setup": setup, "routers": routers, **attrs})()


def boom(*_):
    raise RuntimeError("密码是 abc123")


@pytest.fixture
def host(tmp_path):
    it = testing.Site(tmp_path, {"people"})
    yield it
    it.engine().dispose()


def names(kit):
    return [p.name for p in kit.live()]


@pytest.mark.parametrize("bad", [
    {"setup": boom}, {"routers": boom}, {"start": boom}, {"needs": ("nothing",)}, {"depends": (MAIL,)}, {"protocol": "0.9"},
    {"slots": {"menu.bagde": boom}}, {"provides": ("thing",)},
    {"slots": {"menu.badge": "no_such"}}, {"routers": lambda self: [open_route()]},
], ids=str)
def test_one_bad_plugin_is_left_out(host, bad):
    good, broken = make("good"), make("bad", **bad)
    if "provides" in bad:
        broken = make("bad")
        type(broken).provides = ("thing",)
    with pytest.raises((KitError, RuntimeError)):  # 平时是严格的
        strict = Kit(host, [good, broken])
        strict.router()
        strict.start()
    kit = Kit(host, [broken, good], tolerate=True)
    kit.check()
    kit.start()
    assert names(kit) == ["good"] and list(kit.broken) == ["bad"]
    why = kit.broken["bad"].why
    assert "bad" in why and "abc123" not in why and kit.broken["bad"].because == ""
    app = FastAPI()
    app.include_router(kit.router())
    c = TestClient(app, headers={"x-can": ""})
    assert c.get("/good").status_code == 200 and c.get("/bad").status_code in (404, 503)
    with host.session() as db:
        assert kit.ask(db, "monitor.checks")[0] == [("eavekit", {"eavekit bad": why})]
    kit.stop()


def open_route():
    api = APIRouter()
    api.get("/bad")(lambda: 1)
    return api


@pytest.mark.parametrize("how", ["setup", "start"])
def test_those_that_need_it_stay_down_too(host, how):
    ran = []
    mail = make("mail", ("mail",), project=MAIL, **{how: boom})
    plugins = [
        make("a", needs=("mail",), tasks=(Task("甲", lambda db: ran.append("a")),)), make("b", depends=(MAIL,)), make("c", requires=("b",)),
        make("maybe", uses=("mail",), tasks=(Task("乙", lambda db: ran.append("maybe")),)), mail,
    ]
    kit = Kit(host, plugins, tolerate=True)
    kit.start()
    assert names(kit) == ["maybe"] and {n: b.because for n, b in kit.broken.items()} == {"mail": "", "a": "mail", "b": "mail", "c": "b"}
    assert kit.service("mail") is None and not kit.has("mail")
    with host.session() as db:
        kit.run_tasks(db)
    assert ran == ["maybe"]
    kit.stop()


def test_essential_ones_still_stop_everything(host):
    vault = make("vault", ("vault",), start=boom)
    login = make("login", ("login",), needs=("vault",), essential=True)
    kit = Kit(host, [vault, login, make("x")], tolerate=True)
    with pytest.raises(KitError, match="vault 启动时出错"):  # 它必须依赖的跟着算
        kit.start()
    with pytest.raises(KitError, match="接上时出错"):
        Kit(host, [make("login", essential=True, setup=boom)], tolerate=True)
    assert list(Kit(host, [make("other", essential=True, setup=boom)], tolerate=True, skippable=("other",)).broken) == ["other"]
    with pytest.raises(KitError, match="不能改成允许跳过"):
        Kit(host, [login, vault], tolerate=True, skippable=("login",))


def table(name, *columns):
    meta = MetaData()
    return meta, Table(f"{name}_items", meta, Column("id", Integer, primary_key=True), *columns)


def test_failed_upgrade_stops_only_that_one(host):
    a, items = table("a")
    b, _ = table("b")
    first = Kit(host, [make("a", metadata=a), make("b", metadata=b)])
    first.prepare()
    b2, _ = table("b", Column("more", Integer))
    plugins = [
        make("b", ("b",), metadata=b2, migrations=(Migration("bad", boom),)), make("a", metadata=a, migrations=(Migration("fine", lambda db: None),)),
        make("c", needs=("b",)),
    ]
    with pytest.raises(RuntimeError):
        Kit(host, plugins).prepare()
    kit = Kit(host, plugins, tolerate=True)
    kit.prepare()
    assert set(kit.broken) == {"b", "c"} and "升级没成" in kit.broken["b"].why
    serve = Kit(host, plugins, tolerate=True)  # 另一个进程，自己看出来
    serve.check()
    serve.start()
    assert set(serve.broken) == {"b", "c"} and names(serve) == ["a"]
    assert "b_items" in inspect(host.engine()).get_table_names()
    with host.session() as db:
        assert db.scalars(select(items.c.id)).all() == []
        serve.emit("file.purged", db, None)
    serve.stop()


def test_force_only_lets_versions_through(host):
    old = make("old", protocol="0.9", version="0.3.0")
    with pytest.raises(KitError, match="要插件协议 0.9"):
        Kit(host, [old])
    kit = Kit(host, [old], force={"old": f"0.3.0@{VERSION}"})
    assert names(kit) == ["old"] and kit.forced == {"old"}
    for stale in (f"0.2.9@{VERSION}", "0.3.0@0.0.1"):  # 换了插件或框架，就作废
        with pytest.raises(KitError):
            Kit(host, [old], force={"old": stale})
    user, mail = make("user", depends=(f"{MAIL} >=9",)), make("mail", project=MAIL)
    assert Kit(host, [user, mail], force={"user": f"0.2.0@{VERSION}"}).forced == {"user"}
    assert Kit(host, [mail], force={"mail": f"0.2.0@{VERSION}"}).forced == set()  # 本来就对得上的，不算强制
    with pytest.raises(KitError, match="没有装"):  # 缺依赖不放过
        Kit(host, [user], force={"user": f"0.2.0@{VERSION}"})


def test_site_mistakes_are_never_skipped(host):
    with pytest.raises(KitError, match="装了两次"):
        Kit(host, [make("a"), make("a")], tolerate=True)
    with pytest.raises(KitError, match="只能装一个"):
        Kit(host, [make("a", ("x",)), make("b", ("x",))], tolerate=True)


def test_version_is_written_once():
    told = tomllib.loads((Path(__file__).parent.parent / "pyproject.toml").read_text("utf-8"))
    assert told["project"]["version"] == f"{VERSION}+eave"
