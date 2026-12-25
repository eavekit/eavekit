"""声明里新加的几样：设置的范围、对象种类、通用收法、命令行动作、接口重名；和数据库里写了一半的东西。"""

import argparse
import threading
from dataclasses import dataclass

import pytest
from fastapi import APIRouter
from sqlalchemy import Column, ForeignKey, Integer, MetaData, String, Table, create_engine, event, func, insert, orm, select, text

from eavekit import Command, Kind, Kit, KitError, Migration, Plugin, Refuse, Setting, Shown, check, icon, on_sqlite, public, testing
from eavekit.host import unsaved


def make(name_, **attrs) -> Plugin:
    return type(name_.title(), (Plugin,), {"name": name_, "protocol": "0.1", **attrs})()


@pytest.fixture
def site(tmp_path):
    it = testing.Site(tmp_path)
    yield it
    it.engine().dispose()


def rows():
    m = MetaData()
    return m, Table("a_rows", m, Column("id", Integer, primary_key=True), Column("x", String(9)))


# ---------------- 设置 ----------------

OPEN = Setting("open", "评论", "审核", choices=("关", "审核", "直接"), careful=("直接",))
DAYS = Setting("days", "保留", 30, unit="天", least=1, most=365)
WHO = Setting("who", "名单", "甲,乙", many=True)
FAST = Setting("fast", "加速", True)


def test_clean_setting(site):
    kit = Kit(site, [make("a", settings=(OPEN, DAYS, WHO, FAST))])
    assert kit.clean_setting("open", "直接") == ("直接", True) and kit.clean_setting("open", "关") == ("关", False)
    assert kit.clean_setting("days", " 7 ") == (7, False) and kit.clean_setting("days", "") == (30, False)
    assert kit.clean_setting("who", " 丙， 丁,,") == ("丙,丁", False) == kit.clean_setting("who", ["丙", "丁"])
    assert kit.clean_setting("fast", "关闭") == (False, False) == kit.clean_setting("fast", False)
    for key, bad, why in (("open", "随便", "只能选"), ("days", 0, "最小是 1天"), ("days", 366, "最大是 365天"), ("days", "七", "要填整数"), ("days", True, "要填整数"),
                          ("fast", "也许", "要填开关"), ("days", [1], "要填整数"), ("open", None, "要填文字"), ("没有", 1, "没有设置")):
        with pytest.raises(Refuse, match=why):
            kit.clean_setting(key, bad)


def test_reading_a_stored_value_that_breaks_the_rules(site, caplog):
    host = Kit(site, [make("a", settings=(OPEN, DAYS, WHO, FAST))]).host
    assert host.setting("who") == ["甲", "乙"]
    site.stored.update(open="随便", days="999", who="丙", fast="关闭")
    assert [host.setting(k) for k in ("open", "days", "who", "fast")] == ["审核", 30, ["丙"], False]
    site.stored.update(open=None, days=None, who=None, fast="写错了")
    assert [host.setting(k) for k in ("open", "days", "who", "fast")] == ["审核", 30, ["甲", "乙"], False]
    site.stored.update(open=5, days=True, fast=1)
    assert [host.setting(k) for k in ("open", "days", "fast")] == ["审核", 30, True]
    site.stored.update(days="9007199254740993")
    assert Kit(site, [make("a", settings=(Setting("days", "很大", 1),))]).host.setting("days") == 9007199254740993


def test_secret_settings(site, caplog):
    key = Setting("key", "钥匙", "", secret=True, choices=("", "对的"))
    with pytest.raises(KitError, match="vault"):
        Kit(site, [make("a", settings=(key,))])
    kit = Kit(site, [make("a", settings=(key,))], provide={"vault": object()})
    assert kit.clean_setting("key", "对的") == ("对的", True)
    site.stored["key"] = "不能见人的"
    assert kit.host.setting("key") == "" and "不能见人的" not in caplog.text
    with pytest.raises(Refuse) as e:
        kit.clean_setting("key", "不能见人的")
    assert "不能见人的" not in e.value.why


