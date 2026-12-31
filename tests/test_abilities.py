"""插件之间：能力、提交后的事件、业务上做不成。设置 EAVEKIT_TEST_DB 可以换成 PostgreSQL 的空库来测。"""

import contextvars
import os
import threading

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, MetaData, Table, create_engine, func, insert, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import QueuePool

from eavekit import Host, Kit, KitError, Person, Plugin, Refuse, Task, fit, testing

PG = os.environ.get("EAVEKIT_TEST_DB")
meta = MetaData()
rows = Table("ear_rows", meta, Column("id", Integer, primary_key=True))


class Site(Host):
    def __init__(self, tmp_path):
        # 只有一个连接：提交后的事要是没等连接还掉就开始，会卡住
        self.eng = fit(create_engine(PG or f"sqlite:///{tmp_path}/t.db", poolclass=QueuePool, pool_size=1, max_overflow=0, pool_timeout=3))
        with self.eng.begin() as c:
            c.execute(text("DROP TABLE IF EXISTS ear_rows"))
            meta.create_all(c)

    def engine(self):
        return self.eng

    def session(self):
        return Session(self.eng)

    def db(self):
        def get():
            with self.session() as db:
                yield db

        return Depends(get)

    def user(self, *perms):
        return Depends(lambda: None)


@pytest.fixture
def site(tmp_path):
    it = Site(tmp_path)
    yield it
    it.eng.dispose()


def make(name_, **attrs) -> Plugin:
    return type(name_.title(), (Plugin,), {"name": name_, "protocol": "0.1", **attrs})()


def giver(name, what, thing=1, **attrs):
    def setup(self, kit):
        Plugin.setup(self, kit)
        kit.provide(what, thing)

    return make(name, provides=(what,), setup=setup, **attrs)


# ---------------------------------------------------------------- 能力


def test_needs_can_come_from_a_plugin(site):
    user = make("user", needs=("files",))
    kit = Kit(site, [user, giver("drive", "files", 42)])
    assert [p.name for p in kit.plugins] == ["drive", "user"] and kit.service("files") == 42 and kit.has("files")
    with pytest.raises(KitError, match="也没有插件提供"):
        Kit(site, [make("user", needs=("files",))])


def test_uses_is_optional_and_may_go_round(site):
    kit = Kit(site, [giver("a", "x", uses=("y",)), giver("b", "y", uses=("x",))])
    assert kit.service("x") and kit.service("y")
    alone = Kit(site, [giver("a", "x", uses=("y",))])
    assert alone.service("y") is None and not alone.has("y")
    with pytest.raises(KitError, match="绕成了圈"):
        Kit(site, [giver("a", "x", needs=("y",)), giver("b", "y", needs=("x",))])


def test_only_one_giver_and_keeps_its_word(site):
    with pytest.raises(KitError, match="都提供"):
        Kit(site, [giver("a", "x"), giver("b", "x")])
    with pytest.raises(KitError, match="实际给了 没有"):
        Kit(site, [make("a", provides=("x",))])
    quiet = giver("a", "x")
    type(quiet).provides = ()
    with pytest.raises(KitError, match="声明提供 没有"):
        Kit(site, [quiet])
    site.capabilities = frozenset({"x"})
    with pytest.raises(KitError, match="站点和插件"):
        Kit(site, [giver("a", "x")])


def test_notify_has_a_stand_in(site):
    kit = Kit(site)
    assert kit.service("notify").send(None, [1], "x", "y") == 0 and not kit.has("notify")


def test_methods_by_name(site):
    class Named(Plugin):
        name, protocol, count = "named", "0.1", 0
        slots, on, after, tasks = {"site.home": "home"}, {"site.said": "hear"}, {"named.done": "done"}, (Task("数数", "tick"),)

        def home(self, db):
            return self.count

        def hear(self):
            self.count += 1

        def done(self, db, n):
            self.count += n

        def tick(self, db):
            self.count += 100

    a, b = Named(), Named()
    kit, other = Kit(site, [a]), Kit(site, [b])
    kit.emit("site.said")
    with site.session() as db:
        kit.run_tasks(db)
        kit.after(db, "named.done", 10, wait=True)
        db.commit()
    assert kit.slot("site.home", None) == [("named", 111)] and other.slot("site.home", None) == [("named", 0)]
    with pytest.raises(KitError, match="没有这个方法"):
        Kit(site, [make("bad", slots={"site.home": "nope"})])


