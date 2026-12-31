"""框架：依赖顺序、检查、建表补列、迁移、位置、定时任务。设置 EAVEKIT_TEST_DB 可以换成 PostgreSQL 的空库来测。"""

import os
import threading

import pytest
from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.dependencies.utils import get_dependant
from fastapi.responses import PlainTextResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from eavekit import Host, Kit, KitError, Migration, Permission, Plugin, Setting, Task, fit, merge, public
from eavekit.sql import MARK, is_mysql, wipe

PG = os.environ.get("EAVEKIT_TEST_DB")
_probe = APIRouter()
_probe.include_router(APIRouter())
NESTED = bool(_probe.routes)  # 这一版 FastAPI 合并时不摊开，只记着原来那个


class Site(Host):
    def __init__(self):
        if PG:
            self.eng = fit(create_engine(PG))
            wipe(self.eng)
        else:
            self.eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})

    def engine(self):
        return self.eng

    def session(self):
        return Session(self.eng)

    def user(self, *perms):
        return Depends(lambda: "me")


def make(name_, **attrs) -> Plugin:
    return type(name_.title(), (Plugin,), {"name": name_, "protocol": "0.1", **attrs})()


def test_order_and_checks():
    a, b = make("a", project="x/a", depends=["x/b"]), make("b", project="x/b", version="0.1.0")
    assert [p.name for p in Kit(Site(), [a, b]).plugins] == ["b", "a"]
    perm = (Permission("x:view", "看"),)
    circle = [make("p", project="x/p", version="0.1.0", depends=["x/q"]), make("q", project="x/q", version="0.1.0", depends=["x/p"])]
    for bad in ([a], [b, make("b")], circle, [make("n", needs=["machine"])],
                [make("p", permissions=perm), make("q", permissions=perm)], [Plugin()]):
        with pytest.raises(KitError):
            Kit(Site(), bad)


def test_old_ways_are_refused():
    with pytest.raises(KitError, match='没写 protocol，加上 protocol = "0.1"'):
        Kit(Site(), [make("a", protocol="")])
    with pytest.raises(KitError, match="还写着 requires.*改成 depends"):
        Kit(Site(), [make("a", requires=("b",)), make("b")])


def test_install_and_remove():
    class Hello(Plugin):
        protocol = "0.1"
        name = "hello"
        slots = {"site.todo": lambda user: f"{user} 有 1 件事"}

        def routers(self):
            r = APIRouter()

            @r.get("/hello")
            def hello(user=self.kit.host.user()):
                return {"hi": user}

            return [r]

    def broken(user):
        raise RuntimeError

    app = FastAPI()
    kit = Kit(Site(), [Hello(), make("bad", slots={"site.todo": broken})])
    app.include_router(kit.router())
    assert TestClient(app).get("/hello").json() == {"hi": "me"}
    assert kit.slot("site.todo", "me") == [("hello", "me 有 1 件事")]  # 坏的那个不影响别的
    bare = FastAPI()
    bare.include_router(Kit(Site()).router())
    assert TestClient(bare).get("/hello").status_code == 404


def routes(add, site=None):
    class P(Plugin):
        protocol = "0.1"
        name = "p"

        def routers(self):
            r = APIRouter(prefix="/p")
            add(r, self.kit.host)
            return [r]

    kit = Kit(site or Site(), [P()])
    return kit, kit.router()


def test_unmarked_public_route_is_refused():
    def forgot(r, host):
        r.get("/a")(lambda: 1)

    def both(r, host):
        r.get("/a", dependencies=[public("公开"), host.user()])(lambda: 1)

    def mounted(r, host):
        r.mount("/files", FastAPI())

    for bad in (forgot, both, mounted):
        with pytest.raises(KitError):
            routes(bad)

    def good(r, host):
        r.get("/mine", dependencies=[host.user("x")])(lambda: 1)
        r.get("/open", dependencies=[public("给公开网站用")])(lambda: 1)

    kit, router = routes(good)
    assert kit.public_routes == [("GET", "/p/open", "给公开网站用")]
    app = FastAPI()
    app.include_router(router)
    assert TestClient(app).get("/p/open").json() == 1