def test_wrong_declarations(site):
    for bad in (Setting("k", "k", "x", least=1), Setting("k", "k", 0, least=1), Setting("k", "k", 1, many=True), Setting("k", "k", "没有的", choices=("a",)),
                Setting("k", "k", "a", choices="abc"), Setting("k", "k", "写在代码里", secret=True)):
        with pytest.raises(KitError):
            Kit(site, [make("a", settings=(bad,))], provide={"vault": object()})


# ---------------- 指着别人的对象 ----------------


def test_look(site):
    class Tasks(Plugin):
        name, protocol = "tasks", "0.1"
        kinds = (Kind("task", "任务", "see"), Kind("bad", "坏的", lambda db, user, ids: db.execute(text("SELECT * FROM nope"))))

        def see(self, db, user, ids):
            return {i: Shown(f"任务 {i}", f"/tasks/{i}") for i in ids if i != 3} | {99: Shown("没问的")}

    kit = Kit(site, [Tasks()])
    with site.session() as db:
        assert kit.look(db, None, "task", [2, 3, 2]) == {2: Shown("任务 2", "/tasks/2")}
        assert kit.look(db, None, "task", []) == {}
        assert kit.look(db, None, "bad", [1])[1].gone and db.scalar(text("SELECT 1")) == 1
        assert kit.look(db, None, "没装", [1]) == {1: Shown("已停用的内容", gone=True)}
    with pytest.raises(KitError, match="对象种类 task"):
        Kit(site, [make("a", kinds=(Kind("task", "", print),)), make("b", kinds=(Kind("task", "", print),))])


def test_collect(site):
    @dataclass
    class Notice:
        key: str
        run: str = "go"

    a = make("a", notices=(Notice("a.x"),), go=lambda self: "去了")
    kit = Kit(site, [a, make("b"), make("c", notices=[Notice("c.x")])])
    assert [(p.name, x.key) for p, x in kit.collect("notices")] == [("a", "a.x"), ("c", "c.x")]
    assert kit.method(a, "go")() == "去了" and kit.collect("没人写") == []
    with pytest.raises(KitError, match="都有 k"):
        Kit(site, [make("a", notices=[Notice("k")]), make("b", notices=[Notice("k")])]).collect("notices")


def test_commands(site):
    class Old(Plugin):
        name, title, protocol = "old", "旧评论", "0.1"
        commands = (Command("import", "导入", "load", options=lambda p: p.add_argument("file")), Command("count", "数一数", lambda args: 3))

        def load(self, args):
            return 0 if (self.name, args.file) == ("old", "x.json") else 1

    parser = argparse.ArgumentParser()
    Kit(site, [Old(), make("none")]).add_commands(parser.add_subparsers())
    assert (a := parser.parse_args(["old", "import", "x.json"])).run(a) == 0 and (a := parser.parse_args(["old", "count"])).run(a) == 3
    with pytest.raises(SystemExit):
        parser.parse_args(["old"])
    with pytest.raises(KitError, match="没有这个方法"):
        Kit(site, [make("p", commands=(Command("x", "", "nope"),))])


# ---------------- 接口 ----------------


def api(*paths):
    def routers(self):
        r = APIRouter()
        for path in paths:
            r.get(path, dependencies=[public("测试")])(lambda: 1)
        return [r]

    return routers


def test_two_plugins_with_the_same_route(site):
    for one, two in (("/x", "/x"), ("/x/{id}", "/x/{name}")):
        with pytest.raises(KitError, match="都有接口 GET"):
            Kit(site, [make("a", routers=api(one)), make("b", routers=api(two))]).router()
    kit = Kit(site, [make("a", routers=api("/x")), make("b", routers=api("/y"))])
    kit.router()
    kit.router()  # 合两次不算重


def test_polls_that_do_not_exist(site, caplog):
    kit = Kit(site, [make("a", routers=api("/x/{id}"), polls=("/typo",), large_bodies=(("POST", "/x/{id}"),))])
    kit.router()
    assert "/typo" in caplog.text and "/x/{id}，" not in caplog.text
    assert any("/typo 不是它的接口" in x for x in check.problems(kit))


# ---------------- 数据库 ----------------