# ---------------------------------------------------------------- 提交后的事件


@pytest.fixture
def heard(site):
    """一个会听的插件。每次听到都往库里写一行，证明会话是新的、能提交。"""
    got = []

    def hear(db, *args):
        got.append(args)
        db.execute(insert(rows))
        db.commit()

    kit = Kit(site, [make("ear", after={"ear.heard": hear})])
    yield kit, got
    kit.stop()


def test_after_waits_for_the_commit(site, heard):
    kit, got = heard
    with site.session() as db:
        db.execute(insert(rows))
        kit.after(db, "ear.heard", 1, "二", True, None, wait=True)
        assert not got
        db.commit()
        assert got == [(1, "二", True, None)]
        assert db.scalar(select(func.count()).select_from(rows)) == 2
        db.commit()
        assert len(got) == 1  # 只发一次


def test_after_is_dropped_with_the_transaction(site, heard):
    kit, got = heard
    with site.session() as db:
        kit.after(db, "ear.heard", 1, wait=True)
        db.rollback()
        db.execute(insert(rows))
        db.commit()
    with site.session() as db:
        kit.after(db, "ear.heard", 2, wait=True)  # 没提交就关了
    assert not got


def test_after_follows_savepoints(site, heard):
    kit, got = heard
    with site.session() as db:
        kit.after(db, "ear.heard", "外", wait=True)
        with pytest.raises(Refuse):
            with db.begin_nested():
                kit.after(db, "ear.heard", "撤回的", wait=True)
                with db.begin_nested():
                    kit.after(db, "ear.heard", "里层顺利、外层撤回", wait=True)
                raise Refuse("做不成")
        with db.begin_nested():
            db.execute(insert(rows))
            db.flush()
            kit.after(db, "ear.heard", "留下的", wait=True)
        assert not got
        db.commit()
    assert got == [("外",), ("留下的",)]


def test_a_finished_savepoint_still_waits_for_the_outside(site, heard):
    """保存点顺利结束不算提交，外面撤回了就都不发。"""
    kit, got = heard
    with site.session() as db:
        with db.begin_nested():
            kit.after(db, "ear.heard", 1, wait=True)
            with db.begin_nested():
                kit.after(db, "ear.heard", 2, wait=True)
        db.rollback()
        db.execute(insert(rows))
        db.commit()
    assert not got


def test_after_by_default_does_not_hold_the_answer(site):
    gate, order = threading.Event(), []

    def slow(db, n):
        gate.wait(5)
        order.append(n)

    kit = Kit(site, [make("ear", after={"ear.heard": slow})])
    with site.session() as db:
        for n in range(3):
            kit.after(db, "ear.heard", n)
        db.commit()
    assert not order
    gate.set()
    kit.stop()  # 关闭时做完再走
    assert order == [0, 1, 2]


def test_after_errors_stay_there(site, caplog):
    got = []
    kit = Kit(site, [make("bad", after={"site.x": lambda db: 1 / 0}), make("good", after={"site.x": lambda db: got.append(1)})])
    with site.session() as db:
        kit.after(db, "site.x", wait=True)
        db.commit()
    assert got == [1] and "插件 bad 处理 site.x 出错" in caplog.text


def test_after_names_and_arguments(site, heard):
    kit, _ = heard
    with site.session() as db:
        with pytest.raises(KitError, match="无法识别"):
            kit.after(db, "nobody.did")
        with pytest.raises(TypeError, match="编号"):
            kit.after(db, "ear.heard", rows)
    for wrong in ("thing", "file.gone", "approvals.mine"):
        with pytest.raises(KitError, match="无法识别的提交后的事件"):
            Kit(site, [make("a", after={wrong: lambda db: None})])


