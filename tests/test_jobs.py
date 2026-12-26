"""后台的活：定时任务各跑各的、固定钟点、马上跑、上次结果；关闭时不被卡住的一件拖着。"""

import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from eavekit import Kit, KitError, Plugin, Task, testing
from eavekit.jobs import Jobs, Line

EAST = timezone(timedelta(hours=8))


def make(name_, **attrs) -> Plugin:
    return type(name_.title(), (Plugin,), {"name": name_, "protocol": "0.1", **attrs})()


def until(what, seconds=5):
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "等不到"
        time.sleep(0.005)


@pytest.fixture
def site(tmp_path):
    it = testing.Site(tmp_path)
    yield it
    it.engine().dispose()


def test_a_slow_task_does_not_hold_the_others(site):
    go, ran = threading.Event(), []
    kit = Kit(site, [make("p", tasks=(Task("慢的", lambda db: (ran.append("慢"), go.wait(5)), minutes=0), Task("快的", lambda db: ran.append("快"), minutes=0),
                                     Task("发送", lambda db: ran.append("发"), minutes=0, last=True)))])
    kit.tick(patience=0.1)
    until(lambda: "发" in ran)
    assert ran.index("快") < ran.index("发")
    kit.tick(patience=0.1)
    until(lambda: ran.count("发") == 2)
    assert ran.count("慢") == 1 and [s.running for s in kit.task_states] == [True, False, False]  # 没跑完的不叠着跑
    go.set()
    kit.stop()
    assert not any(s.running for s in kit.task_states)


def test_wake_runs_now_and_once_more_if_busy(site):
    go, started, ran = threading.Event(), threading.Event(), []

    def send(db):
        ran.append(db.scalar(text("SELECT 1")))
        started.set()
        go.wait(5)

    kit = Kit(site, [make("p", tasks=(Task("发送", send, minutes=60),))])
    kit.wake("发送")
    assert started.wait(5)
    kit.wake("发送")
    kit.wake("发送")  # 跑着的时候叫几次，都只再来一次
    go.set()
    until(lambda: len(ran) == 2 and not kit.task_states[0].running)
    kit.tick()
    assert ran == [1, 1]  # 刚叫过，不到点
    with pytest.raises(KitError, match="没有定时任务"):
        kit.wake("没有的")
    kit.stop()
    kit.wake("发送")
    assert len(ran) == 2  # 关了就不跑


def test_waking_from_many_threads_never_loses_the_last_one(site):
    """每个线程先写下自己的，再叫一声。都叫完以后，最后跑的那次要看得到所有人写的。"""
    wrote, saw = [], []
    kit = Kit(site, [make("p", tasks=(Task("发送", lambda db: saw.append(len(wrote)), minutes=60),))])

    def go():
        for _ in range(50):
            wrote.append(1)
            kit.wake("发送")

    many = [threading.Thread(target=go) for _ in range(8)]
    [t.start() for t in many]
    [t.join() for t in many]
    until(lambda: saw and saw[-1] == 400)
    kit.stop()


def test_states_tell_what_went_wrong(site):
    bad = [True]

    def work(db):
        if bad[0]:
            raise ValueError("带着隐私的话")

    kit = Kit(site, [make("p", tasks=(Task("干活", work, minutes=0),))])
    assert kit.task_states[0].started is None
    with site.session() as db:
        kit.run_tasks(db)
        kit.run_tasks(db)
        one = kit.task_states[0]
        assert (one.error, one.failed, one.running) == ("ValueError", 2, False) and one.started
        bad[0] = False
        kit.run_tasks(db)
    assert (kit.task_states[0].error, kit.task_states[0].failed) == ("", 0)


def test_at_runs_once_a_day_even_after_a_restart(site):
    ran = []

    def day(d, h, m=0):
        site.clock = datetime(2026, 1, d, h, m, tzinfo=EAST)

    def fresh():
        return Kit(site, [make("p", tasks=(Task("早报", lambda db: ran.append(site.clock.day), at="08:00"),))])

    def run(kit):
        with site.session() as db:
            kit.run_tasks(db)

    kit = fresh()
    assert "建表 plugin_tasks" in kit.plan()
    kit.prepare()
    assert kit.pending() == [] and "plugin_tasks" in kit.tables
    day(1, 22)
    run(kit)
    assert ran == []  # 晚上刚装好，不补早上的
    day(2, 7, 59)
    run(kit)
    assert ran == []
    day(2, 8)
    run(kit)
    run(kit)
    run(fresh())  # 重启了也不再跑
    assert ran == [2]
    day(5, 9)
    run(fresh())  # 停了几天，当天的补，隔天的不补
    assert ran == [2, 5]


def test_at_first_seen_before_the_hour_runs_that_day(site):
    ran = []
    kit = Kit(site, [make("p", tasks=(Task("早报", lambda db: ran.append(1), at="08:00"),))])
    kit.prepare()
    for h in (7, 8, 9):
        site.clock = datetime(2026, 1, 1, h, tzinfo=EAST)
        kit.tick()
    assert ran == [1]


def test_at_is_claimed_by_one_process(site):
    ran = []
    kits = [Kit(site, [make("p", tasks=(Task("早报", lambda db: ran.append(1), at="08:00"),))]) for _ in range(2)]
    kits[0].prepare()
    for h in (7, 8):
        site.clock = datetime(2026, 1, 1, h, tzinfo=EAST)
        for kit in kits:
            kit.tick()
    assert ran == [1]