def test_slot_errors_do_not_spoil_the_transaction(site):
    m, t = rows()

    def bad(db, user):
        db.execute(insert(t).values(x="坏的写的"))
        db.execute(text("SELECT * FROM nope"))

    kit = Kit(site, [make("a", metadata=m, slots={"menu.badge": bad}), make("b", slots={"menu.badge": lambda db, user: db.scalar(select(func.count()).select_from(t))})])
    kit.prepare()
    with site.session() as db:
        assert kit.slot("menu.badge", db, None) == [("b", 0)] and db.scalar(text("SELECT 1")) == 1


def test_savepoints_follow_the_outer_transaction(site):
    m, t = rows()
    kit = Kit(site, [make("a", metadata=m, slots={"monitor.checks": lambda db: db.execute(insert(t).values(x="1")) and {}})])
    kit.prepare()
    with site.session() as db:
        kit.ask(db, "monitor.checks")
        db.rollback()
        assert db.scalar(select(func.count()).select_from(t)) == 0


def test_sqlite_without_the_fix_is_told(tmp_path, caplog):
    plain = create_engine(f"sqlite:///{tmp_path}/a.db")
    fixed = on_sqlite(create_engine(f"sqlite:///{tmp_path}/b.db"))
    for eng, told in ((fixed, False), (plain, True)):
        kit = Kit(testing.Site(tmp_path))
        kit.prepare(engine=eng)
        assert ("on_sqlite" in caplog.text) is told
        eng.dispose()


def test_release_never_commits_half_done_work(site, caplog):
    m, t = rows()
    kit = Kit(site, [make("a", metadata=m)])
    kit.prepare()
    free = super(testing.Site, site).release  # 框架默认的那个
    with site.session() as db:
        db.scalar(text(" select 1"))
        free(db)
        assert not db.in_transaction()
        for write in (lambda: db.execute(insert(t).values(x="1")), lambda: db.execute(text("INSERT INTO a_rows (x) VALUES ('2')"))):
            write()
            free(db)
            assert db.in_transaction() and "没有还回去" in caplog.text
            with pytest.raises(KitError):
                site.release(db)
            db.rollback()
        assert db.scalar(select(func.count()).select_from(t)) == 0
        free(db)
        assert not db.in_transaction()  # 撤回以后又能还了


def test_what_counts_as_writing(site):
    m, t = rows()

    class Row(orm.registry().generate_base()):
        __table__ = t

    Kit(site, [make("a", metadata=m)]).prepare()
    reads = [func.now(), select(t), text("-- 说明\n SELECT 1"), text("/* x */ (SELECT 1)"), text("WITH a AS (SELECT 1) SELECT * FROM a"),
             text("SELECT id FROM a_rows").columns(t.c.id), select(Row).from_statement(text("SELECT id, x FROM a_rows"))]
    writes = [insert(t).values(x="1"), t.delete(), text("DELETE FROM a_rows"), text("CREATE TABLE more (id INTEGER)")]
    if site.engine().dialect.name == "postgresql":
        reads.append(text("SET LOCAL lock_timeout = 0"))
        writes.append(text("WITH a AS (DELETE FROM a_rows RETURNING id) SELECT * FROM a"))
    else:
        reads[3] = text("/* x */ SELECT 1")
    for q, wrote in [*((q, False) for q in reads), *((q, True) for q in writes)]:
        with site.session() as db:
            db.execute(q)
            assert unsaved(db) is wrote, str(q)


def test_plan_says_what_prepare_does(site):
    m, _ = rows()
    old = make("a", metadata=m, migrations=(Migration("old", lambda db: None), Migration("fill", lambda db: None, new_site=True)))
    kit = Kit(site, [old])
    assert kit.plan() == ["建表 plugin_migrations", "建表 a_rows", "做步骤 a:fill"]  # 新装的不做历史步骤
    kit.prepare()
    assert kit.plan() == [] == kit.pending()
    m2 = MetaData()
    Table("a_rows", m2, Column("id", Integer, primary_key=True), Column("x", String(9)), Column("y", Integer))
    kit = Kit(site, [make("a", metadata=m2, migrations=(*old.migrations, Migration("drop", lambda db: None, when="start"), Migration("then", lambda db: None)))])
    assert kit.plan(start=False) == ["加列 a_rows.y", "留到启动时 a:drop", "留到启动时 a:then"]
    assert kit.plan() == ["加列 a_rows.y", "做步骤 a:drop", "做步骤 a:then"]
    kit.prepare()
    assert kit.plan() == []


