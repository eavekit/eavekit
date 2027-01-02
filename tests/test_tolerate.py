"""坏了的插件跳过，不能跳过的照样报错，和强制加载。"""

import tomllib
from pathlib import Path

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, MetaData, Table, inspect, select

from eavekit import VERSION, Kit, KitError, Migration, Permission, Plugin, Task, i18n, site, testing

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
    app = FastAPI()
    app.include_router(kit.router())
    kit.check()
    kit.start()
    assert names(kit) == ["good"] and list(kit.broken) == ["bad"]
    why = kit.broken["bad"].why
    assert "bad" in why and "abc123" not in why and kit.broken["bad"].because == ""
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
        make("a", needs=("mail",), tasks=(Task("甲", lambda db: ran.append("a")),)), make("b", project="x/b", depends=(MAIL,)), make("c", depends=("x/b",)),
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
    login = make("login", ("login",), needs=("vault",))  # 没写 essential 也算，它是守门的
    kit = Kit(host, [vault, login, make("x")], tolerate=True)
    with pytest.raises(KitError, match="vault 启动时出错"):  # 它必须依赖的跟着算
        kit.start()
    with pytest.raises(KitError, match="接上时出错"):
        Kit(host, [make("other", essential=True, setup=boom), make("x")], tolerate=True)
    assert list(Kit(host, [make("other", essential=True, setup=boom), make("x")], tolerate=True, skippable=("other",)).broken) == ["other"]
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
    with pytest.raises(KitError, match="没有全成：b"):  # 升级命令要看得出来
        kit.prepare()
    assert set(kit.broken) == {"b", "c"} and "升级失败" in kit.broken["b"].why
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
    with pytest.raises(KitError, match="需要插件协议 0.9"):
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


def test_those_that_need_a_failed_one_are_not_upgraded_either(host):
    """b 没升成，要用它的 c 不能接着升，更不能记成做过。"""
    b, _ = table("b")
    c, _ = table("c")
    ran = []

    def plugins(step):
        return [make("b", ("b",), metadata=b, migrations=(Migration("fix", step),)),
                make("c", needs=("b",), metadata=c, migrations=(Migration("copy", lambda db: ran.append(1)),))]

    Kit(host, [make("b", ("b",), metadata=b), make("c", needs=("b",), metadata=c)]).prepare()
    with pytest.raises(KitError):
        Kit(host, plugins(boom), tolerate=True).prepare()
    assert ran == []
    fixed = Kit(host, plugins(lambda db: None))
    assert fixed.plan() == ["做步骤 b:fix", "做步骤 c:copy"]
    fixed.prepare()
    assert ran == [1]


def test_site_asks_login_who_is_there(tmp_path):
    """站点认人时要问登录插件，得等 Kit 建好才行。"""
    class Site(testing.Site):
        kit = None

        def user(self, *perms):
            assert self.kit.service("login")
            return super().user(*perms)

    here = Site(tmp_path)
    here.kit = Kit(here, [make("login", ("login",)), make("x")], tolerate=True)
    here.kit.router()
    assert here.kit.broken == {}
    here.kit = None
    kit = Kit(here, [make("login", ("login",)), make("x")], tolerate=True)
    with pytest.raises(AttributeError):  # 站点自己的错，不算在插件头上
        kit.router()
    assert kit.broken == {}
    here.engine().dispose()


def test_nothing_left_is_the_site_s_problem(host):
    with pytest.raises(KitError, match="没有一个插件能启动"):
        Kit(host, [make("a", setup=boom), make("b", needs=("zzz",))], tolerate=True)


def test_guards_cannot_be_skipped_or_forced(host):
    for name, gives in (("safety", ("vault", "safety")), ("login", ("login",)), ("access", ("access",))):
        with pytest.raises(KitError, match="接上时出错"):
            Kit(host, [make(name, gives, setup=boom), make("x")], tolerate=True)
        with pytest.raises(KitError, match="不能强制加载"):
            Kit(host, [make(name, gives, protocol="0.9")], force={name: f"0.2.0@{VERSION}"})


def write(folder, name, body="", plugin=""):
    home = folder / name
    home.mkdir()
    (home / "pyproject.toml").write_text(f'[project.entry-points."eavekit.plugins"]\n{name} = "{name}_mod:P"\n')
    told = f"class P(Plugin):\n    name = \"{name}\"\n    protocol = \"0.1\"\n    version = \"0.1.0\"\n{plugin}\n"
    (home / f"{name}_mod.py").write_text(f"from eavekit import Plugin\n{body}\n{told}")


