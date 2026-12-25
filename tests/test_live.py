"""能随时开关插件的站点只改写 live 和 gives 两个方法，别的都跟着变。"""

import argparse

import pytest
from sqlalchemy import Column, Integer, MetaData, Table

from eavekit import Command, Host, Kind, Kit, Plugin, Setting, Shown, Task, testing

meta = MetaData()
Table("ear_rows", meta, Column("id", Integer, primary_key=True))


class Switch(Kit):
    def __init__(self, *args, **kw):
        self.off = set()
        super().__init__(*args, **kw)

    def live(self):
        return [p for p in self.plugins if p.name not in self.off]

    def gives(self, name):
        who = self.owner(name)
        return super().gives(name) and (who is None or who.name not in self.off)


class Ear(Plugin):
    name, protocol, provides, metadata = "ear", "0.1", ("ear.cards", "notify"), meta
    slots, on = {"menu.badge": "one"}, {"file.text": "hear", "file.purged": "hear"}
    emits, after = ("ear.done",), {"ear.done": "later"}
    tasks = (Task("听", "work", minutes=0),)
    kinds, notices = (Kind("card", "卡片", "see"),), ("甲",)
    commands, settings = (Command("go", "走", "go"),), (Setting("ear_n", "几个", 1),)

    def __init__(self):
        self.got = []

    def setup(self, kit):
        super().setup(kit)
        kit.provide("ear.cards", "卡片")
        kit.provide("notify", "真的通知")

    def one(self, db, user):
        return 1

    def hear(self, *args):
        self.got.append(args)

    def later(self, db):
        self.got.append("提交后")

    def work(self, db):
        self.got.append("任务")

    def see(self, db, user, ids):
        return {i: Shown("卡片") for i in ids}

    def go(self, args):
        return 0

    def start(self):
        self.got.append("开")

    def stop(self):
        self.got.append("停")


@pytest.fixture
def kit(tmp_path):
    site = testing.Site(tmp_path)
    it = Switch(site, [Ear()])
    it.prepare()
    yield it
    it.stop()
    site.engine().dispose()


def test_everything_follows_the_switch(kit):
    ear = kit.plugins[0]
    with kit.host.session() as db:
        def seen():
            ear.got.clear()
            kit.emit("file.text", 1)
            kit.after(db, "ear.done")
            db.commit()
            kit.settle()
            kit.tick()
            kit.wake("听")
            kit._jobs._wait({"听"}, float("inf"))
            kit.run_tasks(db)
            subs = argparse.ArgumentParser().add_subparsers()
            kit.add_commands(subs)
            return (kit.slot("menu.badge", db, None), kit.ask(db, "menu.badge", None)[0], kit.look(db, None, "card", [1])[1].title, len(kit.collect("notices")),
                    kit.service("ear.cards"), kit.has("ear.cards"), len(kit.task_states), list(subs.choices), ear.got[:])

        on = [("ear", 1)]
        assert seen() == (on, on, "卡片", 1, "卡片", True, 1, ["ear"], [(1,), "提交后", "任务", "任务", "任务"])
        kit.off.add("ear")
        assert seen() == ([], [], "已停用的内容", 0, None, False, 0, [], [])
        assert kit.service("notify").send() == 0  # 停用了，换成什么也不做的那个
        kit.emit("file.purged", 7)  # 清理类的照样听
        assert ear.got == [(7,)]
        assert kit.settings and kit.tasks and "ear_rows" in kit.tables and kit.pending() == []  # 这些仍是全部的
        kit.off.clear()
        assert kit.service("notify") == "真的通知"


def test_after_asks_at_the_last_moment(kit):
    ear = kit.plugins[0]
    with kit.host.session() as db:
        kit.after(db, "ear.done", wait=True)
        kit.off.add("ear")
        db.commit()
    assert ear.got == []


def test_start_skips_what_is_off(kit):
    kit.off.add("ear")
    kit.start()
    kit.stop()
    assert kit.plugins[0].got == []
    kit.off.clear()
    kit.start()
    kit.stop()
    kit.stop()
    assert kit.plugins[0].got == ["开", "停"]


def test_one_worker_for_all_events(kit):
    with kit.host.session() as db:
        for _ in range(5):
            kit.after(db, "ear.done")
            db.commit()
    kit.settle()
    assert kit.plugins[0].got == ["提交后"] * 5 and kit._line._thread is not None


def test_listening_to_a_missing_plugin_is_told(tmp_path, caplog):
    caplog.set_level("INFO")
    kit = Kit(testing.Site(tmp_path), [type("P", (Plugin,), {"name": "p", "protocol": "0.1", "on": {"post.back": print, "site.x": print, "file.text": print}})()])
    assert [r.getMessage() for r in caplog.records if "要听" in r.getMessage()] == ["插件 p 要听 post.back，但插件 post 没有装，这件事不会来"]
    assert kit.live() == kit.plugins and Host().page("/x") == ""