def test_routes_added_after_merge_are_refused(tmp_path):
    """新的 FastAPI 合并以后还跟着原来的 APIRouter 变，后加的不登录就打得开，也没人核对过。"""
    (tmp_path / "index.html").write_text("漏了")

    class Late(Plugin):
        protocol = "0.1"
        name = "late"

        def __init__(self, add):
            self.add = add

        def routers(self):
            self.r, self.inner = APIRouter(prefix="/late"), APIRouter()
            self.r.get("/a", dependencies=[public("公开")])(lambda: 1)
            self.inner.get("/b", dependencies=[public("公开")])(lambda: 1)
            self.r.include_router(self.inner)
            return [self.r]

        def start(self):
            self.add(self)

    ways = [
        lambda p: p.r.get("/new")(lambda: "漏了"),
        lambda p: p.r.get("/new", dependencies=[public("标了也不行")])(lambda: "漏了"),
        lambda p: p.r.mount("/new", StaticFiles(directory=tmp_path, html=True)),
        lambda p: p.r.include_router(other()),
    ]
    if NESTED:  # 旧的 FastAPI 合并时就摊开了，往里面加本来就不算
        ways.append(lambda p: p.inner.get("/new")(lambda: "漏了"))
    if hasattr(APIRouter, "frontend"):
        ways += [lambda p: p.r.frontend("/new", directory=tmp_path), lambda p: p.inner.frontend("/new", directory=tmp_path)]

    def other():
        r = APIRouter()
        r.get("/new")(lambda: "漏了")
        return r

    for add in ways:
        for tolerate in (False, True):
            app, kit = FastAPI(), Kit(Site(), [Late(add), make("ok")], tolerate=tolerate)
            app.include_router(kit.router())
            if tolerate:
                kit.start()
                assert "合完接口以后又加了" in kit.broken["late"].why and "ok" not in kit.broken
            else:
                with pytest.raises(KitError, match="插件 late 在合完接口以后又加了"):
                    kit.start()
            web = TestClient(app)
            assert web.get("/late/new").status_code == web.get("/late/new/").status_code == 404
            assert web.get("/late/a").status_code == web.get("/late/b").status_code == (503 if tolerate else 200)
            kit.stop()

    app, kit, late = FastAPI(), None, Late(lambda p: None)  # 开起来以后才加的，没有再核对的时候，但是打不开
    kit = Kit(Site(), [late])
    app.include_router(kit.router())
    kit.start()
    web = TestClient(app)
    assert web.get("/late/a").status_code == 200
    for add in ways:
        add(late)
    assert web.get("/late/new").status_code == web.get("/late/new/").status_code == 404
    assert web.get("/late/a").status_code == web.get("/late/b").status_code == 200
    kit.stop()


@pytest.mark.skipif(not hasattr(APIRouter, "frontend"), reason="这一版 FastAPI 没有 frontend()")
def test_frontend_pages_are_refused(tmp_path):
    (tmp_path / "index.html").write_text("漏了")

    def direct(r, host):
        r.frontend("/ui", directory=tmp_path)

    def nested(r, host):
        inner = APIRouter()
        inner.frontend("/ui", directory=tmp_path)
        r.include_router(inner)

    for bad in (direct, nested):
        with pytest.raises(KitError, match=r"frontend\(\)"):
            routes(bad)


def test_nested_routers_are_checked_one_by_one():
    def put(*marks, inner_marks=()):
        def add(r, host):
            named = {"我": host.user(), "公开": public("公开")}
            mid, inner = APIRouter(prefix="/mid"), APIRouter(prefix="/in")
            inner.get("/x", dependencies=[named[m] for m in inner_marks])(lambda: 1)
            mid.include_router(inner, prefix="/more", dependencies=[named[m] for m in marks])
            r.include_router(mid)
        return add

    for bad in (put(), put("我", inner_marks=["公开"])):
        with pytest.raises(KitError, match="/p/mid/more/in/x"):
            routes(bad)
    kit, _ = routes(put("我"))  # 外面一层写了也算
    assert kit.public_routes == []
    for good in (put("公开"), put(inner_marks=["公开"])):
        kit, router = routes(good)
        assert kit.public_routes == [("GET", "/p/mid/more/in/x", "公开")]
        app = FastAPI()
        app.include_router(router, prefix="/api")
        assert TestClient(app).get("/api/p/mid/more/in/x").json() == 1


def test_marks_lost_in_merge_do_not_count():
    """认人只加在 dependant 上，FastAPI 合并时会丢，不能看着有就放行。"""
    def patched(route, host):
        route.dependant.dependencies.append(get_dependant(path=route.path, call=host.user().dependency))

    def after(r, host):
        r.get("/a")(lambda: 1)
        patched(r.routes[-1], host)

    def by_class(r, host):
        class Mine(APIRoute):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                patched(self, host)

        r.route_class = Mine
        r.get("/a")(lambda: 1)

    def nested(r, host):
        inner = APIRouter()
        after(inner, host)
        r.include_router(inner)

    class Same(Site):  # 每次给同一个，才认得出加上去的是它
        one = Depends(lambda: "me")

        def user(self, *perms):
            return self.one

    for bad in (after, nested) if not NESTED else (after, by_class, nested):
        with pytest.raises(KitError, match="没有认人"):
            routes(bad, Same())