def test_at_is_tried_again_the_same_day(site, monkeypatch):
    ran = []

    def work(db):
        ran.append(site.clock.day)
        raise OSError("断网")

    kit = Kit(site, [make("p", tasks=(Task("早报", work, at="08:00"),))])
    kit.prepare()
    monkeypatch.setattr(Jobs, "retry_after", 0.0)
    for d, h in ((1, 7), (1, 8), (1, 9), (1, 10), (1, 11), (1, 12), (2, 7)):
        site.clock = datetime(2026, 1, d, h, tzinfo=EAST)
        kit.tick()
    assert ran == [1, 1, 1, 1]  # 连第一次最多四次，不拖到第二天
    monkeypatch.setattr(Jobs, "retry_after", 600.0)
    site.clock = datetime(2026, 1, 2, 8, tzinfo=EAST)
    kit.tick()
    kit.tick()
    assert ran == [1, 1, 1, 1, 2]  # 失败后要隔一阵


def test_run_tasks_and_wake_do_not_overlap(site):
    ran, box = [], {}

    def work(db):
        ran.append(1)
        if len(ran) == 1:
            box["kit"].wake("干活")

    kit = box["kit"] = Kit(site, [make("p", tasks=(Task("干活", work, minutes=60),))])
    with site.session() as db:
        kit.run_tasks(db)
    until(lambda: len(ran) == 2)
    kit.stop()


def test_stop_ends_a_waiting_tick(site):
    go = threading.Event()
    kit = Kit(site, [make("p", tasks=(Task("卡住", lambda db: go.wait(20), minutes=0),))])
    ticking = threading.Thread(target=kit.tick, daemon=True)
    ticking.start()
    until(lambda: kit.task_states[0].running)
    kit.stop(patience=0)
    ticking.join(2)
    assert not ticking.is_alive()
    go.set()


def test_leaving_without_stop_still_finishes(tmp_path):
    """命令行做完就退出，没有调 stop，提交后的事也要做。"""
    file = tmp_path / "go.py"
    file.write_text(f"""
import time
from pathlib import Path
from eavekit import Kit, Plugin, testing

class P(Plugin):
    name, protocol, emits, after = "p", "0.1", ("p.x",), {{"p.x": "hear"}}
    def hear(self, db):
        time.sleep(0.3)
        print("做了")

kit = Kit(testing.Site(Path({str(tmp_path)!r})), [P()])
with kit.host.session() as db:
    kit.after(db, "p.x")
    db.commit()
""", "utf-8")
    env = {k: v for k, v in os.environ.items() if k != "EAVEKIT_TEST_DB"} | {"PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, str(file)], capture_output=True, text=True, encoding="utf-8", env=env, timeout=30)
    assert done.stdout.strip() == "做了", done.stderr


def test_no_at_no_table(site):
    kit = Kit(site, [make("p", tasks=(Task("早报", print),))])
    kit.prepare()
    assert [t for t in kit.tables if t != "plugin_locks"] == ["plugin_migrations"]
    for wrong in ("8:00", "24:00", "08:60", "早上"):
        with pytest.raises(KitError, match="08:00"):
            Kit(site, [make("p", tasks=(Task("早报", print, at=wrong),))])


def test_stop_does_not_wait_forever(site, caplog):
    go = threading.Event()
    kit = Kit(site, [make("p", tasks=(Task("卡住", lambda db: go.wait(20), minutes=0),), emits=("p.x",), after={"p.x": lambda db: go.wait(20)})])
    kit.tick(patience=0)
    with Kit(site).host.session() as db:
        kit.after(db, "p.x")
        kit.after(db, "p.x", 2)
        db.commit()
    begin = time.monotonic()
    kit.stop(patience=0.2)
    assert time.monotonic() - begin < 2
    assert "还没跑完" in caplog.text and "后面还有 1 件没做" in caplog.text
    go.set()


def test_settle_inside_an_event_does_not_hang(site):
    done = []

    def hear(db):
        kit.settle()
        done.append(1)

    kit = Kit(site, [make("p", emits=("p.x",), after={"p.x": hear})])
    with site.session() as db:
        kit.after(db, "p.x")
        db.commit()
    kit.settle()
    assert done == [1]


def test_slow_events_are_named(site, caplog, monkeypatch):
    monkeypatch.setattr(Line, "slow", 0.0)
    kit = Kit(site, [make("p", emits=("p.x",), after={"p.x": lambda db: time.sleep(0.01)})])
    with site.session() as db:
        kit.after(db, "p.x")
        db.commit()
    kit.stop()
    assert "p.x 做了" in caplog.text


def test_failed_start_stops_what_was_opened(site):
    log = []

    def plugin(name, bad=False):
        def start(self):
            log.append(f"{name}开")
            if bad:
                raise RuntimeError("起不来")

        return make(name, start=start, stop=lambda self: log.append(f"{name}停"))

    with pytest.raises(RuntimeError, match="起不来"):
        (kit := Kit(site, [plugin("a"), plugin("b", bad=True), plugin("c")])).start()
    kit.stop()  # 站点又停一遍，不再叫插件
    assert log == ["a开", "b开", "b停", "a停"]