def test_plugins_hear_each_other_by_declared_names(site):
    got = []
    talker = make("post", emits=("post.back", "post.done"))
    ear = make("draft", on={"post.back": lambda db, x: got.append(x)}, after={"post.done": lambda db: got.append("done")})
    kit = Kit(site, [ear, talker])
    with site.session() as db:
        kit.emit("post.back", db, 1)
        kit.after(db, "post.done", wait=True)
        db.commit()
        for call in (lambda: kit.emit("post.bakc", db), lambda: kit.after(db, "post.bakc")):
            with pytest.raises(KitError, match="无法识别"):
                call()
    assert got == [1, "done"]
    Kit(site, [ear])  # 对方没装，听不到，不算错
    with pytest.raises(KitError, match="没有说会发"):
        Kit(site, [make("draft", on={"post.bakc": print}), talker])
    with pytest.raises(KitError, match="只能发自己名下"):
        Kit(site, [make("a", emits=("b.done",))])


# ---------------------------------------------------------------- 业务上做不成


def test_refuse_reaches_the_page_and_can_be_caught(site):
    def do(db, ok):
        db.execute(insert(rows))
        if not ok:
            raise Refuse("文件已经不在了", 409)

    class Page(Plugin):
        name, protocol = "page", "0.1"

        def routers(self):
            r, host = APIRouter(), self.kit.host

            @r.post("/direct")
            def direct(me=host.user(), db=host.db()):
                do(db, False)

            @r.post("/approve")
            def approve(me=host.user(), db=host.db()):
                try:
                    with db.begin_nested():
                        do(db, False)
                except Refuse as e:
                    state = e.why
                db.commit()
                return {"state": state}

            return [r]

    kit = Kit(site, [Page()])
    app = FastAPI()
    app.include_router(kit.router())
    c = TestClient(app)
    got = c.post("/direct")
    assert (got.status_code, got.json()["detail"]) == (409, "文件已经不在了")
    assert c.post("/approve").json() == {"state": "文件已经不在了"}
    with site.session() as db:
        assert db.scalar(select(func.count()).select_from(rows)) == 0


# ---------------------------------------------------------------- 审阅时发现的


def test_the_site_can_stand_in_for_a_plugin(site):
    """功能还没拆成插件时，由站点先提供同样的能力。"""
    kit = Kit(site, [make("user", needs=("approval",))], provide={"approval": 7})
    assert kit.service("approval") == 7 and kit.has("approval")
    with pytest.raises(KitError, match="站点和插件"):
        Kit(site, [giver("a", "approval")], provide={"approval": 7})


def test_some_abilities_and_names_belong_to_the_site(site):
    with pytest.raises(KitError, match="只能由站点提供"):
        Kit(site, [giver("a", "step_up")])
    with pytest.raises(KitError, match="不能叫 site"):
        Kit(site, [make("site")])


def test_an_empty_looking_ability_is_still_there(site):
    assert Kit(site, [giver("a", "notify", [])]).service("notify") == []


def test_unused_uses_are_logged(site, caplog):
    caplog.set_level("INFO")
    Kit(site, [make("a", uses=("notifi",))])
    assert "notifi" in caplog.text


def test_same_thing_once_per_commit(site, heard):
    kit, got = heard
    with site.session() as db:
        with pytest.raises(Refuse):
            with db.begin_nested():
                kit.after(db, "ear.heard", 1, wait=True)
                raise Refuse("撤回")
        for n in (1, 1, True, 2, 1):  # 1 和 True 不是一回事
            kit.after(db, "ear.heard", n, wait=True)
        db.commit()
        assert got == [(1,), (True,), (2,)]
        kit.after(db, "ear.heard", 1, wait=True)
        db.commit()
    assert len(got) == 4


def test_stop_finishes_everything_first(site, caplog):
    """做的过程中又登记的也要做完；听的插件那时还没停。"""
    order = []

    class Ear(Plugin):
        name, protocol, after = "ear", "0.1", {"ear.first": "first", "ear.second": "second"}

        def first(self, db):
            order.append("一")
            self.kit.after(db, "ear.second")
            db.commit()

        def second(self, db):
            order.append("二")

        def stop(self):
            order.append("停")

    kit = Kit(site, [Ear()])
    with site.session() as db:
        kit.after(db, "ear.first")
        db.commit()
    kit.stop()
    assert order == ["一", "二", "停"]
    with site.session() as db:
        kit.after(db, "ear.first")
        db.commit()
    assert order == ["一", "二", "停"] and "没有做" in caplog.text
    kit.start()
    with site.session() as db:
        kit.after(db, "ear.second")
        db.commit()
    kit.stop()
    assert order[3:] == ["二", "停"]