def test_copy_does_not_lead_back_to_the_original():
    class Loop(APIRouter):
        async def handle(self, scope, receive, send):
            await self(scope, receive, send)

    r = Loop()
    out = merge.frozen(r)
    assert [k for k, v in vars(out).items() if getattr(v, "__self__", None) is r] == []


def test_router_defaults_survive_merge():
    """留一份的时候，写在 APIRouter 上的默认做法不能丢。"""
    class P(Plugin):
        protocol = "0.1"
        name = "p"

        def routers(self):
            r = APIRouter(prefix="/p", default_response_class=PlainTextResponse, responses={418: {"description": "茶壶"}}, dependencies=[public("公开")])
            r.get("/a")(lambda: "好")
            r.get("/files/{path:path}")(lambda path: path)
            return [r]

    app = FastAPI()
    app.include_router(Kit(Site(), [P()]).router())
    web = TestClient(app)
    assert web.get("/p/a").text == "好" and web.get("/p/files/a/b").text == "a/b"
    assert web.post("/p/a").status_code == 405
    assert "418" in web.get("/openapi.json").json()["paths"]["/p/a"]["get"]["responses"]


def test_commit_then_error_is_kept():
    site, m = Site(), MetaData()
    t = Table("hits", m, Column("id", Integer, primary_key=True))

    def get():
        with Session(site.eng) as db:
            yield db

    site.db = lambda: Depends(get)

    class Limit(Plugin):
        protocol = "0.1"
        name, metadata = "limit", m

        def routers(self):
            r = APIRouter()

            @r.post("/hit", dependencies=[public("测试")])
            def hit(db=self.kit.host.db()):
                db.execute(t.insert())
                db.commit()
                db.execute(t.insert())  # 没提交的要丢掉
                raise HTTPException(429)

            return [r]

    kit = Kit(site, [Limit()])
    kit.prepare()
    app = FastAPI()
    app.include_router(kit.router())
    assert TestClient(app).post("/hit").status_code == 429
    with site.session() as db:
        assert db.scalar(text("SELECT count(*) FROM hits")) == 1


def test_emit_runs_in_order_and_propagates():
    got = []
    kit = Kit(Site(), [make("a", on={"file.purged": lambda *x: got.append(("a", *x))}, polls=("/a/poll",)),
                       make("b", on={"file.purged": lambda *x: got.append(("b", *x))})])
    kit.emit("file.purged", 7)
    kit.emit("site.没人管的事")
    assert got == [("a", 7), ("b", 7)] and kit.polls == ["/a/poll"]

    def boom():
        raise ValueError

    with pytest.raises(ValueError):
        Kit(Site(), [make("c", on={"site.x": boom})]).emit("site.x")


def test_services():
    class Giver(Plugin):
        protocol = "0.1"
        name, provides = "giver", ("cards",)

        def setup(self, kit):
            super().setup(kit)
            kit.provide("cards", 42)

    kit = Kit(Site(), [Giver()])
    assert kit.service("cards") == 42 and kit.service("none") is None


def test_tables_and_migrations():
    site, ran = Site(), []
    old = MetaData()
    Table("notes", old, Column("id", Integer, primary_key=True))
    Kit(site, [make("notes", metadata=old)]).prepare()
    new = MetaData()
    Table("notes", new, Column("id", Integer, primary_key=True), Column("title", String(20), nullable=False, server_default=""))
    steps = (Migration("one", lambda db: ran.append(1)), Migration("two", lambda db: ran.append(2), when="start"),
             Migration("three", lambda db: ran.append(3)))
    kit = Kit(site, [make("notes", metadata=new, migrations=steps)])
    kit.prepare(start=False)
    assert kit.pending() == ["没做步骤 notes:two", "没做步骤 notes:three"]
    assert ran == [1] and "title" in {c["name"] for c in inspect(site.eng).get_columns("notes")}
    kit.prepare()
    kit.prepare()
    assert ran == [1, 2, 3]
    kit.check()


def test_check_does_not_touch_the_database():
    site, m = Site(), MetaData()
    Table("t", m, Column("id", Integer, primary_key=True))
    kit = Kit(site, [make("t", metadata=m, migrations=(Migration("x", lambda db: None),))])
    with pytest.raises(KitError, match="缺表 t"):
        kit.check()
    assert inspect(site.eng).get_table_names() in ([], [MARK])