def test_import_errors_can_be_skipped(host, tmp_path):
    write(tmp_path, "fine_a")
    write(tmp_path, "bad_a", "from eavekit import NoSuchThing", "    provides = (\"thing\",)")
    write(tmp_path, "user_a", plugin="    needs = (\"thing\",)")
    file = tmp_path / "site.toml"
    file.write_text("".join(f'[plugins.{n}]\npath = "{n}"\n' for n in ("fine_a", "bad_a", "user_a")))
    here = site.read(file)
    with pytest.raises(ImportError):
        here.plugins()
    kit = Kit(host, here.plugins(tolerate=True), tolerate=True, **here.kit)
    assert names(kit) == ["fine_a"] and kit.broken["bad_a"].why == "插件 bad_a 引用时出错：ImportError" and kit.broken["user_a"].because == "bad_a"
    write(tmp_path, "gate_a", "from eavekit import NoSuchThing", "    provides = (\"login\",)")  # 守门的，引用不了也认得出来
    write(tmp_path, "mess_a", "这不是代码 (")  # 读都读不懂，说不定是守门的
    for n in ("gate_a", "mess_a"):
        file.write_text(f'[plugins.fine_a]\npath = "fine_a"\n[plugins.{n}]\npath = "{n}"\n')
        with pytest.raises(KitError, match=f"{n} 引用时出错"):
            Kit(host, site.read(file).plugins(tolerate=True), tolerate=True)
    write(tmp_path, "heir_a", "from eavekit import NoSuchThing\nclass Base(Plugin):\n    provides = (\"login\",)")
    mod = tmp_path / "heir_a/heir_a_mod.py"
    mod.write_text(mod.read_text().replace("class P(Plugin)", "class P(Base)"))  # 能力写在父类里，光看这一个类看不全
    file.write_text('[plugins.fine_a]\npath = "fine_a"\n[plugins.heir_a]\npath = "heir_a"\n')
    with pytest.raises(KitError, match="heir_a 引用时出错"):
        Kit(host, site.read(file).plugins(tolerate=True), tolerate=True)
    file.write_text('[plugins.fine_a]\npath = "fine_a"\n[plugins.gone_a]\nversion = "1.0.0"\n')
    with pytest.raises(KitError, match="gone_a 和配置文件写的对不上：gone_a 需要 1.0.0，未安装"):
        Kit(host, site.read(file).plugins(tolerate=True), tolerate=True)


def test_clashes_are_for_the_site_to_settle(host):
    keys = {"permissions": (Permission("a:b", "x", "y"),)}
    for pair in ([make("one", **keys), make("two", **keys)], [make("two", **keys), make("one", **keys)]):
        with pytest.raises(KitError, match="都声明了权限"):
            Kit(host, pair, tolerate=True)


def test_half_set_up_ones_are_closed_and_their_tables_stay_listed(host):
    did, (meta, _) = [], table("t")
    bad = make("t", metadata=meta,
               setup=lambda self, kit: (did.append("开"), boom()), stop=lambda self: did.append("关"))
    kit = Kit(host, [bad, make("lacks", needs=("zzz",), stop=lambda self: did.append("没开过")), make("x")], tolerate=True)
    assert did == ["开", "关"] and "t_items" in kit.tables


@pytest.mark.parametrize("version, fits", [("0.2.0rc1", True), ("0.2.0.dev1", True), ("0.1", False), ("", None), ("x", None)])
def test_odd_versions(host, version, fits):
    plugins = [make("m", project="o/m", version=version), make("u", depends=("o/m >=0.2",))]
    if fits:
        assert Kit(host, plugins).plugins
    else:
        with pytest.raises(KitError, match="已安装的是" if fits is False else "插件 m 的 version 不对"):
            Kit(host, plugins)


def test_down_before_the_routes_are_joined_still_says_so(host):
    kit = Kit(host, [make("t", start=boom), make("x")], tolerate=True)
    kit.start()
    app = FastAPI()
    app.include_router(kit.router())
    assert TestClient(app, headers={"x-can": ""}).get("/t").status_code == 503
    kit.stop()


def test_plugin_naming_someone_else_does_not_hide_the_error(host):
    def setup(self, kit):
        raise KitError("怪它", "没装的")

    assert "怪它" in Kit(host, [make("a", setup=setup), make("x")], tolerate=True).broken["a"].why


def test_sealed_columns_are_listed_and_checked(host):
    meta, _ = table("s", Column("secret", Integer))
    kit = Kit(host, [make("s", metadata=meta, needs=("vault",), sealed=(("s_items", "secret", "s.secret"),)), make("x")], provide={"vault": object()})
    assert kit.sealed == [("s_items", "secret", "s.secret")]
    for wrong in (("s_items", "nope", "x"), ("nope", "secret", "x")):
        with pytest.raises(KitError, match="它没有这一列"):
            Kit(host, [make("s", metadata=meta, sealed=(wrong,))])
    with pytest.raises(KitError, match="needs 里却没有 vault"):
        Kit(host, [make("s", metadata=meta, sealed=(("s_items", "secret", "s.secret"),))])


def test_start_errors_are_not_quoted(tmp_path):
    """站长看得到原因，插件启动时抛的话可能带着连接地址，只写类型。"""
    def start():
        raise KitError("连不上 postgresql://u:密码@h/x")

    kit = Kit(testing.Site(tmp_path, {"people"}), [make("a", start=lambda self: start())], tolerate=True)
    kit.router()
    kit.start()
    assert kit.broken["a"].why == "插件 a 启动时出错：KitError"
    kit.stop()


def test_start_errors_meant_for_people_are_shown(tmp_path):
    """特意用 T() 写的原因照着显示，能换语言。升级时也一样。"""
    def bad(*_):
        raise KitError(i18n.words("请先填写密钥", {"en": "Enter the key first"}))

    meta = MetaData()
    Table("b_items", meta, Column("id", Integer, primary_key=True))
    kit = Kit(testing.Site(tmp_path, {"people"}), [make("a", start=bad), make("b", metadata=meta, migrations=(Migration("x", bad, new_site=True),))], tolerate=True)
    with pytest.raises(KitError, match="没有全成：b"):
        kit.prepare()
    kit.router()
    kit.start()
    assert {n: (b.why, i18n.local(b.why, "en")) for n, b in kit.broken.items()} == dict.fromkeys("ab", ("请先填写密钥", "Enter the key first"))
    kit.stop()