def test_added_columns_warn_about_what_is_left_out(site, caplog):
    m, _ = rows()
    Kit(site, [make("a", metadata=m)]).prepare()
    m2 = MetaData()
    Table("a_rows", m2, Column("id", Integer, primary_key=True), Column("x", String(9)), Column("up", Integer, ForeignKey("a_rows.id")), Column("plain", Integer))
    Kit(site, [make("a", metadata=m2)]).prepare()
    assert "a_rows.up" in caplog.text and "a_rows.plain" not in caplog.text


def test_checking_does_not_ask_table_by_table(site):
    """启动核对要查几次库，不能跟着表的数量涨。"""
    if site.engine().dialect.name != "postgresql":
        pytest.skip("SQLite 只能一张张看，都在本机，不要紧")
    asked = []
    event.listen(site.engine(), "before_cursor_execute", lambda *a: asked.append(1))

    def count(n):
        m = MetaData()
        for i in range(n):
            Table(f"a_{i}", m, Column("id", Integer, primary_key=True))
        kit = Kit(site, [make("a", metadata=m)])
        kit.prepare()
        asked.clear()
        kit.check()
        kit.prepare()
        return len(asked)

    assert count(3) == count(40) < 12


@pytest.mark.parametrize("how", [{}, {"isolation_level": "AUTOCOMMIT"},
                                 {"connect_args": {"options": "-c idle_in_transaction_session_timeout=50 -c lock_timeout=50"}}], ids=["plain", "autocommit", "timeouts"])
def test_upgrading_twice_at_once(site, how):
    if site.engine().dialect.name != "postgresql":
        pytest.skip("只有 PostgreSQL 有这种锁")
    m, t = rows()

    def fill(db):
        db.execute(insert(t).values(x="1"))
        db.execute(text("SELECT pg_sleep(0.2)"))  # 一直在做事，断的只会是干等着的那条锁

    kit, wrong = Kit(site, [make("a", metadata=m, migrations=(Migration("fill", fill, new_site=True),))]), []

    def go():
        engine = create_engine(site.engine().url, **how)
        try:
            kit.prepare(engine=engine)
        except Exception as e:  # noqa: BLE001
            wrong.append(e)
        finally:
            engine.dispose()

    both = [threading.Thread(target=go) for _ in range(3)]
    [x.start() for x in both]
    [x.join() for x in both]
    with site.session() as db:
        assert wrong == [] and db.scalar(select(func.count()).select_from(t)) == 1


def test_deep_icons_are_refused():
    head = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor">'
    assert icon.look(head + "<g>" * 500 + "</g>" * 500 + "</svg>") == ("", ["套得太深"])
    assert icon.clean(head + "<g>" * 10 + "</g>" * 10 + "</svg>")


# ---------------- 假站点 ----------------


def test_the_shared_test_site(tmp_path):
    class Notes(Plugin):
        name, protocol, needs = "notes", "0.1", ("storage", "step_up")

        def routers(self):
            host, r = self.kit.host, APIRouter()

            @r.get("/me")
            def me(user=host.user("notes:edit"), db=host.db()):
                host.step_up(db, None, user, "看")
                host.audit(db, user, "看了")
                return {"id": user.id, "can": host.can(user, "notes:edit"), "dir": host.data_dir("notes").is_dir()}

            return [r]

    with testing.lab(tmp_path, Notes(), capabilities=("storage", "step_up")) as lab:
        assert [lab.client(c).get("/me").status_code for c in (None, "", "other", "notes:edit")] == [401, 403, 403, 200]
        assert lab.client("notes:edit", id=7).get("/me").json() == {"id": 7, "can": True, "dir": True} and lab.site.audits[-1][:2] == (7, "看了")
        lab.site.verified = False
        assert lab.client("notes:edit").get("/me").status_code == 428