def test_after_knows_who_started_it(site):
    who, got = contextvars.ContextVar("who", default="没有人"), []
    kit = Kit(site, [make("ear", after={"ear.heard": lambda db: got.append(who.get())})])
    token = who.set("小明")
    with site.session() as db:
        kit.after(db, "ear.heard")
        db.commit()
    who.reset(token)
    kit.stop()
    assert got == ["小明"]


# ---------------------------------------------------------------- 问一遍，并知道谁没答上来


def test_ask_tells_who_failed_and_undoes_only_that_one(site):
    def bad(db):
        db.execute(insert(rows).values(id=1))
        db.execute(text("SELECT * FROM no_such_table"))

    def good(db):
        db.execute(insert(rows).values(id=2))
        return {"good-1": "快满了"}

    kit = Kit(site, [make("bad", slots={"monitor.checks": bad}), make("good", slots={"monitor.checks": good}), make("quiet")])
    with site.session() as db:
        assert kit.ask(db, "monitor.checks") == ([("good", {"good-1": "快满了"})], ["bad"])
        db.commit()
        assert db.scalars(select(rows.c.id)).all() == [2]
        with pytest.raises(KitError):
            kit.ask(db, "monitor.check")


def test_declarations_may_be_properties_and_are_left_alone(site):
    class Clean(Plugin):
        name, protocol, keep = "clean", "0.1", 1
        slots = {"monitor.checks": "look"}

        @property
        def tasks(self):
            return (Task("清理", "sweep"),) if self.keep else ()

        def sweep(self, db):
            pass

        def look(self, db):
            return {}

    plugin = Clean()
    for kit in (Kit(site, [plugin]), Kit(site, [plugin])):
        assert kit.tasks[0].run == plugin.sweep and kit.slot("monitor.checks", None) == [("clean", {})]
    assert plugin.slots == {"monitor.checks": "look"}
    plugin.keep = 0
    assert kit.tasks == []


def test_last_tasks_run_after_everything_else(site):
    ran = []
    send = make("send", tasks=(Task("发送", lambda db: ran.append("发送"), last=True),))
    kit = Kit(site, [send, make("write", tasks=(Task("写", lambda db: ran.append("写")),))])
    with site.session() as db:
        kit.run_tasks(db)
    assert ran == ["写", "发送"]


@pytest.mark.parametrize("name", ["Bad", "a b", "a:b", "a.b", "1a", "", "site", "file", "menu", "monitor", "approvals", "project"])
def test_names_that_would_get_mixed_up(site, name):
    with pytest.raises(KitError):
        Kit(site, [make(name)])


def test_audit_goes_to_safety_unless_the_site_has_its_own(tmp_path):
    kept = []

    class Safety:
        def audit(self, db, user, action, target="", detail="", request=None):
            kept.append((action, target))

    for n in "ac":
        (tmp_path / n).mkdir()
    plain = Site(tmp_path / "a")
    kit = Kit(plain, [giver("safety", "safety", Safety())])
    kit.host.audit(None, None, "note.add", "3")
    assert kept == [("note.add", "3")]
    Kit(plain, []).host.audit(None, None, "x")  # 没装就什么也不做

    class Mine(Site):
        def audit(self, db, user, action, target="", detail="", request=None):
            kept.append("站点自己的")

    mine = Mine(tmp_path / "c")
    Kit(mine, [giver("safety", "safety", Safety())]).host.audit(None, None, "x")
    assert kept[1:] == ["站点自己的"]
    for it in (plain, mine):
        it.eng.dispose()


def test_listing_users_is_optional(tmp_path):
    """站点没写就是空，写了的能搜、能翻页，停用的也在。"""
    assert Host().everyone(None) is None
    here = testing.Site(tmp_path)
    here.persons = {i: Person(i, f"用户 {i}", active=i != 3) for i in (12, 3, 7)}
    kit = Kit(here, [])
    with here.session() as db:
        assert [p.id for p in kit.host.everyone(db)] == [3, 7, 12]
        assert [p.id for p in kit.host.everyone(db, skip=1, limit=1)] == [7]
        assert [(p.id, p.active) for p in kit.host.everyone(db, "3")] == [(3, False)]
    here.engine().dispose()
