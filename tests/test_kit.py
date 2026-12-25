"""框架：依赖顺序、检查、建表补列、迁移、位置、定时任务。设置 EAVEKIT_TEST_DB 可以换成 PostgreSQL 的空库来测。"""

import os
import threading

import pytest
from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from eavekit import Host, Kit, KitError, Migration, Permission, Plugin, Setting, Task, public

PG = os.environ.get("EAVEKIT_TEST_DB")


class Site(Host):
    def __init__(self):
        if PG:
            self.eng = create_engine(PG)
            with self.eng.begin() as c:
                c.execute(text("DROP SCHEMA public CASCADE"))
                c.execute(text("CREATE SCHEMA public"))
        else:
            self.eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})

    def engine(self):
        return self.eng

    def session(self):
        return Session(self.eng)

    def user(self, *perms):
        return Depends(lambda: "me")


def make(name_, **attrs) -> Plugin:
    return type(name_.title(), (Plugin,), {"name": name_, **attrs})()


def test_order_and_checks():
    a, b = make("a", requires=["b"]), make("b")
    assert [p.name for p in Kit(Site(), [a, b]).plugins] == ["b", "a"]
    perm = (Permission("x:view", "看"),)
    for bad in ([a], [b, make("b")], [make("p", requires=["q"]), make("q", requires=["p"])], [make("n", needs=["machine"])],
                [make("p", permissions=perm), make("q", permissions=perm)], [Plugin()]):
        with pytest.raises(KitError):
            Kit(Site(), bad)


def test_install_and_remove():
    class Hello(Plugin):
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


def test_commit_then_error_is_kept():
    site, m = Site(), MetaData()
    t = Table("hits", m, Column("id", Integer, primary_key=True))

    def get():
        with Session(site.eng) as db:
            yield db

    site.db = lambda: Depends(get)

    class Limit(Plugin):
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
        name = "giver"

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
    assert inspect(site.eng).get_table_names() == []


@pytest.mark.skipif(not PG, reason="要 PostgreSQL")
def test_upgrade_with_another_account():
    """平时的账号不能建表，升级账号在命令行里做完，平时的账号照样能读写。"""
    site, m = Site(), MetaData()
    Table("t", m, Column("id", Integer, primary_key=True), Column("n", Integer))
    with site.eng.begin() as c:
        c.execute(text("DROP ROLE IF EXISTS daily"))
        c.execute(text("CREATE ROLE daily LOGIN PASSWORD 'daily'"))
        c.execute(text("GRANT USAGE ON SCHEMA public TO daily"))
        c.execute(text("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO daily"))
        c.execute(text("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO daily"))
    owner, site.eng = site.eng, create_engine(make_url(PG).set(username="daily", password="daily"))
    kit = Kit(site, [make("t", metadata=m, migrations=(Migration("x", lambda db: db.execute(text("CREATE INDEX i ON t (n)")), new_site=True),))])
    try:
        with pytest.raises(ProgrammingError):
            kit.prepare()
        kit.prepare(engine=owner)
        kit.check()
        with site.session() as db:
            db.execute(text("INSERT INTO t (n) VALUES (1)"))
            db.commit()
    finally:
        site.eng.dispose()
        with owner.begin() as c:
            c.execute(text("DROP OWNED BY daily"))
            c.execute(text("DROP ROLE daily"))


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
    assert Kit(Site(), [ok, make("old", slots={"随便": print}, polls=("/old/poll",))]).polls == ["/a/poll", "/old/poll"]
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
        with pytest.raises(KitError, match="不认识"):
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
    assert kit.tables == ["plugin_migrations", "old"]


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
    if PG:  # PostgreSQL 连改表结构也一起撤回，SQLite 默认不会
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