@pytest.mark.skipif(not PG, reason="SQLite 不分账号")
def test_upgrade_with_another_account():
    """平时的账号不能建表，升级账号在命令行里做完，平时的账号照样能读写。"""
    site, m = Site(), MetaData()
    Table("t", m, Column("id", Integer, primary_key=True), Column("n", Integer))
    if mysql := is_mysql(site.eng):
        first = ("DROP USER IF EXISTS daily", "CREATE USER daily IDENTIFIED BY 'daily'",
                 f"GRANT SELECT, INSERT, UPDATE, DELETE ON {site.eng.url.database}.* TO daily")
        last = ("DROP USER daily",)
    else:
        first = ("DROP ROLE IF EXISTS daily", "CREATE ROLE daily LOGIN PASSWORD 'daily'", "GRANT USAGE ON SCHEMA public TO daily",
                 "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO daily",
                 "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO daily")
        last = ("DROP OWNED BY daily", "DROP ROLE daily")
    with site.eng.begin() as c:
        for q in first:
            c.execute(text(q))
    owner, site.eng = site.eng, fit(create_engine(make_url(PG).set(username="daily", password="daily")))
    kit = Kit(site, [make("t", metadata=m, migrations=(Migration("x", lambda db: db.execute(text("CREATE INDEX i ON t (n)")), new_site=True),))])
    try:
        with pytest.raises(OperationalError if mysql else ProgrammingError):
            kit.prepare()
        kit.prepare(engine=owner)
        kit.check()
        with site.session() as db:
            db.execute(text("INSERT INTO t (n) VALUES (1)"))
            db.commit()
    finally:
        site.eng.dispose()
        with owner.begin() as c:
            for q in last:
                c.execute(text(q))


def db_with(*sql):
    site = Site()
    with site.eng.begin() as c:
        for q in sql:
            c.execute(text(q))
    return site


def steps(ran):
    m = MetaData()
    Table("t", m, Column("id", Integer, primary_key=True))
    return make("t", metadata=m, migrations=(
        Migration("drop_old", lambda db: (ran.append("drop_old"), db.execute(text("ALTER TABLE t DROP COLUMN old")))),
        Migration("fill", lambda db: ran.append("fill"), new_site=True)))


def test_new_site_skips_history():
    """新装的表已经是最新结构，历史步骤记成做过；老表在就全做。"""
    ran: list[str] = []
    kit = Kit(Site(), [steps(ran)])
    kit.prepare(start=False)
    kit.prepare()
    kit.check()
    assert ran == ["fill"]
    ran.clear()
    kit = Kit(db_with("CREATE TABLE t (id INTEGER PRIMARY KEY, old INTEGER)"), [steps(ran)])
    kit.prepare()
    kit.check()
    assert ran == ["drop_old", "fill"]


def test_machine_must_be_checked():
    site = Site()
    site.capabilities = frozenset({"machine"})

    def check(name):
        if name != "gpu":
            raise HTTPException(401)

    site.machine = lambda: Depends(lambda: check)

    def add(r, host):
        r.get("/good")(lambda name, check=host.machine(): check(name))
        r.get("/forgot")(lambda name, check=host.machine(): name)

    kit, router = routes(add, site)
    app = FastAPI()
    app.include_router(router)
    c = TestClient(app)
    assert c.get("/p/good?name=gpu").status_code == 200 and c.get("/p/good?name=x").status_code == 401
    with pytest.raises(KitError, match="没有调用 check"):
        c.get("/p/forgot?name=x")


def test_protocol_and_names():
    ok = make("a", protocol="0.1", slots={"monitor.queue": print, "site.home": print}, on={"file.text": print}, polls=("/a/poll",))
    assert Kit(Site(), [ok, make("other", polls=("/other/poll",))]).polls == ["/a/poll", "/other/poll"]
    for bad in ({"protocol": "1.0"}, {"protocol": "0.0"}, {"protocol": "0.2"}, {"protocol": "一"}, {"protocol": "0.1", "slots": {"monitor.queues": print}},
                {"protocol": "0.1", "on": {"file.purge": print}}, {"protocol": "0.1", "settings": (Setting("k", "没有默认值"),)},
                {"tasks": (Task("清理", print), Task("清理", print))}):
        with pytest.raises(KitError):
            Kit(Site(), [make("p", **bad)])
    with pytest.raises(KitError, match="定时任务 清理"):
        Kit(Site(), [make("p", tasks=(Task("清理", print),)), make("q", tasks=(Task("清理", print),))])


def test_wrong_names_are_refused_by_the_caller_too():
    kit = Kit(Site())
    for call in (lambda: kit.emit("file.purge"), lambda: kit.slot("monitor.queues")):
        with pytest.raises(KitError, match="无法识别"):
            call()


def test_settings_follow_the_declaration(caplog):
    site, stored = Site(), {}
    site.setting = lambda key, default=None: stored.get(key, default)
    host = Kit(site, [make("p", settings=(Setting("on", "开关", True), Setting("n", "几个", 4), Setting("x", "多少", 1.0), Setting("s", "文字", "")))]).host
    assert (host.setting("on"), host.setting("n"), host.setting("s")) == (True, 4, "")
    stored.update(on="false", n="7", s="false")
    assert (host.setting("on"), host.setting("n"), host.setting("s")) == (False, 7, "false")
    caplog.clear()
    stored.update(on="No", n="7.0", x="2.5")
    assert (host.setting("on"), host.setting("x")) == (False, 2.5) and repr(host.setting("n")) == "7"
    stored.update(on="", n="", x="")
    assert (host.setting("on"), host.setting("n"), host.setting("x")) == (False, 4, 1.0) and not caplog.records  # 清空的数字当没填
    stored.update(on="也许", n="2.5", x="nan")
    for _ in range(3):
        assert (host.setting("on"), host.setting("n"), host.setting("x")) == (False, 4, 1.0)  # 看不懂的开关当关，别的用默认值
    assert len(caplog.records) == 3  # 每个只记一次
    stored.update(n=2.5)
    assert host.setting("n") == 2.5  # 站点给的数字不动
    with pytest.raises(KitError):
        host.setting("没声明")
    assert host.setting("没声明", 1) == 1


def test_only_declared_tables_are_touched():
    """没声明的表完全不碰；声明了的老表接着用，只补缺的列，类型不同也不改。"""
    site, m = Site(), MetaData()
    with site.eng.begin() as c:
        c.execute(text("CREATE TABLE mine (id INTEGER)"))
        c.execute(text("CREATE TABLE old (id INTEGER, n INTEGER, extra INTEGER)"))
        c.execute(text("INSERT INTO old VALUES (1, 2, 3)"))
    Table("old", m, Column("id", Integer, primary_key=True), Column("n", String(10)), Column("added", Integer, index=True))
    kit = Kit(site, [make("a", metadata=m), make("b")])
    kit.prepare()
    insp = inspect(site.eng)
    assert [c["name"] for c in insp.get_columns("mine")] == ["id"]
    cols = {c["name"]: c["type"] for c in insp.get_columns("old")}
    assert set(cols) == {"id", "n", "extra", "added"} and isinstance(cols["n"], Integer) and insp.get_indexes("old") == []
    assert [t for t in kit.tables if t != "plugin_locks"] == ["plugin_migrations", "old"]


def test_failed_migration_rolls_back():
    site, m = Site(), MetaData()
    Table("t", m, Column("id", Integer, primary_key=True))

    def bad(db):
        db.execute(text("ALTER TABLE t ADD COLUMN extra INTEGER"))
        db.execute(text("INSERT INTO t (id) VALUES (1)"))
        raise RuntimeError

    with pytest.raises(RuntimeError):
        Kit(site, [make("t", metadata=m, migrations=(Migration("x", bad, new_site=True),))]).prepare()
    with site.session() as db:
        assert db.scalar(text("SELECT count(*) FROM t")) == 0
        assert db.scalar(text("SELECT count(*) FROM plugin_migrations")) == 0
    if site.eng.dialect.name == "postgresql":  # 连改表结构也一起撤回，别的不会
        assert "extra" not in {c["name"] for c in inspect(site.eng).get_columns("t")}


def test_tasks():
    ran, m, site = [], MetaData(), Site()
    Table("t", m, Column("id", Integer, primary_key=True))

    def boom(db):
        db.execute(text("INSERT INTO t (id) VALUES (1)"))
        raise RuntimeError

    def forgot(db):
        db.execute(text("INSERT INTO t (id) VALUES (2)"))

    def good(db):
        ran.append(threading.get_ident())
        db.execute(text("INSERT INTO t (id) VALUES (3)"))
        db.commit()

    kit = Kit(site, [make("t", metadata=m, tasks=(Task("坏的", boom), Task("忘了提交", forgot), Task("好的", good, minutes=5)))])
    kit.prepare()
    with site.session() as db:
        kit.run_tasks(db)
        assert not db.in_transaction()
        kit.run_tasks(db)
        assert list(db.scalars(text("SELECT id FROM t"))) == [3]
    assert ran == [threading.get_ident()]  # 就在调用的线程里，5 分钟内只跑一次
